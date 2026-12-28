"""M2-CONTEXT-SAFE-01: conversation-state safety.

These tests use in-memory fakes (Mock connection and a dict standing in for the schedule store). They
verify dispatcher state handling only. They are NOT real SQL verification: proposal invalidation,
confirmation and replay safeguards are database-owned and must be exercised against PostgreSQL 17.
"""
from datetime import datetime, timezone
import unittest
from unittest.mock import Mock

from dincharya.daily_live import LiveReview
from dincharya.lunar_natural import NotAnAnswer, missing, parse

NOW = datetime(2026, 12, 3, 6, tzinfo=timezone.utc)
LATER = NOW.timestamp() + 900
LUNAR_REQUEST = "Schedule yoga every Krishna Dashami at 7 AM"


def make_review(store=None):
    review = object.__new__(LiveReview)
    review.daily = True
    review.calendar = None
    review.owner, review.bot = 101, 102
    review.context = None
    review.pending_intent = None
    review.pending_lunar_natural = None
    review.rule_actions = {}
    review.rule_edit = None
    review.reply = Mock(side_effect=lambda request, text: text)
    review.conn = Mock()
    review.conn.execute.return_value.fetchall.return_value = []
    review.store = {} if store is None else store
    review.natural_lunar_preview = Mock(return_value="preview")
    review.reserve_preview = Mock(return_value=("proposal", "ticket", "heading"))
    review.emit = Mock()
    review.apply_civil_preferences = lambda u, duration, offsets: (u, duration, offsets)
    return review


def say(review, text, update_id=1, now=NOW):
    message = {"text": text, "chat": {"type": "private", "id": 101}, "from": {"id": 101, "is_bot": False}}
    return review.message({"update_id": update_id, "message": message}, message, now)


class ExpectedFieldAnswerTests(unittest.TestCase):
    def test_valid_answers_to_each_expected_field(self):
        self.assertEqual(parse("Yoga", parse("Schedule every Krishna Dashami at 7 AM")).title, "Yoga")
        self.assertEqual(parse("7 AM", parse("Schedule yoga every Krishna Dashami")).clock, "07:00")
        self.assertEqual(parse("automatic", parse(LUNAR_REQUEST)).approval, "auto")
        # The approval mode is answered at its own question (tests/test_lunar_approval_contract.py).
        self.assertEqual(parse("Amanta", parse("first only", parse(LUNAR_REQUEST))).convention, "amanta")

    def test_unsupported_or_ambiguous_answers_are_rejected_structurally(self):
        original = parse("Schedule yoga every Krishna Dashami")  # expects the clock
        for text in ("7", "Dashami", "automatic", "tomorrow", "7 AM tomorrow", "What is the weather?",
                     "Schedule dentist tomorrow at 5 PM", "monthly"):
            with self.subTest(text=text), self.assertRaises(NotAnAnswer):
                parse(text, original)
        with self.assertRaises(NotAnAnswer):
            parse("7 AM", parse(LUNAR_REQUEST))  # expects approval, not a clock

    def test_length_alone_does_not_make_a_title(self):
        original = parse("Schedule every Krishna Dashami at 7 AM")
        for text in ("remind me every monday", "dentist tomorrow", "at 5 pm", "x every year"):
            with self.subTest(text=text), self.assertRaises(NotAnAnswer):
                parse(text, original)

    def test_fresh_request_is_flagged_fresh(self):
        with self.assertRaises(NotAnAnswer) as caught:
            parse("Schedule dentist on 2026-12-10 at 5 PM", parse(LUNAR_REQUEST))
        self.assertTrue(caught.exception.fresh)
        with self.assertRaises(NotAnAnswer) as caught:
            parse("Can I schedule dentist?", parse(LUNAR_REQUEST))
        self.assertFalse(caught.exception.fresh)


class LunarClarificationTests(unittest.TestCase):
    def pending(self, review, text=LUNAR_REQUEST):
        review.pending_lunar_natural = (LATER, parse(text))

    def test_valid_answer_drafts_the_correct_proposal(self):
        review = make_review()
        self.pending(review)
        self.assertEqual(say(review, "automatic"), "preview")
        intent = review.natural_lunar_preview.call_args.args[1]
        self.assertEqual((intent.title, intent.tithi, intent.paksha, intent.clock, intent.approval),
                         ("yoga", 10, "krishna", "07:00", "auto"))
        self.assertIsNone(missing(intent))

    def test_unsupported_answer_rejected_without_draft_and_state_cleared(self):
        for text in ("7 AM", "maybe later", "What is the weather?", "Can I schedule dentist?"):
            with self.subTest(text=text):
                review = make_review()
                self.pending(review)
                reply = say(review, text)
                self.assertIn("Nothing was drafted", reply)
                self.assertIn("one complete request", reply)
                self.assertIsNone(review.pending_lunar_natural)
                review.natural_lunar_preview.assert_not_called()
                review.reserve_preview.assert_not_called()

    def test_fresh_civil_request_is_fresh_and_inherits_nothing(self):
        review = make_review()
        self.pending(review, "Schedule yoga every Krishna Dashami")  # expects a clock
        self.assertEqual(say(review, "Schedule Dentist on 2026-12-10 at 5 PM; none"), "preview")
        self.assertIsNone(review.pending_lunar_natural)
        review.natural_lunar_preview.assert_not_called()
        args = review.reserve_preview.call_args.args
        self.assertEqual(args[1], "Dentist")
        self.assertEqual((args[3].isoformat(), args[4].strftime("%H:%M")), ("2026-12-10", "17:00"))

    def test_fresh_lunar_request_replaces_stale_lunar_state(self):
        review = make_review()
        self.pending(review)
        say(review, "Schedule puja every Shukla Purnima at 6 AM")
        intent = review.natural_lunar_preview.call_args.args[1]
        self.assertEqual((intent.title, intent.paksha, intent.tithi, intent.clock),
                         ("puja", "shukla", 15, "06:00"))

    def test_explicit_time_never_merged_with_stale_context(self):
        review = make_review()
        self.pending(review, "Schedule yoga every Krishna Dashami")  # stale question asks for the clock
        say(review, "Schedule Dentist tomorrow at 9 AM; none")
        self.assertEqual(review.reserve_preview.call_args.args[4].strftime("%H:%M"), "09:00")
        review.natural_lunar_preview.assert_not_called()

    def test_stale_pending_expires(self):
        review = make_review()
        review.pending_lunar_natural = (NOW.timestamp() - 1, parse(LUNAR_REQUEST))
        say(review, "automatic")
        review.natural_lunar_preview.assert_not_called()
        self.assertIsNone(review.pending_lunar_natural)


class ClockClarificationTests(unittest.TestCase):
    def setUp(self):
        self.review = make_review()
        self.review.context = (LATER, {"basis": {"amanta": {}}})
        self.review.pending_intent = (LATER, ("clock", "this year"))

    def test_ambiguous_or_unsupported_clock_answer_rejected_and_cleared(self):
        for text in ("7", "evening please", "whenever"):
            with self.subTest(text=text):
                self.setUp()
                reply = say(self.review, text)
                self.assertIn("Nothing was drafted", reply)
                self.assertIsNone(self.review.pending_intent)
                self.review.reserve_preview.assert_not_called()

    def test_fresh_request_not_overridden_by_clock_question(self):
        say(self.review, "Schedule Dentist tomorrow at 9 AM; none")
        self.assertIsNone(self.review.pending_intent)
        self.assertEqual(self.review.reserve_preview.call_args.args[4].strftime("%H:%M"), "09:00")

    def test_open_clock_question_is_never_sent_to_the_model(self):
        update = {"message": {"text": "make it sometime in the evening"}}
        self.assertIsNone(self.review.model_candidate(update, NOW))

    def test_valid_clock_answer_is_accepted(self):
        from unittest.mock import patch
        self.review.lunar_preview = Mock(return_value="preview")
        with patch("dincharya.preference_review.load_preferences", return_value=Mock(settings={})), \
                patch("dincharya.feedback_intent.parse_followup", return_value={"x": 1}) as follow:
            self.assertEqual(say(self.review, "at 7 AM"), "preview")
        self.assertIn("at 7 am", follow.call_args.args[0].casefold())


class AbortTests(unittest.TestCase):
    # Saved-schedule preservation is verified only by native PostgreSQL acceptance (not run); this test checks the offline dispatcher path only.
    def test_abort_clears_pending_clarifications(self):
        review = make_review()
        review.pending_lunar_natural = (LATER, parse(LUNAR_REQUEST))
        review.pending_intent = (LATER, ("clock", "this year"))
        review.context = (LATER, {})
        self.assertIn("Cancelled", say(review, "/abort"))
        self.assertEqual((review.pending_lunar_natural, review.pending_intent, review.context), (None, None, None))
        say(review, "automatic", update_id=2)  # the cleared answer starts nothing
        review.natural_lunar_preview.assert_not_called()
        statements = [c.args[0] for c in review.conn.execute.call_args_list]
        self.assertFalse([s for s in statements if "ui_decide" in s])

    def test_abort_clears_modify_state_and_makes_no_decision_call(self):
        review = make_review()
        review.rule_edit = (NOW.timestamp() + 300, "rule-1", 3)
        say(review, "/abort")
        self.assertIsNone(review.rule_edit)
        reply = say(review, "Replace with Schedule Dentist tomorrow at 9 AM; none", update_id=2)
        self.assertIn("choose Modify again", reply)
        review.reserve_preview.assert_not_called()
        statements = [c.args[0] for c in review.conn.execute.call_args_list]
        self.assertFalse([s for s in statements if "ui_decide" in s])

    def test_abort_does_not_touch_the_database(self):
        review = make_review()
        say(review, "/abort")
        statements = [c.args[0] for c in review.conn.execute.call_args_list]
        self.assertTrue(all("ui_reply" in s for s in statements), statements)  # reply receipt only

    def test_unrelated_message_ends_modify_step(self):
        review = make_review()
        review.rule_edit = (NOW.timestamp() + 300, "rule-1", 3)
        say(review, "Schedule Dentist tomorrow at 9 AM; none")
        self.assertIsNone(review.rule_edit)
        self.assertIn("choose Modify again", say(review, "Replace with Schedule Yoga tomorrow at 9 AM; none", 2))


class StaleCallbackTests(unittest.TestCase):
    def callback(self, message_id=77, data="rule/token"):
        return {"id": "cb", "data": data, "from": {"id": 101, "is_bot": False},
                "message": {"message_id": message_id, "chat": {"type": "private", "id": 101},
                            "from": {"id": 102, "is_bot": True}}}

    def test_valid_modify_callback_sets_step_and_clears_clarifications(self):
        review = make_review()
        review.pending_lunar_natural = (LATER, parse(LUNAR_REQUEST))
        review.rule_actions = {"rule/token": (77, LATER, "modify", "rule-1", 3)}
        review.callback_update(5, self.callback(), NOW)
        self.assertEqual(review.rule_edit[1:], ("rule-1", 3))
        self.assertIsNone(review.pending_lunar_natural)

    def test_stale_or_mismatched_callbacks_change_nothing(self):
        for label, token, message_id, expiry in (("replaced page", "rule/old", 77, LATER),
                                                  ("other message", "rule/token", 78, LATER),
                                                  ("expired", "rule/token", 77, NOW.timestamp() - 1)):
            with self.subTest(label):
                review = make_review()
                review.pending_lunar_natural = (LATER, parse(LUNAR_REQUEST))
                review.record = Mock(return_value={"ok": True, "result": True})
                review.rule_actions = {"rule/token": (77, expiry, "modify", "rule-1", 3)}
                before = dict(review.rule_actions)
                self.assertEqual(review.callback_update(5, self.callback(message_id, token), NOW), "denied")
                self.assertIsNone(review.rule_edit)
                self.assertIsNotNone(review.pending_lunar_natural)
                self.assertEqual(review.rule_actions, before)
                review.conn.execute.assert_not_called()
                review.record.assert_called_once_with("answerCallbackQuery", {
                    "callback_query_id": "cb", "text": "This list is out of date. Open /rules again."})

    def test_token_is_single_use(self):
        review = make_review()
        review.record = Mock(return_value={"ok": True, "result": True})
        review.rule_actions = {"rule/token": (77, LATER, "modify", "rule-1", 3)}
        review.callback_update(5, self.callback(), NOW)
        self.assertEqual(review.callback_update(6, self.callback(), NOW), "denied")


class NoMutationBeforeApprovalTests(unittest.TestCase):
    """Fake-store only (offline preview path). Real no-mutation-before-approval, confirmation, replay and
    proposal invalidation need PostgreSQL 17."""

    def test_preview_writes_nothing_and_only_confirmation_commits(self):
        review = make_review({"rule-1": "Yoga weekly"})
        review.reserve_preview = Mock(side_effect=lambda *a: ("proposal", "ticket", "heading"))
        say(review, "Schedule Dentist tomorrow at 9 AM; none")
        buttons = review.emit.call_args.args[2]["reply_markup"]["inline_keyboard"][0]
        self.assertEqual([b["callback_data"] for b in buttons], ["confirm/proposal", "cancel/proposal"])
        statements = [c.args[0] for c in review.conn.execute.call_args_list]
        self.assertFalse([s for s in statements if "ui_decide" in s])

    # Saved-schedule preservation is verified only by native PostgreSQL acceptance (not run); this test checks the offline dispatcher path only.
    def test_rejection_makes_no_decision_call(self):
        review = make_review()
        review.pending_lunar_natural = (LATER, parse(LUNAR_REQUEST))
        say(review, "maybe later")
        review.natural_lunar_preview.assert_not_called()
        review.reserve_preview.assert_not_called()
        statements = [c.args[0] for c in review.conn.execute.call_args_list]
        self.assertFalse([s for s in statements if "ui_decide" in s])


if __name__ == "__main__":
    unittest.main()
