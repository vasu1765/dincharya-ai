"""UAT-COMPREHENSIVE-01 safety checkpoint: completing a missing-time clarification never commits a schedule.

Replays the exact live trial UAT-cefc99437cf1 (LIVE-CLARIFY-01) message sequence through the live release
dispatcher (LiveReview at b7bc839). Offline fakes only: a Mock connection stands in for PostgreSQL, so this
verifies the dispatcher never reaches a decision without a confirm callback. Database-owned confirmation and
replay safeguards remain covered by the native PostgreSQL acceptance suites.
"""
from datetime import datetime, timezone
import unittest
from unittest.mock import Mock

from tests.test_m2_context_safe import make_review, say

NOW = datetime(2026, 12, 11, 6, tzinfo=timezone.utc)
TITLE = "UAT 978069b483f7 Clarify"
REQUEST = f"Schedule {TITLE} on 2026-12-13"
FOLLOW_UP = f"{REQUEST} at 02:20; none; point"
MISSING_TIME = "What time should it start in IST? Include the activity and date in your reply."


def decision_statements(review):
    return [c.args[0] for c in review.conn.execute.call_args_list if "ui_decide" in str(c.args[0])]


def emitted_texts(review):
    return [c.args[2].get("text", "") for c in review.emit.call_args_list if len(c.args) > 2]


class ClarificationCompletionNeverCommits(unittest.TestCase):
    def setUp(self):
        self.review = make_review()
        self.review.journal_application = Mock()

    def assert_no_decision(self):
        self.assertEqual(decision_statements(self.review), [])
        self.review.journal_application.decide.assert_not_called()
        self.assertFalse([t for t in emitted_texts(self.review) if t.startswith(("Confirmed", "Replacement confirmed"))])

    def test_missing_time_request_only_asks_for_the_clock(self):
        self.assertEqual(say(self.review, REQUEST, update_id=1, now=NOW), MISSING_TIME)
        self.review.reserve_preview.assert_not_called()
        self.review.emit.assert_not_called()
        self.assert_no_decision()

    def test_exact_trial_follow_up_produces_only_an_unconfirmed_preview(self):
        say(self.review, REQUEST, update_id=1, now=NOW)
        say(self.review, FOLLOW_UP, update_id=2, now=NOW)
        self.review.reserve_preview.assert_called_once()
        args = self.review.reserve_preview.call_args.args
        self.assertEqual((args[1], args[3].isoformat(), args[4].strftime("%H:%M")), (TITLE, "2026-12-13", "02:20"))
        body = self.review.emit.call_args.args[2]
        buttons = body["reply_markup"]["inline_keyboard"][0]
        self.assertEqual([b["callback_data"] for b in buttons], ["confirm/proposal", "cancel/proposal"])
        self.assertFalse(body["text"].startswith("Confirmed"))
        self.assert_no_decision()

    def test_bare_clock_after_civil_clarification_drafts_nothing(self):
        say(self.review, REQUEST, update_id=1, now=NOW)
        say(self.review, "02:20", update_id=2, now=NOW)
        self.review.reserve_preview.assert_not_called()
        self.assert_no_decision()

    def test_only_an_owner_confirm_callback_reaches_the_decision(self):
        say(self.review, REQUEST, update_id=1, now=NOW)
        say(self.review, FOLLOW_UP, update_id=2, now=NOW)
        self.assert_no_decision()
        message = {"chat": {"id": 101, "type": "private"}, "from": {"id": 102, "is_bot": True}, "message_id": 9}
        token = "6f1c5c3e-8c4b-4f43-9d7e-3a1f2b9c0d11"
        stranger = {"id": "q1", "data": f"confirm/{token}", "message": message, "from": {"id": 999, "is_bot": False}}
        self.assertEqual(self.review.callback(stranger), "denied")
        self.review.journal_application.decide.assert_not_called()
        self.review.journal_application.decide.return_value = None
        owner = {**stranger, "from": {"id": 101, "is_bot": False}}
        self.assertEqual(self.review.callback(owner), "denied")  # unknown token: decision consulted, nothing emitted
        self.review.journal_application.decide.assert_called_once()
        self.assertTrue(self.review.journal_application.decide.call_args.args[4])  # explicit confirm only


if __name__ == "__main__":
    unittest.main()
