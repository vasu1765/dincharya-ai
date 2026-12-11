from datetime import date, datetime, time, timedelta, timezone
import unittest

from dincharya import conflict_sql_digest as digest
from dincharya.conflict_disclosure_receipt import IncompleteRetrieval, SqlConflictFetcher


PROPOSAL = "00000000-0000-4000-8000-000000000001"
PARTNER = "00000000-0000-4000-8000-000000000002"
EPOCH = "00000000-0000-4000-8000-000000000003"
TITLE = "पाठ 📚"
START = datetime.fromisoformat("2027-01-15T23:45:17.123456+05:30")
END = START + timedelta(minutes=45)


class CanonicalSQLVectors(unittest.TestCase):
    def test_frozen_adapter_validates_count_order_and_digest(self):
        pairs = (
            (1, PROPOSAL, START, END, 45, (30, 0), 9, 2, PARTNER, 4, TITLE, START, END, 45, (15,)),
            (2, PROPOSAL, START, END, 45, (30, 0), 10, 1, PARTNER, 4, TITLE, START, None, None, ()),
        )
        request, plan = "2"*64, "1"*64
        offer = digest.offer_digest(request,plan,digest.pair_set_digest(digest.pair_text(*p) for p in pairs))
        rows = [(2,request,plan,offer,*p) for p in pairs]
        result, entries = SqlConflictFetcher(lambda *_: rows).fetch_frozen(101,102,EPOCH)
        self.assertEqual(result,offer)
        self.assertEqual([entry.existing_title for entry in entries],[TITLE,TITLE])
        corrupted = [rows[0],(*rows[1][:11],99,*rows[1][12:])]
        for malformed in (rows[:1],list(reversed(rows)),corrupted):
            with self.subTest(malformed=malformed), self.assertRaises(IncompleteRetrieval):
                SqlConflictFetcher(lambda *_: malformed).fetch_frozen(101,102,EPOCH)

    def test_cross_midnight_unicode_and_identity(self):
        partner_start = datetime.fromisoformat("2027-01-15T18:25:00+00:00")
        first = digest.pair_text(1, PROPOSAL, START, END, 45, (30, 0), 9, 2, PARTNER, 4, TITLE,
                                 partner_start, partner_start + timedelta(hours=1), 60, (15,))
        second = digest.pair_text(2, PROPOSAL, START.astimezone(timezone.utc), END, 45, (30, 0), 10, 1,
                                  PARTNER, 4, TITLE, START, None, None, ())
        pairs = digest.pair_set_digest((first, second))
        self.assertEqual(pairs, "797d9b65a00d20fee7bd835dc8f239eba635c1e53d9131cfe3a74ed3b972d0ca")
        self.assertNotEqual(pairs, digest.pair_set_digest((second, first)))

        request = digest.request_digest(PROPOSAL, 8, EPOCH, "once", TITLE, date(2027, 1, 15),
                                        time(23, 45, 17), 45, (30, 0), None)
        self.assertEqual(request, "40c860efd4d11c86792f870fe51a7ef24adeb545b37c533191d92eda9d296698")
        plan = digest.plan_digest((
            (2, START + timedelta(days=1), None, (), (), None, ()),
            (1, START, END, (30, 0), (START - timedelta(minutes=30), START), "range", (9, 10)),
        ))
        self.assertEqual(plan, "69959cb2a969cb811975364c4b840f84b07b3e716b2934c3172bc2530579d22a")
        offer = digest.offer_digest(request, plan, pairs)
        self.assertEqual(offer, "76b753f713952e6eb92a6a49385df0c6202ecfd3707be1754fdefac95232995e")
        self.assertEqual(digest.override_receipt(PARTNER, 101, 9000, EPOCH, offer),
                         "5acba49274752fbf0ba32a9f3ffab16466b364f47e82339d644888705b75be60")
