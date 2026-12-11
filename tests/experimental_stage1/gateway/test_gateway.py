"""Offline gateway tests: fake repository + simulated transport only (no Telegram, no network, no DB)."""
import unittest
from datetime import timedelta

from dincharya import conflict_disclosure_receipt as cd
from dincharya import conflict_gateway_routing as rt
from experimental_stage1.disclosure import test_disclosure as base

CTX, NOW, SPAN, UUID_P = base.CTX, base.NOW, base.SPAN, base.UUID_P
LONG = "L" * 300


def serve(db, script=None, **kw):
    return base.open_and_serve(db, script, **kw)


def upd(o, action, page, mid, **over):
    u = dict(data=rt.make_callback(action, "off-1", page), from_id=11, bot_id=22, origin="chat:11",
             message_id=mid, update_id=77)
    u.update(over)
    return u


def route(gw, u, now=NOW):
    return rt.route_callback(gw, u, owner_id=11, bot_id=22, origin="chat:11", now=now)


class Retrieval(unittest.TestCase):
    def test_40_and_120_rows_complete_with_full_titles(self):
        for n in (40, 120):
            db = base.newdb(n, {0: LONG})
            got = cd.fetch_complete_conflicts(base.FakeRepo(db), owner_id=11, bot_id=22, proposal_id=UUID_P,
                                              proposal_revision=3, spans=[SPAN])
            self.assertEqual(len(got), n)
            self.assertEqual(got[0].existing_title, LONG)       # FULL title, not shortened

    def test_sql_adapter_no_limit_and_param_order(self):
        seen = []

        def execute(sql, params):
            seen.append((sql, params))
            return [tuple(r[c] for c in cd._SQL_COLUMNS) for r in base.newdb(120)["rows"]]
        rows = cd.SqlConflictFetcher(execute).fetch_conflicts(11, 22, UUID_P, 3, *SPAN)
        self.assertEqual(len(rows), 120)
        self.assertIn("beta.ui_conflicts_v1", seen[0][0])
        self.assertNotIn("limit", seen[0][0].lower())
        self.assertEqual(seen[0][1], (11, 22, UUID_P, 3, *SPAN))
        with self.assertRaises(cd.IncompleteRetrieval):
            cd.SqlConflictFetcher(lambda s, p: [(1, 2)]).fetch_conflicts(11, 22, UUID_P, 3, *SPAN)

    def test_short_retrieval_refuses_render(self):
        repo = base.FakeRepo(base.newdb(30))
        with self.assertRaises(cd.IncompleteRetrieval):
            cd.Gateway(repo, base.FakeTransport()).open_offer(
                offer_id="off-1", proposal_id=UUID_P, proposal_revision=3, spans=[SPAN], declared_count=31,
                expires_at=NOW + timedelta(minutes=5), **CTX)
        self.assertEqual(repo.db["offers"], {})
        # declared by the repository hook
        repo.count_conflicts = lambda *a: 31
        with self.assertRaises(cd.IncompleteRetrieval):
            cd.fetch_complete_conflicts(repo, owner_id=11, bot_id=22, proposal_id=UUID_P, proposal_revision=3,
                                        spans=[SPAN])
        repo.count_conflicts = lambda *a: 30
        self.assertEqual(len(cd.fetch_complete_conflicts(repo, owner_id=11, bot_id=22, proposal_id=UUID_P,
                                                         proposal_revision=3, spans=[SPAN])), 30)


    def test_sql_count_is_strict_and_accepts_generator_spans(self):
        params = (11, 22, UUID_P, 3, *SPAN)
        seen = []

        def execute(sql, args):
            seen.append((sql, args))
            if sql == cd.SQL_CONFLICT_COUNT:
                return [(1,)]
            return [tuple(row[key] for key in cd._SQL_COLUMNS) for row in base.newdb(1)["rows"]]

        rows = cd.fetch_complete_conflicts(cd.SqlConflictFetcher(execute), owner_id=11, bot_id=22,
                                          proposal_id=UUID_P, proposal_revision=3, spans=iter([SPAN]))
        self.assertEqual(len(rows), 1)
        self.assertEqual(seen, [(cd.SQL_CONFLICT_COUNT, params), (cd.SQL_CONFLICTS, params)])
        for result in ([], [(1,), (2,)], [(True,)], [(-1,)], [(None,)], [(1, 2)]):
            with self.subTest(result=result), self.assertRaises(cd.IncompleteRetrieval):
                cd.SqlConflictFetcher(lambda *_: result).count_conflicts(*params)


class LongTitles(unittest.TestCase):
    def setUp(self):
        self.db = base.newdb(25, {9: LONG})          # row 9 lands on page 2 (8 per page)
        self.gw, self.o, self.texts, un = serve(self.db)
        self.assertEqual(un, [])
        self.final = self.o.page_message_ids[self.o.page_count]
        self.page = next(n for n, t in enumerate(self.texts, 1) if "name truncated" in t)
        self.ctx = dict(CTX, now=NOW)

    def test_summary_shortened_full_available_and_approval_gated(self):
        self.assertNotIn(LONG, "\n".join(self.texts))
        self.assertEqual(self.o.truncated_pages, (self.page,))
        with self.assertRaises(cd.ApprovalRefused) as c:
            base.approve(self.gw, self.gw.token_for("off-1"), callback_message_id=self.final)
        self.assertIn("not inspected", str(c.exception))
        self.assertEqual(self.db["journal"], [])
        chunks = self.gw.inspect_page("off-1", self.page, message_id=self.o.page_message_ids[self.page], **self.ctx)
        self.assertIn(LONG, "\n".join(chunks))
        self.assertEqual(self.o.inspected_pages, {self.page})
        self.assertTrue(base.approve(self.gw, self.gw.token_for("off-1"), callback_message_id=self.final))

    def test_inspecting_another_page_does_not_help(self):
        other = 1 if self.page != 1 else 2
        self.gw.inspect_page("off-1", other, message_id=self.o.page_message_ids[other], **self.ctx)
        with self.assertRaises(cd.ApprovalRefused):
            base.approve(self.gw, self.gw.token_for("off-1"), callback_message_id=self.final)

    def test_inspect_needs_matching_page_message(self):
        with self.assertRaises(cd.ApprovalRefused):
            self.gw.inspect_page("off-1", self.page, message_id=self.o.page_message_ids[1 if self.page != 1 else 2],
                                 **self.ctx)
        self.assertEqual(self.o.inspected_pages, set())

    def test_huge_title_inspection_is_chunked_without_loss(self):
        huge = "H" * 9000
        db = base.newdb(3, {1: huge})
        gw, o, _, _ = serve(db)
        ch = gw.inspect_page("off-1", 1, message_id=o.page_message_ids[1], **self.ctx)
        self.assertGreater(len(ch), 1)
        self.assertTrue(all(len(c) <= cd.INSPECT_CHUNK for c in ch))
        self.assertEqual(sum(c.count("H") for c in ch), 9000)


class Consume(unittest.TestCase):
    def test_atomic_each_fault_leaves_unconsumed_then_single_consume(self):
        for fault in ("before_mark", "after_mark", "after_journal"):
            db = base.newdb(5)
            gw, o, _, _ = serve(db)
            tok, final = gw.token_for("off-1"), o.page_message_ids[o.page_count]
            db["fault"] = fault
            with self.assertRaises(cd.ApprovalRefused, msg=fault):
                base.approve(gw, tok, callback_message_id=final)
            self.assertFalse(o.consumed, fault)
            self.assertEqual(db["journal"], [], fault)
            db["fault"] = None
            obj, ev = base.approve(gw, tok, callback_message_id=final)
            self.assertEqual(obj["decision"], "accept")
            self.assertEqual(ev["receipt_sha256"], cd.receipt_sha256(o))
            self.assertTrue(o.consumed)
            with self.assertRaises(cd.ApprovalRefused):
                base.approve(gw, tok, callback_message_id=final)
            self.assertEqual(len(db["journal"]), 1)

    def test_repo_returning_none_is_refusal(self):
        db = base.newdb(3)
        gw, o, _, _ = serve(db)
        gw.repo.consume_offer = lambda *a: None
        with self.assertRaises(cd.ApprovalRefused):
            base.approve(gw, gw.token_for("off-1"), callback_message_id=o.page_message_ids[o.page_count])


class Binding(unittest.TestCase):
    def setUp(self):
        self.db = base.newdb(25)
        self.repo, self.tr = base.FakeRepo(self.db), base.FakeTransport()
        self.gw = cd.Gateway(self.repo, self.tr)
        self.o, self.texts = self.gw.open_offer(offer_id="off-1", proposal_id=UUID_P, proposal_revision=3,
                                                spans=[SPAN], expires_at=NOW + timedelta(minutes=5), **CTX)

    def test_ack_digest_and_message_mismatch_refused(self):
        a = self.repo.record_send_attempt("off-1", 1)
        good = cd.page_digest(self.texts[0])
        with self.assertRaises(cd.ApprovalRefused):
            self.gw.acknowledge_page("off-1", 1, 901, cd.page_digest(self.texts[1]), a)     # wrong page digest
        with self.assertRaises(cd.ApprovalRefused):
            self.gw.acknowledge_page("off-1", 1, "901", good, a)                           # non-int message id
        self.assertTrue(self.gw.acknowledge_page("off-1", 1, 901, good, a))
        a2 = self.repo.record_send_attempt("off-1", 2)
        with self.assertRaises(cd.ApprovalRefused):                                         # id of page 1
            self.gw.acknowledge_page("off-1", 2, 901, cd.page_digest(self.texts[1]), a2)
        with self.assertRaises(cd.ApprovalRefused):                                         # page out of range
            self.gw.acknowledge_page("off-1", 99, 905, good, 1)
        self.assertEqual(self.o.page_message_ids, {1: 901})

    def test_page_binding_on_callback(self):
        self.gw.serve_pages(self.o, self.texts, 11)
        o = self.repo.get_offer("off-1")
        self.gw.check_binding(o, 2, o.page_message_ids[2], cd.page_digest(self.texts[1]))
        with self.assertRaises(cd.ApprovalRefused):
            self.gw.check_binding(o, 2, o.page_message_ids[1])
        with self.assertRaises(cd.ApprovalRefused):
            self.gw.check_binding(o, 2, o.page_message_ids[2], cd.page_digest(self.texts[0]))


class Routing(unittest.TestCase):
    def setUp(self):
        self.db = base.newdb(25, {9: LONG})
        self.gw, self.o, self.texts, _ = serve(self.db)
        self.mid = self.o.page_message_ids
        self.final = self.mid[self.o.page_count]
        self.page = self.o.truncated_pages[0]

    def snapshot(self):
        o = self.o
        return (o.consumed, o.cancelled, set(o.inspected_pages), dict(o.page_attempts), len(self.db["journal"]))

    def test_malformed_unknown_refused_without_side_effects(self):
        before = self.snapshot()
        calls = len(self.gw.repo.calls)
        for data in (None, 5, "", "approve", "approve|off-1", "approve|off-1|0", "approve|off-1|-1", "approve|off-1|x",
                     "delete|off-1|1", "approve|off 1|1", "approve|off-1|1|extra", "APPROVE|off-1|1",
                     "page|" + "o" * 80 + "|1", "inspect|off-1|01"):
            r = route(self.gw, upd(self.o, "page", 1, self.mid[1], data=data))
            self.assertFalse(r.ok, data)
        self.assertFalse(route(self.gw, "garbage").ok)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(len(self.gw.repo.calls), calls)

    def test_other_owner_bot_origin_refused(self):
        before, calls = self.snapshot(), len(self.gw.repo.calls)
        for k, v in (("from_id", 12), ("bot_id", 23), ("origin", "chat:99"), ("from_id", "11")):
            for a in rt.ACTIONS:
                r = route(self.gw, upd(self.o, a, self.o.page_count, self.final, **{k: v}))
                self.assertFalse(r.ok, (k, a))
                self.assertIn("mismatch", r.reason)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(len(self.gw.repo.calls), calls)

    def test_unknown_offer_and_wrong_message(self):
        self.assertFalse(route(self.gw, upd(self.o, "approve", 1, 1, data="approve|nope|1")).ok)
        self.assertFalse(route(self.gw, upd(self.o, "inspect", self.page, self.mid[1 if self.page != 1 else 2])).ok)
        self.assertFalse(route(self.gw, upd(self.o, "page", 1, 424242)).ok)
        self.assertFalse(route(self.gw, upd(self.o, "cancel", 1, 424242)).ok)
        self.assertFalse(self.o.cancelled)

    def test_page_and_inspect_branches(self):
        r = route(self.gw, upd(self.o, "page", 2, self.mid[1]))
        self.assertTrue(r.ok)
        self.assertEqual(r.texts[0], self.texts[1])
        r = route(self.gw, upd(self.o, "inspect", self.page, self.mid[self.page]))
        self.assertTrue(r.ok)
        self.assertIn(LONG, "\n".join(r.texts))
        self.assertFalse(route(self.gw, upd(self.o, "page", 99, self.mid[1], data="page|off-1|99")).ok)

    def test_approve_branch_needs_final_page_and_inspection(self):
        self.assertFalse(route(self.gw, upd(self.o, "approve", 1, self.mid[1])).ok)        # not final page
        r = route(self.gw, upd(self.o, "approve", self.o.page_count, self.final))
        self.assertFalse(r.ok)
        self.assertIn("not inspected", r.reason)
        route(self.gw, upd(self.o, "inspect", self.page, self.mid[self.page]))
        self.assertFalse(route(self.gw, upd(self.o, "approve", self.o.page_count, self.final, update_id=None)).ok)
        r = route(self.gw, upd(self.o, "approve", self.o.page_count, self.final))
        self.assertTrue(r.ok)
        self.assertEqual(len(self.db["journal"]), 1)
        self.assertFalse(route(self.gw, upd(self.o, "approve", self.o.page_count, self.final)).ok)   # replay

    def test_cancel_branch_then_nothing_works(self):
        self.assertTrue(route(self.gw, upd(self.o, "cancel", 1, self.mid[1])).ok)
        self.assertTrue(self.o.cancelled)
        for a, p, m in (("approve", self.o.page_count, self.final), ("page", 1, self.mid[1]),
                        ("inspect", self.page, self.mid[self.page]), ("cancel", 1, self.mid[1])):
            self.assertFalse(route(self.gw, upd(self.o, a, p, m)).ok, a)
        self.assertEqual(self.db["journal"], [])


class RestartAndEpoch(unittest.TestCase):
    def gw2(self, db):
        return cd.Gateway(base.FakeRepo(db), base.FakeTransport())

    def test_restart_matrix(self):
        def fresh():
            db = base.newdb(8)
            gw, o, _, _ = serve(db)
            return db, o, o.page_message_ids[o.page_count]
        db, o, final = fresh()
        self.assertTrue(route(self.gw2(db), upd(o, "approve", o.page_count, final)).ok)             # valid
        db, o, final = fresh()
        r = route(self.gw2(db), upd(o, "approve", o.page_count, final), now=NOW + timedelta(hours=1))
        self.assertFalse(r.ok)
        self.assertEqual(r.reason, "expired")
        db, o, final = fresh()
        route(self.gw2(db), upd(o, "approve", o.page_count, final))
        r = route(self.gw2(db), upd(o, "approve", o.page_count, final))
        self.assertIn("consumed", r.reason)
        db, o, final = fresh()
        db["epoch"] = 8
        r = route(self.gw2(db), upd(o, "approve", o.page_count, final))
        self.assertIn("fresh review required", r.reason)
        self.assertEqual(db["journal"], [])

    def test_epoch_change_blocks_every_live_action_but_not_cancel(self):
        db = base.newdb(8)
        gw, o, _, _ = serve(db)
        db["epoch"] = 9
        for a, p in (("inspect", 1), ("page", 1)):
            r = route(gw, upd(o, a, p, o.page_message_ids[1]))
            self.assertIn("fresh review required", r.reason)
        with self.assertRaises(cd.ApprovalRefused) as c:
            base.approve(gw, cd.make_token("off-1", o.digest), callback_message_id=o.page_message_ids[o.page_count])
        self.assertIn("fresh review required", str(c.exception))
        self.assertTrue(route(gw, upd(o, "cancel", 1, o.page_message_ids[1])).ok)


class SendAmbiguity(unittest.TestCase):
    def test_timeout_is_unknown_resend_new_attempt_final_ack_required(self):
        db = base.newdb(25)
        gw, o, texts, un = serve(db, {2: "timeout"})
        self.assertEqual(un, [2])
        self.assertEqual(gw.page_status("off-1", 2), "UNKNOWN")
        self.assertEqual(gw.page_status("off-1", 1), "ACKED")
        self.assertFalse(gw.approval_offered("off-1"))
        with self.assertRaises(cd.ApprovalRefused):
            gw.token_for("off-1")
        with self.assertRaises(cd.ApprovalRefused):
            base.approve(gw, cd.make_token("off-1", o.digest), callback_message_id=max(o.page_message_ids.values()))
        self.assertTrue(gw.send_page(o, texts, 2, 11))
        self.assertEqual(o.page_attempts[2], 2)
        self.assertEqual(gw.page_status("off-1", 2), "ACKED")
        self.assertTrue(gw.approval_offered("off-1"))

    def test_late_ack_of_old_attempt_refused_and_duplicate_gives_no_second_path(self):
        db = base.newdb(25)
        gw, o, texts, _ = serve(db, {2: "timeout"})
        dup_mid = 901                                   # first attempt was in fact delivered as another message
        self.assertTrue(gw.send_page(o, texts, 2, 11))
        with self.assertRaises(cd.ApprovalRefused):
            gw.acknowledge_page("off-1", 2, 12345, cd.page_digest(texts[1]), 1)         # stale attempt
        with self.assertRaises(cd.ApprovalRefused):
            gw.send_page(o, texts, 2, 11)                                              # already acked: no more
        tok, final = gw.token_for("off-1"), o.page_message_ids[o.page_count]
        # a callback from the duplicate (never-acknowledged) message must not approve
        with self.assertRaises(cd.ApprovalRefused):
            base.approve(gw, tok, callback_message_id=dup_mid)
        r = route(gw, upd(o, "page", 2, 777777))
        self.assertFalse(r.ok)
        self.assertTrue(base.approve(gw, tok, callback_message_id=final))
        with self.assertRaises(cd.ApprovalRefused):
            base.approve(gw, tok, callback_message_id=final)
        self.assertEqual(len(db["journal"]), 1)

    def test_resend_failure_stays_unknown(self):
        db = base.newdb(5)
        gw, o, texts, _ = serve(db, {1: "timeout"})
        gw.transport.script = {2: "fail"}               # next send is call 2
        self.assertFalse(gw.send_page(o, texts, 1, 11))
        self.assertEqual(o.page_attempts[1], 2)
        self.assertEqual(gw.page_status("off-1", 1), "UNKNOWN")
        self.assertFalse(gw.approval_offered("off-1"))


if __name__ == "__main__":
    unittest.main()
