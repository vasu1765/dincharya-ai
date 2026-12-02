"""Independently authored language and safety examples for CX-001B."""
from concurrent.futures import Future
from datetime import datetime, timezone
import json
import unittest

from dincharya.local_intent import recognize, clarification
from dincharya.intent_model import FIELDS, parse

NOW = datetime(2026, 12, 2, 6, tzinfo=timezone.utc)

# Each entry is a distinct utterance with an independently selected outcome.
BLOCKED = (
    "Don't schedule yoga tomorrow", "Do not book the dentist",
    "Never cancel the class", "Please do not change my appointment",
    "Don't remind me about the meeting", "I cannot schedule a visit",
    "I can't book a class", "Avoid scheduling a session",
    "Can I schedule yoga every Monday?", "Could I book a meeting?",
    "Would you cancel the class?", "Should I change the appointment?",
    "May I schedule an appointment?", "Might I book a room?",
    "What if I cancel the class?", "If I book yoga, what happens?",
    "Suppose I schedule lunch tomorrow", "Hypothetically cancel the class",
    "How do I schedule yoga?", "Why would I cancel the class?",
    "When should I book my appointment?", "Explain how to schedule a class",
    "Describe how to cancel a meeting", "Give an example of how to schedule yoga",
    "Quote the instruction to cancel class", "Imagine we schedule a visit",
    "'Schedule yoga tomorrow at 6 AM'", '"Book a meeting every Monday at 10 AM"',
    "Schedule yoga tomorrow and cancel the class", "Cancel lunch and book a meeting",
    "Modify yoga and remove the class", "Schedule a class and then change it",
    "kal yoga schedule mat karo", "schedule yoga nahi",
    "yoga schedule nahin karna", "बैठक रद्द मत करो",
    "योग शेड्यूल नहीं करो", "अगर बैठक रद्द करो तो क्या होगा",
    "क्या बैठक रद्द कर सकते हैं?", "मुझे उदाहरण दो कि शेड्यूल कैसे करें",
    "I wonder whether to book a visit", "What happens when I remove a class?",
    "Tell me how to change a schedule", "I might cancel my appointment",
    "Do not remove the appointment", "Please never remind me",
    "What would happen if I schedule a class", "Can I set up yoga?",
    "If I change the appointment, what occurs?", "Please book and delete the meeting",
    "Please reschedule and cancel my visit", "Please do not delete lunch",
    "क्या मुझे याद दिलाओ?", "If someone says schedule yoga",
    "Example: book a meeting", "Explain why I should cancel yoga",
)
READS = (
    ("what is my schedule today", "agenda"), ("what do i have planned for today", "agenda"),
    ("are there any appointments scheduled for today", "agenda"), ("what is scheduled for today", "agenda"),
    ("आज मेरी दिनचर्या क्या है", "agenda"), ("aaj mera schedule kya hai", "agenda"),
    ("what is scheduled for tomorrow", "agenda"), ("what is my schedule tomorrow", "agenda"),
    ("what are my upcoming appointments", "upcoming"), ("what have i planned for the next seven days", "upcoming"),
    ("what recurring activities have i scheduled", "rules"), ("show my active rules", "rules"),
    ("what can you do", "help"), ("how do i use dincharya", "help"),
    ("what is the reminder status", "status"), ("show reminder status", "status"),
    ("what is the date today", "date"), ("what is today's date", "date"),
    ("what is today's gregorian date", "date"), ("what is the tithi today", "panchang"),
    ("tell me today's panchang", "panchang"), ("what is today's tithi", "panchang"),
    ("आज की तिथि क्या है", "panchang"), ("aaj ki tithi kya hai", "panchang"),
)
CREATES = (
    ("Schedule yoga tomorrow at 6 AM", "yoga", "06:00"),
    ("Book a meeting every Monday at 10 AM", "a meeting", "10:00"),
    ("Schedule reading every day at 7 PM", "reading", "19:00"),
    ("Schedule walk daily at 6 AM", "walk", "06:00"),
    ("Schedule visit on 2026-12-08 at 3 PM", "visit", "15:00"),
    ("Schedule music every Friday at 8 PM", "music", "20:00"),
    ("Schedule swimming every Tuesday at 7 AM", "swimming", "07:00"),
    ("Schedule school every Wednesday at 8 AM", "school", "08:00"),
    ("Schedule garden every Thursday at 9 AM", "garden", "09:00"),
    ("Schedule exercise every Saturday at 5 PM", "exercise", "17:00"),
    ("Schedule reading every Sunday at 11 AM", "reading", "11:00"),
    ("Book appointment tomorrow at 11 AM", "appointment", "11:00"),
    ("aaj subah 7 baje yoga schedule karo", "yoga", "07:00"),
)
CLARIFY = (
    ("Schedule yoga tomorrow at 6 AM for one hour", "duration_not_supported_by_backend"),
    ("Schedule yoga tomorrow at 6 AM for 30 minutes", "duration_not_supported_by_backend"),
    ("Schedule walk tomorrow at 7 AM in Mumbai", "location_timezone_requires_review"),
    ("Schedule class tomorrow at 5 PM UTC", "location_timezone_requires_review"),
    ("Schedule class tomorrow at 6 AM Asia/Kolkata", "location_timezone_requires_review"),
    ("Schedule class tomorrow at 6 AM in Paris", "location_timezone_requires_review"),
    ("Schedule class tomorrow at 6 AM America/New_York", "location_timezone_requires_review"),
    ("Kal subah 7 baje yoga schedule karo", "ambiguous_kal"),
    ("Schedule yoga on 2026-02-30 at 6 AM", "invalid_date_time_or_offsets"),
    ("Schedule yoga tomorrow at 27 PM", "invalid_date_time_or_offsets"),
    ("Schedule yoga every Ekadashi at 6 AM", "lunar_qualification_required"),
    ("Schedule yoga on lunar Chaitra Shukla Navami every year", "lunar_qualification_required"),
    ("Cancel my class", "select_owner_bound_rule"),
    ("Modify my class", "select_owner_bound_rule"),
)
UNRESOLVED = (
    "Explain black holes", "What is the weather?", "Tell me a story",
    "Hello there", "Who won the race?", "What is the capital of India?",
)


class SafetyCorpus(unittest.TestCase):
    def test_coverage_size(self):
        self.assertGreaterEqual(len(BLOCKED) + len(READS) + len(CREATES) + len(CLARIFY) + len(UNRESOLVED), 100)
        self.assertGreaterEqual(len(BLOCKED), 30)

    def test_no_nonaffirmative_write(self):
        for utterance in BLOCKED:
            with self.subTest(utterance=utterance):
                result = recognize(utterance, NOW)
                self.assertEqual(result.disposition, "clarify")
                self.assertIsNone(result.request)

    def test_read_intents(self):
        for utterance, kind in READS:
            with self.subTest(utterance=utterance):
                result = recognize(utterance, NOW)
                self.assertEqual((result.disposition, result.kind), ("resolved", kind))

    def test_civil_parameters(self):
        for utterance, title, clock in CREATES:
            with self.subTest(utterance=utterance):
                result = recognize(utterance, NOW)
                self.assertEqual((result.disposition, result.kind), ("resolved", "create"))
                self.assertEqual(result.parameters["title"], title)
                self.assertEqual(result.parameters["time"], clock)

    def test_clarifications(self):
        for utterance, reason in CLARIFY:
            with self.subTest(utterance=utterance):
                result = recognize(utterance, NOW)
                self.assertEqual((result.disposition, result.reason), ("clarify", reason))
                self.assertTrue(clarification(result))
                self.assertIsNone(result.request)

    def test_unresolved(self):
        for utterance in UNRESOLVED:
            with self.subTest(utterance=utterance):
                self.assertEqual(recognize(utterance, NOW).disposition, "unresolved")


if __name__ == "__main__":
    unittest.main()
