"""Replies must surface curated Unsupported/Clarify reasons, not generic text."""
import unittest
from unittest.mock import Mock, patch

from dincharya.lunar_intent import Clarify
from prototypes.panchang.astronomy import Unsupported
from dincharya.daily_review import Review
from test_m2_context_safe import NOW

HISTORICAL = "7 December 2023, 4 AM, Delhi — what were the lunar details?"
GENERIC_HISTORICAL = "Please check the date, time and Delhi location."
GENERIC_PREVIEW = "Please give an activity, date and time, or ask a Delhi tithi question."


def make_review():
    review = object.__new__(Review)
    review.calendar = None
    review.owner, review.bot = 101, 102
    review.reply = Mock(side_effect=lambda request, text: text)
    return review


def say(review, text, update_id=1, now=NOW):
    message = {"text": text}
    return review.message({"update_id": update_id, "message": message}, message, now)


class UnsupportedReplyTests(unittest.TestCase):
    def historical(self, error):
        review = make_review()
        review.calendar = Mock()
        with patch("dincharya.daily_review.historical_reply", side_effect=error):
            return say(review, HISTORICAL)

    def test_unsupported_historical_reason_is_shown(self):
        reason = "Historical lunar month needs independent review. No rule derived."
        reply = self.historical(Unsupported(reason))
        self.assertIn(reason, reply)
        self.assertNotIn(GENERIC_HISTORICAL, reply)

    def test_clarify_historical_reason_is_shown(self):
        reason = "Use a historical event before the current time."
        reply = self.historical(Clarify(reason))
        self.assertIn(reason, reply)
        self.assertNotIn(GENERIC_HISTORICAL, reply)

    def test_internal_unsupported_stays_generic(self):
        reply = self.historical(Unsupported("Pinned DE440s digest mismatch"))
        self.assertEqual(reply, GENERIC_HISTORICAL)

    def test_preview_clarify_reason_is_shown(self):
        review = make_review()
        reason = "Give a valid time."
        with patch("dincharya.daily_review.preview", side_effect=Clarify(reason)):
            reply = say(review, "Remind me to stretch tomorrow at 25:99")
        self.assertIn(reason, reply)
        self.assertNotIn(GENERIC_PREVIEW, reply)

    def test_preview_beta_withheld_message_is_shown(self):
        review = make_review()
        reason = "Lunar and festival scheduling is withheld in the personal beta."
        with patch("dincharya.daily_review.preview", side_effect=Clarify(reason)):
            reply = say(review, "Remind me about Diwali every year at 7 AM")
        self.assertIn(reason, reply)

    def test_bare_value_error_keeps_generic_text(self):
        review = make_review()
        with patch("dincharya.daily_review.preview", side_effect=ValueError("SELECT * FROM secret")):
            reply = say(review, "Remind me to stretch tomorrow at 7 AM")
        self.assertEqual(reply, GENERIC_PREVIEW)
        self.assertNotIn("SELECT", reply)


if __name__ == "__main__":
    unittest.main()
