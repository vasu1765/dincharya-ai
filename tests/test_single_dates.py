"""Replacing a schedule with skipped or moved dates, dates on hold and refusals: the texts. Offline, with invented data."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from uuid import uuid4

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


class OnHold(unittest.TestCase):
    def test_skipping_a_held_date_points_to_its_question(self):
        review = live_review()
        review.conn.execute.side_effect = lambda *_: Mock(fetchone=lambda: (None, None, None, None, None, "on_hold"))
        text = review.gregorian_occurrence_preview(5, f"/skip-occurrence {RULE} 2026-12-07 07:00")
        self.assertIn("press Review on my question about it, then Skip", text)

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
