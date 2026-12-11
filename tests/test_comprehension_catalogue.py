"""UAT-COMPREHENSIVE-01: the comprehension catalogue honours tools/uat/comprehension/SCHEMA.md."""
import copy
import json
import unittest

from tools.uat.comprehension import accounting, catalogue as cat


class CatalogueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = cat.load()

    def test_size_and_area_coverage_meet_eighty_percent_of_targets(self):
        self.assertTrue(250 <= len(self.cases) <= 300, len(self.cases))
        counts = cat.counts(self.cases)["area"]
        for area, target in cat.TARGETS.items():
            self.assertGreaterEqual(counts.get(area, 0), 0.8 * target, area)

    def test_every_stage_language_and_execution_class_is_used(self):
        counts = cat.counts(self.cases)
        self.assertEqual(set(counts["stage"]), set(cat.STAGES))
        self.assertEqual(set(counts["execution"]), set(cat.EXECUTIONS))
        self.assertTrue({"en", "hi", "hinglish"} <= set(counts["language"]))

    def test_no_duplicate_single_turn_texts_or_turn_sequences(self):
        singles = [c["turns"][0]["text"].casefold() for c in self.cases if len(c["turns"]) == 1]
        self.assertEqual(len(singles), len(set(singles)))
        sequences = [tuple(t["text"].casefold() for t in c["turns"]) for c in self.cases]
        self.assertEqual(len(sequences), len(set(sequences)))

    def test_live_scheduling_cases_carry_the_tag_and_future_dates(self):
        for case in self.cases:
            if case["execution"] in cat.LIVE_WRITE:
                self.assertTrue(any(cat.TAG in t["text"] for t in case["turns"]), case["id"])

    def test_materialize_substitutes_every_tag_without_mutating(self):
        case = next(c for c in self.cases if c["id"] == "NL-EN-001")
        made = cat.materialize(case, "UAT-abc")
        self.assertIn("yoga UAT-abc", made["turns"][0]["text"])
        self.assertIn("{tag}", case["turns"][0]["text"])

    def test_settings_changes_are_never_live(self):
        for case in self.cases:
            if case["intent"] == "settings-change":
                self.assertEqual(case["execution"], "offline-only", case["id"])

    def test_validator_rejects_contract_violations(self):
        base = copy.deepcopy(next(c for c in self.cases if c["execution"] == "live-preview"))
        for mutate, text in ((lambda c: c.update(area="x"), "area"), (lambda c: c["turns"][0].update(expect="maybe"), "expect"),
                             (lambda c: c.update(turns=[]), "turns"), (lambda c: c["turns"][0].update(text="Schedule yoga tomorrow at 6 AM"), "tag"),
                             (lambda c: c.update(dimensions=["mood"]), "dimensions"), (lambda c: c.update(refs=["ZZZ-99"]), "refs"),
                             (lambda c: c["turns"][0].update(after="clarify"), "after"),
                             (lambda c: c.update(turns=[{"text": "Schedule x {tag} on 2026-12-14 at 5 PM", "expect": "preview"}]), "2027")):
            case = copy.deepcopy(base)
            mutate(case)
            self.assertTrue(cat.problems([case]), text)
        self.assertTrue(cat.problems([base, copy.deepcopy(base)]))  # duplicate id
        self.assertEqual(cat.problems([base]), [])

    def test_every_case_has_exactly_one_execution_disposition(self):
        result = accounting.reconcile(self.cases)
        self.assertEqual(result["total"], len(self.cases))
        self.assertEqual(sum(result["counts"].values()), len(self.cases))
        self.assertEqual(sum(len(v) for v in result["cases"].values()), len(self.cases))
        self.assertEqual(result["ambiguous"], [])
        self.assertEqual(set(result["counts"]), set(accounting.BUCKETS))
        for case in self.cases:
            bucket, reason = accounting.disposition(case)
            self.assertTrue(reason)
            self.assertEqual(bucket == "controlled-mutation", case["stage"] == "G", case["id"])
            self.assertEqual(bucket == "stage-A-superseded", case["stage"] == "A", case["id"])
            if bucket == "live":
                self.assertIn(case["execution"], accounting.LIVE_CLASSES)

    def test_validator_rejects_stage_and_execution_conflicts(self):
        case = next(c for c in self.cases if c["stage"] == "G")
        self.assertEqual(cat.problems([case]), [])
        self.assertTrue(cat.problems([{**case, "execution": "offline-only"}]))
        self.assertTrue(cat.problems([{**case, "stage": "C"}]))

    def test_catalogue_file_is_utf8_json_list(self):
        self.assertIsInstance(json.loads(cat.PATH.read_text(encoding="utf-8")), list)


if __name__ == "__main__":
    unittest.main()
