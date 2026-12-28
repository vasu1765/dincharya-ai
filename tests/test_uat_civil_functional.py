"""Offline checks for the civil batch. SQL snapshots and transport are fixtures."""
from contextlib import nullcontext
from copy import deepcopy
from datetime import datetime, timedelta
from hashlib import sha256
from importlib.util import find_spec
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from dincharya.daily_review import IST, Unconfirmed
from dincharya.personal_recorded import Recorder
from dincharya.preference_review import PreferenceSnapshot
from tools.uat.isolated import environment, native_functional as functional, oracle, target, timeshift


class FunctionalPlanTests(unittest.TestCase):
    def test_only_the_pinned_candidate_sql_and_child_differ_from_smoke(self):
        smoke = environment.build_plan()
        profile = environment.FUNCTIONAL_MODE
        plan = environment.build_plan(mode=profile)
        self.assertEqual(smoke["bounds"], plan["bounds"])
        self.assertEqual(smoke["pins"], plan["pins"])
        steps = plan["steps"][:-2]
        extra = [step for step in steps if step["id"].startswith(("migrate-fixture-", "migrate-gregorian-",
                                                                  "migrate-lunar-"))]
        self.assertEqual(smoke["steps"][:-2],[step for step in steps if step not in extra])
        self.assertEqual([step["id"] for step in extra], [
            "migrate-fixture-before-gregorian-upgrade-before.sql",
            "migrate-gregorian-e0036_00_gregorian_recurrence.sql",
            "migrate-gregorian-e0036_01_occurrence_exceptions.sql",
            "migrate-fixture-after-gregorian-upgrade-after.sql",
            "migrate-lunar-e0037_00_lunar_profile_windows.sql"])
        first = steps.index(extra[0])
        self.assertEqual(steps[first:first + len(extra)], extra)
        self.assertTrue(steps[first - 1]["id"].startswith("migrate-release-e0035_09_"))
        self.assertEqual(steps[first + len(extra)]["id"], "router-function-check")
        for step in extra:
            self.assertEqual(step["stdin_sha256"], sha256((environment.REPO / step["stdin_file"]).read_bytes()).hexdigest())
        self.assertEqual(plan["mandatory_cases"],functional.manifest(profile)["cases"])
        self.assertEqual(plan["case_manifest_sha256"],sha256(functional.MANIFEST.read_bytes()).hexdigest())
        self.assertEqual(smoke["steps"][-1], plan["steps"][-1])
        self.assertIn("tools.uat.isolated.native_functional", plan["steps"][-2]["argv"])
        self.assertIn(profile, plan["steps"][-2]["argv"])
        rev = "a" * 40
        env = {environment.ALLOW_ENV: environment.ALLOW_VALUE,
               environment.GATE_ENV: environment.approval_digest(smoke, rev)}
        self.assertIsNotNone(environment.gate(env, plan, rev))

    def test_l1_templates_bind_the_same_ordered_final_schema(self):
        # The exact digest of the ordered path/SHA pairs in the accepted lunar chain.
        expected_digest = "5044109f812c3f26e1cdf5837ddf5c1feb6b45fd3fb25fb420bf81770d16efa9"
        timeshift_plan, _ = timeshift.render_plan("a" * 40)
        self.assertEqual(timeshift_plan["migration_chain_sha256"], expected_digest)
        for mode in (environment.FUNCTIONAL_MODE, environment.LUNAR_MODE, *environment.WORKER_MODES,
                     environment.WORKER_SOURCE_MODE):
            with self.subTest(mode=mode):
                plan = environment.build_plan(mode=mode)
                migrations = [
                    {"path": step["stdin_file"], "sha256": step["stdin_sha256"]}
                    for step in plan["steps"] if step.get("stdin_file", "").startswith("database/")
                ]
                self.assertEqual(len(migrations), 56)
                self.assertEqual(migrations, timeshift_plan["migrations"])
                self.assertEqual(plan["migration_chain_sha256"], expected_digest)
                self.assertEqual(environment.plan_digest(migrations), expected_digest)
                for migration in migrations:
                    raw = (environment.REPO / migration["path"]).read_bytes()
                    self.assertEqual(sha256(raw).hexdigest(), migration["sha256"])

    def test_manifest_references_existing_catalogue_ids(self):
        root = Path(__file__).resolve().parents[1] / "tools" / "uat"
        full = {r["id"] for r in json.loads((root / "comprehension" / "catalogue.json").read_text())}
        legacy = {r["id"] for r in json.loads((root / "catalogue.json").read_text())}
        for profile in environment.FUNCTIONAL_MODES:
            for case in functional.manifest(profile)["cases"]:
                self.assertLessEqual(set(case["catalogue"]), full)
                self.assertLessEqual(set(case["legacy_catalogue"]), legacy)

    def test_manifest_v2_appends_cases_after_the_accepted_twenty(self):
        old = json.loads(functional.MANIFEST.with_name("civil-functional-manifest.json").read_text())
        new = json.loads(functional.MANIFEST.read_text())
        self.assertEqual(new["version"], 2)
        before = old[environment.FUNCTIONAL_MODE]
        after = new[environment.FUNCTIONAL_MODE]
        self.assertEqual(len(before["cases"]), 20)
        self.assertEqual({**after, "cases": after["cases"][:20]}, before)
        # The legacy single worker profile moved to Package A's dedicated worker manifests.
        self.assertNotIn(environment.WORKER_MODE, new)
        self.assertEqual(set(new), {"version", "baseline", environment.FUNCTIONAL_MODE})
        self.assertEqual([case["id"] for case in after["cases"][20:]],
                         ["CIV-GREGORIAN-SKIP-INVALID", "CIV-GREGORIAN-ORDINAL-WEEKDAY"])


class FunctionalReportTests(unittest.TestCase):
    @staticmethod
    def conflict_proof(*, delivered=True):
        return {"database_decision": "active", "journal_phase": "commit",
                "ui_edit_state": "received" if delivered else "reserved",
                "ui_edit": "edit-ticket", "preview_message": 7,
                "ui_edit_message": 7 if delivered else None, "acknowledgement_matches": delivered,
                "approval_response": ["editMessageText"] if delivered else []}

    def report(self, profile=environment.FUNCTIONAL_MODE):
        rows = [{"id": case, "outcome": outcome, "reason": "",
                 "proof": self.conflict_proof() if case in ("CIV-CONFLICT-APPROVAL","CIV-GREGORIAN-CONFLICT") else {"fixture": True}}
                for case, outcome in functional.expected(profile)]
        return {"profile": profile, "nonce": "a" * 16, "system_identifier": "1234567890123", "evidence": "real-persistence",
                "deferred": functional.manifest(profile)["deferred"], "child_cleanup": "closed",
                "results": rows, "counts": functional.counts(rows)}

    def validate(self, report, profile=environment.FUNCTIONAL_MODE):
        return functional.validate_report(json.dumps(report), "a" * 16, "1234567890123", profile)

    def test_declared_scope_and_binding_are_required(self):
        valid = self.report()
        self.assertTrue(functional.complete(self.validate(valid)))
        for mutation in (lambda report: report["results"].pop(),
                         lambda report: report["results"].reverse(),
                         lambda report: report["results"][0].update(proof={}),
                         lambda report: report["results"][1].update(id=report["results"][0]["id"]),
                         lambda report: report.update(profile=environment.WORKER_MODE),
                         lambda report: report.update(nonce="b" * 16),
                         lambda report: report.update(system_identifier="1234567890124"),
                         lambda report: report.update(evidence="fake-harness"),
                         lambda report: report.update(child_cleanup="not-opened"),
                         lambda report: report.update(counts={}),
                         lambda report: report["results"][4].update(outcome="unsupported")):
            invalid = deepcopy(valid)
            mutation(invalid)
            with self.assertRaises(target.TargetRefused):
                self.validate(invalid)

    def test_failure_is_retained_with_following_case_not_run(self):
        report = self.report()
        failed = next(i for i, row in enumerate(report["results"]) if row["id"] == "CIV-CONFLICT-APPROVAL")
        report["results"][failed].update(outcome="fail", failure_kind="boundary", reason="unverified state")
        for row in report["results"][failed + 1:]:
            row.update(outcome="not-run", reason="stopped after CIV-CONFLICT-APPROVAL")
            row.pop("proof")
        report["counts"] = functional.counts(report["results"])
        self.assertFalse(functional.complete(self.validate(report)))
        report["results"][-1].update(outcome="pass")
        report["counts"] = functional.counts(report["results"])
        with self.assertRaises(target.TargetRefused):
            self.validate(report)

    def test_silent_approval_cannot_pass_even_with_database_and_journal_evidence(self):
        report = self.report()
        row = next(row for row in report["results"] if row["id"] == "CIV-CONFLICT-APPROVAL")
        row.update(proof=self.conflict_proof(delivered=False))
        with self.assertRaises(target.TargetRefused):
            self.validate(report)
        row.update(outcome="fail", failure_kind="product", reason="silent approval")
        report["counts"] = functional.counts(report["results"])
        self.assertFalse(functional.complete(self.validate(report)))
        self.assertEqual(report["results"][-1]["outcome"], "pass")

    def test_conflict_pass_requires_acknowledgement_bound_to_the_preview_receipt(self):
        for mismatch in ({"ui_edit": None}, {"ui_edit_message": 9}, {"acknowledgement_matches": False}):
            with self.subTest(mismatch=mismatch):
                report = self.report()
                row = next(row for row in report["results"] if row["id"] == "CIV-CONFLICT-APPROVAL")
                row["proof"].update(mismatch)
                with self.assertRaises(target.TargetRefused):
                    self.validate(report)

    def test_failed_cleanup_never_completes_even_when_all_cases_matched(self):
        report = self.report()
        report["child_cleanup"] = "failed"
        self.assertFalse(functional.complete(self.validate(report)))

    def run_fixture(self, failure_id, error):
        profile = environment.FUNCTIONAL_MODE
        fixture = Mock()
        fixture.today = datetime(2026, 12, 12).date()
        harness = Mock(epoch="synthetic epoch")
        called = []

        def case(case_id):
            def step(_suite):
                called.append(case_id)
                if case_id == failure_id:
                    raise error
                return (self.conflict_proof() if case_id in ("CIV-CONFLICT-APPROVAL","CIV-GREGORIAN-CONFLICT")
                        else {"fixture": True})
            return step

        cases = tuple((key, case(key) if action else None, expect) for key, action, expect in functional.PROFILES[profile])
        args = SimpleNamespace(mode=profile, nonce="a" * 16, expect_system_identifier="1234567890123",
                               owner_id=target.SYNTHETIC_OWNER, bot_id=target.SYNTHETIC_BOT,
                               expect_database=target.DB_NAME)
        with patch.dict(functional.PROFILES, {profile: cases}), patch.object(functional, "CivilFunctional", return_value=fixture):
            report = functional.run(args, harness_factory=Mock(return_value=harness))
        harness.close.assert_called_once()
        self.assertEqual(report["evidence"], "fake-harness")
        with self.assertRaises(target.TargetRefused):
            self.validate(report)
        # Only a validator unit fixture changes the evidence label.
        self.validate(report | {"evidence": "real-persistence"})
        return {r["id"]: r for r in report["results"]}, called

    def test_product_failure_skips_dependency_and_runs_independent_stale_case(self):
        rows, called = self.run_fixture("CIV-CONFLICT", functional.ProductFailure("disclosure text differs", {"page": 1}))
        self.assertEqual(rows["CIV-CONFLICT"]["failure_kind"], "product")
        self.assertEqual(rows["CIV-CONFLICT-APPROVAL"]["reason"], "prerequisite unsuccessful: CIV-CONFLICT")
        self.assertNotIn("CIV-CONFLICT-APPROVAL", called)
        self.assertEqual(rows["CIV-STALE-APPROVAL"]["outcome"], "pass")
        self.assertEqual(called[-3:], ["CIV-STALE-APPROVAL", "CIV-GREGORIAN-SKIP-INVALID", "CIV-GREGORIAN-ORDINAL-WEEKDAY"])

    def test_integrity_failure_does_not_run_later_independent_cases(self):
        rows, called = self.run_fixture("CIV-CONFLICT", AssertionError("unverified state"))
        self.assertEqual(rows["CIV-CONFLICT"]["failure_kind"], "boundary")
        self.assertEqual(rows["CIV-STALE-APPROVAL"]["reason"], "stopped after CIV-CONFLICT")
        self.assertEqual(called[-1], "CIV-CONFLICT")

    def test_silent_approval_preserves_proof_and_runs_independent_stale_case(self):
        proof = self.conflict_proof(delivered=False)
        rows, called = self.run_fixture("CIV-CONFLICT-APPROVAL", functional.ProductFailure("silent approval", proof))
        self.assertEqual(rows["CIV-CONFLICT-APPROVAL"]["proof"], proof)
        self.assertEqual(rows["CIV-STALE-APPROVAL"]["outcome"], "pass")
        self.assertIn("CIV-STALE-APPROVAL", called)

    def test_sql_mismatch_is_a_boundary_failure_with_a_sanitized_case_and_substep(self):
        before = {"proposal_preference": {}}
        after = {"proposal_preference": {"private-key-marker": {"epoch": "private-value-marker"}}}
        with self.assertRaises(oracle.SqlDeltaMismatch) as failure:
            oracle.smoke_delta(before, after, {}, substep="replacement-preview")
        rows, called = self.run_fixture("CIV-MODIFY-CANCEL", failure.exception)
        row = rows["CIV-MODIFY-CANCEL"]
        self.assertEqual(row["failure_kind"], "boundary")
        self.assertEqual(row["diagnostic"]["sql_delta"], {
            "case": "CIV-MODIFY-CANCEL", "substep": "replacement-preview", "kind": "insert-count",
            "table": "proposal_preference",
            "expected": {"insert": 0, "update": 0, "delete": 0},
            "observed": {"insert": 1, "update": 0, "delete": 0},
        })
        self.assertNotIn("private-", json.dumps(row))
        self.assertEqual(called[-1], "CIV-MODIFY-CANCEL")
        self.assertEqual(rows["CIV-PAUSE-RESUME"]["outcome"], "not-run")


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

    def test_sql_diagnostic_counts_deletions_and_updates_by_identity(self):
        before = {"proposal": {"first": {"state": "pending"}, "second": {"state": "active"}}}
        after = {"proposal": {"first": {"state": "cancelled"}, "third": {"state": "pending"}}}
        updates = {"proposal": {"first": {"state": "active"}}}
        with self.assertRaises(oracle.SqlDeltaMismatch) as failure:
            oracle.smoke_delta(before, after, {"proposal": 1}, updates, substep="replacement-confirm")
        self.assertEqual(failure.exception.evidence, {
            "substep": "replacement-confirm", "kind": "existing-rows", "table": "proposal",
            "expected": {"insert": 1, "update": 1, "delete": 0},
            "observed": {"insert": 1, "update": 1, "delete": 1},
        })
        with self.assertRaises(oracle.SqlDeltaMismatch) as equal_counts:
            oracle.smoke_delta(before, {"proposal": before["proposal"] | {"first": {"state": "cancelled"}}},
                               {}, updates, substep="replacement-confirm")
        report = equal_counts.exception.evidence
        self.assertEqual(report["expected"], report["observed"])
        self.assertEqual(report["kind"], "existing-rows")

    def test_sql_diagnostic_redacts_unlisted_names_and_fingerprint_values(self):
        before = {"unlisted-marker": "before-marker"}
        for after, kind in (({"unlisted-marker": "after-marker"}, "unlisted-fingerprint"), ({}, "table-inventory")):
            with self.subTest(kind=kind), self.assertRaises(oracle.SqlDeltaMismatch) as failure:
                oracle.smoke_delta(before, after, {}, substep="select-modify")
            evidence = failure.exception.evidence
            self.assertEqual(evidence["kind"], kind)
            self.assertIsNone(evidence["table"])
            self.assertIsNone(evidence["observed"])
            self.assertNotIn("marker", json.dumps(evidence))
            self.assertEqual(str(failure.exception), "SQL delta mismatch")

    def test_smoke_default_retains_its_assertion_type_and_message(self):
        with self.assertRaises(AssertionError) as failure:
            oracle.smoke_delta({"proposal": {}}, {"proposal": {"new": {}}}, {})
        self.assertIs(type(failure.exception), AssertionError)
        self.assertEqual(str(failure.exception), "unexpected new rows in proposal")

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


class ApprovalCaseTests(unittest.TestCase):
    def test_replacement_requires_exactly_its_own_preference_binding(self):
        starts = datetime(2026, 12, 13, 7, 45, tzinfo=IST)
        spec = functional.Schedule("UAT Changed", starts, duration=45, offsets=(0,))
        old_rule, new_rule = str(uuid4()), str(uuid4())
        target_rule = functional.Preview(old_rule, 41000, 5, "prior-ticket", spec)
        keys = ("proposal", "proposal_preference", "ui_change", "ui_call")
        before = {key: {} for key in keys}
        preference = {"proposal": new_rule, "epoch": "epoch", "revision": 0}
        after = {"proposal": {new_rule: {"id": new_rule, "request_id": 41001, "epoch": "epoch",
                    "state": "pending", "revision": 1, "title": spec.title, "frequency": "once",
                    "starts": starts.date().isoformat(), "at_time": "07:45:00", "duration_minutes": 45, "offsets": [0]}},
                 "proposal_preference": {new_rule: preference},
                 "ui_change": {new_rule: {"proposal": new_rule, "target": old_rule, "revision": 1,
                                          "action": "replace", "outcome": None}},
                 "ui_call": {"ticket": {"id": "ticket", "epoch": "epoch", "chat": 101, "message": 6,
                            "state": "received", "method": "sendMessage", "proposal": new_rule, "reply_update": None}}}
        suite = object.__new__(functional.CivilFunctional)
        suite.h = SimpleNamespace(epoch="epoch", owner=101)
        suite.exchange = Mock(return_value=(41001, 6, {"text": "Replace with UAT Changed",
            "reply_markup": {"inline_keyboard": [[{"callback_data": f"confirm/{new_rule}"},
                                                   {"callback_data": f"cancel/{new_rule}"}]]}}))
        suite.same_database_day = Mock()
        suite.snapshot = Mock(return_value=after)
        suite.state = before
        draft = suite.draft("fixture", spec, target_rule=target_rule, action="replace")
        self.assertEqual(draft.rule, new_rule)
        for rows in ({}, {old_rule: preference | {"proposal": old_rule}},
                     {new_rule: preference | {"revision": 1}}):
            suite.state = before
            suite.snapshot.return_value = after | {"proposal_preference": rows}
            with self.subTest(rows=rows), self.assertRaises(AssertionError):
                suite.draft("fixture", spec, target_rule=target_rule, action="replace")

    def test_wrong_origin_cannot_advance_either_journal_witness(self):
        for changed in (({"sequence": 3}, {"sequence": 2}), ({"sequence": 2}, {"sequence": 3}),
                        ({"sequence": 3}, {"sequence": 3})):
            suite = object.__new__(functional.CivilFunctional)
            suite.conflict = (Mock(), {"id": "offer"})
            suite.h = SimpleNamespace(journal=SimpleNamespace(head={"sequence": 2}), tip=Mock())
            suite.h.tip.read.side_effect = ({"sequence": 2}, changed[1])
            suite.read_reply = Mock(return_value=(7, {}))
            suite.delta = Mock(return_value={})
            suite.receipt = Mock()

            def wrong_origin(*args, **kwargs):
                suite.h.journal.head = changed[0]
                return 41801, 8, {"text": "That review is unavailable"}

            suite.exchange = Mock(side_effect=wrong_origin)
            with self.subTest(changed=changed), self.assertRaisesRegex(AssertionError, "journal"):
                suite.conflict_approval()
            suite.exchange.assert_called_once_with(("sendMessage",), data="approve|offer|1", origin=7)

    def conflict_approval_fixture(self, *, text=None, receipt_origin=7):
        suite = object.__new__(functional.CivilFunctional)
        starts = datetime(2026, 12, 13, 20, tzinfo=IST)
        suite.last_day = starts.date()
        spec = functional.Schedule("UAT Conflict", starts, duration=30, offsets=())
        draft = functional.Preview("proposal", 41001, 7, "preview-ticket", spec)
        suite.conflict = (draft, {"id": "offer", "digest": "digest"})
        suite.read_reply = Mock(return_value=(8, {}))
        receipt_sha = sha256(b"override-v2:preview-ticket:101:7:offer:digest").hexdigest()
        binding = {"object": {"proposal_id": "proposal", "decision": "accept", "revision": 1},
                   "evidence": {"request_id": 41001, "receipt_sha256": receipt_sha}}
        intent = {"operation": "approval", "event": "approval_consumption", "epoch": "epoch",
                  "binding_text": json.dumps(binding)}
        edit = {"id": "edit-ticket", "epoch": "epoch", "proposal": "proposal", "method": "editMessageText",
                "state": "reserved", "chat": None, "message": None, "reply_update": None}
        if text is not None:
            edit.update(state="received", chat=101, message=receipt_origin)
        rows = {"ui_call": [edit], "occurrence": [{"id": 9, "starts": starts.isoformat(),
                 "ends": (starts + timedelta(minutes=30)).isoformat(), "rule": "proposal", "enabled": True,
                 "generation": 1, "override_offer": "offer", "duration_minutes": 30}], "slot": [],
                "journal_intent": [intent], "journal_operation": [{"operation": "approval", "outcome": "active"}]}
        suite.delta = Mock(side_effect=({"ui_call": [{"id": "rejection-ticket", "epoch": "epoch",
            "chat": 101, "message": 9, "state": "received", "method": "sendMessage",
            "proposal": None, "reply_update": 41002}]}, rows, {}))
        suite.state = {"journal_intent": {}}
        suite.snapshot = Mock(return_value={"journal_intent": {"approval": intent},
                                           "override_offer": {"offer": {"consumed_xid": "44"}},
                                           "override_pair": {("offer", 1): {"new_occurrence": 9}}})
        journal = SimpleNamespace(head={"sequence": 2}, operation=Mock(return_value=(binding, {"phase": "commit"})))
        suite.h = SimpleNamespace(owner=101, epoch="epoch", journal=journal, recorder=SimpleNamespace(calls=[]),
                                  tip=SimpleNamespace(read=lambda: journal.head))

        def exchange(methods, *, data, origin):
            if origin == 8:
                return 41002, 9, {"text": "That review is unavailable"}
            if methods is None:
                journal.head = {"sequence": 4}
                if text is not None:
                    suite.h.recorder.calls.append("editMessageText")
                    return 41003, 7, {"text": text, "reply_markup": {"inline_keyboard": []}}
                return 41003, 7, {}
            return 41004, 7, {}

        suite.exchange = Mock(side_effect=exchange)
        return suite

    def test_conflict_case_keeps_committed_evidence_when_no_edit_is_delivered(self):
        suite = self.conflict_approval_fixture()
        with self.assertRaisesRegex(functional.ProductFailure, "was silent") as failure:
            suite.conflict_approval()
        proof = failure.exception.proof
        self.assertEqual((proof["database_decision"], proof["journal_phase"], proof["ui_edit_state"]),
                         ("active", "commit", "reserved"))
        self.assertEqual((proof["approval_response"], proof["occurrences"], proof["journal_operation"]),
                         ([], [9], "approval"))
        suite.delta.assert_called_with({}, substep="conflict-replay")

    def test_conflict_case_requires_acknowledgement_text_and_received_edit_on_the_final_page(self):
        text = ("Confirmed · UAT Conflict\nSun, 13 Dec 2026, 8:00 PM to 8:30 PM (IST) · 30 min\n"
                "Saved at the same time as the overlapping dates you reviewed.")
        suite = self.conflict_approval_fixture(text=text)
        proof = suite.conflict_approval()
        self.assertEqual((proof["ui_edit"], proof["ui_edit_state"], proof["ui_edit_message"],
                          proof["acknowledgement_matches"]), ("edit-ticket", "received", 7, True))
        suite.delta.assert_called_with({}, substep="conflict-replay")

        suite = self.conflict_approval_fixture(text="Unrelated edit")
        with self.assertRaisesRegex(functional.ProductFailure, "did not acknowledge") as failure:
            suite.conflict_approval()
        self.assertFalse(failure.exception.proof["acknowledgement_matches"])
        suite.delta.assert_called_with({}, substep="conflict-replay")

        suite = self.conflict_approval_fixture(text=text, receipt_origin=9)
        with self.assertRaises(AssertionError):
            suite.conflict_approval()

    def test_stale_approval_expires_only_the_older_preview(self):
        suite = object.__new__(functional.CivilFunctional)
        suite.day = datetime(2026, 12, 13).date()
        spec = functional.Schedule("UAT Superseded", suite.local_start(10, 45), offsets=(0,))
        original = functional.Preview("original", 41001, 1, "original-ticket", spec)
        stale = functional.Preview("stale", 41002, 2, "stale-ticket", spec)
        winner = functional.Preview("winner", 41003, 3, "winner-ticket", spec)
        suite.draft = Mock(side_effect=(original, stale, winner))
        suite.approve = Mock(side_effect=({"rule": "original"}, {"target": "original"}))
        clock = suite.local_start(11)
        suite.h = Mock()
        suite.h.admin.execute.return_value.fetchone.return_value = (clock,)
        suite.state = {"ui_change": {"stale": {"revision": 1}},
                       "proposal": {"original": {"state": "cancelled", "revision": 2},
                                    "stale": {"state": "pending", "revision": 1,
                                              "expires": (clock + timedelta(minutes=15)).isoformat()}}}
        suite.journal_heads = Mock(return_value=({"sequence": 4}, {"sequence": 4}))
        suite.exchange = Mock(return_value=(41005, 2, {
            "text": "Preview expired · UAT Superseded\nTry again.", "reply_markup": {}}))
        rows = {"journal_operation": [{"operation": "expired-operation"}]}
        suite.delta = Mock(return_value=rows)
        suite.receipt = Mock(return_value="edit-ticket")
        suite.journal = Mock()
        proof = suite.stale_approval()
        suite.approve.assert_called_with(winner, previous=original, previous_proof={"rule": "original"}, outcome="removed")
        suite.exchange.assert_called_once_with(("editMessageText",), data="confirm/stale", origin=2)
        suite.delta.assert_called_once_with({"ui_call": 1, "journal_intent": 1, "journal_operation": 1},
                                           {"proposal": {"stale": {"state": "expired"}},
                                            "ui_change": {"stale": {"outcome": "expired"}}},
                                           substep="stale-cancel-confirm")
        suite.journal.assert_called_once_with(rows, "stale", 2, "stale-ticket", 41002, "expired", 6)
        self.assertEqual(proof["journal_operation"], "expired-operation")


@unittest.skipUnless(find_spec("httpx"), "pinned httpx is required for the released dispatcher fixture")
class ReleasedDispatcherTests(unittest.TestCase):
    def test_real_replacement_route_binds_preferences_but_direct_cancel_does_not(self):
        from test_m2_context_safe import make_review, say

        at = datetime(2026, 12, 12, 19, tzinfo=IST)
        original, proposal, ticket = uuid4(), uuid4(), uuid4()
        review = make_review()
        del review.reserve_preview
        del review.apply_civil_preferences
        review.rule_edit = (at.timestamp() + 300, original, 1)
        preview_row = Mock()
        preview_row.fetchone.return_value = (proposal, ticket, "UAT Original")
        preview_row.fetchall.return_value = []
        review.conn.execute.return_value = preview_row
        review.conn.transaction.side_effect = nullcontext
        snap = PreferenceSnapshot(owner_scope="101", revision=0, settings={})
        with patch("dincharya.preference_review.load_preferences", return_value=snap):
            self.assertEqual(say(review, "Replace with Schedule UAT Changed tomorrow at 07:45 for 45 minutes; at start",
                                 update_id=41001, now=at), "preview")
        statements = [call.args for call in review.conn.execute.call_args_list]
        change = next(args for sql, args in statements if "beta.ui_change_revision_v2(" in sql)
        self.assertEqual(change[:6], (101, 102, 41001, original, 1, "replace"))
        self.assertIn(("SELECT beta.ui_bind_preferences(%s,%s,%s,%s,%s)", (101, 102, 41001, proposal, 0)), statements)
        review.conn.execute.reset_mock()
        self.assertEqual(say(review, f"/cancel {original}", update_id=41002, now=at), "preview")
        statements = [call.args for call in review.conn.execute.call_args_list]
        self.assertEqual(len(statements), 1)
        self.assertIn("beta.ui_change_draft(", statements[0][0])
        self.assertEqual(statements[0][1][:5], (101, 102, 41002, original, "cancel"))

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

    def conflict_callback_fixture(self, status="active", method="editMessageText", *, has_ticket=True):
        from dincharya.personal_recorded import dispatch_recorded
        from test_m2_context_safe import make_review

        review = make_review()
        review.key = "s" * 32
        del review.emit
        recorder = Recorder(review.owner, review.bot)
        page = recorder("sendMessage", {"chat_id": review.owner, "text": "Disclosed conflict"})["result"]
        review.record = Mock(side_effect=recorder)
        offer_id = str(uuid4())
        ticket = uuid4() if has_ticket else None
        start = datetime(2026, 12, 13, 20, tzinfo=IST)
        offer = SimpleNamespace(consumed=False, page_count=1, spans=(), page_message_ids={1: page["message_id"]})
        gateway = review.series_conflicts = Mock()
        gateway.repo.get_offer.return_value = offer

        def commit(*args, **kwargs):
            offer.consumed = True
            return status, method, ticket, "UAT Conflict", start.date(), start.time(), 30

        gateway.handle_approval.side_effect = commit
        settlement = Mock()
        settlement.fetchone.return_value = (True,)
        replay = Mock()
        replay.fetchone.return_value = (status,)

        def execute(sql, params):
            if sql == "SELECT beta.ui_finish(%s,%s,%s,%s,%s)":
                return settlement
            if sql == "SELECT status FROM beta.journal_replay_override(%s,%s,%s,%s,true)":
                return replay
            self.fail(f"Unexpected SQL: {sql}")

        review.conn.execute.side_effect = execute
        query = {"id": "synthetic-callback", "data": f"approve|{offer_id}|1",
                 "from": {"id": review.owner, "is_bot": False}, "message": page}

        def invoke(update_id=41001, *, message=page):
            now = datetime(2026, 12, 12, 19, tzinfo=IST)
            update = {"update_id": update_id, "callback_query": {**query, "message": message}}
            return dispatch_recorded(review, update, now)

        return SimpleNamespace(review=review, offer=offer, offer_id=offer_id, page=page, ticket=ticket,
                               settlement=settlement, invoke=invoke)

    def assert_conflict_replay_is_read_only(self, fixture, status="active"):
        review, page = fixture.review, fixture.page
        review.conn.execute.reset_mock()
        review.record.reset_mock()
        self.assertEqual(fixture.invoke(41002, message={**page, "message_id": 9}), "denied")
        review.conn.execute.assert_not_called()
        self.assertEqual(fixture.invoke(), status)  # Exact update replay, then a fresh callback on the same page.
        self.assertEqual(fixture.invoke(41003), status)
        self.assertEqual([call.args for call in review.conn.execute.call_args_list], [
            ("SELECT status FROM beta.journal_replay_override(%s,%s,%s,%s,true)",
             (101, 102, fixture.offer_id, page["message_id"]))] * 2)
        review.series_conflicts.handle_approval.assert_called_once()
        review.record.assert_not_called()
        review.reply.assert_not_called()

    def test_committed_conflict_tuple_edits_final_page_and_settles_its_ticket(self):
        for status, heading in (("active", "Confirmed"), ("replaced", "Replacement confirmed")):
            with self.subTest(status=status):
                f = self.conflict_callback_fixture(status)
                self.assertEqual(f.invoke(), status)
                f.review.series_conflicts.handle_approval.assert_called_once_with(
                    f.review.series_conflicts.token_for.return_value, callback_message_id=f.page["message_id"],
                    spans=(), request_id=41001, now=datetime(2026, 12, 12, 19, tzinfo=IST),
                    owner_id=101, bot_id=102, origin="chat:101")
                f.review.record.assert_called_once_with("editMessageText", {
                    "chat_id": 101, "message_id": f.page["message_id"], "reply_markup": {"inline_keyboard": []},
                    "text": f"{heading} · UAT Conflict\nSun, 13 Dec 2026, 8:00 PM to 8:30 PM (IST) · 30 min"
                            "\nSaved at the same time as the overlapping dates you reviewed.",
                })
                f.review.conn.execute.assert_called_once_with("SELECT beta.ui_finish(%s,%s,%s,%s,%s)",
                                                              (101, 102, f.ticket, True, f.page["message_id"]))
                self.assert_conflict_replay_is_read_only(f, status)

    def test_conflict_edit_transport_failure_keeps_commit_and_fences_replay(self):
        f = self.conflict_callback_fixture()
        f.review.record.side_effect = TimeoutError("edit outcome unknown")
        f.settlement.fetchone.return_value = (False,)
        with self.assertRaisesRegex(Unconfirmed, "requires inspection"):
            f.invoke()
        f.review.record.assert_called_once()
        f.review.conn.execute.assert_called_once_with("SELECT beta.ui_finish(%s,%s,%s,%s,%s)",
                                                      (101, 102, f.ticket, False, None))
        self.assertTrue(f.offer.consumed)
        self.assert_conflict_replay_is_read_only(f)

    def test_conflict_edit_ambiguous_receipt_is_not_accepted_or_replayed(self):
        for mismatch in ({"message_id": 9}, {"from": {"id": 999, "is_bot": True}}, {"text": "unrelated"},
                         {"reply_markup": {"inline_keyboard": [[{"text": "Approve"}]]}}):
            with self.subTest(mismatch=mismatch):
                f = self.conflict_callback_fixture()
                record = f.review.record.side_effect

                def ambiguous(method, body):
                    result = record(method, body)["result"]
                    return {"ok": True, "result": {**result, **mismatch}}

                f.review.record.side_effect = ambiguous
                f.settlement.fetchone.return_value = (False,)
                with self.assertRaisesRegex(Unconfirmed, "UI operation requires inspection"):
                    f.invoke()
                f.review.conn.execute.assert_called_once_with("SELECT beta.ui_finish(%s,%s,%s,%s,%s)",
                                                              (101, 102, f.ticket, False, None))
                f.review.record.assert_called_once()
                self.assert_conflict_replay_is_read_only(f)

    def test_conflict_edit_positive_transport_with_unknown_database_settlement_is_not_replayed(self):
        f = self.conflict_callback_fixture()
        f.settlement.fetchone.side_effect = ConnectionError("settlement outcome unknown")
        with self.assertRaisesRegex(ConnectionError, "settlement outcome unknown"):
            f.invoke()
        f.review.record.assert_called_once()
        f.review.conn.execute.assert_called_once_with("SELECT beta.ui_finish(%s,%s,%s,%s,%s)",
                                                      (101, 102, f.ticket, True, f.page["message_id"]))
        self.assert_conflict_replay_is_read_only(f)

    def test_committed_conflict_without_the_expected_edit_reservation_fails_closed(self):
        for method, has_ticket in (("answerCallbackQuery", True), ("editMessageText", False)):
            with self.subTest(method=method, has_ticket=has_ticket):
                f = self.conflict_callback_fixture(method=method, has_ticket=has_ticket)
                with self.assertRaisesRegex(RuntimeError, "Conflict approval edit requires inspection"):
                    f.invoke()
                f.review.record.assert_not_called()
                f.review.conn.execute.assert_not_called()
                self.assert_conflict_replay_is_read_only(f)



if __name__ == "__main__":
    unittest.main()
