from datetime import datetime, timedelta, timezone
from unittest import TestCase

from dincharya.daily_queries import IST, read_command, yesterday
from dincharya.local_intent import recognize
from dincharya.intents import understand


class Yesterday(TestCase):
    def test_exact_questions_leave_schedule_requests_and_tomorrow_alone(self):
        self.assertEqual(read_command("What did I have yesterday?"), "/yesterday")
        now = datetime(2026, 12, 30, 7, tzinfo=IST)
        self.assertIsNone(understand("/yesterday", now))
        self.assertEqual(recognize("What did I have yesterday?", now).request, "/yesterday")
        self.assertEqual(read_command("kal kya tha"), "/yesterday")
        self.assertEqual(read_command("कल क्या था?"), "/yesterday")
        self.assertIsNone(read_command("Remind me what did I have yesterday at 7"))
        self.assertEqual(read_command("What is my schedule tomorrow?"), "/tomorrow")

    def test_local_year_boundary_multiple_reminders_and_overflow(self):
        now = datetime(2027, 1, 1, 0, 1, tzinfo=IST)
        rows = [("Walk", (now - timedelta(hours=3)).astimezone(timezone.utc), ["sent", "unconfirmed", "missed"])]
        rows += [(f"Job {i}", now - timedelta(minutes=4), []) for i in range(15)]
        answer = yesterday(rows, now)
        self.assertIn("2026", answer)
        self.assertIn("9:01 PM", answer)
        self.assertIn("sent, unconfirmed, missed", answer)
        self.assertIn("More appointments", answer)
        self.assertNotIn("Job 14", answer)
        self.assertIn("No retained appointments", yesterday([], now))
