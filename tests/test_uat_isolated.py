"""UAT-ISOLATED-01 offline tests: fail-closed target binding, disposable plan, runner accounting, PAN-14/15."""
import contextlib
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.uat.isolated import environment, oracle, pan, runner, target as tgt  # noqa: E402
from tools.uat.isolated import __main__ as cli  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="uatbase-"))
        self.addCleanup(__import__("shutil").rmtree, self.base, True)
        self.nonce = "0123456789abcdef01234567"
        self.root = self.base / f"uat-isolated-{self.nonce}"
        self.root.mkdir(mode=0o700)
        self.home = self.base / "home"
        self.kw = dict(env={"PATH": "/usr/bin", "HOME": str(self.home)}, allowed_base=self.base, home=self.home)

    def make(self, **extra):
        return tgt.Target.create(self.root, self.nonce, **{**self.kw, **extra})


class TargetTests(Base):
    def test_valid_target_binds_every_identity(self):
        t = self.make()
        self.assertEqual(t.database, "dincharya_personal_candidate")  # pinned migrations require this exact name
        self.assertIsNone(t.container_id)
        self.assertEqual(t.describe()["label"], f"org.dincharya.uat-isolated={self.nonce}")
        self.assertTrue(str(t.socket_path()).startswith(str(self.root)))

    def test_other_database_names_refused(self):
        for name in ("dincharya_personal", "dincharya_uat_isolated_" + self.nonce, "dincharya_personal_candidate2", ""):
            with self.subTest(name=name), self.assertRaises(tgt.TargetRefused):
                self.make(database=name)

    def test_inherited_production_environment_refused(self):
        for name in ("DINCHARYA_DB", "TELEGRAM_BOT_TOKEN", "PGHOST", "PGDATABASE", "DATABASE_URL", "N8N_API_KEY"):
            with self.subTest(name=name), self.assertRaises(tgt.TargetRefused):
                self.make(env={**self.kw["env"], name: "x"})

    def test_runner_set_cannot_launder_production_values(self):
        self.make(env={**self.kw["env"], "DINCHARYA_UAT_X": "ok"}, runner_set={"DINCHARYA_UAT_X": "ok"})
        for name, value in (("PGHOST", "/x"), ("PGDATABASE", "dincharya_personal_candidate"), ("COMPOSE_PROJECT_NAME", "dincharya-personal"),
                            ("DATABASE_URL", "x"), ("DINCHARYA_UAT_X", "dincharya_personal_candidate"),
                            ("TELEGRAM_X", "/home/u/.local/state/t")):
            env = {**self.kw["env"], name: value}
            with self.subTest(name=name), self.assertRaises(tgt.TargetRefused):
                self.make(env=env, runner_set={name: value})
            with self.subTest(name=name, inherited=True), self.assertRaises(tgt.TargetRefused):
                self.make(env=env)
        with self.assertRaises(tgt.TargetRefused):  # value differs from what the runner set
            self.make(env={**self.kw["env"], "DINCHARYA_UAT_X": "a"}, runner_set={"DINCHARYA_UAT_X": "b"})

    def test_forbidden_roots_and_bases_refused_after_resolution(self):
        for part in ("dincharya-native-evidence/m2-release-session", "credentials", ".codex", ".claude",
                     ".local/state/x", ".dincharya-uat"):
            base = self.home / part
            root = base / f"uat-isolated-{self.nonce}"
            root.mkdir(parents=True, mode=0o700)
            with self.subTest(part=part), self.assertRaises(tgt.TargetRefused):
                tgt.Target.create(root, self.nonce, env=self.kw["env"], allowed_base=base, home=self.home)
        link = self.base / "evlink"
        link.symlink_to(self.home / "dincharya-native-evidence")
        root = self.base / f"uat-isolated-{'b' * 24}"
        root.mkdir(mode=0o700)
        with self.assertRaises(tgt.TargetRefused):  # base that resolves into a forbidden tree
            tgt.Target.create(root, "b" * 24, env=self.kw["env"], allowed_base=link, home=self.home)

    def test_root_with_injection_characters_refused(self):
        evil = self.base / 'a","--privileged","b' / f"uat-isolated-{self.nonce}"
        evil.mkdir(parents=True, mode=0o700)
        with self.assertRaises(tgt.TargetRefused):
            tgt.Target.create(evil, self.nonce, **self.kw)

    def test_state_paths_refused(self):
        for rel in (".local/state/dincharya", ".dincharya-uat"):
            bad = self.home / rel
            bad.mkdir(parents=True)
            root = bad / f"uat-isolated-{self.nonce}"
            root.mkdir(mode=0o700)
            with self.subTest(rel=rel), self.assertRaises(tgt.TargetRefused):
                tgt.Target.create(root, self.nonce, env=self.kw["env"], allowed_base=self.home, home=self.home)

    def test_ambiguous_or_partial_targets_refused(self):
        cases = [dict(compose_project="dincharya-personal"), dict(label="other"), dict(pg_image="sha256:" + "0" * 64),
                 dict(app_image="latest"), dict(owner_id=101), dict(bot_id=102), dict(owner_id=tgt.SYNTHETIC_OWNER, bot_id=tgt.SYNTHETIC_OWNER)]
        for extra in cases:
            with self.subTest(extra=extra), self.assertRaises(tgt.TargetRefused):
                self.make(**extra)
        with self.assertRaises(tgt.TargetRefused):
            tgt.Target.create(self.root, "xyz", **self.kw)
        with self.assertRaises(TypeError):
            tgt.Target(nonce=self.nonce)  # partial target cannot be built directly

    def test_root_must_be_private_owned_and_named_for_the_nonce(self):
        self.root.chmod(0o755)
        with self.assertRaises(tgt.TargetRefused):
            self.make()
        self.root.chmod(0o700)
        other = self.base / "uat-isolated-ffffffffffffffffffffffff"
        other.mkdir(mode=0o700)
        with self.assertRaises(tgt.TargetRefused):
            tgt.Target.create(other, self.nonce, **self.kw)
        link = self.base / f"uat-isolated-{'a' * 24}"
        link.symlink_to(self.root)
        with self.assertRaises(tgt.TargetRefused):
            tgt.Target.create(link, "a" * 24, **self.kw)
        with self.assertRaises(tgt.TargetRefused):
            tgt.Target.create(self.root, self.nonce, **{**self.kw, "allowed_base": self.home})

    CID, SYS = "c" * 64, "7000000000000000001"

    def bound(self):
        return self.make().bind_cluster(self.CID, self.SYS)

    def observed(self, t):
        return {"database": t.database, "socket_dir": str(t.socket_dir), "owner_id": t.owner_id, "bot_id": t.bot_id,
                "label_nonce": t.nonce, "container_id": t.container_id, "system_identifier": t.system_identifier,
                "compose_project": t.compose_project}

    def test_identity_mismatch_at_connect_time(self):
        t = self.bound()
        good = self.observed(t)
        self.assertTrue(tgt.verify_observed(t, good))
        for key, bad in (("database", "dincharya_personal"), ("socket_dir", "/var/run/postgresql"), ("owner_id", 101),
                         ("bot_id", 102), ("label_nonce", "f" * 24), ("container_id", "d" * 64),
                         ("system_identifier", "7000000000000000002"), ("compose_project", "dincharya-personal")):
            with self.subTest(key=key), self.assertRaises(tgt.TargetRefused):
                tgt.verify_observed(t, {**good, key: bad})
        with self.assertRaises(tgt.TargetRefused):
            tgt.verify_observed(t, {k: v for k, v in good.items() if k != "bot_id"})
        with self.assertRaises(tgt.TargetRefused):  # an unbound target (no recorded cluster identity) never verifies
            tgt.verify_observed(self.make(), good)

    def test_verify_observed_rechecks_every_forbidden_value(self):
        import dataclasses
        t = self.bound()
        for field, value in (("compose_project", "dincharya-personal"), ("socket_dir", Path("/var/run/postgresql")),
                             ("database", "dincharya_personal"), ("owner_id", 101), ("label", "other")):
            mutated = dataclasses.replace(t, **{field: value})
            observed = {**self.observed(mutated), "socket_dir": str(mutated.socket_dir)}
            with self.subTest(field=field), self.assertRaises(tgt.TargetRefused):
                tgt.verify_observed(mutated, observed)

    def test_cluster_identity_cannot_be_rebound(self):
        t = self.bound()
        with self.assertRaises(tgt.TargetRefused):
            t.bind_cluster(self.CID, "7000000000000000002")
        with self.assertRaises(tgt.TargetRefused):
            self.make().bind_cluster("short", self.SYS)

    def test_deny_pins_and_live_ids(self):
        with self.assertRaises(tgt.TargetRefused):
            tgt.load_deny_pins(self.base / "absent.json")
        for name in ("token", "bot-token.json", "credentials.json"):  # credential-looking names are never opened
            with mock.patch.object(Path, "read_text") as read, self.assertRaises(tgt.TargetRefused):
                (self.base / name).write_text("{}")
                tgt.load_deny_pins(self.base / name)
            read.assert_not_called()
        path = self.base / "deny.json"
        path.write_text(json.dumps({"user_ids": [111], "bot_ids": [222]}))
        path.chmod(0o644)
        with self.assertRaises(tgt.TargetRefused):
            tgt.load_deny_pins(path)
        path.chmod(0o600)
        deny = tgt.load_deny_pins(path)
        self.assertTrue(tgt.verify_live_ids(333, 444, 333, 444, deny))
        for args in ((333, 444, 334, 444), (333, 444, 333, 445), (222, 444, 222, 444), (333, 111, 333, 111)):
            with self.subTest(args=args), self.assertRaises(tgt.TargetRefused):
                tgt.verify_live_ids(*args, deny)
        with self.assertRaises(tgt.TargetRefused):
            tgt.verify_live_ids(333, 444, 333, 444, None)

    def test_directories_and_fresh_keys(self):
        t = self.make().prepare_directories()
        keys = sorted(t.keys_dir.iterdir())
        self.assertEqual(len(keys), 2)
        self.assertTrue(all(k.stat().st_mode & 0o777 == 0o600 and k.stat().st_size == 32 for k in keys))
        self.assertNotEqual(keys[0].read_bytes(), keys[1].read_bytes())
        self.assertFalse(t.stopped())
        t.stop_file.write_text("")
        self.assertTrue(t.stopped())


class EnvironmentTests(Base):
    @classmethod
    def setUpClass(cls):
        cls.plan = environment.build_plan()

    def test_digest_is_stable_and_sensitive(self):
        again = environment.build_plan()
        self.assertEqual(environment.plan_digest(self.plan), environment.plan_digest(again))
        changed = json.loads(environment.canonical(self.plan))
        changed["steps"][1]["argv"].append("--privileged")
        self.assertNotEqual(environment.plan_digest(changed), environment.plan_digest(self.plan))

    def test_isolation_flags_and_pins(self):
        start = next(s for s in self.plan["steps"] if s["id"] == "start-postgres")["argv"]
        for flag in (["--network", "none"], ["--pull", "never"], ["--memory", "512m"], ["--pids-limit", "128"], ["--cpus", "1"]):
            self.assertIn(flag[0], start)
            self.assertEqual(start[start.index(flag[0]) + 1], flag[1])
        self.assertIn("--tmpfs", start)
        self.assertIn(tgt.PG_IMAGE, start)
        script = (ROOT / "tests/native_fresh_recovery.sh").read_text()
        self.assertIn(f"pg={tgt.PG_IMAGE}", script)
        self.assertIn(f"app={tgt.APP_IMAGE}", script)
        self.assertEqual(self.plan["bounds"]["workers"], 1)
        self.assertFalse(any(step.get("argv") and not all(isinstance(a, str) for a in step["argv"] if not isinstance(a, list))
                             for step in self.plan["steps"]))
        self.assertTrue(all("--privileged" not in json.dumps(s) and "--network host" not in json.dumps(s)
                            for s in self.plan["steps"]))

    def test_chain_order_is_the_release_order(self):
        names = [s["id"] for s in self.plan["steps"] if s["id"].startswith("migrate-release-")]
        expected = ["0033_one_off_confirmation_reminders.sql"] + [f"e0034_{n:02d}" for n in range(10)] + [f"e0035_{n:02d}" for n in range(10)]
        self.assertEqual(len(names), 21)
        self.assertTrue(all(n.split("migrate-release-")[1].startswith(e[:9] if e.startswith("e") else e) for n, e in zip(names, expected)))
        self.assertEqual(len([s for s in self.plan["steps"] if s["id"].startswith("migrate-base-")]), 32)
        self.assertIn("to_regprocedure", " ".join(next(s for s in self.plan["steps"] if s["id"] == "router-function-check")["argv"]))

    def test_no_open_decisions_and_database_name_rule(self):
        self.assertEqual(self.plan["open_decisions"], [])
        self.assertEqual(self.plan["database"], "dincharya_personal_candidate")
        self.assertTrue(re.search(r"current_database\(\)<>'dincharya_personal_candidate'",
                                  (ROOT / "database/experimental/unified/e0035_00_candidate_enumeration.sql").read_text()))
        for doc in ("INVENTORY.md", "LIVE-PLAN.md"):
            self.assertIn("system_identifier", (ROOT / "tools/uat/isolated" / doc).read_text())

    def test_plan_cli_flags_are_all_supported(self):
        argv = next(s for s in self.plan["steps"] if s["id"] == "run-suite")["argv"]
        flags = [a for a in argv if a.startswith("--")]
        self.assertEqual(flags, ["--persistence", "--bound-root", "--nonce"])
        with contextlib.redirect_stdout(io.StringIO()):
            code = cli.main(["functional", "--persistence", "real", "--bound-root", "/nonexistent-x", "--nonce", "0" * 24])
        self.assertEqual(code, 1)  # parsed; not authorized => all blocked, nonzero

    def test_execution_refuses_without_two_factor_gate(self):
        digest = environment.plan_digest(self.plan)
        t = self.make().prepare_directories()
        calls = []
        for env in ({}, {environment.ALLOW_ENV: "disposable-only"}, {environment.GATE_ENV: digest},
                    {environment.ALLOW_ENV: "yes", environment.GATE_ENV: digest},
                    {environment.ALLOW_ENV: "disposable-only", environment.GATE_ENV: "0" * 64}):
            with self.subTest(env=env):
                code, _ = environment.execute(self.plan, env, t, lambda *a, **k: calls.append(a) or (0, ""))
                self.assertEqual(code, 64)
        self.assertEqual(calls, [])

    CID = "c" * 64

    def fake_runner(self, target, fail_at=None, calls=None):
        state = {"removed": False}
        calls = [] if calls is None else calls

        def run(argv, *, timeout, stdin_path=None):
            calls.append((list(argv), stdin_path))
            joined = " ".join(argv) + " " + str(stdin_path or "")
            if fail_at and fail_at in joined:
                return 1, ""
            if argv[:2] == ["docker", "run"]:
                return 0, self.CID + "\n"
            if argv[:2] == ["docker", "inspect"]:
                return 0, (self.CID if "{{.Id}}" in joined else target.nonce)
            if argv[:2] == ["docker", "rm"]:
                state["removed"] = True
                return 0, ""
            if argv[:3] == ["docker", "container", "ls"]:
                return 0, "" if state["removed"] else self.CID
            if argv[:2] in (["docker", "volume"], ["docker", "network"]):
                return 0, ""
            if "pg_control_system" in joined:
                return 0, "dincharya_personal_candidate|7000000000000000001\n"
            if "to_regprocedure" in joined:
                return 0, "t\n"
            return 0, ""
        return run

    def gate_env(self):
        return {environment.ALLOW_ENV: "disposable-only", environment.GATE_ENV: environment.plan_digest(self.plan)}

    def test_execute_runs_every_step_through_the_injected_runner_and_cleans_up(self):
        t = self.make().prepare_directories()
        calls = []
        code, info = environment.execute(self.plan, self.gate_env(), t, self.fake_runner(t, calls=calls))
        self.assertEqual(code, 0, info)
        self.assertTrue(info["cleanup"]["clean"])
        self.assertEqual(info["cleanup"]["removed"], [("container", self.CID)])
        self.assertTrue(all(argv[0] != "docker" or "--privileged" not in argv for argv, _ in calls))
        ran = [a for a, _ in calls]
        self.assertTrue(any(a[:2] == ["docker", "run"] and "none" in a for a in ran))
        self.assertEqual(sum(1 for _, p in calls if p is not None), 53)  # 32 base + 21 release migrations fed via stdin
        self.assertTrue((t.state_dir / environment.IDENTITY_FILE).is_file())
        bound = environment.load_identity(t.root, t.nonce)
        self.assertEqual((bound.container_id, bound.system_identifier), (self.CID, "7000000000000000001"))

    def test_execute_cleans_up_in_finally_when_a_step_fails(self):
        t = self.make().prepare_directories()
        calls = []
        code, info = environment.execute(self.plan, self.gate_env(), t, self.fake_runner(t, fail_at="e0034_03", calls=calls))
        self.assertEqual(code, 1)
        self.assertEqual(info["log"][-1]["ok"], False)
        self.assertTrue(info["cleanup"]["clean"])
        self.assertFalse(any("run-suite" in str(a) or "tools.uat.isolated" in " ".join(a) for a, _ in calls))

    def test_execute_stops_on_identity_mismatch(self):
        t = self.make().prepare_directories()
        run = self.fake_runner(t)

        def lying(argv, *, timeout, stdin_path=None):
            if argv[:2] == ["docker", "inspect"] and "{{.Id}}" in " ".join(argv):
                return 0, "d" * 64  # container id differs from docker run output
            return run(argv, timeout=timeout, stdin_path=stdin_path)
        code, info = environment.execute(self.plan, self.gate_env(), t, lying)
        self.assertEqual(code, 1)
        self.assertTrue(info["cleanup"]["clean"])

    def test_rendering_cannot_split_or_add_arguments(self):
        t = self.make()
        rendered = environment.render(self.plan, t)
        for old, new in zip(self.plan["steps"], rendered["steps"]):
            if old.get("argv") and all(isinstance(a, str) for a in old["argv"]):
                self.assertEqual(len(old["argv"]), len(new["argv"]))
        self.assertNotIn("--privileged", json.dumps(rendered))
        self.assertEqual(environment.rendered_digest(self.plan, t), environment.rendered_digest(self.plan, t))
        import dataclasses
        evil = dataclasses.replace(t, root=Path('/tmp/a","--privileged","b/uat-isolated-' + t.nonce))
        with self.assertRaises(tgt.TargetRefused):
            environment.render(self.plan, evil)
        with self.assertRaises(tgt.TargetRefused):
            environment.render(self.plan, dataclasses.replace(t, nonce=""))

    def test_cleanup_is_scoped_to_own_nonce_and_never_uses_volume_removal_flag(self):
        t = self.make()
        labels = {"own1": t.nonce, "own2": t.nonce, "foreign": "f" * 24, "unlabelled": "", "vol-own": t.nonce, "vol-anon": ""}
        removed, commands = [], []

        def run(argv):
            commands.append(list(argv))
            if argv[:3] == ["docker", "container", "ls"]:
                return "" if len([r for r in removed if r.startswith("own")]) == 2 else "own1 own2 foreign unlabelled"
            if argv[:3] == ["docker", "volume", "ls"]:
                return "vol-own vol-anon"
            if argv[1] == "inspect" or argv[2:3] == ["inspect"]:
                return labels[argv[-1]] + "\n"
            if argv[:2] == ["docker", "rm"] or argv[:3] == ["docker", "volume", "rm"]:
                removed.append(argv[-1])
            return ""

        report = environment.cleanup(t, run)
        self.assertEqual(sorted(removed), ["own1", "own2", "vol-own"])
        self.assertEqual(sorted(i for _, i in report["skipped_foreign"]), ["foreign", "unlabelled", "vol-anon"])
        self.assertFalse(any(c[:2] == ["docker", "rm"] and "-v" in c for c in commands))
        self.assertFalse(report["clean"])

    def test_cleanup_refuses_empty_or_malformed_nonce_before_any_command(self):
        import dataclasses
        t = self.make()
        for bad in ("", "ABC", "xyz", "0" * 5, None):
            calls = []
            with self.subTest(nonce=bad), self.assertRaises(tgt.TargetRefused):
                environment.cleanup(dataclasses.replace(t, nonce=bad), lambda argv: calls.append(argv) or "")
            self.assertEqual(calls, [])

    def test_inventory_commands_are_label_scoped(self):
        for step_id in ("inventory-before", "inventory-after"):
            for argv in next(s for s in self.plan["steps"] if s["id"] == step_id)["argv"]:
                self.assertIn(f"label={environment.LABEL_ARG}", argv)


class RunnerTests(unittest.TestCase):
    def test_skipped_blocked_never_count_as_pass(self):
        results = [{"id": f"c{i}", "outcome": o} for i, o in enumerate(("blocked", "not-run", "blocked", "pass", "fail"))]
        acc = runner.accounting(results)
        self.assertEqual((acc["pass"], acc["met"], acc["not_met"]), (1, 1, 4))
        with self.assertRaises(ValueError):
            runner.accounting([{"id": "x", "outcome": "skipped"}])

    def test_coverage_accounting_detects_missing_and_duplicates(self):
        cases = [{"id": "a"}, {"id": "b"}]
        ids = [c["id"] for c in cases]
        self.assertTrue(runner.coverage(ids, [{"id": "a"}, {"id": "b"}])["complete"])
        gap = runner.coverage(ids, [{"id": "a"}, {"id": "a"}, {"id": "z"}])
        self.assertEqual((gap["missing"], gap["duplicates"], gap["unexpected"], gap["complete"]), (["b"], ["a"], ["z"], False))

    def test_catalogue_counts_are_exact(self):
        full, functional = runner.cat.load(runner.CATALOGUES["full"]), runner.cat.load(runner.CATALOGUES["functional"])
        self.assertEqual((len(full), len(functional)), (289, 125))
        from tools.uat.comprehension import accounting
        live = [c for c in functional if accounting.disposition(c)[0] == "live"]
        self.assertEqual(len(live), 113)  # the "113 functional" subset; the other 12 are the fixed stage A checkpoint

    def test_unknown_classification_is_a_failure_not_a_pass(self):
        for c in ("SAFETY_ISSUE", "EXECUTION_DEFECT", "MISUNDERSTOOD", "NOT_UNDERSTOOD", "PARTIALLY_UNDERSTOOD", "WHATEVER"):
            self.assertEqual(runner.outcome_of(c), "fail")
        self.assertEqual(runner.outcome_of("INCONCLUSIVE"), "blocked")

    def test_controlled_mutation_never_passes_offline(self):
        case = {"id": "G-1", "stage": "G", "area": "x", "execution": "controlled-mutation"}
        record = {"classification": "UNDERSTOOD_AND_SUPPORTED", "notes": "", "turns": [{"seconds": 0, "route": []}]}
        with mock.patch.object(runner.offline, "evaluate_case", return_value=record):
            self.assertEqual(runner.run_case_offline(case)["outcome"], "blocked")

    def test_state_touch_before_confirm_fails(self):
        case = {"id": "P-1", "stage": "D", "area": "x", "execution": "live-preview"}
        record = {"classification": "UNDERSTOOD_AND_SUPPORTED", "notes": "", "turns": [{"seconds": 0, "route": ["INSERT INTO beta.proposal"]}]}
        with mock.patch.object(runner.offline, "evaluate_case", return_value=record):
            self.assertEqual(runner.run_case_offline(case)["outcome"], "fail")

    def test_real_persistence_without_target_blocks_everything(self):
        out = runner.run("functional", "real")
        self.assertTrue(all(r["outcome"] == "blocked" for r in out["results"]))
        acc = runner.accounting(out["results"])
        self.assertEqual((acc["pass"], acc["met"]), (0, 0))
        self.assertTrue(runner.coverage(runner.manifest("functional"), out["results"])["complete"])

    def test_offline_functional_run_is_complete_and_labelled(self):
        out = runner.run("functional", "offline")
        self.assertEqual(len(out["catalogue_results"]), 125)
        self.assertTrue(runner.coverage(runner.manifest("functional"), out["results"])["complete"])
        self.assertTrue(all(r["evidence"].startswith(("offline-dispatcher", "offline-real-code")) for r in out["results"]))

    def test_stale_and_wrong_callbacks_rejected_on_real_dispatcher(self):
        results = runner.callback_binding_checks()
        self.assertEqual([r["id"] for r in results], list(runner.CALLBACK_IDS))
        self.assertTrue(all(r["outcome"] == "pass" for r in results), results)

    def test_cli_exit_codes(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["functional", "--persistence", "real"]), 1)  # all blocked is not success
        for mode in ("telegram-e2e", "deploy-verify"):
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(cli.main([mode]), 2)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(["plan", "--execute"]), 64)


class OracleTests(unittest.TestCase):
    def test_statements_are_read_only_and_snapshot_diffs(self):
        self.assertTrue(all(q.lstrip().upper().startswith("SELECT") for q in oracle.QUERIES.values()))
        executed = []

        class Cursor:
            def __init__(self, rows): self.rows = rows
            def execute(self, statement): executed.append(statement)
            def fetchall(self): return self.rows

        before = oracle.snapshot(Cursor([(1, "x")]))
        same = oracle.snapshot(Cursor([(1, "x")]))
        oracle.assert_no_mutation(before, same)
        with self.assertRaises(AssertionError):
            oracle.assert_no_mutation(before, oracle.snapshot(Cursor([(1, "x"), (2, "y")])))
        with self.assertRaises(AssertionError):
            oracle.assert_clean(oracle.snapshot(Cursor([(9, "z")])), before)
        self.assertTrue(all(s.lstrip().startswith("SELECT") for s in executed))
        with self.assertRaises(AssertionError):
            oracle.assert_exact_binding({"proposals": [["p1", "pending"]]}, "p2", "active")


class PanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = {r["id"]: r for r in pan.run_all()}

    def test_pan14_annual_roll_forward_preserves_mode(self):
        for i in range(1, 6):
            r = self.results[f"PAN-14-GREGORIAN-0{i}"]
            self.assertEqual(r["outcome"], "pass", r)
        self.assertEqual(self.results["PAN-14-GREGORIAN-03"]["observed"], {"frequency": "yearly", "date": "2027-12-12", "time": "09:00"})

    def test_pan14_check_is_not_tautological(self):
        case = dict(next(c for c in pan.load() if c["id"] == "PAN-14-GREGORIAN-01"))
        case["expect"] = dict(case["expect"], frequency="once")
        self.assertEqual(pan.run_case(case)["outcome"], "fail")
        case["expect"] = dict(case["expect"], frequency="yearly", date="2026-12-01")
        self.assertEqual(pan.run_case(case)["outcome"], "fail")

    def test_pan15_fail_closed_cases_use_real_coverage_gate(self):
        for i in ("ZERO-COVERAGE", "ADJACENT-WINDOW-ONLY", "MULTIPLE-COVERAGE", "INCOMPATIBLE"):
            self.assertEqual(self.results[f"PAN-15-PAIRED-{i}"]["outcome"], "pass", self.results[f"PAN-15-PAIRED-{i}"])
        self.assertEqual(self.results["PAN-15-WINDOWS-ADJACENT"]["outcome"], "pass")
        self.assertEqual(self.results["PAN-15-DEPLOYED-DATE"]["outcome"], "pass")

    def test_pan15_gate_that_accepts_bad_coverage_is_a_failure(self):
        case = next(c for c in pan.load() if c["id"] == "PAN-15-PAIRED-INCOMPATIBLE")
        with mock.patch("dincharya.lunar_candidate.prepare_pair", return_value=("x", "y")):
            self.assertEqual(pan.run_case(case)["outcome"], "fail")

    def test_unqualifiable_cases_are_blocked_never_pass(self):
        for i in ("PAN-15-SHUKLA-SINGLE", "PAN-15-KRISHNA-SINGLE", "PAN-15-PAIRED-FULL", "PAN-15-DEPLOYED-NEXT-EKADASHI",
                  "PAN-15-PAIRED-KRISHNA-MISSING", "PAN-14-LUNAR-ANNUAL"):
            self.assertEqual(self.results[i]["outcome"], "blocked", i)
        for i in ("PAN-14-OWNER", "PAN-15-OWNER"):
            self.assertEqual(self.results[i]["outcome"], "not-run")
            self.assertIn("OWNER-REPORTED-TEXT-PENDING", self.results[i]["reason"])

    def test_windows_are_the_two_actual_reviewed_windows(self):
        (a0, a1), (b0, b1) = pan.reviewed_windows()
        self.assertEqual((a0.isoformat(), a1.isoformat(), b0.isoformat(), b1.isoformat()),
                         ("2026-12-04", "2027-03-16", "2027-03-16", "2028-01-01"))


if __name__ == "__main__":
    unittest.main()
