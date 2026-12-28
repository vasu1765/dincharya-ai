"""The read-only calendar check: one READ ONLY query, and what each finding means. Invented rows."""
import copy
from datetime import datetime
import json
from pathlib import Path
import runpy
from types import SimpleNamespace
import unittest
from unittest import mock

from tools.l2test import cases

TOOL = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/lunar-coverage.py"), run_name="coverage_test")


def window(first, end, rules=60, ahead=100):
    return dict(first_day=first, end_day=end, profiles=rules, rules=rules, reviewed=rules, selected=200, withheld=3, ahead=ahead)


REPORT = dict(today="2026-12-26", profiles=120, usable=120, withdrawn=0, overlapping=0, adjacent_window_fix=True, grants={},
              windows=[window("2026-12-04", "2027-03-16"), window("2027-03-16", "2028-01-01")])


class Verdict(unittest.TestCase):
    def state(self, **changes):
        return TOOL["decide"]({**copy.deepcopy(REPORT), **changes})

    def test_two_adjacent_periods_are_valid_through_the_second(self):
        state, reason, last = self.state()
        self.assertEqual((state, str(last)), ("valid", "2027-12-31"))
        self.assertIn("02 Nov 2027", reason)

    def test_refresh_is_due_sixty_days_before_the_end(self):
        self.assertEqual(self.state(today="2027-11-01")[0], "valid")
        self.assertEqual(self.state(today="2027-11-02")[0], "refresh")
        self.assertEqual(self.state(today="2027-12-31")[0], "refresh")

    def test_ended_missing_and_incomplete_calendars_are_not_usable(self):
        self.assertEqual(self.state(today="2028-01-01")[0], "stale")
        self.assertEqual(self.state(profiles=0, windows=[])[0], "publish")
        self.assertEqual(self.state(windows=[window("2026-12-04", "2027-03-16", rules=59)])[0], "publish")
        self.assertEqual(self.state(windows=[window("2027-03-16", "2028-01-01")])[0], "publish")

    def test_a_gap_ends_the_coverage(self):
        state, _, last = self.state(windows=[window("2026-12-04", "2027-03-16"), window("2027-03-17", "2028-01-01")])
        self.assertEqual((state, str(last)), ("valid", "2027-03-15"))

    def test_overlap_and_the_old_database_are_named(self):
        self.assertEqual(self.state(overlapping=1)[0], "inspect")
        self.assertEqual(self.state(adjacent_window_fix=False)[0], "upgrade")


class Query(unittest.TestCase):
    def test_one_read_only_transaction_as_the_backup_role(self):
        with mock.patch.object(TOOL["subprocess"], "run",
                               return_value=SimpleNamespace(returncode=0, stdout=json.dumps(REPORT))) as run:
            self.assertEqual(TOOL["read"]("some-db"), REPORT)
        command, sql = run.call_args.args[0], run.call_args.kwargs["input"].decode()
        self.assertEqual(command[:4] + command[command.index("-U") + 1:][:1], ["docker", "exec", "-i", "some-db", "personal_backup"])
        self.assertTrue(sql.startswith("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;") and sql.endswith("ROLLBACK;\n"))
        self.assertEqual(sql.count(";"), 3)
        for private in ("proposal", "occurrence", "slot", "ui_call", "authority", "title"):
            self.assertNotIn(private, sql)

    def test_all_reviewed_profiles_are_compared(self):
        self.assertEqual(len(TOOL["query"]().split("'{")[1].split("}'")[0].split(",")), 60 * len(TOOL["INVENTORIES"]))
        self.assertGreaterEqual(len(TOOL["INVENTORIES"]), 3)


class Pan15Dates(unittest.TestCase):
    def dates(self, text):
        return cases.pan15_dates(datetime.fromisoformat(text).replace(tzinfo=cases.IST))

    def test_the_pair_moves_to_the_next_period_once_one_side_has_ended(self):
        self.assertEqual([d[:1] for d in self.dates("2026-12-26T12:00")[:2]], [["2027-01-19"], ["2027-01-03"]])
        shukla, krishna, first, end = self.dates("2027-02-02T06:00")
        self.assertEqual((shukla[0], krishna[0], first, end), ("2027-03-18", "2027-04-02", "2027-03-16", "2028-01-01"))
        self.assertIsNone(self.dates("2027-12-31T12:00"))
        self.assertIsNotNone(cases.pan15_precheck(datetime(2028, 1, 1, tzinfo=cases.IST)))


if __name__ == "__main__":
    unittest.main()
