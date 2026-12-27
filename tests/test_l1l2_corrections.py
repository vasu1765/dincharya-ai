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

from uuid import uuid4

from dincharya.daily_review import Review
from test_m2_context_safe import NOW, make_review, say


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
                ("Schedule UAT Lunar Partner on 2027-01-03 at 14:30 for 15 minutes; none", "UAT Lunar Partner"),
                ("Schedule Ekadashi party tomorrow at 7 PM for 15 minutes; none", "Ekadashi party"),
                ("Schedule Panchang lookup workshop tomorrow at 7 PM; none", "Panchang lookup workshop")):
            with self.subTest(text=text):
                review = self.send(text)
                review.reply.assert_not_called()
                review.reserve_preview.assert_called_once()
                update, title, frequency, day, clock, offsets = review.reserve_preview.call_args.args
                self.assertEqual((title, frequency, offsets), (expected, "once", []))
                self.assertEqual(day, date(2027, 1, 3) if expected == "UAT Lunar Partner" else date(2026, 12, 14))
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
                ("practice this Sunday at 12:00", "future"),
                ("practice next Fridays at 7 PM", "couldn’t read “next”"),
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
                review = self.send(f"Schedule Gym {interval} on Monday at 09:00")
                self.assertIn("one date or re", review.reply.call_args.args[1])
                review.reserve_preview.assert_not_called()

    def test_supported_gregorian_intervals_still_reach_the_extension(self):
        for interval in ("fortnightly", "biweekly", "every 2 weeks", "every two weeks"):
            with self.subTest(interval=interval):
                review = self.send(f"Schedule Gym {interval} on Monday at 09:00", gregorian=True)
                review.reply.assert_not_called()
                update, title, frequency, *_ = review.reserve_preview.call_args.args
                self.assertEqual((title, frequency, update["gregorian"]["interval"]), ("Gym", "gregorian", 2))

    def test_duration_residue_requires_a_quantity(self):
        for name in ("Office hours", "Board minutes review"):
            with self.subTest(title=name):
                review = self.send(f"Schedule {name} Friday at 7 PM; none")
                review.reply.assert_not_called()
                self.assertEqual(review.reserve_preview.call_args.args[1], name)
        for name, minutes in (("a 30 minute call", 30), ("a 30-minute call", 30), ("a 30min call", 30), ("a twenty-five minute call", 25),
                              ("call for an hour", 60), ("half hour call", 30), ("an hour long call", 60), ("a minute long call", 1),
                              ("call for 1.5 hours", 90), ("a fifteen minute call", 15)):
            with self.subTest(title=name):
                update, title, *_ = self.send(f"Schedule {name} Friday at 7 PM").reserve_preview.call_args.args
                self.assertEqual((title, update["duration_minutes"]), ("call", minutes))
        for name in ("quarter hour", "a couple of hours"):          # no activity, or a length that is not read
            with self.subTest(title=name):
                review = self.send(f"Schedule {name} Friday at 7 PM")
                review.reply.assert_called_once()
                review.reserve_preview.assert_not_called()

    def test_parso_is_the_day_after_tomorrow(self):
        for word in ("parso", "परसों"):
            self.assertEqual(self.send(f"Schedule practice {word} at 7 PM").reserve_preview.call_args.args[1:4],
                             ("practice", "once", date(2026, 12, 15)))

    def test_relative_range_keeps_the_title_and_ignores_an_extra_on(self):
        review = self.send("Schedule practice on tomorrow from 9 AM to 10 AM; none")
        review.reply.assert_not_called()
        update, title, frequency, day, *_ = review.reserve_preview.call_args.args
        self.assertEqual((title, frequency, day, update["duration_minutes"]),
                         ("practice", "once", date(2026, 12, 14), 60))
        review = self.send("Schedule practice on on 2026-12-20 at 19:00")
        self.assertEqual(review.reserve_preview.call_args.args[1:4], ("practice", "once", date(2026, 12, 20)))
        review = self.send('Schedule "Lights on" tomorrow at 7 PM; none')
        self.assertEqual(review.reserve_preview.call_args.args[1], "Lights on")

    def test_tradition_specific_observance_is_fenced_for_literal_dates(self):
        for name in ("Smarta Ekadashi", "Vaishnava Ekadashi", "Vaiṣṇava Ekadashi",
                     "Vaishnavas Ekadashi", "Vaishnavism Ekadashi", "Smartas Ekadashi", "Smarthas Ekadashi",
                     "स्मार्त एकादशी", "वैष्णव एकादशी", '"Smarta Ekadashi"'):
            with self.subTest(title=name):
                review = self.send(f"Schedule {name} on 2026-12-20 at 06:00")
                review.reply.assert_called_once()
                self.assertIn("traditions differ", review.reply.call_args.args[1])
                review.reserve_preview.assert_not_called()
                review.natural_lunar_preview.assert_not_called()
        for name in ("smartphone", "smartwatch"):
            title = f"Ekadashi {name} workshop"
            with self.subTest(title=title):
                review = self.send(f"Schedule {title} on 2026-12-20 at 06:00; none")
                review.reply.assert_not_called()
                self.assertEqual(review.reserve_preview.call_args.args[1], title)

    def test_festival_named_gregorian_yearly_rule_preserves_existing_behavior(self):
        review = self.send("Schedule Diwali gathering every year on 10-20 at 18:00; none")
        review.reply.assert_not_called()
        _, title, frequency, day, *_ = review.reserve_preview.call_args.args
        self.assertEqual((title, frequency, day), ("Diwali gathering", "yearly", date(2027, 10, 20)))

    def test_date_based_civil_recurrences_carry_an_unconditional_gregorian_label(self):
        from dincharya.recurring_intent import GREGORIAN_LABEL, gregorian_label
        self.assertEqual(GREGORIAN_LABEL, " (Gregorian calendar)")
        for frequency in ("yearly", "gregorian"):
            self.assertEqual(gregorian_label(frequency), GREGORIAN_LABEL)
        for frequency in ("once", "daily", "weekly", "lunar monthly", "lunar annual", None):
            self.assertEqual(gregorian_label(frequency), "")

    def test_festival_named_and_plain_yearly_previews_state_the_gregorian_basis(self):
        for text in ("Schedule Diwali gathering every year on 10-20 at 18:00; none",
                     "Schedule Ganeshotsav prep every year on 10-20 at 18:00; none",
                     "Schedule Practice every year on 10-20 at 18:00; none"):
            with self.subTest(text=text):
                review = self.send(text)
                (_, method, payload), _ = review.emit.call_args
                self.assertEqual(method, "sendMessage")
                self.assertIn("Every year on 20 Oct at 6:00 PM (Gregorian calendar)", payload["text"])
        review = self.send("Schedule Diwali cleanup on the 5th of every month at 9 AM", gregorian=True)
        self.assertIn("(Gregorian calendar)", review.emit.call_args.args[2]["text"])
        review = self.send("Schedule Lunar Robotics club every Monday at 18:00; none")
        self.assertNotIn("Gregorian", review.emit.call_args.args[2]["text"])

    def test_rules_page_stays_within_the_telegram_limit_and_keeps_the_label(self):
        from dincharya.daily_live import fit_rule_page, _units
        cadence = ("Every 1 month on day 5, 1st Monday, 2nd Tuesday, 3rd Wednesday, 4th Thursday, last calendar day, "
                   "anchored 2026-12-14, clamp to month end, through 2030-12-31 inclusive")
        pointer = " (Gregorian calendar) · full rule: /rule 2a4d89c3-1611-4b42-bafc-4ecbd1f3d2aa"
        entries = [(f"{n}. {'T' * 80} · ", cadence, pointer,
                    " at 09:00 · Duration unspecified · Next 05 Jan 2027, 09:00\nRule ID: "
                    "2a4d89c3-1611-4b42-bafc-4ecbd1f3d2aa\nReminders: 60 min before, 15 min before, at start")
                   for n in range(1, 7)]
        header, footer = ["Active rules · page 1/2 · IST"], ["Next: /rules 2"]
        full = "\n".join([*header, *(p + c + l + r for p, c, l, r in entries), *footer])
        self.assertLessEqual(_units(full), 4096)  # the realistic six-rule page fits unchanged
        long_entries = [(p, c * 3, l, r) for p, c, l, r in entries]
        text = fit_rule_page(header, long_entries, footer)
        self.assertLessEqual(_units(text), 4096)
        self.assertEqual(text.count("(Gregorian calendar)"), 6)
        self.assertEqual(text.count("full rule: /rule "), 6)
        self.assertEqual(text.count("…"), 6)
        self.assertTrue(text.endswith("Next: /rules 2"))
        self.assertIsNone(fit_rule_page(header, [(p * 40, c, l, r) for p, c, l, r in entries], footer))
        # A cadence without a /rule detail view is never shortened: the page is refused instead.
        self.assertIsNone(fit_rule_page(header, [(p, c * 3, " (Gregorian calendar)", r) for p, c, l, r in entries], footer))

    def test_conflict_offer_replacing_a_preview_carries_that_preview_as_its_heading(self):
        review = make_review()
        review.gregorian_recurrence = False
        proposal = uuid4()
        self.assertEqual(review.conflict_heading(proposal), "")
        preview = "Practice\nEvery year on 20 Oct (Gregorian calendar) · 20 Oct 2027 · 06:00 PM IST\nReminders: none"
        review.preview_headings = {str(proposal): preview}
        self.assertEqual(review.conflict_heading(proposal), preview)
        self.assertEqual(review.legacy_conflict_heading(proposal), "")
        review.gregorian_recurrence = True
        review.gregorian_summary = Mock(return_value="Every 1 year on 10-20, anchored 2027-10-20, no end date")
        self.assertEqual(review.conflict_heading(proposal), preview)      # the full preview wins over the repeat text
        review.preview_headings = {}                                      # after a restart
        self.assertEqual(review.conflict_heading(proposal),
                         "Every 1 year on 10-20, anchored 2027-10-20, no end date (Gregorian calendar)")

    def test_rule_detail_command_shows_the_complete_labelled_cadence(self):
        review = make_review()
        review.gregorian_recurrence = True
        rule = uuid4()
        review.gregorian_summary = Mock(return_value="Every 1 month on day 5, anchored 2026-12-14, through 2030-12-31 inclusive")
        self.assertIn("through 2030-12-31 inclusive (Gregorian calendar)", say(review, f"/rule {rule}"))
        review.gregorian_summary.assert_called_once_with(rule)
        review.gregorian_summary = Mock(return_value="")
        self.assertEqual(say(review, f"/rule {uuid4()}"), "No active schedule with that ID has more details. Open /rules.")

    def test_recorded_rule_list_fits_the_reply_guard_and_keeps_labels(self):
        from dincharya.personal_recorded import recorded_rule_list
        rows = [(uuid4(), "🎉" * 52, "yearly") for _ in range(25)]
        text = recorded_rule_list(rows)
        self.assertLessEqual(len(text.encode("utf-16-le")), 8000)
        self.assertEqual(text.count("yearly (Gregorian calendar)"), 25)
        self.assertTrue(all(str(uid) in text for uid, _, _ in rows))
        for count in (70, 100):
            rows = [(uuid4(), "x", "yearly") for _ in range(count)]
            text = recorded_rule_list(rows)
            self.assertLessEqual(len(text.encode("utf-16-le")), 8000)
            shown = text.count("yearly (Gregorian calendar)")
            self.assertIn(f"+{count - shown} more rules not shown", text)
            self.assertGreater(shown, 50)
        short = [(uuid4(), "Practice", "yearly")]
        self.assertEqual(recorded_rule_list(short), f"Active rules (up to 25)\nPractice · yearly (Gregorian calendar) · {short[0][0]}")

    def test_guided_replacement_applies_the_observance_fence_and_accepts_civil_recurrences(self):
        for text, refused in (("Replace with Schedule Holi parana every day at 18:00", "traditions differ"),
                              ("Replace with Schedule Ekadashi fast every day at 18:00", "traditions differ")):
            with self.subTest(text=text):
                review = make_review()
                review.rule_edit = (NOW.timestamp() + 600, uuid4(), 3)
                with patch.object(Review, "message") as civil:
                    say(review, text)
                civil.assert_not_called()
                self.assertIn(refused, review.reply.call_args.args[1])
        # A lunar request never binds the civil replacement target: it is routed to the separate reviewed lunar preview.
        review = make_review()
        review.rule_edit = (NOW.timestamp() + 600, uuid4(), 3)
        with patch.object(Review, "message") as civil:
            say(review, "Replace with Schedule yoga every year on this tithi at 7 AM")
        civil.assert_not_called()
        review.natural_lunar_preview.assert_called_once()
        for text in ("Replace with Schedule Diwali gathering every year on 10-20 at 18:00; none",
                     "Replace with Schedule Ekadashi planning every year on 10-20 at 18:00",
                     "Replace with Schedule Practice every year on 10-20 at 18:00; none"):
            with self.subTest(text=text):
                review = make_review()
                target = uuid4()
                review.rule_edit = (NOW.timestamp() + 600, target, 3)
                with patch.object(Review, "message", return_value="preview") as preview:
                    self.assertEqual(say(review, text), "preview")
                update, message, _ = preview.call_args.args[1:]
                self.assertEqual((update["change_target"], update["change_revision"]), (target, 3))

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
        suite.now = datetime.fromisoformat("2026-12-21T12:00:00+05:30")  # first IST date of the successor clock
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
