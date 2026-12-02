"""Offline validation of the independent 2027 Ekadashi benchmark result."""
import json
import re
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
        self.assertEqual(self.result["scan"]["mode"], "independent_candidate_windows")
        self.assertEqual(self.result["scan"]["window_days"], 2)
        self.assertEqual(self.result["scan"]["step_days"], 1)

    def test_source_integrity_is_explicit_and_verified(self):
        self.assertEqual({v["status"] for v in self.result["source_integrity"].values()}, {"verified"})

    def test_authority_context_and_time_format_are_explicit(self):
        self.assertEqual(set(self.result["authority_context"]), set(self.result["profiles"]))
        self.assertEqual(self.result["calculated_times_timezone"], "Asia/Kolkata")
        for source_id, context in self.result["authority_context"].items():
            self.assertIn("publisher", context, source_id)
            self.assertIn("location", context, source_id)
            self.assertIn("timezone", context, source_id)
            self.assertIn("authority", context, source_id)

    def test_candidate_classifications_are_identity_bound(self):
        for source_id in self.result["profiles"]:
            rows = next(s for s in self.fixture["sources"] if s["id"] == source_id)["rows"]
            classifications = self.profile(source_id)["candidate_classifications"]
            self.assertEqual([(row["date"], row["name"]) for row in classifications],
                             [(row["date"], row["name"]) for row in rows], source_id)
            for classification in classifications:
                self.assertIn(classification["status"],
                              {"matched", "selected_other_date", "withheld_or_ambiguous", "missing_occurrence"},
                              source_id)
                self.assertIn("evaluator_reason", classification, source_id)
                self.assertIn("evaluator_selected_date", classification, source_id)

    def test_iskcon_profiles_require_evidence_and_do_not_match(self):
        for source_id in ("drik_iskcon_2027", "iskcon_gurugram_2027"):
            profile = self.profile(source_id)
            self.assertEqual(profile["matched_dates"], [], source_id)
            self.assertEqual(profile["selected_dates"], [], source_id)
            self.assertEqual(len(profile["withheld_dates"]), 23, source_id)
            self.assertEqual(len(profile["missing_occurrences"]), 2, source_id)
            self.assertEqual(len(profile["missing_required_evidence_dates"]), 23, source_id)
            self.assertEqual(profile["evidence_assisted_selection"], [], source_id)
            self.assertEqual(profile["missing_occurrences"][0]["date"], "2027-06-15", source_id)
            self.assertEqual(profile["missing_occurrences"][1]["date"], "2027-10-26", source_id)

    def test_smarta_profile_has_exact_discrepancies(self):
        profile = self.profile("drik_smarta_2027")
        self.assertEqual(len(profile["matched_dates"]), 23)
        self.assertEqual(profile["additional_or_incorrect_dates"], ["2027-01-19", "2027-03-03"])
        self.assertEqual([row["date"] for row in profile["missing_occurrences"]], ["2027-07-29"])
        self.assertEqual(profile["withheld_dates"], [])

    def test_smarta_discrepancies_are_astronomically_explained(self):
        discrepancies = self.result["smarta_discrepancies"]
        self.assertEqual(discrepancies["baseline_missing_dates"],
                         ["2027-01-18", "2027-03-04", "2027-07-29"])
        self.assertEqual(discrepancies["baseline_additional_selected_date"], "2027-01-19")
        self.assertEqual(discrepancies["corrected_candidate_outcomes"]["2027-01-18"],
                         "evaluator_selects_2027-01-19_at_sunrise")
        self.assertEqual(discrepancies["corrected_candidate_outcomes"]["2027-03-04"],
                         "matched_after_candidate_specific_scan")
        self.assertEqual(discrepancies["corrected_candidate_outcomes"]["2027-07-29"],
                         "no_evaluator_selected_date")
        self.assertEqual(discrepancies["corrected_candidate_outcomes"]["2027-01-19"],
                         "additional_selected_date_not_in_smarta_source")
        detail = {row["date"]: row for row in discrepancies["astronomical_detail"]}
        for date_text in ("2027-07-29", "2027-01-19", "2027-03-03"):
            self.assertIn(date_text, detail)
            for model in ("upper_limb_50", "pac_47_hypothesis"):
                self.assertRegex(detail[date_text][model]["sunrise"], r"\+05:30$")
                self.assertRegex(detail[date_text][model]["tithi_interval"]["start"], r"\+05:30$")
                self.assertRegex(detail[date_text][model]["tithi_interval"]["end"], r"\+05:30$")

    def test_source_digest_mismatch_fails_closed(self):
        import importlib.util
        import tempfile
        spec = importlib.util.spec_from_file_location(
            "benchmark_script", ROOT / "scripts/benchmark-ekadashi-2027.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as directory:
            for name in module.SOURCE_FILES.values():
                (Path(directory) / name).write_bytes(b"not the pinned source")
            with self.assertRaisesRegex(ValueError, "source digest mismatch"):
                module.verify_sources(self.fixture, Path(directory))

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
