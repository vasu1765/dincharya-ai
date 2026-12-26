import unittest
from datetime import datetime, timedelta, timezone

from dincharya import conflict_disclosure_receipt as cd

IST = timezone(timedelta(hours=5, minutes=30))
NOW = datetime(2026, 12, 8, 10, 0, tzinfo=IST)
UUID_P = "11111111-1111-4111-8111-111111111111"
CTX = dict(owner_id=11, bot_id=22, origin="chat:11")
SPAN = (datetime(2026, 12, 20, 0, 0, tzinfo=IST), datetime(2026, 12, 30, 0, 0, tzinfo=IST))


def row(i, title="", dur=30, offsets=(10, 60), prop=(5,)):
    start = datetime(2026, 12, 20, 9, 0, tzinfo=IST) + timedelta(hours=i)
    return dict(proposed_start=start, proposed_end=start + timedelta(minutes=30), existing_id=f"occ-{i:03d}",
                existing_revision=i + 1, existing_title=title, existing_start=start + timedelta(minutes=10),
                existing_end=start + timedelta(minutes=10 + dur), existing_offsets=list(offsets),
                proposed_offsets=list(prop))


def entry(i, **kw):
    return cd.ConflictEntry(**{**row(i, **kw), "existing_offsets": tuple(row(i, **kw)["existing_offsets"]),
                               "proposed_offsets": tuple(row(i, **kw)["proposed_offsets"])})


class FakeRepo:
    """Stands in for the database. `db` is shared state; new instances model a gateway restart."""
    def __init__(self, db):
        self.db = db
        self.calls = []

    def fetch_conflicts(self, owner, bot, proposal, rev, s, e):
        self.calls.append((owner, bot, proposal, rev, s, e))   # no limit parameter exists
        return list(self.db["rows"])

    def current_epoch(self, owner, bot):
        return self.db["epoch"]

    def create_offer(self, o):
        self.db["offers"][o.offer_id] = o

    def get_offer(self, oid):
        return self.db["offers"].get(oid)

    def record_page_ack(self, oid, page, mid, attempt=None):
        o = self.db["offers"][oid]
        if page not in o.page_message_ids:
            o.page_message_ids[page] = mid
            if attempt is not None:
                o.page_ack_attempts[page] = attempt
        elif attempt is not None and o.page_message_ids[page] == mid:
            o.page_ack_attempts[page] = attempt

    def record_send_attempt(self, oid, page):
        o = self.db["offers"][oid]
        o.page_attempts[page] = o.page_attempts.get(page, 0) + 1
        return o.page_attempts[page]

    def record_inspection(self, oid, page):
        self.db["offers"][oid].inspected_pages.add(page)

    def cancel_offer(self, oid, now):
        self.db["offers"][oid].cancelled = True

    def consume_offer(self, oid, receipt, request_id, now):
        """Atomic: mark consumed + journal in one step; `fault` injects a failure at a step and rolls back."""
        o = self.db["offers"][oid]
        if o.consumed or o.cancelled:
            return None
        fault = self.db.get("fault")
        snap = (o.consumed, len(self.db["journal"]))
        try:
            if fault == "before_mark":
                raise RuntimeError("fault before mark")
            o.consumed = True
            if fault == "after_mark":
                raise RuntimeError("fault after mark")
            self.db["journal"].append((oid, receipt, request_id))
            if fault == "after_journal":
                raise RuntimeError("fault after journal")
        except Exception:
            o.consumed = snap[0]
            del self.db["journal"][snap[1]:]
            raise
        return ({"proposal_id": o.proposal_id, "revision": o.proposal_revision, "decision": "accept"},
                {"request_id": request_id, "receipt_sha256": receipt})


class FakeTransport:
    def __init__(self, script=None):
        self.next = 900
        self.script = script or {}   # call index (1-based) -> "fail" | "timeout" | "wrong" | "none" | int
        self.sent = []

    def send(self, chat_id, text):
        n = len(self.sent) + 1
        self.sent.append(text)
        act = self.script.get(n)
        if act == "fail":
            raise ConnectionError("send failed")
        if act == "timeout":
            raise TimeoutError()
        if act == "none":
            return {}
        if act == "wrong":
            return {"message_id": 901}      # id of the first page
        self.next += 1
        return {"message_id": self.next}


def newdb(n=25, titles=None):
    return {"rows": [row(i, title=(titles or {}).get(i, "")) for i in range(n)], "epoch": 7, "offers": {}, "journal": []}


def open_and_serve(db, script=None, n_items=8, max_chars=cd.PAGE_CHAR_BUDGET):
    repo, tr = FakeRepo(db), FakeTransport(script)
    gw = cd.Gateway(repo, tr)
    offer, texts = gw.open_offer(offer_id="off-1", proposal_id=UUID_P, proposal_revision=3, spans=[SPAN],
                                 expires_at=NOW + timedelta(minutes=5), max_items=n_items, max_chars=max_chars, **CTX)
    un = gw.serve_pages(offer, texts, chat_id=11)
    return gw, offer, texts, un


def approve(gw, token, **over):
    a = dict(CTX, callback_message_id=None, spans=[SPAN], request_id=1, now=NOW)
    a.update(over)
    return gw.handle_approval(token, **a)


class Rendered(unittest.TestCase):
    def test_cross_midnight_shows_both_dates_offsets_times_durations(self):
        s = datetime(2026, 12, 20, 23, 40, tzinfo=IST)
        e = cd.ConflictEntry(s, s + timedelta(minutes=60), "occ-x", 4,
                             s + timedelta(minutes=5), s + timedelta(minutes=95), (15, 120), (10, 30))
        txt = cd.render_pages([e])[0]
        for needle in ("Sun, 20 Dec 2026, 11:40 PM to 12:40 AM next day (1 hour)", "30 min before, 10 min before",
                       "11:45 PM to 1:15 AM next day (1 hour 30 min)", "2 hours before, 15 min before"):
            self.assertIn(needle, txt)

    def test_same_day_single_date_form_and_title(self):
        txt = cd.render_pages([entry(0, title="Standup")])[0]
        for n in ("9:00 AM", "30 min", "Page 1 of 1", "overlaps Standup"):
            self.assertIn(n, txt)

    def test_unrenderable_pair_blocks_offer(self):
        r = row(0)
        r["proposed_start"] = r["proposed_start"].replace(tzinfo=None)
        with self.assertRaises(cd.NotRenderable):
            cd.paginate([cd.ConflictEntry(**{**r, "existing_offsets": (1,), "proposed_offsets": (1,)})])


class Paging(unittest.TestCase):
    def test_25_items_three_pages_by_count(self):
        pages = cd.paginate([entry(i) for i in range(25)], max_items=10)
        self.assertEqual([len(p) for p in pages], [10, 10, 5])

    def test_long_names_split_by_char_budget(self):
        names = {i: f"occ-{i:03d}" + "N" * 5000 for i in range(20)}
        ents = [entry(i, title=names[i]) for i in range(20)]
        texts = cd.render_pages(ents, max_items=50)
        self.assertGreater(len(texts), 1)
        for t in texts:
            self.assertLessEqual(len(t), cd.PAGE_CHAR_BUDGET)
            self.assertLess(len(t), cd.TELEGRAM_TEXT_LIMIT)
        self.assertIn("name shortened", texts[0])
        joined = "\n".join(texts)
        for i in range(20):
            self.assertIn(f"occ-{i:03d}", joined)

    def test_every_entry_appears_exactly_once(self):
        texts = cd.render_pages([entry(i, title=f"occ-{i:03d} " + "x" * 150) for i in range(40)])
        joined = "\n".join(texts)
        for i in range(40):
            self.assertEqual(joined.count(f"overlaps occ-{i:03d} "), 1)


class Retrieval(unittest.TestCase):
    def test_returns_more_than_agenda_limit(self):
        repo = FakeRepo(newdb(40))
        got = cd.fetch_complete_conflicts(repo, owner_id=11, bot_id=22, proposal_id=UUID_P,
                                          proposal_revision=3, spans=[SPAN])
        self.assertEqual(len(got), 40)       # > 16 (ui_agenda_v2 LIMIT)
        self.assertEqual(len(repo.calls[0]), 6)

    def test_one_call_per_span_and_duplicates_rejected(self):
        db = newdb(3)
        repo = FakeRepo(db)
        with self.assertRaises(cd.IncompleteRetrieval):
            cd.fetch_complete_conflicts(repo, owner_id=11, bot_id=22, proposal_id=UUID_P,
                                        proposal_revision=3, spans=[SPAN, SPAN])
        self.assertEqual(len(repo.calls), 2)

    def test_malformed_row_rejected(self):
        db = newdb(2)
        del db["rows"][1]["existing_title"]
        with self.assertRaises(cd.IncompleteRetrieval):
            cd.fetch_complete_conflicts(FakeRepo(db), owner_id=11, bot_id=22, proposal_id=UUID_P,
                                        proposal_revision=3, spans=[SPAN])


class Serving(unittest.TestCase):
    def test_all_served_offers_approval(self):
        gw, o, texts, un = open_and_serve(newdb(25))
        self.assertEqual(un, [])
        self.assertEqual(o.page_count, 4 if len(texts) == 4 else len(texts))
        self.assertTrue(gw.approval_offered("off-1"))
        self.assertEqual(gw.token_for("off-1"), cd.make_token("off-1", o.digest))

    def test_each_failure_mode_on_each_page_blocks_approval(self):
        for mode in ("fail", "timeout", "wrong", "none"):
            for page in (1, 2, 3, 4):
                if mode == "wrong" and page == 1:
                    continue     # there is no earlier page to collide with
                gw, o, texts, un = open_and_serve(newdb(25), {page: mode})
                self.assertEqual(un, [page], (mode, page))
                self.assertFalse(gw.approval_offered("off-1"))
                with self.assertRaises(cd.ApprovalRefused):
                    gw.token_for("off-1")
                with self.assertRaises(cd.ApprovalRefused):
                    approve(gw, cd.make_token("off-1", o.digest), callback_message_id=999)

    def test_non_int_ack_not_accepted(self):
        gw, o, texts, un = open_and_serve(newdb(3), {1: "none"})
        self.assertEqual(un, [1])

    def test_retry_of_failed_page_recovers(self):
        db = newdb(25)
        gw, o, texts, un = open_and_serve(db, {2: "timeout"})
        self.assertEqual(un, [2])
        # resend only page 2
        self.assertEqual(gw.page_status("off-1", 2), "UNKNOWN")
        self.assertTrue(gw.send_page(o, texts, 2, 11))
        self.assertEqual(gw.repo.get_offer("off-1").page_attempts[2], 2)
        self.assertTrue(gw.approval_offered("off-1"))

    def test_stored_message_id_not_overwritten(self):
        gw, o, texts, un = open_and_serve(newdb(3))
        first = gw.repo.get_offer("off-1").page_message_ids[1]
        gw.repo.record_page_ack("off-1", 1, 99999)
        self.assertEqual(gw.repo.get_offer("off-1").page_message_ids[1], first)


class Approval(unittest.TestCase):
    def setUp(self):
        self.db = newdb(25)
        self.gw, self.o, self.texts, _ = open_and_serve(self.db)
        self.tok = self.gw.token_for("off-1")
        self.final = self.o.page_message_ids[self.o.page_count]

    def ok(self, **kw):
        return approve(self.gw, self.tok, callback_message_id=kw.pop("callback_message_id", self.final), **kw)

    def test_good_consumes_and_journals_once(self):
        self.assertTrue(self.ok())
        self.assertEqual(len(self.db["journal"]), 1)
        self.assertEqual(self.db["journal"][0][1], cd.receipt_sha256(self.o))
        with self.assertRaises(cd.ApprovalRefused):
            self.ok()

    def test_token_has_no_secret(self):
        self.assertEqual(self.tok, f"off-1.{self.o.digest}")

    def test_mismatch_each_field(self):
        for k, v in (("owner_id", 12), ("bot_id", 23), ("origin", "chat:99"), ("callback_message_id", self.final - 1)):
            with self.assertRaises(cd.ApprovalRefused, msg=k):
                self.ok(**{k: v})
        for tok in ("nope", "off-2." + self.o.digest, "off-1." + "0" * 64, "off-1.short"):
            with self.assertRaises(cd.ApprovalRefused, msg=tok):
                approve(self.gw, tok, callback_message_id=self.final)

    def test_expired(self):
        with self.assertRaises(cd.ApprovalRefused):
            self.ok(now=NOW + timedelta(minutes=5))

    def test_stale_set_requires_repreview(self):
        self.db["rows"].pop()
        with self.assertRaises(cd.StaleSet) as c:
            self.ok()
        self.assertIn("re-preview", str(c.exception))

    def test_changed_revision_is_stale(self):
        self.db["rows"][0]["existing_revision"] += 1
        with self.assertRaises(cd.StaleSet):
            self.ok()

    def test_epoch_change_refused(self):
        self.db["epoch"] = 8
        with self.assertRaises(cd.ApprovalRefused) as c:
            self.ok()
        self.assertIn("epoch", str(c.exception))
        self.assertEqual(self.db["journal"], [])

    def test_approval_refused_unless_every_page_served(self):
        for page in range(1, len(self.texts) + 1):
            db = newdb(25)
            gw, o, _, un = open_and_serve(db, {page: "fail"})
            self.assertEqual(un, [page])
            # even a forged-but-well-formed token cannot approve
            with self.assertRaises(cd.ApprovalRefused):
                approve(gw, cd.make_token("off-1", o.digest),
                        callback_message_id=max(o.page_message_ids.values()))
            self.assertEqual(db["journal"], [])


class Restart(unittest.TestCase):
    def test_restart_with_valid_offer_accepts(self):
        db = newdb(25)
        gw, o, _, _ = open_and_serve(db)
        tok, final = gw.token_for("off-1"), o.page_message_ids[o.page_count]
        gw2 = cd.Gateway(FakeRepo(db), FakeTransport())     # new process, no in-memory state
        self.assertTrue(approve(gw2, tok, callback_message_id=final))

    def test_restart_with_expired_refuses(self):
        db = newdb(25)
        gw, o, _, _ = open_and_serve(db)
        tok, final = gw.token_for("off-1"), o.page_message_ids[o.page_count]
        gw2 = cd.Gateway(FakeRepo(db), FakeTransport())
        with self.assertRaises(cd.ApprovalRefused):
            approve(gw2, tok, callback_message_id=final, now=NOW + timedelta(hours=1))

    def test_restart_with_consumed_refuses(self):
        db = newdb(25)
        gw, o, _, _ = open_and_serve(db)
        tok, final = gw.token_for("off-1"), o.page_message_ids[o.page_count]
        approve(gw, tok, callback_message_id=final)
        gw2 = cd.Gateway(FakeRepo(db), FakeTransport())
        with self.assertRaises(cd.ApprovalRefused):
            approve(gw2, tok, callback_message_id=final)
        self.assertEqual(len(db["journal"]), 1)


class JournalShape(unittest.TestCase):
    def test_intent_shape_validates_against_journal(self):
        gw, o, _, _ = open_and_serve(newdb(3))
        obj, ev = cd.approval_consumption_intent(o, 5)
        self.assertEqual(set(obj), {"proposal_id", "revision", "decision"})
        self.assertEqual(set(ev), {"request_id", "receipt_sha256"})
        self.assertEqual(len(ev["receipt_sha256"]), 64)
        try:
            from dincharya import authority_journal as aj
        except Exception:
            self.skipTest("authority_journal not importable")
        aj._uuid(obj["proposal_id"], "p")
        aj._digest(ev["receipt_sha256"], "d")


class Digest(unittest.TestCase):
    def test_order_independent(self):
        a = [entry(i) for i in range(20)]
        self.assertEqual(cd.digest(a), cd.digest(list(reversed(a))))

    def test_versioned_and_hex(self):
        self.assertIn(cd.DIGEST_VERSION, cd.canonical_bytes([entry(0)]).decode())
        self.assertEqual(len(cd.digest([entry(0)])), 64)

    def test_changes_alter_digest(self):
        base = cd.digest([entry(0)])
        self.assertNotEqual(base, cd.digest([entry(0, offsets=(10, 61))]))
        self.assertNotEqual(base, cd.digest([entry(0, prop=(6,))]))
        self.assertNotEqual(base, cd.digest([entry(0, title="renamed")]))

    def test_offset_order_does_not_matter(self):
        self.assertEqual(cd.digest([entry(0, offsets=(60, 10))]), cd.digest([entry(0, offsets=(10, 60))]))


if __name__ == "__main__":
    unittest.main()
