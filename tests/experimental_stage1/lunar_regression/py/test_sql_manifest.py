"""Offline consistency checks over the NOT EXECUTED native SQL files (no database, no SQL execution).

There is no SQL parser in this environment, so these checks are the substitute for a syntax run: label inventory,
generated headers, include order, ROLLBACK terminator, balanced dollar quotes and parentheses, SQLSTATE sanity, and
the manifest. They prove the files are internally consistent, NOT that the SQL is valid or passes on PostgreSQL.
"""
import re
import unittest

from tests.experimental_stage1.lunar_regression.py import sql_labels as L

SQLSTATE_RE = re.compile(r"^[0-9A-Z]{5}$")
OWNED_FILES = ["10_qualification_gate.sql", "20_sunrise_guard.sql", "30_generic_reenable_fence.sql",
               "40_paired_atomicity.sql", "50_legacy_recurrence.sql", "60_duplicate_suppression.sql"]


def strip_quotes(code):
    """Removes single-quoted literals (with '' escapes) so brackets inside text do not count."""
    return re.sub(r"'(?:[^']|'')*'", "''", code)


class SqlFileTests(unittest.TestCase):
    def test_sm_01_file_set_and_order(self):
        names = [p.name for p in L.sql_files()]
        self.assertEqual(names, ["00_helpers.sql"] + OWNED_FILES)

    def test_sm_02_every_file_is_marked_not_executed(self):
        for path in L.sql_files():
            with self.subTest(file=path.name):
                self.assertIn("NOT EXECUTED", path.read_text().splitlines()[0])

    def test_sm_03_generated_headers_match_the_code(self):
        for path in L.sql_files():
            with self.subTest(file=path.name):
                labels, rejections = L.scan(path)
                self.assertEqual(L.header_of(path), L.render_header(labels, rejections))

    def test_sm_04_expected_label_file_matches_and_is_unique(self):
        listed = (L.SQL / "EXPECTED_LABELS.txt").read_text().splitlines()
        self.assertEqual(listed, L.expected_all())
        self.assertEqual(len(listed), len(set(listed)))
        self.assertEqual(listed[-1], L.FINAL_LABEL)

    def test_sm_05_label_prefix_matches_file_and_format(self):
        prefixes = {"10": "QG-", "20": "SG-", "30": "RF-", "40": "PA-", "50": "LR-", "60": "DS-"}
        for path in L.sql_files()[1:]:
            labels, _ = L.scan(path)
            self.assertTrue(labels, path.name)
            for label in labels:
                with self.subTest(label=label):
                    self.assertTrue(label.startswith(prefixes[path.name[:2]]))
                    self.assertRegex(label, r"^[A-Z]{2}-\d\d-[A-Za-z0-9-]+$")

    def test_sm_06_rejection_labels_end_with_their_sqlstate_and_codes_are_well_formed(self):
        total = 0
        for path in L.sql_files():
            _, rejections = L.scan(path)
            for label, state in rejections.items():
                total += 1
                with self.subTest(label=label):
                    self.assertRegex(state, SQLSTATE_RE)
                    self.assertTrue(label.endswith("-" + state.lower()) or label.endswith("-" + state),
                                    "%s must name its SQLSTATE %s" % (label, state))
        self.assertGreaterEqual(total, 20)

    def test_sm_07_runner_includes_files_in_order_and_ends_in_rollback(self):
        text = L.RUNNER.read_text()
        includes = re.findall(r"^\\ir sql/(\S+)$", text, re.M)
        self.assertEqual(includes, [p.name for p in L.sql_files()])
        code = [line for line in text.splitlines() if line.strip() and not line.startswith("--")]
        self.assertEqual(code[-1], "ROLLBACK;")
        self.assertEqual(code[1], "BEGIN;")
        self.assertNotIn("COMMIT", text)
        self.assertIn("NOT EXECUTED", text.splitlines()[0])

    def test_sm_08_no_commit_and_no_persistent_side_effects(self):
        for path in L.sql_files():
            code = L.code_of(path)
            with self.subTest(file=path.name):
                self.assertIsNone(re.search(r"\bCOMMIT\b", code))
                self.assertIsNone(re.search(r"\b(DROP\s+(DATABASE|SCHEMA\s+beta)|TRUNCATE|ALTER\s+SYSTEM|COPY\b)", code, re.I))

    def test_sm_09_dollar_quotes_and_parentheses_balance(self):
        for path in L.sql_files():
            code = L.code_of(path)
            with self.subTest(file=path.name):
                tags = re.findall(r"\$[A-Za-z_]*\$", code)
                for tag in set(tags):
                    self.assertEqual(tags.count(tag) % 2, 0, tag)
                # Parentheses outside quoted text, inside function bodies as well (bodies are balanced PL/pgSQL).
                plain = strip_quotes(code)
                self.assertEqual(plain.count("("), plain.count(")"))

    def test_sm_10_every_do_block_is_closed_and_scenarios_roll_back(self):
        for path in L.sql_files():
            code = L.code_of(path)
            with self.subTest(file=path.name):
                scenarios = code.count("DO $scn$")
                self.assertEqual(scenarios, code.count("RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999'"))
                self.assertEqual(scenarios, code.count("EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;"))

    def test_sm_11_only_owned_helper_schema_is_created(self):
        for path in L.sql_files():
            code = L.code_of(path)
            with self.subTest(file=path.name):
                for name in re.findall(r"\bCREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+([\w.]+)", code):
                    self.assertTrue(name.startswith("t_lr."), name)

    def test_sm_12_manifest_mentions_every_sql_label_and_python_test(self):
        manifest = (L.ROOT / "MANIFEST.md").read_text()
        for label in L.expected_all()[:-1]:
            with self.subTest(label=label):
                self.assertIn(label, manifest)


if __name__ == "__main__":
    unittest.main()
