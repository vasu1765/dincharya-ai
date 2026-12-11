"""M2 weekday and relative-date correction.

Convention: weeks are ISO Monday-Sunday in IST. A bare singular weekday is ONE appointment on the soonest
date whose start time is still in the future; "this <day>" is that day of the current week (clarify if
past); "next <day>" is that day of the following week; "every/each/weekly on/plural" stay weekly rules.
"""
from datetime import datetime
import unittest
from zoneinfo import ZoneInfo

from dincharya.beta_preview import preview
from dincharya.feedback_intent import civil_relative
from dincharya.local_intent import recognize
from dincharya.lunar_intent import Clarify

IST = ZoneInfo("Asia/Kolkata")
FRIDAY = datetime(2026, 12, 11, 10, 0, tzinfo=IST)   # Friday 10:00 IST
WEDNESDAY = datetime(2026, 12, 9, 10, 0, tzinfo=IST)


def run(text, now=FRIDAY):
    """The live normalisation (civil_relative) followed by the live parser (beta_preview.preview)."""
    update = {"message": {"text": civil_relative(text, now), "chat": {"type": "private", "id": 101},
                          "from": {"id": 101, "is_bot": False}}}
    activity = preview(update, 101, now)["activity"]
    rule = activity["recurrence_rule"]
    return rule["frequency"], rule["start_date"], activity["title"], activity.get("duration_minutes")


class BareWeekdayTests(unittest.TestCase):
    def test_bare_weekday_is_one_appointment_on_next_occurrence(self):
        self.assertEqual(run("Schedule yoga X Friday at 7 AM"), ("once", "2026-12-18", "yoga X", None))
        self.assertEqual(run("Schedule yoga Friday at 11 AM"), ("once", "2026-12-11", "yoga", None))
        self.assertEqual(run("Schedule yoga Monday at 7 AM"), ("once", "2026-12-14", "yoga", None))
        self.assertEqual(run("Schedule yoga Friday at 7 AM", WEDNESDAY), ("once", "2026-12-11", "yoga", None))

    def test_hindi_weekday_is_one_appointment(self):
        self.assertEqual(run("मुझे योग शुक्रवार को 11:00 बजे")[:2], ("once", "2026-12-11"))
        self.assertEqual(run("मुझे योग शुक्रवार को 7:00 बजे")[:2], ("once", "2026-12-18"))

    def test_explicit_recurrence_stays_weekly(self):
        for text in ("Schedule yoga every Friday at 7 AM", "Schedule yoga each Friday at 7 AM",
                     "Schedule yoga Fridays at 7 AM", "Schedule yoga weekly on Friday at 7 AM",
                     "मुझे योग हर शुक्रवार को 7:00 बजे"):
            with self.subTest(text=text):
                self.assertEqual(run(text)[:3:2], ("weekly", "योग" if "योग" in text else "yoga"))

    def test_transliterated_weekday_names_are_clarified_never_guessed(self):
        with self.assertRaises(Clarify):
            run("mujhe yoga har shukravar ko 7:00 baje")
        with self.assertRaises(Clarify):
            run("mujhe yoga shukravar ko 7:00 baje")


class ThisNextTests(unittest.TestCase):
    def test_next_is_following_iso_week(self):
        self.assertEqual(run("Schedule a call next Friday at 5 PM"), ("once", "2026-12-18", "a call", None))
        self.assertEqual(run("Schedule a call next Monday at 8 AM"), ("once", "2026-12-14", "a call", None))
        self.assertEqual(run("Schedule a call next Monday at 8 AM", WEDNESDAY)[1], "2026-12-14")
        self.assertEqual(run("Schedule a call next Friday at 5 PM", WEDNESDAY)[1], "2026-12-18")

    def test_this_is_current_iso_week(self):
        self.assertEqual(run("Schedule a call this Friday at 5 PM"), ("once", "2026-12-11", "a call", None))
        self.assertEqual(run("Schedule a call this Sunday at 5 PM")[1], "2026-12-13")
        self.assertEqual(run("Schedule a call this Friday at 5 PM", WEDNESDAY)[1], "2026-12-11")

    def test_past_this_weekday_clarifies(self):
        for text in ("Schedule a call this Friday at 9 AM", "Schedule a call this Monday at 5 PM"):
            with self.subTest(text=text), self.assertRaises(Clarify):
                run(text)


class RelativeDayTests(unittest.TestCase):
    def test_day_after_tomorrow_is_today_plus_two(self):
        for text in ("Schedule a call the day after tomorrow at 8 AM", "Schedule a call day after tomorrow at 8 AM",
                     "Schedule a call parso at 8 AM", "Schedule a call परसों at 8 AM"):
            with self.subTest(text=text):
                self.assertEqual(run(text), ("once", "2026-12-13", "a call", None))

    def test_tomorrow_and_today_unchanged(self):
        self.assertEqual(run("Schedule yoga tomorrow at 9 AM"), ("once", "2026-12-12", "yoga", None))
        self.assertEqual(run("Schedule yoga today at 11 AM"), ("once", "2026-12-11", "yoga", None))

    def test_local_intent_recognises_day_after_tomorrow(self):
        result = recognize("Schedule a call X the day after tomorrow at 8 AM", FRIDAY)
        self.assertEqual((result.disposition, result.parameters["title"], result.parameters["date"]),
                         ("resolved", "a call X", "2026-12-13"))
        result = recognize("parso subah 8 baje yoga schedule karo", FRIDAY)
        self.assertEqual((result.disposition, result.parameters["title"], result.parameters["date"]),
                         ("resolved", "yoga", "2026-12-13"))


class ResidueTests(unittest.TestCase):
    def test_duration_in_title_is_clarified(self):
        for text in ("Schedule a 15 minute standup tomorrow at 9 AM", "Schedule 1 hour review tomorrow at 9 AM",
                     "Schedule a 30-min call tomorrow at 9 AM", "Schedule an hour review tomorrow at 9 AM"):
            with self.subTest(text=text), self.assertRaisesRegex(Clarify, "for 15 minutes"):
                run(text)

    def test_explicit_duration_still_works(self):
        self.assertEqual(run("Schedule standup on 2026-12-14 at 09:00 for 45 minutes"),
                         ("once", "2026-12-14", "standup", 45))
        self.assertEqual(run("Schedule review on 2026-12-14 from 9 AM to 10 AM")[3], 60)

    def test_date_words_left_in_title_are_clarified(self):
        for text in ("Schedule a call the day after Monday every Friday at 7 AM",
                     "Schedule a call next every Friday at 7 AM",
                     "Schedule a call next Friday every Monday at 7 AM",
                     "Schedule call tomorrow every Friday at 7 AM"):
            with self.subTest(text=text), self.assertRaises(Clarify):
                run(text)

    def test_word_boundaries_do_not_flag_ordinary_titles(self):
        self.assertEqual(run("Schedule Nextcloud sync tomorrow at 9 AM")[2], "Nextcloud sync")
        self.assertEqual(run("Schedule Afterschool club Friday at 7 AM")[2], "Afterschool club")
        self.assertEqual(run("Schedule Thistle walk tomorrow at 9 AM")[2], "Thistle walk")


class AcceptedFormsUnchangedTests(unittest.TestCase):
    def test_daily_yearly_dated_and_range_forms(self):
        self.assertEqual(run("Schedule yoga daily at 6 AM"), ("daily", "2026-12-12", "yoga", None))
        self.assertEqual(run("Schedule yoga every year on 12-25 at 7:00 AM")[:2], ("yearly", "2026-12-25"))
        self.assertEqual(run("Schedule yoga on 2026-12-14 at 07:00")[:3], ("once", "2026-12-14", "yoga"))

    def test_hinglish_local_intent(self):
        result = recognize("aaj subah 7 baje yoga schedule karo", WEDNESDAY)
        self.assertEqual((result.disposition, result.parameters["title"]), ("resolved", "yoga"))
        self.assertEqual(recognize("kal subah 7 baje yoga schedule karo", WEDNESDAY).reason, "ambiguous_kal")


if __name__ == "__main__":
    unittest.main()
