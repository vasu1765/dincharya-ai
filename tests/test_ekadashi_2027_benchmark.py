"""Offline validation of the independent 2027 Ekadashi benchmark result."""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "prototypes/panchang/ekadashi-2027-evidence.json"
RESULT = ROOT / "prototypes/panchang/ekadashi-2027-benchmark.json"


class EkadashiBenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = json.loads(FIXTURE.read_text())
        cls.result = json.loads(RESULT.read_text())

    def profile(self, source_id):
        return self.result["profiles"][source_id]

    def test_result_is_independent_and_fail_closed(self):
        self.assertEqual(self.result["schema"], "fest001c-ekadashi-benchmark-v1")
        self.assertTrue(self.result["engine"]["independent_calculation"])
        self.assertFalse(self.result["engine"]["expected_dates_supplied_to_prediction"])
        self.assertFalse(self.result["engine"]["evidence_assisted_selection"]["enabled"])

    def test_source_integrity_is_explicit(self):
        self.assertEqual({v["status"] for v in self.result["source_integrity"].values()}, {"verified"})

    def test_authority_context_is_explicit(self):
        self.assertEqual(set(self.result["authority_context"]), set(self.profile and self.result["profiles"]))
        for source_id, context in self.result["authority_context"].items():
            self.assertIn("publisher", context, source_id)
            self.assertIn("location", context, source_id)
            self.assertIn("timezone", context, source_id)
            self.assertIn("authority", context, source_id)

    def test_iskcon_profiles_require_evidence_and_do_not_match(self):
        for source_id in ("drik_iskcon_2027", "iskcon_gurugram_2027"):
            profile = self.profile(source_id)
            self.assertEqual(profile["matched_dates"], [], source_id)
            self.assertEqual(profile["selected_dates"], [], source_id)
            self.assertEqual(len(profile["withheld_dates"]), 25, source_id)
            self.assertEqual(len(profile["missing_required_evidence_dates"]), 25, source_id)
            self.assertEqual(profile["evidence_assisted_selection"], [], source_id)

    def test_smarta_profile_has_explicit_mismatch_and_withholding(self):
        profile = self.profile("drik_smarta_2027")
        self.assertEqual(len(profile["matched_dates"]), 22)
        self.assertEqual(profile["additional_or_incorrect_dates"], ["2027-01-19"])
        self.assertEqual([row["date"] for row in profile["missing_occurrences"]],
                         ["2027-01-18", "2027-03-04", "2027-07-29"])
        self.assertEqual(profile["withheld_dates"], [])

    def test_differing_observances_have_two_sunrise_models(self):
        expected = set(self.fixture["differences"]["drik_smarta_2027_vs_drik_iskcon_2027"]["smarta_only_dates"])
        expected |= set(self.fixture["differences"]["drik_smarta_2027_vs_drik_iskcon_2027"]["iskcon_only_dates"])
        self.assertEqual({row["date"] for row in self.result["differing_observances"]}, expected)
        for row in self.result["differing_observances"]:
            for model in ("upper_limb_50", "pac_47_hypothesis"):
                detail = row[model]
                self.assertIn("sunrise", detail)
                self.assertIn("sunset", detail)
                self.assertIn("next_sunrise", detail)
                self.assertIn("arunodaya_interval", detail)
                self.assertIn("tithi_interval", detail)

    def test_2026_and_2027_examples_reconcile_separately(self):
        reconciliation = self.result["reconciliation"]
        self.assertEqual(reconciliation["published_2026_shat_tila"]["status"],
                         "retained_as_2026_published_example_not_used_in_2027_benchmark")
        self.assertEqual(reconciliation["corrected_2027_shat_tila"]["date"], "2027-02-02")
        self.assertEqual(reconciliation["corrected_2027_shat_tila"]["paksha"], "krishna")
        self.assertEqual(reconciliation["corrected_2027_shat_tila"]["ordinal"], 26)


if __name__ == "__main__":
    unittest.main()
