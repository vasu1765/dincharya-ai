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
    review.active_rules = lambda: []          # the replaced schedule is not listed, so its own overlap stays named
    if target:
        review.rule_edit = (NOW.timestamp() + 300, uuid4(), 3)
        text = "Replace with " + text
    result = say(review, text)
    sent = [c.args[2] for c in review.emit.call_args_list]
    return review, result, sent[0]["text"] if sent else None


def agenda_disclosure(rows, text):
    """Like disclosure(), but ui_agenda_v2 applies the 0027 predicate at the test clock NOW: rows that start on or
    after first_day's IST midnight, or end after it, start before last_day+1, and (unless include_elapsed) have not
    elapsed; ordered by start, then capped at 16."""
    review = make_review()
    review.conn = Mock()

    def execute(sql, params=()):
        result = Mock()
        if "ui_agenda_v2" in sql:
            first = datetime.combine(params[2], datetime.min.time(), IST)
            last = datetime.combine(params[3] + timedelta(days=1), datetime.min.time(), IST)
            chosen = sorted((r for r in rows if (r[1] >= first or (r[2] is not None and r[2] > first)) and r[1] < last
                             and (params[4] or (r[2] or r[1]) > NOW)), key=lambda r: r[1])
            result.fetchall.return_value = chosen[:16]
        else:
            result.fetchall.return_value = rows
        return result

    review.conn.execute.side_effect = execute
    result = say(review, text)
    sent = [c.args[2] for c in review.emit.call_args_list]
    return review, result, sent[0]["text"] if sent else None


class ConflictDisclosureRemediation(unittest.TestCase):
    def test_overnight_interval_queries_the_next_day(self):
        rows = [("Early flight", datetime(2026, 12, 11, 0, 30, tzinfo=IST), datetime(2026, 12, 11, 1, 0, tzinfo=IST), 30)]
        review, _, body = disclosure(rows)
        agenda = [c.args[1] for c in review.conn.execute.call_args_list if "ui_agenda_v2" in c.args[0]]
        self.assertEqual([(a[2].isoformat(), a[3].isoformat()) for a in agenda], [("2026-12-10", "2026-12-11")])
        self.assertIn("Overlaps Early flight at 12:30 AM (30 min)", body)

    def test_truncated_agenda_that_could_hide_a_clash_withholds_the_preview(self):
        rows = [(f"Item {n}", datetime(2026, 12, 10, 8, n, tzinfo=IST), None, None) for n in range(16)]
        review, result, body = disclosure(rows, text="Schedule dentist on 2026-12-10 at 5 PM")
        self.assertIsNone(body)
        self.assertEqual(result, "I could not check that time for overlaps, so nothing was prepared. Please try again.")
        review.reserve_preview.assert_not_called()

    def test_truncated_agenda_entirely_after_the_proposal_is_complete(self):
        rows = [(f"Item {n}", datetime(2026, 12, 10, 18, n, tzinfo=IST), None, None) for n in range(16)]
        _, result, body = disclosure(rows, text="Schedule dentist on 2026-12-10 at 5 PM")
        self.assertEqual(result, "preview")
        self.assertNotIn("Overlaps", body)

    def test_replacement_discloses_that_a_match_may_be_the_replaced_rule(self):
        rows = [("Dentist", datetime(2026, 12, 10, 17, tzinfo=IST), None, None)]
        _, _, body = disclosure(rows, text="Schedule dentist on 2026-12-10 at 5 PM", target=True)
        self.assertIn("Overlaps Dentist at 5:00 PM", body)
        self.assertIn("If that is the schedule you are replacing, you can confirm.", body)



class Cycle2Residuals(unittest.TestCase):
    """Independent review cycle 2 residuals (self-remediated; awaiting independent verification)."""

    def test_any_dash_before_the_clock_is_rejected(self):
        for dash in "-−–—‒―‐":
            with self.subTest(dash=dash), self.assertRaises(Clarify):
                historical_text(f"What is the tithi on 15 August 2027 at {dash}7 AM?")

    def test_alternatives_and_negation_are_not_answers(self):
        needs_clock = parse_lunar("Schedule yoga every Krishna Dashami")
        needs_mode = parse_lunar("Schedule yoga every Krishna Dashami at 7 AM")
        for prior, answer in ((needs_clock, "7 AM or 09:00"), (needs_mode, "auto or first only"),
                              (needs_mode, "not automatic"), (needs_mode, "never automatic"),
                              (needs_mode, "automatic / first only")):
            with self.subTest(answer=answer), self.assertRaises(ValueError):
                parse_lunar(answer, prior)
        self.assertEqual(parse_lunar("first only", needs_mode).approval, "first")

    def test_affirmative_request_during_open_clock_question_is_not_read_checked(self):
        text = "Schedule Today and Tomorrow Panchang study every Krishna Dashami at 7 AM"
        fresh = make_review()
        fresh_out = say(fresh, text)
        review = make_review()
        review.context = (NOW.timestamp() + 900, {"basis": {}, "day": "2026-12-03"})
        review.pending_intent = (NOW.timestamp() + 900, ("clock", "every year"))
        self.assertNotEqual(say(review, text), "Give one Delhi date.")
        self.assertEqual(review.natural_lunar_preview.called, fresh.natural_lunar_preview.called)
        self.assertEqual(fresh_out, "preview")

    def test_previous_day_overnight_block_comes_from_the_proposal_day_query(self):
        # ui_agenda_v2 (0027) already returns intervals that end after first_day's midnight, so the lookup starts on
        # the proposal day. The fake models that predicate.
        rows = [("Late call", datetime(2026, 12, 9, 23, 30, tzinfo=IST), datetime(2026, 12, 10, 1, 30, tzinfo=IST), 120)]
        review, _, body = disclosure(rows, text="Schedule dentist on 2026-12-10 at 12:30 AM")
        agenda = [c.args[1] for c in review.conn.execute.call_args_list if "ui_agenda_v2" in c.args[0]]
        self.assertEqual([(a[2].isoformat(), a[3].isoformat()) for a in agenda], [("2026-12-10", "2026-12-10")])
        self.assertIn("Overlaps Late call at 11:30 PM (2 hours)", body)

    def test_busy_previous_day_does_not_block_a_free_slot(self):
        # Codex narrow check: 20 preceding-day daytime rows must not fill the capped result (fails on b40e63a).
        busy = [(f"Item {n}", datetime(2026, 12, 9, 9, n, tzinfo=IST), None, None) for n in range(20)]
        _, result, body = agenda_disclosure(busy, "Schedule dentist on 2026-12-10 at 12:30 AM")
        self.assertEqual(result, "preview")
        self.assertNotIn("Overlaps", body)

    def test_busy_previous_day_still_discloses_an_overnight_block(self):
        busy = [(f"Item {n}", datetime(2026, 12, 9, 9, n, tzinfo=IST), None, None) for n in range(20)]
        late = ("Late call", datetime(2026, 12, 9, 23, 30, tzinfo=IST), datetime(2026, 12, 10, 1, 30, tzinfo=IST), 120)
        _, result, body = agenda_disclosure(busy + [late], "Schedule dentist on 2026-12-10 at 12:30 AM")
        self.assertEqual(result, "preview")
        self.assertIn("Overlaps Late call at 11:30 PM (2 hours)", body)

    def test_proposed_overnight_interval_discloses_a_next_day_clash(self):
        early = ("Early flight", datetime(2026, 12, 11, 0, 30, tzinfo=IST), datetime(2026, 12, 11, 1, 0, tzinfo=IST), 30)
        _, _, body = agenda_disclosure([early], "Schedule dentist on 2026-12-10 at 11:30 PM for 120 minutes")
        self.assertIn("Overlaps Early flight at 12:30 AM (30 min)", body)

    def test_declined_approval_mode_is_not_selected(self):
        needs_mode = parse_lunar("Schedule yoga every Krishna Dashami at 7 AM")
        for answer in ("no automatic", "no auto", "not automatic", "never automatic", "don't use automatic",
                       "without automatic", "dont automatic", "skip automatic", "avoid automatic", "automatic nahi",
                       "yes automatic", "without; automatic", "automatic; without automatic", "automatic, not",
                       "no; automatic", "skip, automatic", "automatic; nahi", "first only; without first only",
                       "automatic; disable auto", "automatic; auto off", "automatic; disable it",
                       "automatic; cancel that", "automatic; turn off", "automatic; stop"):
            with self.subTest(answer=answer), self.assertRaises(ValueError):
                parse_lunar(answer, needs_mode)
        # A request never selects a mode (contract: tests/test_lunar_approval_contract.py).
        for request in ("Schedule yoga every Krishna Dashami at 7 AM without automatic",
                        "Schedule yoga every Krishna Dashami at 7 AM; without; automatic",
                        "Schedule yoga every Krishna Dashami at 7 AM; automatic; without automatic",
                        "Schedule yoga every Krishna Dashami at 7 AM; automatic; disable auto"):
            with self.subTest(request=request):
                self.assertIsNone(parse_lunar(request).approval)
        self.assertEqual(parse_lunar("Schedule yoga every Krishna Dashami at 7 AM; no reminder").offsets, ())

    def test_supported_approval_answers_still_select_their_mode(self):
        needs_mode = parse_lunar("Schedule yoga every Krishna Dashami at 7 AM")
        for answer, mode in (("automatic", "auto"), ("auto", "auto"), ("automatically", "auto"),
                             ("Automatic.", "auto"), ("automatic future occurrences", "auto"),
                             ("automatic; repeat first", "auto"), ("first", "first"), ("first only", "first"),
                             ("this year only", "first"), ("first only; review", "first")):
            with self.subTest(answer=answer):
                self.assertEqual(parse_lunar(answer, needs_mode).approval, mode)
        self.assertEqual(parse_lunar("Schedule yoga every Krishna Dashami at 7 AM; automatic; no reminder").offsets, ())

    def test_replacement_preview_does_not_claim_confirmation_is_impossible(self):
        rows = [("Dentist", datetime(2026, 12, 10, 17, tzinfo=IST), None, None)]
        _, _, body = disclosure(rows, text="Schedule dentist on 2026-12-10 at 5 PM", target=True)
        self.assertNotIn("can’t be saved", body)

    def test_the_replaced_schedule_is_not_its_own_overlap(self):
        clash = ("Dentist", datetime(2026, 12, 10, 17, tzinfo=IST), None)
        other = ("Call", datetime(2026, 12, 10, 17, tzinfo=IST), 30)
        review = make_review()
        review.conn = Mock()
        review.conn.execute.return_value.fetchall.return_value = [
            ("rule", 1, "Dentist", "daily", clash[1].date(), clash[1].time(), [], None, None, 1)]
        self.assertEqual(review.without_replaced([clash, other], "rule"), ([other], True))
        self.assertEqual(review.without_replaced([clash, clash], "rule"), ([clash], True))      # an equal second one stays
        self.assertEqual(review.without_replaced([clash], "unknown"), ([clash], False))


if __name__ == "__main__":
    unittest.main()
