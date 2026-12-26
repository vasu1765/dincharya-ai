"""UAT-ISOLATED-02 offline tests: one concrete reproduction per Gate A / Gate B finding (1-7), PgHarness control flow,
owner commands, calendar readiness and the exact owner PAN inputs. Fake evidence is always labelled."""
import contextlib
import dataclasses
import io
import json
import os
import shutil
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
from types import ModuleType, SimpleNamespace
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
from uat_isolated_fakes import APP_CID, CID, SYSID, FakeDocker, FakeHarness, Stat, socket_lstat  # noqa: E402

CAND = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()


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
        shutil.rmtree(self.root)
        self.root.mkdir(mode=0o700)
        self.t.prepare_directories()
        fake = FakeDocker(self.t, CAND, **flags)
        code, info = environment.execute(self.plan, self.env, self.t, fake, candidate=CAND, repo=ROOT,
                                         lstat=flags.get("lstat", socket_lstat), sleep=lambda _: None,
                                         deadline=flags.get("deadline"))
        return code, info, fake


class Finding1FailOpenBinding(Env):
    def test_correct_run_binds_every_operation_to_the_observed_container_id(self):
        code, info, fake = self.go()
        self.assertEqual(code, 0, info)
        name = f"dincharya-uat-isolated-{self.nonce}"
        started = next(i for i, (a, _) in enumerate(fake.calls) if a[:2] == ["docker", "create"])
        after = [a for a, _ in fake.calls[started + 2:] if a[0] == "docker" and a[1] in ("exec",)]
        self.assertTrue(after and all((CID in a or APP_CID in a) and name not in a for a in after))
        self.assertEqual(sum(1 for _, s in fake.calls if s is not None), 53)

    def refuse_with(self, **flags):
        code, info, fake = self.go(**flags)
        self.assertEqual(code, 1)
        self.assertFalse(any(s is not None for _, s in fake.calls), "migration bytes were sent after a failed observation")
        return info

    def test_socket_mapping_must_be_the_test_root(self):
        self.refuse_with(socket_source=str(self.root / "other"))

    def test_network_ports_mounts_privilege_label_and_compose_are_observed(self):
        for flags in (dict(network="host"), dict(ports={"5432/tcp": [{"HostPort": "5432"}]}), dict(privileged=True),
                      dict(attached={"none": {}, "bridge": {}}), dict(extra_env=["PGHOST=foreign"]),
                      dict(missing_tmpfs="/tmp"), dict(label="f" * 24), dict(extra_labels={"com.docker.compose.project": "dincharya-personal"}),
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
        path.unlink()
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
        code, info, _ = self.go(inventory_rc=True)
        self.assertEqual(code, 1)
        self.assertFalse(info["cleanup"]["clean"])

    def test_removal_failure_is_a_failure(self):
        code, info, _ = self.go(rm_rc=True)
        self.assertEqual(code, 1)
        self.assertFalse(info["cleanup"]["clean"])

    def test_precheck_collision_does_not_authorize_any_deletion(self):
        code, info, fake = self.go(collision_ids=[CID], volume_ids="labelled")
        self.assertEqual(code, 1)
        self.assertEqual(info["cleanup"]["ledger"], {})
        self.assertFalse(any(call[1] in ("create", "rm", "stop") for call, _ in fake.calls))

    def test_ambiguous_create_never_authorizes_deletion(self):
        code, info, fake = self.go(ambiguous_create=CID)
        self.assertEqual(code, 1)
        self.assertTrue(info["cleanup"]["uncertain_creation"])
        self.assertEqual(fake.removed, [])

    def test_unowned_or_uninspectable_resources_are_never_removed(self):
        code, info, fake = self.go(label="f" * 24)
        self.assertEqual(code, 1)
        self.assertEqual(info["cleanup"]["ledger"], {"pg": CID})
        self.assertFalse(info["cleanup"]["clean"])
        self.assertEqual(fake.removed, [])

    def test_success_removes_only_the_two_created_ids_in_reverse_order(self):
        code, info, fake = self.go()
        self.assertEqual(code, 0, info)
        self.assertEqual(fake.removed, [APP_CID, CID])
        self.assertEqual(info["execution"], "offline command fixture")


class Finding4DigestBypass(Env):
    def test_same_bytes_are_hashed_and_executed(self):
        code, info, fake = self.go()
        sent = [s for _, s in fake.calls if s is not None]
        pins = {d for steps in self.plan["steps"] for d in [steps.get("stdin_sha256")] if d}
        self.assertEqual({environment.sha256(s) for s in sent}, pins)

    def test_export_ignores_dirty_and_untracked_files(self):
        code, info, _ = self.go()
        self.assertEqual(code, 0, info)
        self.assertEqual(len(info["source_sha256"]), 64)
        tree = subprocess.check_output(["git", "ls-tree", "-r", "-z", CAND], cwd=ROOT)
        self.assertEqual(environment.sha256(tree), info["source_sha256"])
        self.assertFalse((self.root / "source" / ".git").exists())

    def test_bytes_that_differ_from_the_pin_are_not_executed(self):
        real = Path.read_bytes
        with mock.patch.object(Path, "read_bytes", lambda s: b"tampered" if s.name.startswith("e0034_03") else real(s)):
            code, info, fake = self.go()
        self.assertEqual(code, 1)
        self.assertNotIn(b"tampered", [s for _, s in fake.calls])


class NativeLaunchCorrections(Env):
    @staticmethod
    def mountinfo(role, socket_paths):
        pg = role == "pg"
        entries = [(path, "rw" if pg else "ro", "ext4") for path in socket_paths]
        entries.extend((path, "rw", "tmpfs") for path in (environment.PG_TMPFS if pg else environment.APP_TMPFS))
        if not pg:
            entries.append(("/repo", "ro", "ext4"))
        return "\n".join(f"1 2 0:1 / {path} {mode} - {kind} none rw" for path, mode, kind in entries)

    def test_mountinfo_accepts_either_exact_socket_path_for_both_containers(self):
        for role in ("pg", "app"):
            for path in ("/var/run/postgresql", "/run/postgresql"):
                with self.subTest(role=role, path=path):
                    environment.observe_live_mounts(self.mountinfo(role, [path]), role)

    def test_mountinfo_rejects_alias_duplicates_nested_mounts_and_unplanned_paths(self):
        for paths in (["/var/run/postgresql", "/run/postgresql"],
                      ["/var/run/postgresql", "/run/postgresql/extra"],
                      ["/run/postgresql", "/var/run/postgresql/extra"],
                      ["/run/postgresql-other"],
                      ["/run/postgresql/../postgresql"]):
            with self.subTest(paths=paths), self.assertRaises(tgt.TargetRefused):
                environment.observe_live_mounts(self.mountinfo("pg", paths), "pg")
        app = self.mountinfo("app", ["/run/postgresql"])
        for path in ("/run/postgresql", "/repo"):
            with self.subTest(writable=path), self.assertRaises(tgt.TargetRefused):
                environment.observe_live_mounts(app.replace(f" {path} ro ", f" {path} rw "), "app")

    def test_verified_export_is_traversable_under_private_umask(self):
        source = self.root / "source"
        old_umask = os.umask(0o077)
        try:
            observed = environment.export_source(ROOT, CAND, source, environment.SubprocessRunner(), lambda: None)
        finally:
            os.umask(old_umask)
        tree = subprocess.check_output(["git", "ls-tree", "-r", "-z", CAND], cwd=ROOT)
        self.assertEqual(observed, environment.sha256(tree))
        self.assertEqual(stat.S_IMODE(self.root.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(source.stat().st_mode), 0o755)
        for path in source.rglob("*"):
            mode = stat.S_IMODE(path.stat().st_mode)
            if path.is_dir():
                self.assertEqual(mode, 0o755, str(path.relative_to(source)))
            else:
                self.assertIn(mode, (0o444, 0o555))


class NativeBoundary(Env):
    def test_malformed_or_incomplete_child_cannot_pass(self):
        cases = (dict(child_ids=native_smoke.IDS[:-1]), dict(child_ids=native_smoke.IDS[:-1] + (native_smoke.IDS[0],)),
                 dict(child_nonce="f" * 24), dict(child_rc=1), dict(child_cleanup="failed"))
        for flags in cases:
            with self.subTest(flags=flags):
                code, info, _ = self.go(**flags)
                self.assertEqual(code, 1)
                self.assertTrue(info["cleanup"]["clean"])

    def test_nonzero_child_preserves_structured_blocked_and_not_run(self):
        code, info, _ = self.go(child_rc=1, harness_outcome="blocked")
        self.assertEqual(code, 1)
        self.assertEqual(info["harness"]["results"][0]["outcome"], "blocked")
        self.assertEqual(len(info["harness"]["results"]), len(native_smoke.IDS))
        self.assertTrue(all(row["outcome"] == "not-run" for row in info["harness"]["results"][1:]))

    def test_overall_deadline_reserves_time_for_ledger_cleanup(self):
        ticks = [0.0]
        clock = lambda: ticks[0]
        fake = FakeDocker(self.t, CAND)
        deadline = environment.Deadline(clock)

        def run(argv, *, timeout, stdin=None):
            if stdin is not None:
                ticks[0] += min(20, timeout)
            return fake(argv, timeout=timeout, stdin=stdin)

        code, info = environment.execute(self.plan, self.env, self.t, run, repo=ROOT, candidate=CAND,
                                         deadline=deadline, lstat=socket_lstat)
        self.assertEqual(code, 1)
        self.assertTrue(info["cleanup"]["clean"])
        self.assertEqual(fake.removed, [CID])
        self.assertEqual(ticks[0], deadline.work)
        self.assertLess(sum(data is not None for _, data in fake.calls), 53)

    def test_worker_wait_does_not_accept_temporary_postmaster(self):
        ticks = [0.0]
        clock = lambda: ticks[0]
        fake = FakeDocker(self.t, CAND, pid_one="docker-entrypoint.sh")
        code, info = environment.execute(self.plan, self.env, self.t, fake, repo=ROOT, candidate=CAND,
                                         deadline=environment.Deadline(clock), lstat=socket_lstat,
                                         sleep=lambda seconds: ticks.__setitem__(0, ticks[0] + seconds))
        self.assertEqual(code, 1)
        self.assertEqual(ticks[0], 60)
        self.assertFalse(any(data is not None for _, data in fake.calls))

    def test_rejects_symlink_above_identity_root(self):
        environment.write_identity(self.t.bind_cluster(CID, SYSID))
        inside = self.base / "real"
        inside.mkdir()
        alias = inside / "alias"
        alias.symlink_to(self.base, target_is_directory=True)
        with self.assertRaises(OSError):
            environment.read_identity_hint(alias / self.root.name, self.nonce)
        with self.assertRaises(tgt.TargetRefused):
            tgt.Target.create(alias / self.root.name, self.nonce, env={}, allowed_base=self.base)

    def test_archive_that_omits_candidate_entries_stops_before_docker(self):
        fake = FakeDocker(self.t, CAND)
        def run(argv, *, timeout, stdin=None):
            if argv[0] == "git" and "archive" in argv:
                archive = subprocess.check_output(["git", "archive", CAND, "tools/uat/isolated/target.py"], cwd=ROOT)
                return 0, archive
            return fake(argv, timeout=timeout, stdin=stdin)
        code, info = environment.execute(self.plan, self.env, self.t, run, repo=ROOT, candidate=CAND)
        self.assertEqual(code, 1)
        self.assertIn("incomplete", info["log"][0]["detail"])
        self.assertTrue(all(argv[0] == "git" for argv, _ in fake.calls))


class ExactCivilOracle(unittest.TestCase):
    def test_cancellation_rejects_replacement_slot_unrelated_rule_and_enabled_occurrence(self):
        from copy import deepcopy
        before = {"proposal": {"victim": {"state": "active"}, "other": {"state": "active"}},
                  "occurrence": {1: {"rule": "victim", "enabled": True}},
                  "slot": {2: {"occurrence": 1, "state": "pending"}}, "authority": "hash"}
        updates = {"proposal": {"victim": {"state": "cancelled"}}, "occurrence": {1: {"enabled": False}},
                   "slot": {2: {"state": "cancelled"}}}
        expected = deepcopy(before)
        for table, rows in updates.items():
            for key, fields in rows.items():
                expected[table][key].update(fields)
        oracle.smoke_delta(before, expected, {}, updates)
        for table, key, fields in (("proposal", "other", {"state": "cancelled"}),
                                   ("occurrence", 1, {"enabled": True}),
                                   ("slot", 2, {"occurrence": 3}), ("slot", 2, {"state": "pending"})):
            with self.subTest(fields=fields), self.assertRaises(AssertionError):
                changed = deepcopy(expected)
                changed[table][key].update(fields)
                oracle.smoke_delta(before, changed, {}, updates)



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


class NativeSmokeBinding(unittest.TestCase):
    def setUp(self):
        self.args = SimpleNamespace(owner_id=tgt.SYNTHETIC_OWNER, bot_id=tgt.SYNTHETIC_BOT,
                                    expect_database=tgt.DB_NAME, expect_system_identifier=SYSID, nonce="a" * 24)
        epoch = uuid4()
        identity = (tgt.DB_NAME, SYSID, True, native_smoke.SOCKET, 170011)

        def result(row):
            return mock.Mock(fetchone=mock.Mock(return_value=row))

        admin = mock.Mock()
        bootstrap = [result(row) for row in (identity, (False,), (epoch,), None)]
        baseline = [mock.Mock(fetchall=mock.Mock(return_value=[])) for _ in oracle.QUERIES]
        admin.execute.side_effect = bootstrap + baseline
        sessions = {}
        for role in pgharness.ROLES:
            runtime = (tgt.DB_NAME, role, role, epoch, "synthetic-postmaster", None, None)
            rows = []
            if role in pgharness.ROLES[:2]:
                rows.append((True,))  # Acquire the owning session.
            if role == "personal_gateway":
                rows.append((True,))  # Detect the runtime schema.
            rows.extend([runtime, None])  # Verify the session and set synchronous_commit.
            if role == "personal_gateway":
                rows.extend([runtime, None, (tgt.DB_NAME, role, role), (True,False)])  # Accepted router, pre-Gregorian schema.
            session = mock.Mock(autocommit=True, info=SimpleNamespace(transaction_status=0))
            session.execute.side_effect = [result(row) for row in rows]
            sessions[role] = session
        self.gateway = sessions["personal_gateway"]
        self.harness = pgharness.PgHarness(
            native_smoke.SOCKET, self.args.owner_id, self.args.bot_id, tgt.DB_NAME, SYSID,
            connect=lambda role=None: admin if role is None else sessions[role],
        )
        self.addCleanup(self.harness.close)
        # Importing the dispatcher is inert. Its HTTP dependency is unused by the binding path.
        if "httpx" not in sys.modules:
            self.enterContext(mock.patch.dict(sys.modules, {"httpx": ModuleType("httpx")}))

    def run_binding_failure(self):
        report = native_smoke.run_smoke(self.args, lambda *_: self.harness)
        self.assertEqual(report["evidence"], "fake-harness")
        self.assertEqual(report["child_cleanup"], "closed")
        self.assertTrue(all(row["outcome"] == "not-run" for row in report["results"][1:]))
        return report["results"][0]

    def test_fixture_signer_reaches_review_identity_and_civil_initialization(self):
        self.harness.bind()
        with mock.patch.object(oracle, "smoke_snapshot", return_value={table: {} for table in oracle.SMOKE_TABLES}):
            native_smoke.CivilSmoke(self.harness)
        self.gateway.execute.assert_any_call("SELECT current_database(),current_user,session_user")
        self.assertIs(self.harness.review.conflict_router.gateway, self.gateway)
        self.assertEqual(self.harness.tip.read(), self.harness.journal.head)
        self.assertEqual(self.harness.recorder.calls, [])

    def test_original_short_signer_reproduces_value_error_with_source_location(self):
        with mock.patch.object(pgharness, "token_hex", return_value="synthetic uat-isolated signer"):
            row = self.run_binding_failure()
        self.assertEqual(row["outcome"], "fail")
        diagnostic = row["diagnostic"]
        self.assertEqual(diagnostic["stage"], "construct-live-review")
        self.assertEqual(diagnostic["exception"], "ValueError")
        self.assertEqual(diagnostic["detail"], "Scoped rehearsal connection required")
        self.assertEqual(diagnostic["source"]["file"], "dincharya/daily_review.py")
        self.assertEqual(diagnostic["source"]["function"], "__init__")
        self.assertGreater(diagnostic["source"]["line"], 0)
        self.assertNotIn(mock.call("SELECT current_database(),current_user,session_user"),
                         self.gateway.execute.call_args_list)

    def test_runtime_refusal_keeps_blocked_outcome_and_diagnoses_the_cause(self):
        self.gateway.info.transaction_status = 1
        row = self.run_binding_failure()
        self.assertEqual(row["outcome"], "blocked")
        diagnostic = row["diagnostic"]
        self.assertEqual(diagnostic["stage"], "bind-journal-runtime")
        self.assertEqual(diagnostic["exception"], "ValueError")
        self.assertEqual(diagnostic["detail"], "Journal operation requires an idle autocommit connection")
        self.assertEqual(diagnostic["source"]["file"], "dincharya/journal_operations.py")
        self.assertEqual(diagnostic["source"]["function"], "_idle")

    def test_civil_snapshot_failure_omits_unapproved_exception_text(self):
        marker = "synthetic-private-value /tmp/absolute-path"
        with mock.patch.object(oracle, "smoke_snapshot", side_effect=ValueError(marker)):
            row = self.run_binding_failure()
        self.assertEqual(row["outcome"], "fail")
        diagnostic = row["diagnostic"]
        self.assertEqual(diagnostic["stage"], "snapshot-civil-baseline")
        self.assertEqual(diagnostic["exception"], "ValueError")
        self.assertEqual(diagnostic["source"]["file"], "tools/uat/isolated/native_smoke.py")
        self.assertNotIn("detail", diagnostic)
        self.assertNotIn("synthetic-private-value", json.dumps(row))
        self.assertNotIn("/tmp/", json.dumps(row))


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
        harness = steps["start-app"]["argv"]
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
            cli.main(["plan", "--plan-mode", "functional", "--candidate", CAND, "--repo", str(ROOT)])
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
