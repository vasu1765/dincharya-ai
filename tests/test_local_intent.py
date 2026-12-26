"""Independently specified synthetic local-intent corpus."""
from datetime import datetime, timezone
import unittest

from dincharya.local_intent import recognize

NOW = datetime(2026, 12, 2, 6, 0, tzinfo=timezone.utc)
# Expected outcomes are hand-authored, including requests withheld for review.
CASES = (
    ("What's my schedule today?", "resolved", "agenda", {}),
    ("What is scheduled for tomorrow?", "resolved", "agenda", {}),
    ("What are my upcoming appointments?", "resolved", "upcoming", {}),
    ("What recurring activities have I scheduled?", "resolved", "rules", {}),
    ("What's the date today?", "resolved", "date", {}),
    ("What's the tithi today?", "resolved", "panchang", {}),
    ("आज मेरी दिनचर्या क्या है?", "resolved", "agenda", {}),
    ("Aaj mera schedule kya hai?", "resolved", "agenda", {}),
    ("Schedule yoga tomorrow at 6 AM", "resolved", "create",
     {"title": "yoga", "time": "06:00", "date": "2026-12-03", "offset_minutes": []}),
    ("Book a meeting every Monday at 10 AM", "resolved", "create",
     {"title": "a meeting", "time": "10:00", "when": "every monday"}),
    ("Schedule class tomorrow at 6 AM; 15 minutes before", "resolved", "create",
     {"offset_minutes": [15]}),
    ("aaj subah 7 baje yoga schedule karo", "resolved", "create",
     {"title": "yoga", "time": "07:00"}),
    ("Schedule yoga every Ekadashi at 6 AM", "clarify", "create",
     {"calendar": "lunar", "tithi": 11, "recurrence": "monthly"}),
    ("Schedule yoga on lunar Chaitra Shukla Navami every year", "clarify", "create",
     {"month": "chaitra", "paksha": "shukla", "tithi": 9, "recurrence": "annual"}),
    ("Kal subah 7 baje yoga schedule karo", "clarify", "create", {}),
    ("Schedule yoga tomorrow at 6 AM for one hour", "clarify", "create",
     {"title": "yoga", "time": "06:00", "duration_minutes": 60}),
    ("Schedule yoga on 2026-02-30 at 6 AM", "clarify", "create", {}),
    ("Schedule yoga tomorrow at 27 PM", "clarify", "create", {}),
    ("Cancel my class", "clarify", "cancel", {}),
    ("Modify my class", "clarify", "modify", {}),
    ("Explain black holes", "unresolved", None, {}),
)
NEGATIVE = (
    "Don't schedule yoga tomorrow",
    "Do not book class tomorrow",
    "Never cancel my appointment",
    "Can I schedule yoga every Monday?",
    "Could you schedule yoga tomorrow?",
    "If I schedule yoga tomorrow, what happens?",
    "What if I cancel the meeting?",
    "kal yoga schedule mat karo",
)


class LocalIntentTests(unittest.TestCase):
    def test_corpus(self):
        for text, disposition, kind, parameters in CASES:
            with self.subTest(text=text):
                result = recognize(text, NOW)
                self.assertEqual((result.disposition, result.kind), (disposition, kind))
                for name, expected in parameters.items():
                    self.assertEqual(result.parameters[name], expected)
                if result.disposition != "resolved":
                    self.assertIsNone(result.request)

    def test_negative_never_proposes_a_write(self):
        for text in NEGATIVE:
            with self.subTest(text=text):
                result = recognize(text, NOW)
                self.assertNotEqual(result.disposition, "resolved")
                self.assertIsNone(result.request)

    def test_unknown_preferences_fail_closed(self):
        self.assertEqual(recognize("Schedule yoga tomorrow at 6 AM", NOW, {"version": 1}).disposition,
                         "clarify")


if __name__ == "__main__":
    unittest.main()
