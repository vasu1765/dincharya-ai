"""Offline checks for the civil batch. SQL snapshots and transport are fixtures."""
from copy import deepcopy
from datetime import datetime, timedelta
from importlib.util import find_spec
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from uuid import uuid4

from dincharya.daily_review import IST
from dincharya.personal_recorded import Recorder
from dincharya.preference_review import PreferenceSnapshot
from tools.uat.isolated import environment, native_functional as functional, oracle, target


class FunctionalPlanTests(unittest.TestCase):
    def test_only_the_child_and_assignment_change(self):
        smoke = environment.build_plan()
        for profile in environment.FUNCTIONAL_MODES:
            plan = environment.build_plan(mode=profile)
            self.assertEqual(smoke["bounds"], plan["bounds"])
            self.assertEqual(smoke["pins"], plan["pins"])
            self.assertEqual(smoke["steps"][:-2], plan["steps"][:-2])
            self.assertEqual(smoke["steps"][-1], plan["steps"][-1])
            self.assertIn("tools.uat.isolated.native_functional", plan["steps"][-2]["argv"])
            self.assertIn(profile, plan["steps"][-2]["argv"])
            rev = "a" * 40
            env = {environment.ALLOW_ENV: environment.ALLOW_VALUE,
                   environment.GATE_ENV: environment.approval_digest(smoke, rev)}
            self.assertIsNotNone(environment.gate(env, plan, rev))
        self.assertNotEqual(*(environment.plan_digest(environment.build_plan(mode=m))
                              for m in environment.FUNCTIONAL_MODES))

    def test_manifest_references_existing_catalogue_ids(self):
        root = Path(__file__).resolve().parents[1] / "tools" / "uat"
        full = {r["id"] for r in json.loads((root / "comprehension" / "catalogue.json").read_text())}
        legacy = {r["id"] for r in json.loads((root / "catalogue.json").read_text())}
        for profile in environment.FUNCTIONAL_MODES:
            for case in functional.manifest(profile)["cases"]:
                self.assertLessEqual(set(case["catalogue"]), full)
                self.assertLessEqual(set(case["legacy_catalogue"]), legacy)


class FunctionalReportTests(unittest.TestCase):
    def report(self, profile=environment.FUNCTIONAL_MODE):
        rows = [{"id": case, "outcome": outcome, "reason": "", "proof": {"fixture": True}}
                for case, outcome in functional.expected(profile)]
        return {"profile": profile, "nonce": "a" * 16, "system_identifier": "1234567890123", "evidence": "real-persistence",
                "deferred": functional.manifest(profile)["deferred"], "child_cleanup": "closed",
                "results": rows, "counts": functional.counts(rows)}

    def validate(self, report, profile=environment.FUNCTIONAL_MODE):
        return functional.validate_report(json.dumps(report), "a" * 16, "1234567890123", profile)

    def test_declared_scope_and_binding_are_required(self):
        valid = self.report()
        self.assertTrue(functional.complete(self.validate(valid)))
        self.assertTrue(functional.complete(self.validate(self.report(environment.WORKER_MODE), environment.WORKER_MODE)))
        for mutation in (lambda report: report["results"].pop(),
                         lambda report: report["results"].reverse(),
                         lambda report: report["results"][0].update(proof={}),
                         lambda report: report["results"][1].update(id=report["results"][0]["id"]),
                         lambda report: report.update(profile=environment.WORKER_MODE),
                         lambda report: report.update(nonce="b" * 16),
                         lambda report: report.update(system_identifier="1234567890124"),
                         lambda report: report.update(evidence="fake-harness"),
                         lambda report: report.update(child_cleanup="failed"),
                         lambda report: report.update(counts={}),
                         lambda report: report["results"][4].update(outcome="pass")):
            invalid = deepcopy(valid)
            mutation(invalid)
            with self.assertRaises(target.TargetRefused):
                self.validate(invalid)

    def test_failure_is_retained_with_following_case_not_run(self):
        report = self.report()
        report["results"][-2].update(outcome="fail", reason="double settlement")
        report["results"][-1].update(outcome="not-run")
        report["counts"] = functional.counts(report["results"])
        self.assertFalse(functional.complete(self.validate(report)))
        report["results"][-1].update(outcome="pass")
        report["counts"] = functional.counts(report["results"])
        with self.assertRaises(target.TargetRefused):
            self.validate(report)


class FunctionalOracleTests(unittest.TestCase):
    def test_occurrence_cadence_uses_inclusive_ist_horizon(self):
        start = datetime(2026, 12, 12, 0, 10, tzinfo=IST)
        last = start.date() + timedelta(days=400)
        self.assertEqual(len(functional.Schedule("", start, "daily").starts(last)), 401)
        self.assertEqual(len(functional.Schedule("", start, "weekly").starts(last)), 58)
        self.assertEqual(functional.Schedule("", start, "yearly").starts(last), {start, start.replace(year=2027)})

    def test_oracle_detects_foreign_pair_and_unrelated_mutation(self):
        key = ("offer", 1)
        before = {"override_pair": {key: {"offer": "offer", "ord": 1, "new_occurrence": None}},
                  "occurrence": {}, "authority": "digest"}
        after = deepcopy(before)
        after["override_pair"][key]["new_occurrence"] = 12
        updates = {"override_pair": {key: {"new_occurrence": 12}}}
        oracle.smoke_delta(before, after, {}, updates, functional.TABLES)
        for table, mutation in (("override_pair", {("foreign", 1): after["override_pair"][key]}),
                                ("authority", "changed"), ("occurrence", {12: {"id": 12, "rule": "unrelated"}})):
            with self.subTest(table=table), self.assertRaises(AssertionError):
                oracle.smoke_delta(before, after | {table: mutation}, {}, updates, functional.TABLES)

    def test_slot_model_rejects_wrong_due_time_and_occurrence(self):
        suite = object.__new__(functional.CivilFunctional)
        start = datetime(2026, 12, 12, 13, tzinfo=IST)
        suite.last_day = start.date()
        spec = functional.Schedule("UAT Range", start, duration=60, offsets=(0, 15))
        draft = functional.Preview("rule", 40001, 1, "receipt", spec)
        rows = {"occurrence": [{"id": 7, "rule": "rule", "enabled": True, "generation": 1, "override_offer": None,
                                "starts": start.isoformat(), "ends": (start + timedelta(hours=1)).isoformat(),
                                "duration_minutes": 60}],
                "slot": [{"id": i, "occurrence": 7, "minutes": m, "due": (start - timedelta(minutes=m)).isoformat(),
                          "state": "pending", "attempts": 0, "chat": None, "message": None, "lease": None,
                          "deadline": None, "retry_after": None} for i, m in enumerate((0, 15), 1)]}
        self.assertEqual(suite.check_materialization(rows, draft)["slots"], [1, 2])
        for change in ({"occurrence": 8}, {"due": start.isoformat()}):
            wrong = deepcopy(rows)
            wrong["slot"][1].update(change)
            with self.assertRaises(AssertionError):
                suite.check_materialization(wrong, draft)


@unittest.skipUnless(find_spec("httpx"), "pinned httpx is required for the released dispatcher fixture")
class ReleasedDispatcherTests(unittest.TestCase):
    def test_selected_syntax_reaches_the_actual_dispatcher(self):
        from test_m2_context_safe import make_review, say

        at = datetime(2026, 12, 11, 23, 0, tzinfo=IST)
        samples = (
            ("Schedule UAT Reading every day at 00:00; none", "daily", "2026-12-12", "00:00", None, []),
            ("Schedule UAT Walk every Friday at 00:10; none", "weekly", "2026-12-18", "00:10", None, []),
            ("Schedule UAT Checkpoint every year on 12-12 at 18:00; none", "yearly", "2026-12-12", "18:00", None, []),
            ("Schedule UAT Range tomorrow from 1 PM to 2 PM; 15 minutes before and at start", "once", "2026-12-12", "13:00", 60, [0, 15]),
            ("Schedule UAT Point tomorrow at 4 PM; none; point", "once", "2026-12-12", "16:00", None, []),
            ("Schedule UAT Relative in 90 minutes; none", "once", "2026-12-12", "00:30", None, []),
            ("Schedule UAT Original tomorrow at 07:00 for 30 minutes; at start", "once", "2026-12-12", "07:00", 30, [0]),
            ("Schedule UAT Delivery on 2026-12-12 at 05:07; at start and 1 minute before", "once", "2026-12-12", "05:07", None, [0, 1]),
        )
        for text, freq, day, clock, duration, offs in samples:
            with self.subTest(text=text):
                review = make_review()
                with patch("dincharya.preference_review.load_preferences", return_value=PreferenceSnapshot(owner_scope="101", revision=0, settings={})):
                    self.assertEqual(say(review, text, now=at), "preview")
                update, _, actual_freq, actual_day, actual_clock, actual_offs = review.reserve_preview.call_args.args
                self.assertEqual((actual_freq, actual_day.isoformat(), actual_clock.strftime("%H:%M"),
                                  update.get("duration_minutes"), actual_offs), (freq, day, clock, duration, offs))

    def test_monthly_baseline_reply_is_a_lunar_context_prompt(self):
        from test_m2_context_safe import make_review, say

        review = make_review()
        with patch("dincharya.preference_review.load_preferences", return_value=PreferenceSnapshot(owner_scope="101", revision=0, settings={})):
            reply = say(review, "Schedule rent review UAT on the 5th of every month at 9 AM")
        self.assertEqual(reply, "Ask for one clear Delhi Panchang date or event time before scheduling this tithi.")
        review.reserve_preview.assert_not_called()

    def test_conflict_disclosure_returns_its_received_message(self):
        from test_m2_context_safe import make_review

        review = make_review()
        review.series_conflicts = object()
        review.record = Recorder(review.owner, review.bot)
        ticket, rule = str(uuid4()), str(uuid4())

        def disclosed(proposal):
            self.assertEqual(proposal, rule)
            review.record("sendMessage", {"chat_id": review.owner, "text": "Fixture disclosure"})
            return True, 1

        review.present_series_conflicts = disclosed
        del review.emit
        result = review.emit(ticket, "sendMessage", {"chat_id": review.owner, "text": "Fixture ordinary preview",
                             "reply_markup": {"inline_keyboard": [[{"callback_data": f"confirm/{rule}"}]]}})
        self.assertEqual(result, 1)
        self.assertEqual(review.record.calls, ["sendMessage"])
        review.conn.execute.assert_not_called()



if __name__ == "__main__":
    unittest.main()
