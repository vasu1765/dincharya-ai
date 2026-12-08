import unittest
from datetime import datetime, timedelta, timezone

from dincharya import conflict_disclosure_receipt as cd

IST = timezone(timedelta(hours=5, minutes=30))
NOW = datetime(2026, 12, 8, 10, 0, tzinfo=IST)
KEY = b"k" * 32
CTX = dict(owner_id=11, bot_id=22, origin="chat:11", proposal_id="p-1", proposal_revision=3, epoch=7)


def entry(i, start=None, dur=30, offsets=(10, 60), prop=(5,)):
    start = start or datetime(2026, 12, 20, 9, 0, tzinfo=IST) + timedelta(hours=i)
    return cd.ConflictEntry(
        proposed_start=start, proposed_end=start + timedelta(minutes=30),
        existing_id=f"occ-{i:03d}", existing_revision=i + 1,
        existing_start=start + timedelta(minutes=10), existing_end=start + timedelta(minutes=10 + dur),
        existing_offsets=offsets, proposed_offsets=prop)


def make(n=25, **kw):
    return cd.Disclosure([entry(i) for i in range(n)], page_size=kw.pop("page_size", 10), **CTX)


def serve_all(d, msg_id=900):
    for p in range(1, d.page_count + 1):
        d.render_page(p)
        d.ack_sent(p, msg_id)


class Rendered(unittest.TestCase):
    def test_cross_midnight_shows_both_dates_offsets_times_durations(self):
        s = datetime(2026, 12, 20, 23, 40, tzinfo=IST)
        e = cd.ConflictEntry(s, s + timedelta(minutes=60), "occ-x", 4,
                             s + timedelta(minutes=5), s + timedelta(minutes=95), (15, 120), (10, 30))
        txt = cd.Disclosure([e], **CTX).render_page(1)
        for needle in ("20 Dec 2026", "21 Dec 2026", "23:40", "00:40", "23:45", "01:15",
                       "60 min", "90 min", "occ-x", "rev 4", "15, 120", "10, 30"):
            self.assertIn(needle, txt)

    def test_same_day_single_date_form(self):
        txt = make(1).render_page(1)
        self.assertIn("09:00", txt)
        self.assertIn("30 min", txt)
        self.assertIn("Page 1 of 1", txt)

    def test_unrenderable_pair_blocks_offer(self):
        bad = entry(0)
        bad = cd.ConflictEntry(bad.proposed_start.replace(tzinfo=None), bad.proposed_end, "o", 1,
                               bad.existing_start, bad.existing_end, (1,), (1,))
        with self.assertRaises(cd.NotRenderable):
            cd.Disclosure([bad], **CTX)


class Paging(unittest.TestCase):
    def test_25_items_three_pages(self):
        d = make(25)
        self.assertEqual(d.page_count, 3)
        seen = []
        for p in (1, 2, 3):
            t = d.render_page(p)
            self.assertIn(f"Page {p} of 3", t)
            seen += [f"occ-{i:03d}" for i in range(25) if f"occ-{i:03d}" in t]
        self.assertEqual(seen, [f"occ-{i:03d}" for i in range(25)])
        self.assertEqual(d.page_sizes(), [10, 10, 5])

    def test_out_of_bounds_refused(self):
        d = make(25)
        for p in (0, 4, -1, 1.5, True):
            with self.assertRaises(cd.PageOutOfBounds):
                d.render_page(p)


class Eligibility(unittest.TestCase):
    def test_not_offered_until_all_pages_acked(self):
        d = make(25)
        self.assertFalse(d.approval_offered())
        d.render_page(1); d.ack_sent(1, 900)
        d.render_page(2); d.ack_sent(2, 900)
        self.assertFalse(d.approval_offered())
        d.render_page(3); d.ack_sent(3, 900)
        self.assertTrue(d.approval_offered())

    def test_failed_send_of_any_page_blocks(self):
        for failing in (1, 2, 3):
            d = make(25)
            for p in (1, 2, 3):
                d.render_page(p)
                if p == failing:
                    d.send_failed(p)
                else:
                    d.ack_sent(p, 900)
            self.assertFalse(d.approval_offered(), failing)
            with self.assertRaises(cd.ApprovalRefused):
                d.issue_token(KEY, NOW + timedelta(minutes=5))

    def test_ack_without_render_refused(self):
        with self.assertRaises(cd.ApprovalRefused):
            make(5).ack_sent(1, 900)

    def test_retry_after_failure_can_recover(self):
        d = make(5)
        d.render_page(1); d.send_failed(1)
        self.assertFalse(d.approval_offered())
        d.render_page(1); d.ack_sent(1, 901)
        self.assertTrue(d.approval_offered())


class Binding(unittest.TestCase):
    def setUp(self):
        self.d = make(25); serve_all(self.d)
        self.exp = NOW + timedelta(minutes=5)
        self.tok = self.d.issue_token(KEY, self.exp)
        self.cur = [entry(i) for i in range(25)]

    def check(self, **over):
        a = dict(CTX, preview_message_id=900, current_entries=self.cur, now=NOW)
        a.update(over)
        return cd.verify_approval(KEY, self.tok, **a)

    def test_good(self):
        self.check()

    def test_mismatch_each_field(self):
        for k, v in (("owner_id", 12), ("bot_id", 23), ("origin", "chat:99"), ("preview_message_id", 901),
                     ("epoch", 8), ("proposal_id", "p-2"), ("proposal_revision", 4)):
            with self.assertRaises(cd.ApprovalRefused, msg=k):
                self.check(**{k: v})

    def test_expired(self):
        with self.assertRaises(cd.ApprovalRefused):
            self.check(now=self.exp)

    def test_forged_token(self):
        self.tok = self.tok[:-1] + ("0" if self.tok[-1] != "0" else "1")
        with self.assertRaises(cd.ApprovalRefused):
            self.check()

    def test_stale_set_requires_repreview(self):
        self.cur = self.cur[:-1]
        with self.assertRaises(cd.StaleSet) as c:
            self.check()
        self.assertIsInstance(c.exception, cd.ApprovalRefused)
        self.assertIn("re-preview", str(c.exception))

    def test_changed_revision_is_stale(self):
        e = self.cur[0]
        self.cur[0] = cd.ConflictEntry(e.proposed_start, e.proposed_end, e.existing_id, e.existing_revision + 1,
                                       e.existing_start, e.existing_end, e.existing_offsets, e.proposed_offsets)
        with self.assertRaises(cd.StaleSet):
            self.check()


class Digest(unittest.TestCase):
    def test_order_independent(self):
        a = [entry(i) for i in range(8)]
        self.assertEqual(cd.digest(a), cd.digest(list(reversed(a))))
        self.assertEqual(cd.digest(a), cd.digest(a[3:] + a[:3]))

    def test_versioned_and_hex(self):
        self.assertIn(cd.DIGEST_VERSION, cd.canonical_bytes([entry(0)]).decode())
        self.assertEqual(len(cd.digest([entry(0)])), 64)

    def test_changed_reminder_offset_changes_digest(self):
        base = cd.digest([entry(0)])
        self.assertNotEqual(base, cd.digest([entry(0, offsets=(10, 61))]))
        self.assertNotEqual(base, cd.digest([entry(0, prop=(6,))]))

    def test_offset_order_does_not_matter(self):
        self.assertEqual(cd.digest([entry(0, offsets=(60, 10))]), cd.digest([entry(0, offsets=(10, 60))]))

    def test_tie_break_by_existing_id(self):
        s = datetime(2026, 12, 20, 9, 0, tzinfo=IST)
        a, b = entry(1, start=s), entry(2, start=s)
        self.assertEqual(cd.digest([a, b]), cd.digest([b, a]))


if __name__ == "__main__":
    unittest.main()
