from copy import deepcopy
from datetime import date, timedelta
import json
import unittest

from cal005a_batch import END, FIRST, pair_compatible
from cal005a_inventory import (_ENGINE_ROOT, PublisherInventory, disposition, edge_band,
                              inventory_for, rule, stamp)


class InventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sources = json.loads((_ENGINE_ROOT/"independent-calendar-references.json").read_bytes())["sources"]
        cls.pac = next(r["extraction"] for r in sources if r["edition"].startswith("1948 Saka"))
        cls.html = [r["extraction"] for r in sources if r["edition"] in
                    {f"New Delhi month grid {m}" for m in ("2026-12","2027-01","2027-02","2027-03")}]
        cls.pdf = next(r["extraction"] for r in sources if r["edition"].startswith("2027 Drik"))

    def publisher(self):
        return PublisherInventory(deepcopy(self.pac), deepcopy(self.html), deepcopy(self.pdf))

    def test_every_ordinal_and_determinism(self):
        publisher = self.publisher()
        rows = publisher.derive_window(FIRST, END)
        self.assertEqual(list(rows), list(range(1,31)))
        self.assertEqual(rows, publisher.derive_window(FIRST, END))
        for n in rows:
            outcomes, blockers = inventory_for(rule(n),rows)
            self.assertFalse(blockers, n)
            self.assertTrue(outcomes)
            self.assertEqual(len({o["cycle"] for o in outcomes}),len(outcomes))

    def test_paksha_and_full_new_moon_boundaries(self):
        pub = self.publisher()
        rows = pub.derive_window(FIRST, END)
        for n, month, cycle in ((1,"pausha",334),(15,"pausha",334),(16,"magha",335),(30,"pausha",334)):
            self.assertEqual((rows[n][0].row["month"],rows[n][0].row["cycle"]), (month,cycle))
        self.assertEqual(rows[30][1].row["cycle"],335)
        self.assertEqual(pub.check_month_snapshots(FIRST, END),
                         ["2027-01-02","2027-02-02","2027-03-02"])

    def test_repeated_skipped_and_guarded(self):
        rows = self.publisher().derive_window(FIRST, END)
        self.assertEqual(rows[3][0].row["status"],"repeated")
        self.assertEqual(rows[12][0].row["status"],"skipped")
        self.assertIsNone(rows[3][0].row["day"])
        self.assertIsNone(rows[12][0].row["day"])
        instant = stamp(FIRST,360)
        self.assertEqual(disposition(edge_band(instant),edge_band(instant+timedelta(hours=20)),
                                    [(FIRST,edge_band(instant+timedelta(seconds=60)))])[0],"guarded")
        self.assertEqual(disposition(edge_band(instant),edge_band(instant+timedelta(hours=20)),
                                    [(FIRST,edge_band(instant+timedelta(seconds=300)))])[0],"unsupported")

    def test_missing_pac_day_or_invalid_declared_horizon(self):
        for pac in (dict(self.pac, rows=self.pac["rows"][:-1]),dict(self.pac, end=self.pac["first"])):
            with self.assertRaisesRegex(ValueError,"incomplete PAC horizon"):
                PublisherInventory(pac,self.html,self.pdf)

    def test_missing_transition_rejects(self):
        pac=deepcopy(self.pac)
        next(r for r in pac["rows"] if r[0]=="2027-01-16")[5].clear()
        with self.assertRaisesRegex(ValueError,"missing or out-of-order PAC transition"):
            PublisherInventory(pac,self.html,self.pdf).derive_window(FIRST, END)

    def test_duplicate_sources_reject(self):
        with self.assertRaisesRegex(ValueError,"duplicate publisher civil day"):
            PublisherInventory(dict(self.pac, rows=self.pac["rows"]+[self.pac["rows"][0]]),self.html,self.pdf)
        with self.assertRaisesRegex(ValueError,"duplicate Delhi monthly"):
            PublisherInventory(self.pac,self.html+[self.html[-1]],self.pdf)

    def test_missing_local_day_rejects(self):
        pub=self.publisher()
        del pub.local[date(2027,1,17)]
        with self.assertRaisesRegex(ValueError,"missing Delhi sunrise day"):
            pub.derive_window(FIRST, END)

    def test_conflicting_published_observations_reject(self):
        pub=self.publisher()
        pub.local[date(2027,1,17)][1]=8
        with self.assertRaisesRegex(ValueError,"conflicting Delhi publisher formats"):
            pub.derive_window(FIRST, END)

    def test_unsupported_intercalary_classification(self):
        pub=self.publisher()
        for civil,row in pub.pac.items():
            if date(2027,1,8) <= civil <= date(2027,2,6):
                row[3]="adhika"
        rows=pub.derive_window(FIRST,END)
        _, blockers=inventory_for(rule(9),rows)
        self.assertIn("unsupported intercalary month",blockers)
        with self.assertRaisesRegex(ValueError,"unsupported independent inventory rule"):
            inventory_for(dict(rule(9),intercalation="both"),rows)

    def test_exact_window_and_insufficient_padding(self):
        pub=self.publisher()
        outcomes,_=inventory_for(rule(9),pub.derive_window(date(2027,1,17),date(2027,1,18)))
        self.assertEqual(outcomes,[dict(cycle=334, month="pausha", intercalation="ordinary",anchor="2027-01-17",
                                       status="selected",reason="single_sunrise",day="2027-01-17")])
        for end in (date(2028,1,1), date(2027,3,21)):
            with self.assertRaisesRegex(ValueError,"horizon|transition brackets"):
                pub.derive_window(FIRST,end)

    def test_complement_requires_two_receipts_same_scope_and_no_collision(self):
        left=dict(rule=rule(9),receipt_sha256="a", first="2027-01-01",end="2027-03-08",
                  coverage_sha256="c",selected_days=["2027-01-17"])
        right=dict(left,rule=rule(24),receipt_sha256="b",selected_days=["2027-01-30"])
        self.assertTrue(pair_compatible(left,right))
        for patch in (dict(receipt_sha256=None),dict(end="2027-03-09"),dict(coverage_sha256="d"),
                      dict(selected_days=left["selected_days"]),dict(rule=rule(25))):
            self.assertFalse(pair_compatible(left,dict(right,**patch)))


if __name__ == "__main__":
    unittest.main()
