"""Package C regressions through the signed daily dispatcher."""
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from dincharya.daily_live import dispatch
from dincharya.gregorian_intent import preview_gregorian
from dincharya.lunar_service import sign
from dincharya.preference_review import PreferenceSnapshot
from tools.uat.isolated import native_functional, native_lunar

from test_m2_context_safe import make_review


class SignedCivilCorrectionsTests(TestCase):
    def send(self, text, *, at=None):
        at = at or datetime.fromisoformat("2026-12-13T12:00:00+05:30")
        review = make_review()
        review.key = "s" * 32
        review.calendar = object()
        tg = SimpleNamespace(approval=SimpleNamespace(owner=101, bot=102, start=0, profile="daily"))
        model = SimpleNamespace(offer=lambda *_: self.fail("unexpected model call"))
        update = {"update_id": 41001, "message": {"text": text, "date": int(at.timestamp()),
                  "from": {"id": 101, "is_bot": False}, "chat": {"type": "private", "id": 101}}}
        signed = []
        prefs = PreferenceSnapshot(owner_scope="101", revision=0, settings={})
        with patch("dincharya.preference_review.load_preferences", return_value=prefs):
            dispatch(review, tg, update, at, lambda body, sig: signed.append((body, sig)), model)
        [(body, sig)] = signed
        self.assertEqual(body["command"]["update"], update)
        self.assertEqual(sig, sign(review.key, "command", body))
        return review

    def test_calendar_keywords_inside_complete_civil_titles(self):
        for text, expected in (
                ("Schedule UAT Lunar Partner on 2026-12-20 at 14:30 for 15 minutes; none", "UAT Lunar Partner"),
                ("Schedule Ekadashi party tomorrow at 7 PM for 15 minutes; none", "Ekadashi party"),
                ("Schedule Panchang lookup workshop tomorrow at 7 PM; none", "Panchang lookup workshop")):
            with self.subTest(text=text):
                review = self.send(text)
                review.reply.assert_not_called()
                review.reserve_preview.assert_called_once()
                update, title, frequency, day, clock, offsets = review.reserve_preview.call_args.args
                self.assertEqual((title, frequency, offsets), (expected, "once", []))
                self.assertEqual(day, date(2026, 12, 20 if expected == "UAT Lunar Partner" else 14))
                self.assertEqual(update.get("duration_minutes"), None if expected.startswith("Panchang") else 15)

    def test_singular_and_explicit_weekly_forms(self):
        for when, frequency, day in (
                ("Sunday", "once", 13), ("Friday", "once", 18), ("this Sunday", "once", 13),
                ("next Sunday", "once", 20), ("next Monday", "once", 14),
                ("every Sunday", "weekly", 13), ("each Sunday", "weekly", 13),
                ("weekly on Sunday", "weekly", 13), ("Sundays", "weekly", 13)):
            with self.subTest(when=when):
                review = self.send(f"Schedule practice {when} at 7 PM; none")
                review.reply.assert_not_called()
                self.assertEqual(review.reserve_preview.call_args.args[2:4], (frequency, date(2026, 12, day)))
        past = self.send("Schedule practice Sunday at 9 AM; none")
        self.assertEqual(past.reserve_preview.call_args.args[2:4], ("once", date(2026, 12, 20)))

    def test_day_after_tomorrow_uses_ist_for_start_and_range(self):
        at = datetime.fromisoformat("2026-12-13T21:00:00+00:00")
        for clause, duration in (("at 9 AM", None), ("from 9 AM to 10 AM", 60)):
            with self.subTest(clause=clause):
                review = self.send(f"Schedule practice the day  after tomorrow {clause}; none", at=at)
                update, _, frequency, day, start, _ = review.reserve_preview.call_args.args
                self.assertEqual((frequency, day, start.isoformat(), update.get("duration_minutes")),
                                 ("once", date(2026, 12, 16), "09:00:00", duration))

    def test_ambiguity_clarifies_without_preview_or_model(self):
        for wording, hint in (
                ("practice this Friday at 7 PM", "passed"),
                ("practice this Sunday at noon", "time"),
                ("practice this Sunday at 12:00", "passed"),
                ("practice next Fridays at 7 PM", "singular"),
                ("practice parso at 7 PM", "explicit date"),
                ("practice परसों at 7 PM", "explicit date"),
                ("a fifteen minute call Friday at 7 PM", "duration"),
                ("practice on 2026-12-20 next Friday at 7 PM", "one date"),
                ("practice on Monday every Friday at 7 PM", "one date"),
                ("practice at 9 AM Friday at 7 PM", "one date")):
            with self.subTest(wording=wording):
                review = self.send(f"Schedule {wording}")
                self.assertIn(hint, review.reply.call_args.args[1])
                review.reserve_preview.assert_not_called()

    def test_quoted_residue_is_preserved(self):
        review = self.send('Schedule "Parso at 9 AM Monday 30 minute lecture" Friday at 7 PM; none')
        self.assertEqual(review.reserve_preview.call_args.args[1], "Parso at 9 AM Monday 30 minute lecture")

    def test_explicit_lunar_route_and_observance_fence_remain(self):
        review = self.send("Schedule yoga every Krishna Dashami at 7 AM")
        review.natural_lunar_preview.assert_called_once()
        review.reserve_preview.assert_not_called()
        review = self.send("Schedule Ekadashi fast tomorrow at 7 AM")
        review.reserve_preview.assert_not_called()


class NativeCaseFixtureTests(TestCase):
    def test_appended_cases_match_gregorian_parser_and_independent_dates(self):
        at = datetime.fromisoformat("2026-12-13T12:00:00+05:30")
        for method, dates in (
                ("gregorian_skip_invalid", ("2026-12-31", "2027-01-31", "2027-03-31", "2027-05-31")),
                ("gregorian_ordinal_weekday", ("2027-01-12", "2027-02-09", "2027-03-09", "2027-04-13"))):
            with self.subTest(method=method):
                suite = object.__new__(native_functional.CivilFunctional)
                suite.day = at.date() + timedelta(days=1)
                suite.state = {"proposal": {}}
                proposed = Mock(rule="case-rule")
                suite.approve = Mock(return_value={"fake": True})

                def draft(text, spec):
                    update = {"message": {"text": text, "from": {"id": 101, "is_bot": False},
                                          "chat": {"id": 101, "type": "private"}}}
                    activity = preview_gregorian(update, 101, at)["activity"]
                    rule = activity["recurrence_rule"]
                    self.assertEqual(tuple(day.isoformat() for day in spec.expected_dates), dates)
                    self.assertEqual((rule["start_date"], activity["start_time"]),
                                     (dates[0], spec.start.strftime("%H:%M")))
                    suite.state["proposal"][proposed.rule] = {"gregorian": rule["gregorian"]}
                    return proposed

                suite.draft = Mock(side_effect=draft)
                self.assertEqual(getattr(suite, method)(), {"fake": True})
                suite.approve.assert_called_once_with(proposed)

    def test_lunar_lifecycle_keeps_the_fences_and_uses_a_new_rule(self):
        suite = object.__new__(native_lunar.LunarFunctional)
        suite.now = datetime.fromisoformat("2026-12-13T12:00:00+05:30")
        suite.h = Mock(owner=101, bot=102)
        suite.paired = Mock(rule="old-rule")
        suite.paired_proof = {"active": True}
        suite.text = Mock(side_effect=["Cancel the existing lunar rule", "No paused civil rules"])
        suite.rule_control = Mock(return_value=(17, "cancel-action"))
        suite.exchange = Mock()
        suite.delta = Mock()
        suite.draft = Mock()
        suite.approve = Mock(side_effect=[{"removed": True}, {"active": True}])
        suite.pair_draft = Mock(return_value=Mock(rule="new-rule"))
        suite.transition = Mock(return_value={"paused": True})
        suite.h.review.conn.execute.return_value.fetchone.return_value = (
            "refused", "lunar_resume_fenced", None, None, None, None)
        self.assertTrue(suite.lifecycle()["resume_fenced"])
        suite.exchange.assert_called_once_with((), data="cancel-action", origin=17, at=suite.now + timedelta(seconds=901))
        suite.draft.assert_called_once_with("/cancel old-rule", suite.paired.spec, target_rule=suite.paired, action="cancel")
        suite.transition.assert_called_once_with(suite.pair_draft.return_value, {"active": True}, "pause", 1)
        self.assertEqual([call.kwargs["substep"] for call in suite.delta.call_args_list],
                         ["expired-lunar-rule-action", "lunar-resume-refused"])
