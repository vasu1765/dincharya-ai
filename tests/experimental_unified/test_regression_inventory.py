from pathlib import Path
import re
import unittest

HERE = Path(__file__).resolve().parent
INVENTORY = HERE / "REGRESSION_INVENTORY.txt"
REM01 = HERE.parent / "integration" / "rem01_confirmation_native.py"
MIGRATIONS = HERE.parents[1] / "database" / "experimental" / "unified"
PRIORITY_MODULES = (
    "test_occurrence_decision", "test_occurrence_revalidation", "test_occurrence_recovery",
    "test_lunar_approval", "test_initial_lunar_approval", "test_rule_transition",
    "test_action_routing", "test_action_routing_durable", "test_held_batch_dismissal",
)


def entries():
    rows = [line.split(" ", 2) for line in INVENTORY.read_text().splitlines() if line and not line.startswith("#")]
    return [(kind, tag, rest) for kind, tag, rest in rows]


def defined_tests(module):
    text = (HERE / f"{module}.py").read_text()
    classes = re.split(r"^class ", text, flags=re.M)[1:]
    return {f"{module}.{c.split('(')[0]}.{t}" for c in classes for t in re.findall(r"def (test_\w+)", c)}


class InventoryTests(unittest.TestCase):
    def test_every_offline_label_names_a_real_test_and_every_priority_is_covered(self):
        offline = [(tag, rest) for kind, tag, rest in entries() if kind == "OFFLINE"]
        covered = {tag for tag, _ in offline}
        self.assertTrue({"P1", "P2", "P3", "P4", "P5", "P6"} <= covered)
        for tag, test_id in offline:
            module = test_id.split(".")[0]
            self.assertIn(test_id, defined_tests(module), test_id)
        self.assertEqual(len({rest for _, rest in offline}), len(offline))

    def test_inventory_lists_every_test_of_every_priority_module(self):
        listed = {rest for kind, _, rest in entries() if kind == "OFFLINE"}
        for module in PRIORITY_MODULES:
            self.assertLessEqual(defined_tests(module), listed, module)

    def test_rem01_group_is_all_seven_assertions_and_pending_native(self):
        actual = re.findall(r"def (test_\w+)", REM01.read_text())
        rem = [(kind, rest) for kind, tag, rest in entries() if tag == "REM-01"]
        self.assertEqual(len(actual), 7)
        self.assertEqual(sorted(rest for _, rest in rem), sorted(actual))
        self.assertEqual({kind for kind, _ in rem}, {"NATIVE-PENDING"})
        self.assertNotIn("OFFLINE REM-01", INVENTORY.read_text())
        # The host runner has an owned scratch directory and no /fixture mount.
        adapter = (HERE / "rem01_on_runner_socket.py").read_text()
        self.assertIn('TemporaryDirectory(prefix="rem01-", dir=socket.parent)', adapter)
        self.assertIn('_phase(socket_arg, journal_dir=Path(scratch) / "journal")', adapter)

    def test_manifest_pins_the_contiguous_migration_chain_the_native_runner_expects(self):
        files = sorted(p.name for p in MIGRATIONS.glob("e0035_*.sql"))
        self.assertEqual([f[:8] for f in files], [f"e0035_{n:02d}" for n in range(len(files))])
        pinned = [line.split()[1] for line in (MIGRATIONS / "MANIFEST.sha256").read_text().splitlines()]
        self.assertEqual(pinned, files)
        runner = (HERE.parent / "experimental_stage1" / "native" / "run_stage1.sh").read_text()
        self.assertIn('"$work/source/$ext/$migration" == "${migration_files[ordinal]}"', runner)
        self.assertIn('[[ $ordinal == ${#migration_files[@]} ]]', runner)
