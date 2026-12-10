"""Independent review cycle 1 (Codex) findings: red-first regressions. Offline fakes only."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4
import unittest
from unittest.mock import Mock

from dincharya.historical_intent import historical_text
from dincharya.lunar_intent import Clarify, parse_request
from dincharya.lunar_natural import parse as parse_lunar
from dincharya.recurring import Recurring
from prototypes.panchang.astronomy import Unsupported
from test_lunar_development import AVAILABLE, ENGLISH, call
from test_m2_context_safe import NOW, make_review, say
from test_m2_feedback_regressions import EVENT, dispatch
import test_lunar_development

IST = timezone(timedelta(hours=5, minutes=30))


class AnniversaryStaysAffirmative(unittest.TestCase):
    def test_question_form_is_not_drafted(self):
        review, out = dispatch(f"{EVENT} Remind me every year at 7 AM?")
        review.lunar_preview.assert_not_called()
        review.calendar_request.assert_not_called()
        self.assertEqual(out, "Please state explicitly if you want to create or change a schedule.")


class SignedClockRejected(unittest.TestCase):
    def test_signed_clock_is_not_read_as_a_time(self):
        for text in ("What will be the tithi on 15 August 2027 at -7 AM?", "What is the tithi on 15 August 2027 at +7 AM?",
                     "What was the tithi on 6 December 2023 at -10:15 in Delhi?"):
            with self.subTest(text=text), self.assertRaises(Clarify):
                historical_text(text)


class AmbiguousLunarAnswers(unittest.TestCase):
    def test_two_clocks_or_two_modes_are_rejected(self):
        needs_clock = parse_lunar("Schedule yoga every Krishna Dashami")
        for answer in ("7 AM or 9 AM", "7 AM, 9 AM", "7 AM and 9 AM"):
            with self.subTest(answer=answer), self.assertRaises(ValueError):
                parse_lunar(answer, needs_clock)
        self.assertEqual(parse_lunar("at 7 AM", needs_clock).clock, "07:00")
        needs_mode = parse_lunar("Schedule yoga every Krishna Dashami at 7 AM")
        for answer in ("automatic or first only", "automatic and manual"):
            with self.subTest(answer=answer), self.assertRaises(ValueError):
                parse_lunar(answer, needs_mode)
        self.assertEqual(parse_lunar("automatic", needs_mode).approval, "auto")
        with self.assertRaises(ValueError):
            parse_lunar("Schedule yoga every Krishna Dashami at 7 AM or 9 AM")


class PendingQuestionReadErrors(unittest.TestCase):
    def test_clarification_during_pending_clock_is_replied(self):
        review = make_review()
        review.context = (NOW.timestamp() + 900, {"basis": {}, "day": "2026-12-03"})
        review.pending_intent = (NOW.timestamp() + 900, ("clock", "every year"))
        self.assertEqual(say(review, "What is the tithi today and tomorrow?"), "Give one Delhi date.")


@unittest.skipUnless(AVAILABLE, "optional pinned astronomy dependencies")
class AdoptionEligibility(unittest.TestCase):
    def setUp(self):
        test_lunar_development.ReviewTests.setUp(self)
        self.service.development.recurring = Recurring(self.service.development)
        rule = dict(parse_request(ENGLISH)["rule"], profile=self.service.development.profile)
        self.owner.inspect_annual_rule.return_value = {
            "series": dict(enabled=True, purpose="monthly", rule=rule, revision=1),
            "annual": dict(title="Family puja", appointment_time="18:00:00", start_year=2027)}
        self.owner._call.side_effect = lambda query, params: (
            dict(controls=[], withheld=[]) if "recurring_controls" in query else None)

    def adopt(self, nonce):
        return call(self.service, {"operation": "review_recurring_adoption", "series": str(uuid4()),
                                   "mode": "automatic"}, nonce)

    def test_adoption_without_eligible_occurrence_is_withheld(self):
        self.calendar.side_effect = Unsupported("no_qualified_candidate")
        result = self.adopt("d1")
        self.assertEqual(result["status"], "withheld")
        self.assertNotIn("review", result)
        self.assertIn("No safe occurrence in the rolling window.", result["reply"])
        self.assertEqual(self.service.development.pending, {})

    def test_adoption_positive_control(self):
        self.assertEqual(self.adopt("d2")["status"], "rule_preview")


def disclosure(rows, *, text="Schedule dentist on 2026-12-10 at 11:30 PM for 120 minutes", target=False):
    review = make_review()
    review.conn = Mock()
    review.conn.execute.return_value.fetchall.return_value = rows
    if target:
        review.rule_edit = (NOW.timestamp() + 300, uuid4(), 3)
        text = "Replace with " + text
    result = say(review, text)
    sent = [c.args[2] for c in review.emit.call_args_list]
    return review, result, sent[0]["text"] if sent else None


class ConflictDisclosureRemediation(unittest.TestCase):
    def test_overnight_interval_queries_the_next_day(self):
        rows = [("Early flight", datetime(2026, 12, 11, 0, 30, tzinfo=IST), datetime(2026, 12, 11, 1, 0, tzinfo=IST), 30)]
        review, _, body = disclosure(rows)
        agenda = [c.args[1] for c in review.conn.execute.call_args_list if "ui_agenda_v2" in c.args[0]]
        self.assertEqual([(a[2].isoformat(), a[3].isoformat()) for a in agenda], [("2026-12-10", "2026-12-11")])
        self.assertIn("Conflict: overlaps 'Early flight' at 00:30 (30 min).", body)

    def test_truncated_agenda_that_could_hide_a_clash_withholds_the_preview(self):
        rows = [(f"Item {n}", datetime(2026, 12, 10, 8, n, tzinfo=IST), None, None) for n in range(16)]
        review, result, body = disclosure(rows, text="Schedule dentist on 2026-12-10 at 5 PM")
        self.assertIsNone(body)
        self.assertEqual(result, "I could not check availability for that time, so I have not prepared a confirmation. "
                                 "Please try again.")
        review.reserve_preview.assert_not_called()

    def test_truncated_agenda_entirely_after_the_proposal_is_complete(self):
        rows = [(f"Item {n}", datetime(2026, 12, 10, 18, n, tzinfo=IST), None, None) for n in range(16)]
        _, result, body = disclosure(rows, text="Schedule dentist on 2026-12-10 at 5 PM")
        self.assertEqual(result, "preview")
        self.assertNotIn("Conflict", body)

    def test_replacement_discloses_that_a_match_may_be_the_replaced_rule(self):
        rows = [("Dentist", datetime(2026, 12, 10, 17, tzinfo=IST), None, None)]
        _, _, body = disclosure(rows, text="Schedule dentist on 2026-12-10 at 5 PM", target=True)
        self.assertIn("Conflict: overlaps 'Dentist' at 17:00", body)
        self.assertIn("may be the rule being replaced", body)


if __name__ == "__main__":
    unittest.main()
