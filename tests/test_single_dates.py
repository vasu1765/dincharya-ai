"""Replacing a schedule with skipped or moved dates, dates on hold and refusals: the texts. Offline, with invented data."""
from contextlib import redirect_stderr
from io import StringIO
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from uuid import uuid4

from dincharya.conflict_action_routing import ActionRouter
from dincharya.conflict_rule_transition import TransitionRefused
from test_m2_context_safe import NOW, say
from test_telegram_ui import live_review, press

IST = timezone(timedelta(hours=5, minutes=30))
RULE = uuid4()


def review_with(changes=(), row=(), installed=True, reserved=True):
    review = live_review([(RULE, 4, "Yoga", "daily", datetime(2026, 12, 4).date(), datetime(2026, 12, 4, 7).time(), [], None, *(row or (None,)))])
    review.rule_edit = (NOW.timestamp() + 300, RULE, 4)
    usual = review.conn.execute.side_effect

    def execute(sql, params=()):
        result = usual(sql, params)
        if "to_regprocedure" in sql:
            result.fetchone.return_value = (installed,)
        elif "beta.ui_single_date_changes(%s" in sql:
            assert installed and params[2] == RULE
            result.fetchall.return_value = list(changes)
        return result

    review.conn.execute.side_effect = execute
    if not reserved:
        review.reserve_preview.return_value = None
    return review


def at(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=IST).astimezone(timezone.utc)


class Replacement(unittest.TestCase):
    def preview(self, **options):
        review = review_with(**options)
        self.assertEqual(say(review, "Replace with Schedule Yoga every day at 8 AM; none"), "preview")
        return review.emit.call_args.args[2]["text"]

    def test_the_preview_names_up_to_three_lost_changes(self):
        changes = [(at(7, 7), None), (at(8, 7), at(9, 18, 30)), (at(10, 7), None)]
        self.assertTrue(self.preview(changes=changes).endswith(
            "\nSingle-date changes are not kept. The new schedule applies to all its dates:\nSkipped: Mon, 7 Dec 2026, 7:00 AM\n"
            "Moved: Tue, 8 Dec 2026, 7:00 AM to Wed, 9 Dec 2026, 6:30 PM\nSkipped: Thu, 10 Dec 2026, 7:00 AM"))
        more = self.preview(changes=changes + [(at(11, 7), None), (at(12, 7), None)])
        self.assertTrue(more.endswith("\nand 2 more"))
        self.assertNotIn("11 Dec", more)

    def test_nothing_is_said_without_changes_or_without_the_new_schema(self):
        self.assertNotIn("Single-date", self.preview())
        self.assertNotIn("Single-date", self.preview(changes=[(at(7, 7), None)], installed=False))

    def test_a_refusal_says_what_is_missing(self):
        review = review_with(row=(45,), reserved=False)
        self.assertIn("lasts 45 min, so the new one needs a length too, for example: for 45 minutes",
                      say(review, "Replace with Schedule Yoga every day at 8 AM; none"))
        review = review_with(reserved=False)
        self.assertIn("changed or ended in the meantime", say(review, "Replace with Schedule Yoga every day at 8 AM; none"))


class HeldQuestion:
    """The database side of /held: one open question; the messages that asked it are its origins."""
    def __init__(self, more):
        self.more, self.origins = more, set()

    def reserve_dismissal_prompt(self):
        return None

    def reserve_held_question(self):
        return (RULE, uuid4(), "Yoga", at(11, 7), 1, self.more)

    def finish_dismissal_prompt(self, ticket, message):
        self.origins.add(message)
        return True

    def notice_origin(self, review):
        return 5

    def dismissal_origins(self, review):
        return self.origins


class OneFailure(unittest.TestCase):
    def test_a_failed_schedule_is_returned_logged_and_named_in_status(self):
        from contextlib import redirect_stderr
        from io import StringIO
        from dincharya.personal_service import roll_forward

        class Worker:
            handlers = []

            def add_notice_handler(self, handler):
                self.handlers.append(handler)

            def remove_notice_handler(self, handler):
                self.handlers.remove(handler)

            def execute(self, _):
                for text in (f"projection failed: {RULE} P0001", "another notice"):
                    self.handlers[0](SimpleNamespace(message_primary=text))
        with redirect_stderr(StringIO()) as log:
            self.assertEqual(roll_forward(Worker()), [str(RULE)])
        self.assertEqual((log.getvalue(), Worker.handlers), (f"operation=projection rule={RULE} sqlstate=P0001\n", []))
        review = live_review()
        self.assertEqual(review.projection_note(), "")
        review.active_rules, review.not_projected = lambda: [(RULE, 1, "Yoga"), (uuid4(), 1, "Tea")], [str(RULE)]
        self.assertIn("Schedules that could not be updated: Yoga. ", review.projection_note())


class MovedNear(unittest.TestCase):
    def test_reminders_whose_time_has_passed_are_named(self):
        for rows, told in (([], ""), ([(60, False)], ""), ([(1440, True), (0, False)], "\nToo late for this date, not sent: 1 day before"),
                           ([(1440, True)], "\nToo late for this date, not sent: 1 day before\nNo reminder will be sent for this date.")):
            review = live_review()
            review.conn.execute.side_effect = lambda *_: Mock(fetchall=lambda: rows)
            self.assertEqual(review.move_reminders(RULE), told)

    def test_a_failed_check_is_said(self):
        review = live_review()
        review.conn.execute.side_effect = RuntimeError("gone")
        with redirect_stderr(StringIO()) as log:
            self.assertIn("could not check the reminders", review.move_reminders(RULE))
        self.assertEqual(log.getvalue(), "operation=move_reminders error=RuntimeError\n")


class OnHold(unittest.TestCase):
    def test_held_asks_an_open_question_again_with_a_working_review_button(self):
        for more, told in ((0, ""), (1, "\n1 more question is waiting. Answer this one, then send /held again."),
                           (2, "\n2 more questions are waiting. Answer this one, then send /held again.")):
            occurrence, transport = HeldQuestion(more), Mock(send=Mock(return_value={"message_id": 70}))
            routers = [ActionRouter(owner=101, bot=102, occurrence=occurrence, transitions=None, transport=transport, gateway=None, durable=True)
                       for _ in range(2)]                    # the second one is the worker after a restart
            self.assertEqual(routers[0].present_held_review(), str(RULE))
            transport.send.assert_called_once_with(
                101, "Scheduling conflict · Yoga\nFri, 11 Dec 2026, 7:00 AM (IST) overlaps something else and is on hold." + told,
                [("Review", f"ovr|{RULE}")])
            self.assertEqual(routers[0].dismissal_message(str(RULE)), 70)
            for router in routers:
                router.present_offer = Mock()
                press_from = lambda origin: router.route(dict(data=f"ovr|{RULE}", from_id=101, bot_id=102, origin=origin, update_id=9))
                self.assertEqual([press_from(n).ok for n in (70, 5, 71)], [True, True, False])

    def test_skipping_a_held_date_points_to_its_question(self):
        review = live_review()
        review.conn.execute.side_effect = lambda *_: Mock(fetchone=lambda: (None, None, None, None, None, "on_hold"))
        text = review.gregorian_occurrence_preview(5, f"/skip-occurrence {RULE} 2026-12-07 07:00")
        self.assertIn("press Review on my question about it, then Skip", text)

    def test_a_redelivered_held_sends_no_second_question(self):
        review = live_review()
        review.conflict_router = Mock(present_held_review=Mock(return_value=None))
        usual, reserved = review.conn.execute.side_effect, []

        def execute(sql, params=()):
            result = usual(sql, params)
            if "beta.ui_reply(" in sql:                      # one reply for one update, as in the database
                result.fetchone.return_value = (None,) if params[2] in reserved else (uuid4(),)
                reserved.append(params[2])
            return result

        review.conn.execute.side_effect = execute
        self.assertEqual([say(review, "/held", 7), say(review, "/held", 7)], ["held", "held"])
        self.assertEqual((review.conflict_router.present_held_review.call_count, review.emit.call_count), (1, 1))
        say(review, "/held", 8)
        self.assertEqual(review.conflict_router.present_held_review.call_count, 2)
        self.assertEqual(review.emit.call_args.args[2]["text"], "Nothing on hold needs an answer now.")
        review.conflict_router.held_unsent = True
        say(review, "/held", 9)
        self.assertEqual(review.emit.call_args.args[2]["text"], "The question may not have arrived. Send /held again.")

    def test_dismiss_on_an_open_question_points_to_review(self):
        for reason, told in (("path_not_enabled", "This still needs an answer. Press Review."), ("decided", "This button is no longer current. Open /held or /rules.")):
            review = live_review()
            review.conflict_router = SimpleNamespace(dispatch=lambda _: SimpleNamespace(ok=False, action="dismiss", reason=reason))
            self.assertEqual(press(review, f"ovd|{RULE}"), "denied")
            self.assertEqual(review.notices, [told])

    def test_resume_into_an_overlap_is_not_called_a_change(self):
        review = live_review()
        review.conflict_router = SimpleNamespace(present_transition=Mock(side_effect=TransitionRefused("conflict")))
        self.assertIn("overlaps something else", review.rule_operation(5, "resume", RULE, 4))
        review.conflict_router.present_transition.side_effect = TransitionRefused("wrong_state")
        self.assertIn("changed in the meantime", review.rule_operation(5, "resume", RULE, 4))


if __name__ == "__main__":
    unittest.main()
