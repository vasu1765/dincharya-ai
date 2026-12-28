"""/status and the facts the host script leaves for it. Missing or broken facts never fail. Invented times."""
from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest

from dincharya.daily_queries import health_lines
from dincharya.feedback_intent import IST

NOW = datetime(2026, 12, 27, 9, 0, tzinfo=IST)
END = datetime(2027, 1, 20, 19, 12, tzinfo=IST).timestamp()


def at(day, hour, minute):
    return datetime(2026, 12, day, hour, minute, tzinfo=IST).timestamp()


class StatusHealth(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "host-status.json"

    def lines(self, facts=None, end=END):
        if facts is not None:
            self.path.write_text(facts if isinstance(facts, str) else json.dumps(facts))
        return health_lines(self.path, end, NOW).splitlines()

    def test_all_well(self):
        self.assertEqual(self.lines(dict(maintenance=at(27, 3, 31), check=at(26, 3, 35), passed=at(26, 3, 35))), [
            "Last backup and maintenance: Sun, 27 Dec 2026, 3:31 AM", "Weekly restore check: passed Sat, 26 Dec 2026, 3:35 AM",
            "Approval ends: Wed, 20 Jan 2027, 7:12 PM"])

    def test_a_failed_check_and_a_near_end(self):
        lines = self.lines(dict(maintenance=at(27, 3, 31), check=at(27, 3, 35), passed=at(19, 3, 35)), at(31, 12, 0))
        self.assertEqual(lines[1], "Weekly restore check: FAILED Sun, 27 Dec 2026, 3:35 AM. Last passed: Sat, 19 Dec 2026, 3:35 AM. "
                                   "It is repeated every night.")
        self.assertEqual(lines[2], "Approval ends: Thu, 31 Dec 2026, 12:00 PM. Run renew on the laptop before then, or the bot stops.")
        self.assertIn("Last passed: never.", self.lines(dict(maintenance=at(27, 3, 31), check=at(27, 3, 35), passed=None))[1])

    def test_the_copy_outside_the_laptop(self):
        facts = dict(maintenance=at(27, 3, 31), check=None, passed=None)
        good, bad = dict(at=at(27, 3, 40), passed=at(27, 3, 40)), dict(at=at(27, 3, 40), passed=None)
        self.assertEqual(self.lines(dict(facts, copy=good))[2], "Backup copy outside the laptop: made Sun, 27 Dec 2026, 3:40 AM")
        self.assertIn("FAILED Sun, 27 Dec 2026, 3:40 AM. Last made: never.", self.lines(dict(facts, copy=bad))[2])

    def test_not_checked_yet(self):
        self.assertEqual(self.lines(dict(maintenance=at(27, 3, 31), check=None, passed=None))[1], "Weekly restore check: not yet")

    def test_missing_or_broken_facts_are_not_known_and_the_approval_is_still_told(self):
        for facts in (None, "", "{", "[]", "null", "{}", '{"maintenance":"x"}', '{"maintenance":1e300,"check":null,"passed":null}',
                      '{"maintenance":NaN,"check":null}', "\x00\xff"):
            with self.subTest(facts=facts):
                self.assertEqual(self.lines(facts), ["Last backup, maintenance and restore check: not known",
                                                     "Approval ends: Wed, 20 Jan 2027, 7:12 PM"])
        self.path.unlink()
        self.path.mkdir()
        self.assertEqual(len(self.lines()), 2)


if __name__ == "__main__":
    unittest.main()
