"""Offline checks behind docs/M2_UNIFIED_LUNAR_CAPABILITY.md. Static reads of unexecuted SQL; no database."""
import re
import unittest
from pathlib import Path

try:
    from . import unified_sql as sql
except ImportError:  # discovered with tests/experimental_unified as the top-level directory
    import unified_sql as sql

DOC = sql.ROOT / "docs" / "M2_UNIFIED_LUNAR_CAPABILITY.md"
DIRS = (sql.MIGRATIONS, sql.ROOT / "database/experimental/stage1/migration", sql.ROOT / "database/personal")
CITATION = re.compile(r"`((?:e0035_\d\d|e0034_\d\d|\d{4}):\d+) (\w+)`")


def resolve(stem):
    for directory in DIRS:
        hits = sorted(directory.glob(stem + "_*.sql"))
        if hits:
            return hits[0]
    raise AssertionError(f"no migration for {stem}")


class MatrixCitationTests(unittest.TestCase):
    def test_every_file_line_citation_names_the_object_defined_at_that_line(self):
        cites = CITATION.findall(DOC.read_text())
        self.assertGreaterEqual(len(cites), 30)
        for where, name in cites:
            stem, line = where.split(":")
            text = resolve(stem).read_text().splitlines()[int(line) - 1]
            self.assertRegex(text, rf"(FUNCTION|TABLE|TRIGGER) (\w+\.)?{name}\b", f"{where} {name}")

    def test_every_row_carries_exactly_one_allowed_status_and_no_row_is_missing(self):
        rows = [l for l in DOC.read_text().splitlines() if l.startswith("| L")]
        self.assertEqual(len(rows), 12)
        for row in rows:
            statuses = re.findall(r"COVERED-OFFLINE|COVERED-SQL-UNEXECUTED|MISSING", row)
            self.assertEqual(len(statuses), 1, row)
            self.assertNotIn("MISSING", statuses, row)


class SharedMechanismTests(unittest.TestCase):
    """The claim that one mechanism serves every lunar path is checked in code, not taken from prose."""

    def setUp(self):
        self.enum = sql.functions("e0035_00_candidate_enumeration.sql")
        self.review = sql.read("e0035_01_occurrence_review_inbox.sql")
        self.decision = sql.functions("e0035_03_occurrence_decision.sql")
        self.lunar = sql.functions("e0035_05_lunar_approval.sql")

    def test_legacy_candidates_cover_both_annual_and_monthly_sources(self):
        body = self.enum["beta.legacy_lunar_candidates"][1]
        self.assertIn("beta.lunar_schedule l", body)
        self.assertIn("l.annual", body)
        self.assertIn("beta.monthly_dashami_rule m", body)

    def test_generic_and_paired_candidates_have_no_frequency_fence(self):
        for name in ("beta.single_lunar_candidates", "beta.paired_lunar_candidates"):
            body = self.enum[name][1]
            self.assertNotRegex(body, r"frequency|annual|monthly", name)
            self.assertIn("beta.lunar_generic_occurrence", body)

    def test_installed_projectors_consume_the_shared_candidate_selection(self):
        self.assertIn("beta.single_lunar_candidates(p,bound)", self.enum["beta.project_generic_lunar_scope_base"][1])
        self.assertIn("beta.paired_lunar_candidates", self.enum["beta.project_lunar_members"][1])
        self.assertIn("beta.legacy_lunar_candidates(p)", self.enum["beta.project_lunar"][1])
        plan = self.lunar["beta.recurring_occurrence_plan"][1]
        for source in ("beta.paired_lunar_candidates", "beta.single_lunar_candidates", "beta.legacy_lunar_candidates",
                       "beta.civil_enumerate"):
            self.assertIn(source, plan)

    def test_capture_records_every_lunar_path_from_the_shared_plan(self):
        self.assertIn("beta.recurring_occurrence_plan(rule_row.id,cutoff)", self.review)
        self.assertIn("path IN ('civil','generic','paired','legacy')", self.review)
        plan = self.lunar["beta.recurring_occurrence_plan"][1]
        for path in ("'generic'", "'paired'", "'legacy'"):
            self.assertIn(path, plan)

    def test_decision_function_is_path_agnostic_and_delegates_to_the_path_aware_appliers(self):
        body = self.decision["beta.journal_decide_occurrence"][1]
        branch = r"(IF|WHEN|ELSIF|CASE)[^;]*rv\.path"
        self.assertNotRegex(body, branch)
        self.assertIn("beta.apply_occurrence_approval(o,rv,r,op)", body)
        self.assertIn("beta.apply_occurrence_skip(rv,r)", body)
        snapshot = self.decision["beta.occurrence_review_snapshot"][1]
        self.assertNotRegex(snapshot, branch)   # the path only enters the candidate digest
        self.assertIn("beta.override_pairs_of(p,plan_arr)", snapshot)

    def test_lunar_path_is_never_a_second_grant_architecture(self):
        text = sql.read("e0035_05_lunar_approval.sql")
        self.assertEqual(len(re.findall(r"\bGRANT\b", text)), 1)
        self.assertNotRegex(text, r"CREATE TABLE|CREATE TRIGGER|CREATE ROLE")
        self.assertFalse((sql.MIGRATIONS / "e0035_08_lunar_gap.sql").exists())

    def test_unrelated_lunar_changes_are_refused_by_classification(self):
        text = sql.read("e0035_06_pause_resume_modify.sql")
        self.assertIn("WHEN beta.rule_is_lunar(s.id) THEN 'lunar_unsupported'", text)
        self.assertIn("WHEN action_arg='resume' AND beta.rule_is_lunar(p.id) THEN 'lunar_resume_fenced'", text)


if __name__ == "__main__":
    unittest.main()
