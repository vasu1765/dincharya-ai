"""Offline checks of the completion native harness: pins, populated-upgrade fingerprint SQL and mode guard.
Starts no container."""
import importlib
import os
from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent / "integration"))


def load(**env):
    with mock.patch.dict(os.environ, env, clear=False):
        import m2_completion_native
        return importlib.reload(m2_completion_native)


class CompletionHarnessStatic(unittest.TestCase):
    def test_release_chain_is_the_twenty_pinned_files_in_order(self):
        chain = load().release_chain()
        self.assertEqual([p.name[:8] for p in chain],
                         [f"e0034_{n:02d}" for n in range(10)] + [f"e0035_{n:02d}" for n in range(10)])

    def test_fingerprint_reads_only_the_given_columns(self):
        sql = load().fingerprint_sql({"slot": ["occurrence", "minutes"], "proposal": ["id"]})
        self.assertIn('SELECT ROW("id")::text AS r FROM beta."proposal"', sql)
        self.assertIn('SELECT ROW("occurrence","minutes")::text AS r FROM beta."slot"', sql)
        self.assertLess(sql.index("'proposal'"), sql.index("'slot'"))

    def test_fingerprint_rejects_unexpected_identifiers(self):
        harness = load()
        for columns in ({"slot; drop": ["a"]}, {"slot": ['a"b']}, {"slot": []}):
            with self.subTest(columns=columns), self.assertRaises(ValueError):
                harness.fingerprint_sql(columns)

    def test_release_chain_and_upgrade_are_separate_runs(self):
        with self.assertRaises(RuntimeError):
            load(M2C_RELEASE_CHAIN="1", M2C_UPGRADE="1").check_modes()
        load(M2C_UPGRADE="1").check_modes()

    def test_every_packet_container_is_bounded_and_networkless(self):
        root = Path(__file__).resolve().parent
        harness = load()
        self.assertEqual(harness.base.LIMITS, ("--cpus", "2", "--memory", "2g", "--pids-limit", "256"))
        for name in ("integration/rem01_confirmation_native.py", "integration/m2_completion_native.py"):
            text = (root / name).read_text()
            runs = text.count('"run", "--')
            with self.subTest(name=name):
                self.assertGreaterEqual(runs, 1)
                self.assertEqual(text.count("LIMITS,"), runs)
                self.assertEqual(text.count('"--network", "none"'), runs)
        delta = (root / "daily_feedback_delta.sh").read_text()
        self.assertEqual(delta.count("docker run"), delta.count("--cpus 2 --memory 2g --pids-limit 256"))
        self.assertEqual(delta.count("docker run"), delta.count("--network none"))

    def test_sch08_availability_step_runs_in_the_duration_mode(self):
        root = Path(__file__).resolve().parent
        delta = (root / "daily_feedback_delta.sh").read_text()
        steps = delta[delta.index('elif [[ "$mode" == duration ]]'):delta.index('elif [[ "$mode" == intelligence ]]')]
        self.assertLess(steps.index("tests/duration_acceptance.sql"), steps.index("tests/duration_availability.sql"))
        sql = (root / "duration_availability.sql").read_text()
        self.assertIn("SET SESSION AUTHORIZATION personal_gateway;", sql)
        self.assertEqual(sql.count("BEGIN"), sql.count("END $$;"))
        for needle in ("beta.ui_availability_v2", "unknown_duration", "ARRAY[0],90)", "ARRAY[0],NULL)",
                       "::date+1;", "RESET SESSION AUTHORIZATION;"):
            self.assertIn(needle, sql)
        self.assertNotIn("UPDATE ", sql)
        self.assertNotIn("DELETE ", sql)

    def tearDown(self):
        os.environ.pop("M2C_UPGRADE", None)
        os.environ.pop("M2C_RELEASE_CHAIN", None)
        load()


if __name__ == "__main__":
    unittest.main()
