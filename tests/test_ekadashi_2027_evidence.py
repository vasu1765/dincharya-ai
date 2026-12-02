"""Focused offline validation of the 2027 Ekadashi source-evidence fixture."""
import json
import re
import unittest
from datetime import date
from pathlib import Path

FIXTURE = Path(__file__).resolve().parents[1] / "prototypes/panchang/ekadashi-2027-evidence.json"


class EkadashiEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(FIXTURE.read_text())

    def source(self, source_id):
        matches = [s for s in self.data["sources"] if s["id"] == source_id]
        self.assertEqual(len(matches), 1, source_id)
        return matches[0]

    def test_fixture_and_sources_are_bound(self):
        self.assertEqual(self.data["schema"], "fest001b-ekadashi-source-evidence-v1")
        self.assertEqual(self.data["basis_commit"], "766ce945bdb781ae6aea7611b7dc920dfb4d0550")
        self.assertEqual(len(self.data["sources"]), 3)
        digests = {s["sha256"] for s in self.data["sources"]}
        self.assertEqual(len(digests), 3)
        self.assertTrue(all(re.fullmatch(r"[0-9a-f]{64}", value) for value in digests))
        roles = [s["role"] for s in self.data["sources"]]
        self.assertEqual(roles, ["primary_smarta", "iskcon_specific_supplement_not_gcal",
                                 "official_iskcon_temple_calendar_not_canonical_gcal"])

    def test_each_source_covers_25_unique_2027_dates(self):
        for source in self.data["sources"]:
            rows = source["rows"]
            dates = [r["date"] for r in rows]
            self.assertEqual(len(rows), 25, source["id"])
            self.assertEqual(len(dates), len(set(dates)), source["id"])
            self.assertEqual(dates, sorted(dates), source["id"])
            self.assertTrue(all(date.fromisoformat(value).year == 2027 for value in dates), source["id"])
            self.assertTrue(all(r["name"] for r in rows), source["id"])

    def test_alternate_names_do_not_become_mahadvadashi_classifications(self):
        for source in self.data["sources"]:
            for row in source["rows"]:
                combined = " ".join([row["name"], *row["other_names"]])
                if row["mahadvadashi_name"]:
                    self.assertTrue(row["mahadvadashi_name"], source["id"])
                else:
                    self.assertNotRegex(combined, r"Mahadwadashi|Mahadvadashi", source["id"])

    def test_parana_windows_are_published_evidence_or_absent(self):
        for source in self.data["sources"]:
            for row in source["rows"]:
                if row["parana"] is not None:
                    self.assertRegex(row["parana"][0], r"^\d\d:\d\d$", source["id"])
                    self.assertRegex(row["parana"][1], r"^\d\d:\d\d$", source["id"])

    def test_shat_tila_is_krishna_ekadashi_ordinal_26(self):
        for source_id in ("drik_smarta_2027", "drik_iskcon_2027"):
            row = next(r for r in self.source(source_id)["rows"] if r["date"] == "2027-02-02")
            self.assertRegex(row["name"], r"Shattila|Shat ?Tila", source_id)
            self.assertEqual(row["paksha"], "krishna", source_id)
            self.assertEqual(row["ordinal"], 26, source_id)

    def test_iskcon_and_gurugram_dates_and_parana_agree(self):
        iskcon = self.source("drik_iskcon_2027")["rows"]
        gurugram = self.source("iskcon_gurugram_2027")["rows"]
        self.assertEqual([r["date"] for r in iskcon], [r["date"] for r in gurugram])
        iskcon_windows = {r["date"]: r["parana"] for r in iskcon}
        gurugram_windows = {r["date"]: r["parana"] for r in gurugram}
        self.assertEqual(iskcon_windows, gurugram_windows)

    def test_smart_and_iskcon_date_differences_are_explicit(self):
        differences = self.data["differences"]["drik_smarta_2027_vs_drik_iskcon_2027"]
        self.assertEqual(differences["smarta_only_dates"],
                         ["2027-01-18", "2027-06-14", "2027-07-29", "2027-10-25"])
        self.assertEqual(differences["iskcon_only_dates"],
                         ["2027-01-19", "2027-06-15", "2027-07-30", "2027-10-26"])
        self.assertIn("no ritual rule inferred", differences["interpretation"])

    def test_unresolved_requirements_and_non_goals_are_recorded(self):
        text = " ".join(self.data["unresolved_requirements"])
        self.assertIn("GCal", text)
        self.assertIn("Mahadvadashi", text)
        self.assertIn("Parana", text)
        self.assertIn("No festival engine implementation", self.data["non_goals"])


if __name__ == "__main__":
    unittest.main()
