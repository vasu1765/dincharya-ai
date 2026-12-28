"""Everyday sentences of the M6 fixes (docs/engineering/PERSONAL-REQUIREMENTS-A.md). For each item: sentences with the result the owner
means, written before the change, and sentences that must stay as they are. Today is Friday 11 December 2026, 11:30 in Delhi."""
import importlib.util
from datetime import date, time
from pathlib import Path
import re
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("corpus_report", ROOT / "scripts/corpus-report.py")
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)
SAVED = report.read(report.REVIEWS[2][0])["saved"]
GOALS = {"Algebra": ["Matrices", "Vectors", "Yesterday"], "Sanskrit grammar": ["Sandhi", "Samasa"]}


class Sentences(unittest.TestCase):
    def setUp(self):
        started = patch.dict("os.environ", {"DINCHARYA_MODEL_MODE": "mock"})
        started.start()
        self.addCleanup(started.stop)

    def world(self, saved=(), goals=None):
        return report.World({name: SAVED[name] for name in saved}, goals)

    def said(self, text, saved=(), goals=None, world=None):
        world = world or self.world(saved, goals)
        for turn in text.split(" >> "):
            seen = world.say(turn)
        self.assertIsNone(seen["error"], text)
        return world, seen

    def drafts(self, *cases):
        """(text, saved names, the fields of the one draft). Titles are compared as written."""
        for text, saved, want in cases:
            with self.subTest(text=text):
                _, seen = self.said(text, saved)
                self.assertEqual(len(seen["did"]), 1, (seen["did"], seen["reply"]))
                got = seen["did"][0]
                self.assertEqual({k: got.get(k) for k in want}, want)

    def asks(self, *cases):
        """(text, saved names, what the question or the refusal is about). Nothing is drafted."""
        for text, saved, about in cases:
            with self.subTest(text=text):
                _, seen = self.said(text, saved, GOALS)
                self.assertFalse([d for d in seen["did"] if report.is_change(d) or d["kind"].startswith("study_")], seen["did"])
                self.assertRegex(seen["reply"], about)


class SunTests(Sentences):
    """Item 9: sunrise and sunset are the answer, not an apology."""

    def test_only_the_sun_is_answered(self):
        for text, day in (("When is sunrise tomorrow?", "12 Dec"), ("What time is sunset today?", "11 Dec"), ("kal suryoday kab hai?", "12 Dec"), ("कल सूर्योदय कब है?", "12 Dec"),
                          ("Sunrise and sunset on Sunday", "13 Dec"), ("Sunrise time on 25 December", "25 Dec"), ("aaj suryast kitne baje hai", "11 Dec"),
                          ("When does the sun rise tomorrow?", "12 Dec"), ("What time will the sun set on Sunday?", "13 Dec"), ("आज सूर्यास्त कितने बजे है?", "11 Dec"), ("sunset", "11 Dec")):
            with self.subTest(text=text):
                _, seen = self.said(text)
                self.assertRegex(seen["reply"], rf"^\w+, {day} 2026 · New Delhi \(IST\)\nSunrise: 7:04 AM · Sunset: 5:25 PM$")

    def test_other_questions_stay(self):
        for text, begins in (("What is the tithi tomorrow?", "Sat, 12 Dec"), ("What is the sunrise and tithi tomorrow?", "Sat, 12 Dec"), ("/panchang 2026-12-12", "Sat, 12 Dec"),
                             ("What is the nakshatra tomorrow?", "I don’t have the Nakshatra yet"), ("Sunrise and nakshatra tomorrow?", "I don’t have the Nakshatra yet")):
            with self.subTest(text=text):
                _, seen = self.said(text)
                self.assertTrue(seen["reply"].startswith(begins) and "Tithi at sunrise" in seen["reply"], seen["reply"])
        self.asks(("Remind me at sunrise tomorrow to do yoga", (), "."))
        self.drafts(("Schedule sunset walk tomorrow at 5 PM", (), dict(kind="civil_once", title="sunset walk")))


class ConfirmedRepeatTests(Sentences):
    """Item 8: Confirm replaces the preview, so it repeats the reminders."""

    def confirmed(self, text, status="active"):
        world, seen = self.said(text)
        draft = seen["did"][0]
        world.review.journal_application.decide.return_value = (status, "editMessageText", "ticket", draft["title"], date.fromisoformat(draft["date"]),
                                                                time.fromisoformat(draft["time"]), draft["duration"])
        world.review.callback = type(world.review).callback.__get__(world.review)
        with patch("dincharya.daily_live.UUID", side_effect=str), patch("dincharya.daily_review.UUID", side_effect=str):
            return world.press(seen["buttons"][0][0], "confirm/proposal")["shown"]

    def test_repeats_show_their_reminders(self):
        for text, want in (("Schedule yoga every day at 6 AM; 10 minutes before", "10 min before"), ("Schedule gym every Monday and Friday at 7 AM; 1 day before, 1 hour before", "1 day before, 1 hour before"),
                           ("Remind me every Sunday at 11 AM to call Mom", "at start"), ("Schedule rent every month on the 1st at 9 AM; at start", "at start"),
                           ("Schedule medicine every day at 9 PM; none", "none"), ("Schedule standup weekdays at 10 AM; 5 minutes before", "5 min before"),
                           ("Schedule insurance every year on 07-15 at 10 AM; 7 days before", "7 days before"), ("roz subah 6 baje yoga, 15 minute pehle yaad dilana", "15 min before"),
                           ("Schedule class every 2 weeks on Monday at 7 PM; 30 minutes before", "30 min before"), ("हर सोमवार शाम 7 बजे क्लास, 1 घंटा पहले याद दिलाना", "1 hour before")):
            with self.subTest(text=text):
                self.assertRegex(self.confirmed(text), rf"^Confirmed · .+\n.+\nFirst: .+\nReminders: {re.escape(want)}$")
        self.assertRegex(self.confirmed("Schedule yoga every day at 6 AM; 10 minutes before", "replaced"), r"\nReminders: 10 min before$")

    def test_other_outcomes_stay(self):
        for status in ("cancelled", "expired", "kept", "conflict"):
            with self.subTest(status=status):
                self.assertNotIn("Reminders", self.confirmed("Schedule yoga every day at 6 AM; 10 minutes before", status))
        self.assertNotIn("Reminders", self.confirmed("Schedule dentist tomorrow at 5 PM; 1 hour before"))      # read from the database (decision_reminders)


if __name__ == "__main__":
    unittest.main()
