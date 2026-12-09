"""Offline checks behind docs/M2_UNIFIED_NATIVE_COVERAGE.md. No database; the SQL is unexecuted."""
import re
import unittest

try:
    from . import native_inventory as inventory
    from . import unified_sql as sql
except ImportError:  # discovered with tests/experimental_unified as the top-level directory
    import native_inventory as inventory
    import unified_sql as sql

DOC = sql.ROOT / "docs" / "M2_UNIFIED_NATIVE_COVERAGE.md"
LABEL_ROW = re.compile(r"^\| (\d+) \| `(tests/[^`]+)` \|$", re.M)


class LabelCountTests(unittest.TestCase):
    def test_documented_label_counts_equal_the_inventory_files(self):
        rows = LABEL_ROW.findall(DOC.read_text())
        self.assertGreaterEqual(len(rows), 8)
        for count, path in rows:
            lines = [l for l in (sql.ROOT / path).read_text().splitlines() if l.strip() and not l.startswith("#")]
            self.assertEqual(len(lines), int(count), path)

    def test_stage1_groups_sum_to_620_and_unified_native_inventory_is_complete(self):
        counts = {path: int(count) for count, path in LABEL_ROW.findall(DOC.read_text())}
        stage1 = [v for k, v in counts.items() if "experimental_stage1" in k and "restore" not in k]
        self.assertEqual(sum(stage1), 620)
        new_labels = sum(len(inventory.calls(g)) for g in inventory.new_groups())
        self.assertEqual(counts["tests/experimental_unified/EXPECTED_LABELS.txt"], 15 + new_labels)
        self.assertGreater(new_labels, 0)
        # Every new SQL group is run by run_native.sh, every label is expected, every rejection names its SQLSTATE.
        for problem in inventory.problems():
            with self.subTest(problem=problem):
                self.fail(problem)

    def test_rem01_has_exactly_seven_assertions(self):
        text = (sql.ROOT / "tests/integration/rem01_confirmation_native.py").read_text()
        self.assertEqual(len(re.findall(r"^    def test_\w+", text, re.M)), 7)


class RunnerPinTests(unittest.TestCase):
    def test_runner_expects_the_exact_number_of_unified_offline_tests(self):
        runner = (sql.ROOT / "tests/experimental_stage1/native/run_stage1.sh").read_text()
        expected = int(re.search(r"SET tests/experimental_unified: Ran (\d+) tests", runner).group(1))
        suite = unittest.TestLoader().discover(str(sql.ROOT / "tests/experimental_unified"), pattern="test_*.py")
        self.assertEqual(suite.countTestCases(), expected)


class ReminderConsistencyTests(unittest.TestCase):
    """Reminder slots come only from the historical materializer; the receipt binds the offsets."""

    def test_no_unified_migration_writes_slots_directly(self):
        for path in sorted(sql.MIGRATIONS.glob("e0035_*.sql")):
            self.assertNotRegex(path.read_text(), r"(INSERT INTO|UPDATE|DELETE FROM) beta\.slot\b", path.name)

    def test_approval_materializes_through_the_historical_materializer_only(self):
        body = sql.functions("e0035_05_lunar_approval.sql")["beta.apply_occurrence_approval"][1]
        self.assertEqual(body.count("beta.materialize_candidate("), 1)

    def test_offer_digests_bind_offsets_and_plan_reminder_times(self):
        snapshot = sql.functions("e0035_03_occurrence_decision.sql")["beta.occurrence_review_snapshot"][1]
        self.assertIn("array_to_string(p.offsets,',')", snapshot)
        self.assertIn("beta.civil_plan_digest_of(plan_arr)", snapshot)
        plan = sql.read("e0035_00_candidate_enumeration.sql")
        self.assertIn("c.s-u.m*interval '1 minute'>as_of", plan)


if __name__ == "__main__":
    unittest.main()
