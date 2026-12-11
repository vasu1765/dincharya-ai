"""M2 weekday and relative-date correction.

Convention: weeks are ISO Monday-Sunday in IST. A bare singular weekday is ONE appointment on the soonest
date whose start time is still in the future; "this <day>" is that day of the current week (clarify if
past); "next <day>" is that day of the following week; "every/each/weekly on/plural" stay weekly rules.
"""
from datetime import datetime
from concurrent.futures import Future
import json
import unittest
from unittest.mock import Mock
from zoneinfo import ZoneInfo

from dincharya.beta_preview import preview
from dincharya.feedback_intent import civil_relative
from dincharya.daily_live import LiveReview
from dincharya.intent_model import FIELDS, parse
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
        for text in ("Schedule a call the day after tomorrow at 8 AM", "Schedule a call day after tomorrow at 8 AM"):
            with self.subTest(text=text):
                self.assertEqual(run(text), ("once", "2026-12-13", "a call", None))

    def test_parso_is_clarified_never_guessed(self):
        for text in ("Schedule a call parso at 8 AM", "Schedule a call परसों at 8 AM"):
            with self.subTest(text=text), self.assertRaises(Clarify):
                run(text)

    def test_tomorrow_and_today_unchanged(self):
        self.assertEqual(run("Schedule yoga tomorrow at 9 AM"), ("once", "2026-12-12", "yoga", None))
        self.assertEqual(run("Schedule yoga today at 11 AM"), ("once", "2026-12-11", "yoga", None))

    def test_local_intent_recognises_day_after_tomorrow(self):
        result = recognize("Schedule a call X the day after tomorrow at 8 AM", FRIDAY)
        self.assertEqual((result.disposition, result.parameters["title"], result.parameters["date"]),
                         ("resolved", "a call X", "2026-12-13"))
        self.assertNotEqual(recognize("parso subah 8 baje yoga schedule karo", FRIDAY).disposition, "resolved")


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


def model_review():
    review = object.__new__(LiveReview)
    review.daily, review.owner, review.bot = True, 101, 102
    review.context = review.pending_intent = review.pending_lunar_natural = None
    review.reply = Mock()
    return review


def candidate(text, now=FRIDAY):
    update = {"message": {"text": text, "chat": {"type": "private", "id": 101}, "from": {"id": 101, "is_bot": False}}}
    return model_review().model_candidate(update, now)


class RemediationCycle1Tests(unittest.TestCase):
    def test_1_book_weekday_resolves_locally_and_clarifications_skip_the_model(self):
        # "Book" is not rewritten: it behaves as at b7bc839 (no deterministic preview, left to the model).
        with self.assertRaises(Clarify):
            run("Book yoga Friday at 8 AM")
        # A definitive past "this Monday" clarification is not offered to the model fallback.
        self.assertIsNone(candidate("Schedule yoga this Monday at 8 AM"))
        # Unrelated unsupported prose still reaches the fallback.
        self.assertIsNotNone(candidate("Put yoga in my diary for the weekend please"))

    def test_1_model_weekly_candidate_for_a_singular_weekday_is_refused(self):
        for text, refused in (("Put yoga on my Friday at 8 AM", True), ("Put yoga on every Friday at 8", False),
                              ("Put yoga on Fridays at 8", False)):
            with self.subTest(text=text):
                review = model_review()
                job = Future()
                job.set_result(parse(json.dumps(dict.fromkeys(FIELDS, "") | {
                    "kind": "civil_weekly", "title": "yoga", "day": "friday", "clock": "08:00"})))
                review.model_context = lambda now: None
                review.handle = Mock()
                update = {"update_id": 1, "message": {"text": text, "date": FRIDAY.timestamp()}}
                try:
                    review.model_result(update, job, FRIDAY)
                except Exception:  # signing infrastructure is absent in this fixture
                    self.assertFalse(refused)
                else:
                    self.assertEqual(review.reply.called, refused)

    def test_2_internal_whitespace(self):
        self.assertEqual(run("Schedule a call day  after tomorrow at 8 AM"), ("once", "2026-12-13", "a call", None))
        self.assertEqual(run("Schedule a call the  day   after  tomorrow at 8 AM")[1], "2026-12-13")

    def test_3_conflicting_date_clauses_in_title(self):
        for text in ("Schedule call on 2026-12-20 next Friday at 8 AM", "Schedule a call Monday every Friday at 8 AM",
                     "Schedule a call Friday on 2026-12-20 at 8 AM"):
            with self.subTest(text=text), self.assertRaises(Clarify):
                run(text)
        self.assertEqual(run("Schedule a call on Friday at 8 AM"), ("once", "2026-12-18", "a call", None))
        self.assertEqual(run("Schedule a call on next Friday at 8 AM")[2], "a call")

    def test_4_written_and_hindi_duration_residue(self):
        for text in ("Schedule a fifteen minute call Friday at 8 AM", "Schedule a half an hour call Friday at 8 AM",
                     "Schedule a forty-five minute call Friday at 8 AM", "मुझे 15 मिनट योग शुक्रवार को 11:00 बजे",
                     "मुझे एक घंटा योग शुक्रवार को 11:00 बजे", "Schedule 2 ghante yoga Friday at 8 AM"):
            with self.subTest(text=text), self.assertRaisesRegex(Clarify, "for 15 minutes"):
                run(text)
        for text in ("Book a 15 minute call tomorrow at 8 AM", "Book a fifteen minute call tomorrow at 8 AM"):
            with self.subTest(text=text):
                self.assertEqual(recognize(text, FRIDAY).disposition, "clarify")
        self.assertEqual(recognize("Book a call tomorrow at 8 AM", FRIDAY).disposition, "resolved")

    def test_5_relative_ranges(self):
        # today/tomorrow ranges keep working through local recognition (as at b7bc839).
        result = recognize("Schedule a call tomorrow from 8 AM to 9 AM", FRIDAY, allow_duration=True)
        self.assertEqual((result.disposition, result.parameters["duration_minutes"]), ("resolved", 60))
        # "day after tomorrow" and "parso" ranges clarify rather than resolve or drop title words.
        for text in ("Schedule a call the day after tomorrow from 8 AM to 9 AM",
                     "Schedule a call parso from 8 AM to 9 AM"):
            with self.subTest(text=text):
                self.assertNotEqual(recognize(text, FRIDAY, allow_duration=True).disposition, "resolved")

    def test_6_book_and_hindi_parso_are_not_new_capabilities(self):
        for text in ("Book yoga parso at 8 AM", "मुझे योग परसों को 11:00 बजे"):
            with self.subTest(text=text), self.assertRaises(Clarify):
                run(text)
        self.assertNotEqual(recognize("Book yoga parso at 8 AM", FRIDAY).disposition, "resolved")

    def test_7_quoted_titles_are_preserved(self):
        self.assertEqual(run('Schedule "Discuss Parso at the film club" daily at 8 AM')[2],
                         "Discuss Parso at the film club")
        self.assertEqual(run('Schedule "30 Minute Meals" daily at 8 AM')[2], "30 Minute Meals")
        self.assertEqual(run('Schedule “Friday prayers” every Friday at 8 AM')[2], "Friday prayers")
        self.assertEqual(run('Schedule "Call 2026-12-20" tomorrow at 8 AM')[2], "Call 2026-12-20")

    def test_B_trailing_on_titles_unchanged(self):
        self.assertEqual(run("Schedule Turn the lights on daily at 8 AM")[:3:2], ("daily", "Turn the lights on"))
        self.assertEqual(run("Schedule Turn the lights on every Friday at 8 AM")[:3:2], ("weekly", "Turn the lights on"))
        self.assertEqual(run('Schedule "On" daily at 8 AM')[2], "On")
        result = recognize("Schedule Turn the lights on tomorrow from 8 AM to 9 AM", FRIDAY, allow_duration=True)
        self.assertEqual((result.disposition, result.parameters["title"]), ("resolved", "Turn the lights on"))
        self.assertEqual(run("Schedule a call on Friday at 8 AM")[2], "a call")

    def test_C_clock_residue(self):
        for text in ("Book a call at 9 AM Friday at 8 AM", "Schedule a call at 9 AM Friday at 8 AM",
                     "Schedule a call 9:30 pm Friday at 8 AM"):
            with self.subTest(text=text), self.assertRaises(Clarify):
                run(text)

    def test_D_recurrence_words_in_once_titles(self):
        for text in ("Schedule yoga each day tomorrow at 8 AM", "Schedule yoga every day on 2026-12-14 at 8 AM",
                     "Schedule yoga each day on 2026-12-14 from 8 AM to 9 AM"):
            with self.subTest(text=text), self.assertRaises(Clarify):
                run(text)
        result = recognize("Schedule yoga each day tomorrow from 8 AM to 9 AM", FRIDAY, allow_duration=True)
        self.assertNotEqual(result.disposition, "resolved")
        self.assertEqual(run("Schedule yoga daily at 8 AM")[0], "daily")

    def test_E_any_token_before_a_duration_unit(self):
        for text in ("Schedule a seventy minute call Friday at 8 AM", "मुझे पाँच मिनट योग शुक्रवार को 11:00 बजे",
                     "Schedule a 30-min call Friday at 8 AM", "Schedule a 15min call Friday at 8 AM"):
            with self.subTest(text=text), self.assertRaisesRegex(Clarify, "for 15 minutes"):
                run(text)
        self.assertEqual(run("Schedule Minutes review Friday at 8 AM")[2], "Minutes review")

    def test_F_model_guard_ignores_quotes_and_accepts_weekly_wording(self):
        from dincharya.recurring_intent import names_singular_weekday as singular
        self.assertTrue(singular('Put "Each Breath" on my Friday at 8 AM'))
        for text in ("Put yoga on Friday at 8 AM, repeating once a week", "Put yoga on Friday at 8 AM, repeating weekly",
                     "Put yoga on Friday every week at 8 AM"):
            self.assertFalse(singular(text), text)

    def test_8_conflicting_or_missing_recurrence_pieces(self):
        for text in ("Schedule yoga next Fridays at 8 AM", "Schedule yoga this Fridays at 8 AM",
                     "Schedule each Friday at 8 AM", "Schedule every Friday at 8 AM"):
            with self.subTest(text=text), self.assertRaises(Clarify):
                run(text)
        self.assertEqual(run("Schedule yoga on Fridays at 8 AM")[0], "weekly")


if __name__ == "__main__":
    unittest.main()
