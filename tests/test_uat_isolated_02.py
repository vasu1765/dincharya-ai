"""UAT-ISOLATED-02 offline tests: one concrete reproduction per Gate A / Gate B finding (1-7), PgHarness control flow,
owner commands, calendar readiness and the exact owner PAN inputs. Fake evidence is always labelled."""
import contextlib
import dataclasses
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest import mock
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from tools.uat.isolated import calendar_assets, environment, lifecycle, native_smoke, oracle, pan, pgharness, report, runner  # noqa: E402
from tools.uat.isolated import target as tgt  # noqa: E402
from tools.uat.isolated import __main__ as cli  # noqa: E402
from tools.uat.isolated.telegram import logic  # noqa: E402
from uat_isolated_fakes import CID, SYSID, FakeDocker, FakeHarness, Stat, socket_lstat  # noqa: E402

CAND = "a" * 40


class Env(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="uatbase-"))
        self.addCleanup(__import__("shutil").rmtree, self.base, True)
        self.nonce = "0123456789abcdef01234567"
        self.root = self.base / f"uat-isolated-{self.nonce}"
        self.root.mkdir(mode=0o700)
        self.t = tgt.Target.create(self.root, self.nonce, env={"PATH": "/usr/bin"}, allowed_base=self.base,
                                   home=self.base / "h").prepare_directories()
        self.plan = environment.build_plan()
        self.env = {environment.ALLOW_ENV: "disposable-only", environment.GATE_ENV: environment.approval_digest(self.plan, CAND)}

    def go(self, **flags):
        fake = FakeDocker(self.t, CAND, **flags)
        code, info = environment.execute(self.plan, self.env, self.t, fake, candidate=CAND, lstat=flags.pop("lstat", socket_lstat))
        return code, info, fake


class Finding1FailOpenBinding(Env):
    def test_correct_run_binds_every_operation_to_the_observed_container_id(self):
        code, info, fake = self.go()
        self.assertEqual(code, 0, info)
        name = f"dincharya-uat-isolated-{self.nonce}"
        started = next(i for i, (a, _) in enumerate(fake.calls) if a[:2] == ["docker", "run"] and "-d" in a)
        after = [a for a, _ in fake.calls[started + 2:] if a[0] == "docker" and a[1] in ("exec",)]
        self.assertTrue(after and all(CID in a and name not in a for a in after))
        self.assertEqual(sum(1 for _, s in fake.calls if s is not None), 53)

    def refuse_with(self, **flags):
        code, info, fake = self.go(**flags)
        self.assertEqual(code, 1)
        self.assertFalse(any(s is not None for _, s in fake.calls), "migration bytes were sent after a failed observation")
        self.assertTrue(info["cleanup"]["clean"])
        return info

    def test_socket_mapping_must_be_the_test_root(self):
        self.refuse_with(socket_source=str(self.root / "other"))

    def test_network_ports_mounts_privilege_label_and_compose_are_observed(self):
        for flags in (dict(network="host"), dict(ports={"5432/tcp": [{"HostPort": "5432"}]}), dict(privileged=True),
                      dict(label="f" * 24), dict(extra_labels={"com.docker.compose.project": "dincharya-personal"}),
                      dict(extra_mounts=[{"Type": "bind", "Source": "/", "Destination": "/host", "RW": True}]),
                      dict(inspect_json_id="d" * 64)):
            with self.subTest(flags=flags):
                self.refuse_with(**flags)

    def test_identity_must_prove_a_fresh_cluster(self):
        for ident in ("dincharya_personal_candidate|%s|/var/run/postgresql|false|0" % SYSID,
                      "dincharya_personal_candidate|%s|/var/run/postgresql|true|2" % SYSID,
                      "dincharya_personal_candidate|%s|/tmp|true|0" % SYSID, "other|%s|/var/run/postgresql|true|0" % SYSID):
            with self.subTest(ident=ident):
                self.refuse_with(identity=ident)

    def test_socket_must_be_a_real_socket(self):
        for mode in (stat.S_IFLNK, stat.S_IFREG):
            code, info, fake = self.go(lstat=lambda p, m=mode: Stat(m | 0o600))
            self.assertEqual(code, 1)

    def test_a_persisted_identity_file_is_never_an_observation(self):
        self.assertFalse(hasattr(environment, "load_identity"))
        environment.write_identity(self.t.bind_cluster(CID, SYSID))
        hint = environment.read_identity_hint(self.root, self.nonce)
        self.assertEqual(hint["system_identifier"], SYSID)
        with self.assertRaises(tgt.TargetRefused):  # a hint cannot satisfy verify_observed on an unbound target
            tgt.verify_observed(self.t, {k: None for k in tgt.OBSERVED_KEYS})


class Finding2IdentityFile(Env):
    def test_symlinked_identity_file_is_never_opened_or_truncated(self):
        victim = self.base / "credentials-note.txt"
        victim.write_text("secret-ish")
        link = self.t.state_dir / environment.IDENTITY_FILE
        link.symlink_to(victim)
        with self.assertRaises(tgt.TargetRefused):
            environment.write_identity(self.t.bind_cluster(CID, SYSID))
        self.assertEqual(victim.read_text(), "secret-ish")
        with mock.patch.object(Path, "read_text") as read, self.assertRaises(OSError):
            environment.read_identity_hint(self.root, self.nonce)
        read.assert_not_called()

    def test_write_is_atomic_exclusive_and_owner_only(self):
        path = environment.write_identity(self.t.bind_cluster(CID, SYSID))
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual([p.name for p in self.t.state_dir.iterdir() if p.name.endswith(".tmp")], [])
        temp = self.t.state_dir / f".{environment.IDENTITY_FILE}.{os.getpid()}.tmp"
        temp.write_text("pre-existing")  # O_EXCL: an existing temp file is refused, not overwritten
        with self.assertRaises(FileExistsError):
            environment.write_identity(self.t.bind_cluster(CID, SYSID))
        self.assertEqual(temp.read_text(), "pre-existing")

    def test_state_directory_symlink_refused(self):
        real = self.root / "state"
        moved = self.root / "state-real"
        real.rename(moved)
        real.symlink_to(moved)
        with self.assertRaises(tgt.TargetRefused):
            environment.write_identity(self.t.bind_cluster(CID, SYSID))


class Finding3CleanupFalseSuccess(Env):
    def test_failed_final_inventory_is_a_failure(self):
        report = environment.cleanup(self.t, lambda argv, *, timeout, stdin=None: (1, ""))
        self.assertFalse(report["clean"])
        self.assertTrue(report["errors"])
        code, info, _ = self.go(inventory_rc=True)
        self.assertEqual(code, 1)
        self.assertFalse(info["cleanup"]["clean"])

    def test_removal_failure_is_a_failure(self):
        code, info, _ = self.go(rm_rc=True)
        self.assertEqual(code, 1)
        self.assertFalse(info["cleanup"]["clean"])

    def test_unowned_or_uninspectable_resources_are_never_removed(self):
        removed, calls = [], []

        def run(argv, *, timeout, stdin=None):
            calls.append(argv)
            if argv[:3] == ["docker", "container", "ls"]:
                return 0, "own foreign broken"
            if argv[:2] == ["docker", "inspect"]:
                return {"own": (0, self.nonce), "foreign": (0, "f" * 24), "broken": (1, "")}[argv[-1]]
            if argv[:2] == ["docker", "rm"]:
                removed.append(argv[-1])
            return 0, ""
        rep = environment.cleanup(self.t, run)
        self.assertEqual(removed, ["own"])
        self.assertIn(("container", "foreign"), rep["skipped_foreign"])
        self.assertIn(("container", "broken"), rep["skipped_foreign"])
        self.assertTrue(rep["errors"])


class Finding4DigestBypass(Env):
    def test_same_bytes_are_hashed_and_executed(self):
        code, info, fake = self.go()
        sent = [s for _, s in fake.calls if s is not None]
        pins = {d for steps in self.plan["steps"] for d in [steps.get("stdin_sha256")] if d}
        self.assertEqual({environment.sha256(s) for s in sent}, pins)

    def test_each_migration_file_is_read_exactly_once(self):
        reads = []
        real = Path.read_bytes

        def counting(self_):
            reads.append(self_.name)
            return real(self_)
        with mock.patch.object(Path, "read_bytes", counting):
            self.go()
        sql = [n for n in reads if n.endswith(".sql") and n[0] in "0e"]
        self.assertEqual(len(sql), len(set(sql)))

    def test_bytes_that_differ_from_the_pin_are_not_executed(self):
        real = Path.read_bytes
        with mock.patch.object(Path, "read_bytes", lambda s: b"tampered" if s.name.startswith("e0034_03") else real(s)):
            code, info, fake = self.go()
        self.assertEqual(code, 1)
        self.assertNotIn(b"tampered", [s for _, s in fake.calls])


class Finding5Coverage(unittest.TestCase):
    def test_a_run_cannot_redefine_its_own_scope(self):
        one = {"id": "READ-001", "outcome": "pass", "reason": "", "seconds": 0.0, "classification": "X", "evidence": "x"}
        fake = {"selection": "full", "persistence": "offline", "limit": 1, "include_regression": False,
                "catalogue_results": [one], "regression_results": [], "results": [one]}
        for mode in ("milestone", "functional", "smoke"):
            self.assertFalse(report.build(fake, mode)["coverage"]["complete"], mode)
        with mock.patch.object(runner, "run", return_value=fake), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["milestone"]), 1)

    def test_inventory_is_pinned_and_independent_of_the_catalogues(self):
        self.assertEqual(runner.inventory(), runner.build_inventory())
        with mock.patch.object(runner, "INVENTORY_SHA256", "0" * 64), self.assertRaises(ValueError):
            runner.manifest("milestone")
        cases = runner.cat.load(runner.CATALOGUES["full"])
        out = {"selection": "full", "limit": None, "include_regression": True, "persistence": "offline",
               "results": [{"id": c["id"], "outcome": "pass"} for c in cases[1:]], "catalogue_results": [], "regression_results": []}
        cov = report.coverage_for(out, "milestone")
        self.assertIn(cases[0]["id"], cov["missing"])  # a dropped catalogue case is detected from the pinned inventory
        self.assertFalse(cov["complete"])

    def test_blocked_and_missing_never_count_as_met(self):
        acc = runner.accounting([{"id": "a", "outcome": "blocked"}, {"id": "b", "outcome": "not-run"}, {"id": "c", "outcome": "pass"}])
        self.assertEqual((acc["met"], acc["not_met"]), (1, 2))


class Finding6Lifecycle(unittest.TestCase):
    def run_all(self, scenarios=lifecycle.SCENARIOS, **defects):
        return {r["id"][len("LIFECYCLE-"):]: r for r in lifecycle.run(FakeHarness(**defects), 1.0, 2.0, scenarios)}

    def test_correct_fake_passes_but_is_labelled_fake_evidence(self):
        out = self.run_all()
        self.assertTrue(all(r["outcome"] == "pass" for r in out.values()), {k: v["reason"] for k, v in out.items()})
        self.assertEqual({r["evidence"] for r in out.values()}, {"fake-harness"})
        smoke = self.run_all(lifecycle.SMOKE_SCENARIOS)
        self.assertEqual(list(smoke), list(lifecycle.SMOKE_SCENARIOS))
        self.assertTrue(all(r["outcome"] == "pass" for r in smoke.values()))

    def test_unrelated_modify_response_fails(self):
        self.assertEqual(self.run_all(modify_prompt="unrelated response")["modify-exact"]["outcome"], "fail")

    def test_same_slot_delivered_twice_with_different_message_ids_fails(self):
        r = self.run_all(duplicate_slot=True)["reminder-delivery-no-duplicate"]
        self.assertEqual(r["outcome"], "fail")
        self.assertIn("slot", r["reason"])

    def test_other_defects_are_detected(self):
        for defect, scenario in (("preview_mutates", "preview-no-mutation"), ("accept_any", "wrong-uuid-rejected"),
                                 ("stale_ok", "stale-proposal-rejected"), ("residue", "cleanup-verified"),
                                 ("pause_wrong_rule", "pause-resume")):
            with self.subTest(defect=defect):
                self.assertEqual(self.run_all(**{defect: True})[scenario]["outcome"], "fail")

    def test_missing_clock_is_blocked_never_pass(self):
        self.assertEqual(self.run_all(blocked_clock=True)["reminder-delivery-no-duplicate"]["outcome"], "blocked")

    def test_pgharness_is_distinct_real_evidence_and_blocks_reminders(self):
        self.assertEqual(pgharness.PgHarness.evidence, "real-persistence")
        self.assertNotEqual(pgharness.PgHarness.evidence, FakeHarness.evidence)
        h = pgharness.PgHarness("/var/run/postgresql", 1, 2, "d", "s", connect=lambda role=None: None)
        with self.assertRaises(lifecycle.HarnessBlocked):
            h.deliver_due(1.0)

    def test_pgharness_identity_proof_and_fresh_requirement(self):
        good = ("dincharya_personal_candidate", SYSID, True, "/var/run/postgresql", 170011)
        self.assertTrue(pgharness.check_identity(good, "dincharya_personal_candidate", SYSID))
        for bad in (good[:1] + ("7000000000000000002",) + good[2:], good[:2] + (False,) + good[3:], good[:3] + ("/tmp", 170011),
                    good[:4] + (160000,), ("other",) + good[1:]):
            with self.subTest(bad=bad), self.assertRaises(pgharness.IdentityMismatch):
                pgharness.check_identity(bad, "dincharya_personal_candidate", SYSID)

        class Conn:
            def __init__(self, rows): self.rows = rows
            def execute(self, statement, params=None):
                return mock.Mock(fetchone=lambda: self.rows.pop(0))
        stale = Conn([good, (True,)])  # authority/proposal rows already exist: not fresh
        h = pgharness.PgHarness("/s", 1, 2, "dincharya_personal_candidate", SYSID, connect=lambda role=None: stale)
        with self.assertRaises(pgharness.IdentityMismatch):
            h.bind()

    def test_native_smoke_reports_blocked_and_fail_honestly(self):
        args = mock.Mock(owner_id=1, bot_id=2, expect_database="d", expect_system_identifier="s", nonce="n")

        class Blocked:
            def __init__(self, *a): pass
            def bind(self): raise lifecycle.HarnessBlocked("journal runtime not bindable")
            def close(self): pass

        class Mismatch(Blocked):
            def bind(self): raise pgharness.IdentityMismatch("wrong cluster")
        self.assertEqual(native_smoke.run_smoke(args, Blocked)["results"][0]["outcome"], "blocked")
        self.assertEqual(native_smoke.run_smoke(args, Mismatch)["results"][0]["outcome"], "fail")

    def test_oracle_preview_only_rule(self):
        base = {"proposals": [], "occurrences": [], "slots": [], "operations": [[0]]}
        oracle.assert_preview_only(base, dict(base, proposals=[["p", "pending"]]))
        for bad in (dict(base, proposals=[["p", "active"]]), dict(base, slots=[[1]]), dict(base, occurrences=[[1]])):
            with self.assertRaises(AssertionError):
                oracle.assert_preview_only(base, bad)


class Finding7TelegramPair(unittest.TestCase):
    def setUp(self):
        self.u = str(uuid4())
        self.c = logic.Correlator(1, 9)
        self.c.send(1, 100, 5.0, "preview", "2027-12-01", "09:00")

    def upd(self, buttons, **kw):
        return {"chat_id": 1, "from_id": 9, "is_bot": True, "message_id": 101, "reply_to": 100, "date": 6.0,
                "text": "Rent on 01 December 2027 at 09:00 IST", "buttons": buttons, **kw}

    def test_unrelated_reply_with_only_cancel_never_resolves(self):
        self.assertIsNone(self.c.receive(self.upd([f"cancel/{self.u}"]), 6.5))
        self.assertEqual(self.c.turns[1].state, "awaiting")

    def test_pair_must_be_exact_and_bound_to_one_proposal(self):
        for buttons in ([f"confirm/{self.u}"], [f"confirm/{self.u}", f"cancel/{uuid4()}"], [f"confirm/{self.u}", f"confirm/{self.u}"],
                        [f"confirm/{self.u}", f"cancel/{self.u}", f"cancel/{self.u}"], [f"confirm/{self.u}", f"cancel/{str(self.u).upper()}"],
                        [f"confirm/{self.u}", "cancel/x"], []):
            with self.subTest(buttons=buttons):
                self.assertIsNone(self.c.receive(self.upd(buttons), 6.5))

    def test_reply_dated_after_receipt_is_rejected(self):
        self.assertIsNone(self.c.receive(self.upd([f"confirm/{self.u}", f"cancel/{self.u}"], date=9.0), 6.5))

    def test_exact_pair_resolves_and_binds_the_proposal_and_time(self):
        turn = self.c.receive(self.upd([f"confirm/{self.u}", f"cancel/{self.u}"]), 6.5)
        self.assertTrue(turn.matches_expected)
        self.assertEqual(turn.proposal, self.u)
        self.assertTrue(logic.callback_matches(f"confirm/{self.u}", "confirm", turn.proposal))
        self.assertFalse(logic.callback_matches(f"confirm/{uuid4()}", "confirm", turn.proposal))

    def test_wrong_time_resolves_but_does_not_match(self):
        turn = self.c.receive(self.upd([f"confirm/{self.u}", f"cancel/{self.u}"], text="Rent on 01 December 2027 at 09:00 PM"), 6.5)
        self.assertFalse(turn.matches_expected)


class OwnerCommandsAndPlan(Env):
    def test_native_smoke_refuses_without_the_approved_digest(self):
        for env in ({}, {environment.ALLOW_ENV: "disposable-only"},
                    {environment.ALLOW_ENV: "disposable-only", environment.GATE_ENV: "0" * 64},
                    {environment.GATE_ENV: environment.approval_digest(self.plan, CAND)}):
            with mock.patch.dict(os.environ, env, clear=True), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(cli.main(["native-smoke", "--candidate", CAND]), 64)
        with mock.patch.dict(os.environ, self.env, clear=True), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(["native-smoke", "--candidate", "b" * 40, "--plan-mode", "functional"]), 64)
            self.assertEqual(cli.main(["native-smoke", "--candidate", "b" * 40]), 64)  # digest was for another candidate

    def test_approval_digest_binds_the_candidate_and_plan(self):
        other = environment.approval_digest(self.plan, "b" * 40)
        self.assertNotEqual(other, self.env[environment.GATE_ENV])
        with self.assertRaises(tgt.TargetRefused):
            environment.approval_digest(self.plan, "main")
        changed = json.loads(environment.canonical(self.plan))
        changed["bounds"]["memory"] = "8g"
        self.assertNotEqual(environment.approval_digest(changed, CAND), self.env[environment.GATE_ENV])

    def test_plan_pins_bounds_and_launcher_pattern(self):
        steps = {s["id"]: s for s in self.plan["steps"]}
        self.assertEqual(steps["daemon-check"]["expect_stdout"], "44c1ef83-c50e-4ecc-8f19-4b112bc40f29")
        self.assertIn("44c1ef83-c50e-4ecc-8f19-4b112bc40f29", (ROOT / "tests/native_fresh_recovery.sh").read_text())
        harness = steps["harness-smoke"]["argv"]
        for needle in ("--network", "--pull", "--read-only", "--cap-drop", "no-new-privileges", "--memory", "--pids-limit", "--label"):
            self.assertIn(needle, harness)
        self.assertIn("type=bind,src={REPO},dst=/repo,readonly", harness)
        self.assertNotIn("-p", harness)
        self.assertEqual(self.plan["ports"], "none")
        self.assertEqual(self.plan["candidate"], environment.CAND_T)
        self.assertLessEqual(self.plan["bounds"]["total_runtime_s"], 900)

    def test_functional_plan_is_a_draft(self):
        draft = environment.build_plan(mode="functional")
        self.assertNotEqual(environment.plan_digest(draft), environment.plan_digest(self.plan))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            cli.main(["plan", "--plan-mode", "functional", "--candidate", CAND])
        self.assertIn("DRAFT", out.getvalue())

    def test_rendered_digest_is_target_bound(self):
        self.assertNotEqual(environment.rendered_digest(self.plan, self.t, ROOT, CAND),
                            environment.rendered_digest(self.plan, self.t, ROOT, "b" * 40))


class CalendarAndPan(unittest.TestCase):
    def test_calendar_assets_status_blocks_pan_success(self):
        s = calendar_assets.status()
        self.assertEqual(s["pin_count"], 7)
        self.assertEqual(len(s["pins"]["wheels"]), 6)
        self.assertFalse(s["assets_available"])
        self.assertIn("BLOCKED", s["pan_success"])
        self.assertEqual(s["windows"]["forecast-2027"]["file_hashes"], 120)

    def test_owner_inputs_and_real_outcomes(self):
        results = {r["id"]: r for r in pan.run_all()}
        self.assertEqual(results["PAN-14-OWNER-TURN1"]["outcome"], "blocked")
        self.assertEqual(results["PAN-14-NEXT-QUALIFIED"]["outcome"], "blocked")
        for convention in ("PURNIMANTA", "AMANTA"):
            for paksha in ("SHUKLA", "KRISHNA"):
                self.assertEqual(results[f"PAN-15-{paksha}-{convention}-FOLLOWUP"]["outcome"], "pass")
                self.assertEqual(results[f"PAN-15-{paksha}-{convention}-COMBINED"]["outcome"], "fail")  # product behaviour, recorded
        self.assertEqual(results["PAN-15-OWNER-EKADASHI-FOLLOWUP"]["outcome"], "pass")
        self.assertEqual(results["PAN-15-PROFILE-SELECTION-AMANTA"]["outcome"], "blocked")
        texts = " ".join(t for c in pan.load() for t in c.get("turns", []))
        self.assertIn("Schedule UAT-M Yoga every Shukla Ekadashi at 6 AM for 1 hour", texts)
        self.assertIn("automatic future occurrences", texts)

    def test_conversation_check_is_not_tautological(self):
        case = dict(next(c for c in pan.load() if c["id"] == "PAN-15-SHUKLA-PURNIMANTA-FOLLOWUP"))
        case["expect"] = dict(case["expect"], paksha="krishna")
        self.assertEqual(pan.run_case(case)["outcome"], "fail")


if __name__ == "__main__":
    unittest.main()
