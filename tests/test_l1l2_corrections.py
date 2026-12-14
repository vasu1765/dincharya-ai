"""Package C regressions through the signed daily dispatcher."""
from datetime import date, datetime, timedelta
from pathlib import Path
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
    def send(self, text, *, at=None, gregorian=False):
        at = at or datetime.fromisoformat("2026-12-13T12:00:00+05:30")
        review = make_review()
        review.key = "s" * 32
        review.calendar = object()
        review.gregorian_recurrence = gregorian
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

    def test_ambiguous_intervals_do_not_become_one_offs(self):
        for interval in ("biweekly", "bi-weekly", "fortnightly", "alternate", "other", "every 2", "every two"):
            with self.subTest(interval=interval):
                review = self.send(f"Schedule Gym {interval} on Monday at 9:00")
                self.assertIn("one date or recurrence", review.reply.call_args.args[1])
                review.reserve_preview.assert_not_called()
        review = self.send("Schedule Gym biweekly on Monday at 9:00", gregorian=True)
        self.assertIn("one date or recurrence", review.reply.call_args.args[1])
        review.reserve_preview.assert_not_called()

    def test_supported_gregorian_intervals_still_reach_the_extension(self):
        for interval in ("fortnightly", "every 2 weeks", "every two weeks"):
            with self.subTest(interval=interval):
                review = self.send(f"Schedule Gym {interval} on Monday at 9:00", gregorian=True)
                review.reply.assert_not_called()
                update, title, frequency, *_ = review.reserve_preview.call_args.args
                self.assertEqual((title, frequency, update["gregorian"]["interval"]), ("Gym", "gregorian", 2))

    def test_duration_residue_requires_a_quantity(self):
        for name in ("Office hours", "Board minutes review"):
            with self.subTest(title=name):
                review = self.send(f"Schedule {name} Friday at 7 PM; none")
                review.reply.assert_not_called()
                self.assertEqual(review.reserve_preview.call_args.args[1], name)
        for name in ("a 30 minute call", "a 30-minute call", "a 30min call", "a twenty-five minute call",
                     "call for an hour", "half hour call", "an hour long call", "quarter hour",
                     "a couple of hours", "a minute long call"):
            with self.subTest(title=name):
                review = self.send(f"Schedule {name} Friday at 7 PM")
                review.reply.assert_called_once()
                self.assertIn("duration", review.reply.call_args.args[1])
                review.reserve_preview.assert_not_called()

    def test_relative_range_keeps_the_title_and_rejects_an_extra_on(self):
        review = self.send("Schedule practice on tomorrow from 9 AM to 10 AM; none")
        review.reply.assert_not_called()
        update, title, frequency, day, *_ = review.reserve_preview.call_args.args
        self.assertEqual((title, frequency, day, update["duration_minutes"]),
                         ("practice", "once", date(2026, 12, 14), 60))
        review = self.send("Schedule practice on on 2026-12-20 at 19:00")
        self.assertIn("one date", review.reply.call_args.args[1])
        review.reserve_preview.assert_not_called()
        review = self.send('Schedule "Lights on" tomorrow at 7 PM; none')
        self.assertEqual(review.reserve_preview.call_args.args[1], "Lights on")

    def test_tradition_specific_observance_is_fenced_for_literal_dates(self):
        for name in ("Smarta Ekadashi", "Vaishnava Ekadashi", "Vaiṣṇava Ekadashi",
                     "Vaishnavas Ekadashi", "Vaishnavism Ekadashi", "Smartas Ekadashi", "Smarthas Ekadashi",
                     "स्मार्त एकादशी", "वैष्णव एकादशी", '"Smarta Ekadashi"'):
            with self.subTest(title=name):
                review = self.send(f"Schedule {name} on 2026-12-20 at 6:00")
                review.reply.assert_called_once()
                self.assertIn("reviewed tradition", review.reply.call_args.args[1])
                review.reserve_preview.assert_not_called()
                review.natural_lunar_preview.assert_not_called()
        for name in ("smartphone", "smartwatch"):
            title = f"Ekadashi {name} workshop"
            with self.subTest(title=title):
                review = self.send(f"Schedule {title} on 2026-12-20 at 6:00; none")
                review.reply.assert_not_called()
                self.assertEqual(review.reserve_preview.call_args.args[1], title)

    def test_festival_named_gregorian_yearly_rule_preserves_existing_behavior(self):
        review = self.send("Schedule Diwali gathering every year on 10-20 at 18:00; none")
        review.reply.assert_not_called()
        _, title, frequency, day, *_ = review.reserve_preview.call_args.args
        self.assertEqual((title, frequency, day), ("Diwali gathering", "yearly", date(2027, 10, 20)))

    def test_festival_named_gregorian_rule_discloses_its_fixed_gregorian_basis(self):
        from dincharya.recurring_intent import GREGORIAN_DISCLOSURE, gregorian_disclosure
        for title in ("Diwali gathering", "Holi party", "Janmashtami decorations", "दिवाली सफाई", "Ekadashi workshop"):
            with self.subTest(title=title):
                self.assertEqual(gregorian_disclosure(title), GREGORIAN_DISCLOSURE)
        for title in ("Practice", "Holiday planning", "Navamigration review", "Study", None):
            with self.subTest(title=title):
                self.assertEqual(gregorian_disclosure(title), "")
        self.assertIn("fixed Gregorian date", GREGORIAN_DISCLOSURE)

    def test_festival_named_yearly_preview_states_the_fixed_gregorian_basis(self):
        review = self.send("Schedule Diwali gathering every year on 10-20 at 18:00; none")
        (_, method, payload), _ = review.emit.call_args
        self.assertEqual(method, "sendMessage")
        self.assertIn("Every year on 20 Oct (fixed Gregorian date; does not follow the lunar festival calendar)",
                      payload["text"])
        review = self.send("Schedule Practice every year on 10-20 at 18:00; none")
        self.assertNotIn("Gregorian", review.emit.call_args.args[2]["text"])
        review = self.send("Schedule Diwali cleanup on the 5th of every month at 9 AM", gregorian=True)
        text = review.emit.call_args.args[2]["text"]
        self.assertIn("(fixed Gregorian date; does not follow the lunar festival calendar)", text)

    def test_explicit_lunar_route_and_observance_fence_remain(self):
        review = self.send("Schedule yoga every Krishna Dashami at 7 AM")
        review.natural_lunar_preview.assert_called_once()
        review.reserve_preview.assert_not_called()
        review = self.send("Schedule Ekadashi fast tomorrow at 7 AM")
        review.reserve_preview.assert_not_called()


class NativeCaseFixtureTests(TestCase):
    def test_sch05_distinguishes_candidate_cases_from_historical_evidence(self):
        matrix = Path(__file__).resolve().parents[1] / "docs/M2_L1_L2_REQUIREMENTS_MATRIX.md"
        [row] = [line for line in matrix.read_text().splitlines() if line.startswith("| SCH-05 |")]
        evidence = row.strip("|").split("|")[-1].strip()
        self.assertIn("E3 historical", evidence)
        for case_id in ("CIV-GREGORIAN-SKIP-INVALID", "CIV-GREGORIAN-ORDINAL-WEEKDAY"):
            self.assertIn(f"{case_id} (candidate E2)", row)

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
