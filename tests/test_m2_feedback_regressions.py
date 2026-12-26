"""Regressions for the mandatory M2 feedback items SCH-03, REM-03/NLP-08, REM-05, PAN-01 and PAN-06.

Offline and deterministic: invented requests, mocked calendar and preview hooks, no database or network.
"""
import unittest
from datetime import date
from unittest.mock import Mock, patch

from dincharya.historical_intent import anniversary_text, historical_text, split_month_type
from dincharya.lunar_intent import EXAMPLE, Clarify, parse_request
from dincharya.preference_review import PreferenceSnapshot
from dincharya.recurring_intent import notification
from test_m2_context_safe import NOW, make_review, say

BASIS = {c: {"paksha": "krishna", "tithi": 9, "intercalation": "ordinary", "convention": c,
             "month": "margashirsha" if c == "purnimanta" else "kartika", "birth_basis": "instant"}
         for c in ("purnimanta", "amanta")}
EVENT = "I was born on 6 December 2023 at 10:15 AM in Delhi."


def dispatch(text, *, context=False, offsets_seen=None):
    """Send one message through LiveReview.message with calendar, preferences and previews mocked."""
    review = make_review()
    review.lunar_preview = Mock(return_value="lunar-preview")
    review.calendar_request = Mock(return_value={"text": "answer", "context": {"basis": BASIS, "day": "2023-12-06"}})
    if context:
        review.context = (NOW.timestamp() + 900, {"basis": BASIS, "day": "2023-12-06"})
    snapshot = PreferenceSnapshot(owner_scope="1", revision=1, settings={})
    with patch("dincharya.preference_review.load_preferences", return_value=snapshot):
        out = say(review, text)
    return review, out


class SuggestedSyntaxRoundTrip(unittest.TestCase):
    """NLP-08 / REM-03: every syntax the bot itself suggests is understood when sent back."""

    def test_anniversary_hint_after_event(self):
        # historical_intent suggests "remind me every year at 7 AM" after a historical event sentence.
        for tail in ("", "; Purnimanta; ordinary; review", "; ordinary", "; Amanta", "; 1 day before"):
            with self.subTest(tail=tail):
                review, out = dispatch(f"{EVENT} Remind me every year at 7 AM{tail}")
                self.assertEqual(out, "lunar-preview")
                review.calendar_request.assert_called_once()

    def test_anniversary_rejects_a_disagreeing_month_type(self):
        review, out = dispatch(f"{EVENT} Remind me every year at 7 AM; adhika")
        self.assertEqual(out, "The lunar month of that event does not match your choice of ordinary or Adhika.")
        review.lunar_preview.assert_not_called()

    def test_contextual_hint(self):
        for text in ('Remind me "Anniversary" every year at 7 AM; Purnimanta; ordinary; review',
                     "Remind me on this tithi every year at 7 AM"):
            with self.subTest(text=text):
                review, out = dispatch(text, context=True)
                self.assertEqual(out, "lunar-preview")

    def test_clock_question_example_answer(self):
        review, out = dispatch("Remind me every year", context=True)
        self.assertEqual(out, "What time should it start? Choose one, or type a time such as at 5:30 PM.")
        review.reply.reset_mock()
        snapshot = PreferenceSnapshot(owner_scope="1", revision=1, settings={})
        with patch("dincharya.preference_review.load_preferences", return_value=snapshot):
            self.assertEqual(say(review, "at 7 AM", update_id=2), "lunar-preview")

    def test_lunar_example(self):
        # EXAMPLE is printed only by the development draft_lunar route, whose parser must accept it.
        intent = parse_request(EXAMPLE.split(": ", 1)[1])
        self.assertEqual((intent["rule"]["month"], intent["rule"]["tithi"], intent["time"]), ("chaitra", 9, "18:00"))

    def test_direct_anniversary_route_accepts_month_type(self):
        # The development route strips the month type and checks it against the derived month instead of
        # misreading it as a reminder offset.
        text, month_type = split_month_type(f"{EVENT} Remind me every year at 7 AM; Purnimanta; ordinary; review")
        self.assertEqual(month_type, "ordinary")
        *_, offsets, _, _ = anniversary_text(text)
        self.assertEqual(offsets, [0])
        with self.assertRaises(Clarify):
            split_month_type(f"{EVENT} Remind me every year at 7 AM; ordinary; adhika")


class ReminderWording(unittest.TestCase):
    """REM-05: bounded natural at-start and advance wording."""

    def test_at_start_synonyms(self):
        for text in ("at start", "at the start", "at start time", "at the start time", "on time", "when it starts"):
            with self.subTest(text=text):
                self.assertEqual(notification(text), [0])

    def test_advance_synonyms(self):
        for text, expected in (("1 hour in advance", [60]), ("2 hours ahead", [120]), ("15 minutes early", [15]),
                               ("1 day in advance, at the start", [0, 1440]), ("30 min before", [30])):
            with self.subTest(text=text):
                self.assertEqual(notification(text), expected)

    def test_unsupported_wording_still_rejected(self):
        for text in ("at the end", "1 hour after", "later", "sometime", "0 minutes in advance", "8 days ahead"):
            with self.subTest(text=text), self.assertRaises(Clarify):
                notification(text)

    def test_dispatcher_accepts_natural_wording(self):
        for text in ("Schedule Dentist tomorrow at 5 PM; at the start",
                     "Schedule Dentist tomorrow at 5 PM; 1 hour in advance"):
            with self.subTest(text=text):
                review, _ = dispatch(text)
                review.reserve_preview.assert_called_once()


class StrictTimeAndDuration(unittest.TestCase):
    """SCH-03: invalid clocks and durations never reach a preview; the full valid range does."""

    def test_invalid_clocks_and_durations_are_rejected(self):
        for text in ("Schedule Dentist tomorrow at 25:00", "Schedule Dentist tomorrow at 24:00",
                     "Schedule Dentist tomorrow at 13 PM", "Schedule Dentist tomorrow at 7:60 PM",
                     "Schedule Dentist tomorrow at 0 AM", "Schedule Dentist tomorrow at 5",
                     "Schedule Dentist tomorrow at 5 PM for 0 minutes", "Schedule Dentist tomorrow at 5 PM for 25 hours",
                     "Schedule Dentist tomorrow at 5 PM for 1441 minutes", "Schedule Dentist tomorrow at 5 PM for -1 hours",
                     "Schedule Dentist tomorrow at 5 PM for 1.5 hours", "Schedule Dentist tomorrow from 5 PM to 4 PM",
                     "Schedule Dentist tomorrow from 5 PM to 6:61 PM", "Schedule Walk every day at 13:30 PM; none",
                     "Schedule Study every Friday at 4:30 PM; 8 days before", "Schedule Dentist on 2026-02-30 at 5 PM"):
            with self.subTest(text=text):
                review, _ = dispatch(text)
                review.reserve_preview.assert_not_called()

    def test_out_of_range_duration_is_explained(self):
        _, out = dispatch("Schedule Dentist tomorrow at 5 PM for 2000 minutes")
        self.assertEqual(out, "Give a duration from one minute to 24 hours.")

    def test_full_valid_duration_range(self):
        for text in ("Schedule Dentist tomorrow at 5 PM for 1 minute", "Schedule Dentist tomorrow at 5 PM for 1000 minutes",
                     "Schedule Dentist tomorrow at 5 PM for 1440 minutes", "Schedule Dentist tomorrow at 5 PM for 24 hours"):
            with self.subTest(text=text):
                review, _ = dispatch(text)
                review.reserve_preview.assert_called_once()


class PanchangQuestions(unittest.TestCase):
    """PAN-01 and PAN-06: future-tense and two-sentence Delhi questions parse; other places stay rejected."""

    def test_future_tense_questions(self):
        for text in ("What will be the tithi on 15 August 2027?", "What will the tithi be on 15 August 2027?",
                     "Which tithi is on 15 August 2027?", "What tithi falls on 15 August 2027?",
                     "15 August 2027 ko kya tithi hogi", "15 अगस्त 2027 को कौन सी तिथि होगी"):
            with self.subTest(text=text):
                self.assertEqual(historical_text(text).day, date(2027, 8, 15))

    def test_two_sentence_historical_question(self):
        for text in (f"{EVENT} What was the tithi?", f"{EVENT} What was the tithi then?",
                     "I was born on 6 December 2023 at 10:15 AM IST in Delhi. Which tithi was it?"):
            with self.subTest(text=text):
                event = historical_text(text)
                self.assertEqual((event.day.isoformat(), event.clock.isoformat()), ("2023-12-06", "10:15:00"))

    def test_other_places_and_extra_words_still_rejected(self):
        for text in ("What will be the tithi on 15 August 2027 in Mumbai?",
                     "I was born on 6 December 2023 at 10:15 AM in Mumbai. What was the tithi?",
                     "What will be the weather on 15 August 2027?"):
            with self.subTest(text=text), self.assertRaises(Clarify):
                historical_text(text)
        review, _ = dispatch("I was born on 6 December 2023 at 10:15 AM in Mumbai. Remind me every year at 7 AM")
        review.lunar_preview.assert_not_called()


if __name__ == "__main__":
    unittest.main()
