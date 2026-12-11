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
        self.assertEqual(counts["tests/experimental_unified/EXPECTED_LABELS.txt"], 15 + new_labels + len(inventory.race_labels()))
        self.assertGreater(new_labels, 0)
        # Every new SQL group is run by run_native.sh, every label is expected, every rejection names its SQLSTATE.
        for problem in inventory.problems():
            with self.subTest(problem=problem):
                self.fail(problem)
        # The legacy-path and modification-journey groups are wired in the native sequence, each after the family it extends,
        # and the initial lunar approval group runs after the gateway boundaries. Assertions, not new test methods: the
        # Stage 1 runner pins the number of offline tests.
        order = inventory.runner_groups()
        for earlier, later in (("run_occurrence_recovery.sql", "run_legacy_paths.sql"),
                               ("run_legacy_paths.sql", "run_rule_transitions.sql"),
                               ("run_rule_transitions.sql", "run_modification_journey.sql"),
                               ("run_modification_journey.sql", "run_gateway_boundaries.sql"),
                               ("run_gateway_boundaries.sql", "run_initial_lunar_approval.sql")):
            self.assertLess(order.index(earlier), order.index(later), (earlier, later))
        runner = inventory.RUNNER.read_text()
        expected = inventory.EXPECTED.read_text().splitlines()
        for group in ("run_legacy_paths.sql", "run_modification_journey.sql"):
            self.assertIn(group, runner)
            rows = inventory.calls(group)
            self.assertGreater(len(rows), 0, group)
            self.assertTrue(all(label in expected for _, label, _ in rows), group)
            # Every rejection asserts an explicit SQLSTATE equal to its label suffix, and the header declares it.
            declared = inventory.header(group)[1]
            for kind, label, state in rows:
                if kind in ("expect", "chk_sqlstate"):
                    self.assertRegex(state or "", r"^[0-9A-Z]{5}$", label)
                    self.assertTrue(label.endswith("-" + state), label)
                    self.assertEqual(declared.get(label), state, label)
                else:
                    self.assertNotIn("rejected", label, label)
        # The cross-owner scenarios: P2110 is what beta.recover_occurrence_intent raises for an intent that names an offer of
        # another owner or an unknown offer; the decision and binding entry points raise 42501 and P0002 instead.
        gateway = {label: state for kind, label, state in inventory.calls("run_gateway_boundaries.sql")}
        self.assertEqual(gateway["UG-cross-owner-intent-recovery-is-rejected-P2110"], "P2110")
        self.assertEqual(gateway["UG-unknown-offer-intent-recovery-is-rejected-P2110"], "P2110")
        self.assertEqual(gateway["UG-cross-owner-offer-decision-is-rejected-42501"], "42501")
        self.assertEqual(gateway["UG-cross-owner-offer-binding-is-rejected-P0002"], "P0002")
        recovery = sql.functions("e0035_04_skip_recovery_archive.sql")["beta.recover_occurrence_intent"][1]
        self.assertRegex(recovery, r"has no offer for this owner' USING ERRCODE='P2110'")

        # The end-to-end native group has a separate exact inventory: the
        # Python transport/worker fixture and real dump/restore run after the
        # rollback-only SQL groups, and cannot substitute for those checks.
        stage1_runner = (sql.ROOT / "tests/experimental_stage1/native/run_stage1.sh").read_text()
        for path in ("gateway_journey.py", "archive_roundtrip.sh", "JOURNEY_EXPECTED_LABELS.txt"):
            self.assertIn("/tests/experimental_unified/" + path, stage1_runner)
        labels = []
        for path in ("gateway_journey.py", "archive_checks.sql", "archive_activation_checks.sql",
                     "archive_roundtrip.sh"):
            content = (inventory.HERE / path).read_text()
            labels.extend(re.findall(r"""["'](UN-[a-z][a-z0-9-]*)["']""", content))
        shell = (inventory.HERE / "archive_roundtrip.sh").read_text()
        for variant in re.findall(r"^roundtrip (clean|damaged) (?:on|off)$", shell, re.M):
            labels.append(f"UN-archive-{variant}-dump-restore-preserves-exact-fingerprint")
        self.assertEqual(sorted(labels), (inventory.HERE / "JOURNEY_EXPECTED_LABELS.txt").read_text().splitlines())
        self.assertEqual(len(set(labels)), 32)

        # Changed-path repeat uses the frozen behavioral files in the same order.
        stage1 = sql.ROOT / "tests/experimental_stage1/contract/run_all.psql"
        includes = re.findall(r"^\\ir (.+)$", stage1.read_text(), re.M)
        self.assertEqual(includes[0], "00_installed_definitions.sql")
        repeated = inventory.HERE / "stage1_contract_regression.sql"
        self.assertEqual(re.findall(r"^\\ir (.+)$", repeated.read_text(), re.M),
                         ["../experimental_stage1/contract/" + path for path in includes[1:]])
        self.assertIn('check_contract_labels "$evidence/unified-stage1-contract.log"', stage1_runner)

        # Archived prototypes may be removed only after their active includes
        # have been retained. Check the full native tree from the checkout.
        for suite in ("experimental_stage1", "experimental_unified"):
            for source in (sql.ROOT / "tests" / suite).rglob("*"):
                if source.suffix in (".sql", ".psql"):
                    includes = re.findall(r"^\\ir ([^ \n]+)$", source.read_text(), re.M)
                    for include in includes:
                        self.assertTrue((source.parent / include).is_file(), (source, include))
        for group in ("contention", "gateway"):
            self.assertIn(f"run_{group} unified-stage1-{'concurrency' if group == 'contention' else group} install_unified",
                          stage1_runner)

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
