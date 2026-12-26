from datetime import datetime, timedelta, timezone
from unittest import TestCase

from dincharya.daily_queries import agenda
from dincharya.feedback_intent import IST
from dincharya.local_intent import recognize
from dincharya.lunar_intent import Clarify
from dincharya.recurring_intent import parse_recurring


NOW = datetime(2026, 12, 2, 6, tzinfo=timezone.utc)


class DurationTest(TestCase):
    def test_recurrences_and_elapsed_boundaries(self):
        for date_rule, frequency, duration in (
            ("on 2026-12-03", "once", 1),
            ("every day", "daily", 1440),
            ("every Monday", "weekly", 60),
            ("every year on 12-15", "yearly", 90),
        ):
            with self.subTest(frequency=frequency):
                local = NOW.astimezone(IST)
                _, offsets, result = parse_recurring(
                    f"Schedule Practice {date_rule} at 23:30 for {duration} minutes; 30 minutes before",
                    local.date(), local, civil_only=True,
                )
                self.assertEqual(result["desired"]["duration_minutes"], duration)
                self.assertEqual(result["desired"]["recurrence_rule"]["frequency"], frequency)
                self.assertEqual(offsets, [30])

    def test_unrepresentable_or_conflicting_parameters_require_review(self):
        for text in (
            "Schedule Visit tomorrow at 6 AM for 0 minutes",
            "Schedule Visit tomorrow at 6 AM for 1441 minutes",
            "Schedule Visit tomorrow from 22:00 to 01:00",
            "Schedule Visit tomorrow from 06:00 to 07:00 for 90 minutes",
            "Schedule Visit tomorrow at 6 AM for one hour in Mumbai",
        ):
            with self.subTest(text=text):
                self.assertEqual(recognize(text, NOW, allow_duration=True).disposition, "clarify")
        with self.assertRaises(Clarify):
            parse_recurring("Schedule Visit every day at 06:00 for 1441 minutes", NOW.date())

    def test_point_event_and_ongoing_overnight_block(self):
        ongoing = NOW - timedelta(hours=1)
        text = agenda([
            ("Point", NOW - timedelta(minutes=3), None, None),
            ("Block", ongoing, NOW + timedelta(hours=1), 120),
        ], NOW, "/today")
        self.assertRegex(text, r"(?m)^\d+:\d\d [AP]M · Point \(over\)$")      # no length is mentioned
        self.assertIn("· Block (now)", text)
        midnight = datetime(2026, 12, 3, tzinfo=IST)
        self.assertIn("11:30 PM to 1:00 AM next day · Overnight", agenda([
            ("Overnight", midnight - timedelta(minutes=30), midnight + timedelta(hours=1), 90),
        ], midnight, "/today"))
