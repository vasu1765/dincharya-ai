import json
import unittest

from cal004b_inventory import _ENGINE_ROOT, cycle_number, published_inventory, stamp
from datetime import date, timedelta


class PublishedInventoryTests(unittest.TestCase):
    def setUp(self):
        by_kind = {}
        for source in json.loads((_ENGINE_ROOT / "independent-calendar-references.json").read_bytes())["sources"]:
            edition = source["edition"]
            if edition.startswith("1948 Saka"):
                by_kind["pac"] = source["extraction"]
            elif edition == "New Delhi month grid 2027-01":
                by_kind["html"] = source["extraction"]
            elif edition.startswith("2027 Drik"):
                by_kind["pdf"] = source["extraction"]
        self.pac, self.html, self.pdf = (by_kind[name] for name in ("pac","html","pdf"))

    def row(self, source, day):
        return next(row for row in source["rows"] if row[0] == day)

    def test_published_month_and_cycle_binding(self):
        expected = [dict(cycle=334, month="pausha", intercalation="ordinary", anchor="2027-01-17",
                         status="selected", reason="single_sunrise", day="2027-01-17")]
        outcomes, facts = published_inventory(self.pac, self.html, self.pdf)
        self.assertEqual(outcomes, expected)
        self.assertEqual(facts["conjunctions"][0], "2027-01-08T01:54:00+05:30")
        self.assertGreater(facts["conservative_published_margin_seconds"], 300)

    def test_missing_transition_rejects(self):
        self.row(self.pac, "2027-01-16")[5].clear()
        with self.assertRaisesRegex(ValueError, "missing, duplicate or conflicting PAC transition"):
            published_inventory(self.pac, self.html, self.pdf)

    def test_duplicated_transition_rejects(self):
        edges = self.row(self.pac, "2027-01-17")[5]
        edges.append(edges[0])
        with self.assertRaisesRegex(ValueError, "missing, duplicate or conflicting PAC transition"):
            published_inventory(self.pac, self.html, self.pdf)

    def test_publisher_grid_disagreement_rejects(self):
        self.row(self.html, "2027-01-17")[2] = 10
        with self.assertRaisesRegex(ValueError, "sunrise grids differ"):
            published_inventory(self.pac, self.html, self.pdf)

    def test_boundary_sensitive_sunrise_rejects(self):
        for grid in (self.html, self.pdf):
            self.row(grid, "2027-01-17")[1] = 12*60+25
        with self.assertRaisesRegex(ValueError, "sunrise or civil guard"):
            published_inventory(self.pac, self.html, self.pdf)

    def test_intercalary_claim_rejects(self):
        self.row(self.pac, "2027-01-17")[4] = "adhika"
        with self.assertRaisesRegex(ValueError, "ordinary month not corroborated"):
            published_inventory(self.pac, self.html, self.pdf)

    def test_shifted_conjunction_outside_cycle_band_rejects(self):
        opening = stamp(date(2027, 1, 8), 114)
        with self.assertRaisesRegex(ValueError, "unique canonical cycle"):
            cycle_number(opening+timedelta(days=7))
