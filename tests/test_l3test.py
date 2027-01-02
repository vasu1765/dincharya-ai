"""Level 3 operational acceptance harness: offline checks only (the Docker rehearsal is run by scripts/l3test.py)."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest import mock

from tools.l2test import l3, l3attended as att, pg

REPO = Path(__file__).resolve().parents[1]
HEX = "a" * 64
REV = "b" * 40


class Rehearsal(unittest.TestCase):
    def test_backup_payload_matches_the_daily_backup_script(self):
        lines = [l.strip() for l in (REPO / "scripts/daily-backup.sh").read_text().splitlines()]
        tail = [l for l in lines if l and not l.startswith("#")][-3:]
        self.assertEqual(tuple(tail), l3.BACKUP_PAYLOAD)

    def test_persistent_server_keeps_data_on_its_own_named_volume_and_port(self):
        server = l3.PersistentPostgres()
        args = server.run_args()
        self.assertTrue(server.name.startswith(l3.PREFIX) and server.volume == server.name + "-data")
        self.assertNotIn("--rm", args)
        self.assertNotIn("--tmpfs", args)
        self.assertIn(f"type=volume,src={server.volume},dst=/var/lib/postgresql/data", args)
        self.assertIn(f"127.0.0.1:{server.host_port}:5432", args)
        self.assertIn(f"{l3.LABEL}={server.name}", args)
        self.assertEqual(args[args.index("--pull") + 1], "never")
        self.assertIn(pg.IMAGE, args)

    def fake_docker(self, volume_left=False):
        calls = []

        def run(argv, **kw):
            calls.append(argv)
            rc, out = 0, ""
            if argv[1:3] == ["volume", "inspect"]:
                rc = 0 if volume_left else 1
            return subprocess.CompletedProcess(argv, rc, out, "")
        return run, calls

    def test_cleanup_removes_exactly_the_container_and_its_volume(self):
        server = l3.PersistentPostgres()
        server.started = server.volume_created = True
        server.volumes = [server.volume]
        run, calls = self.fake_docker()
        server.remove(run=run, settle=0)
        self.assertIn(["docker", "rm", "-f", server.name], calls)
        self.assertIn(["docker", "volume", "rm", "-f", server.volume], calls)
        self.assertFalse(any(len(c) > 2 and c[1] in ("system", "prune") for c in calls))

    def test_cleanup_failure_is_reported(self):
        server = l3.PersistentPostgres()
        server.started = server.volume_created = True
        run, _ = self.fake_docker(volume_left=True)
        with self.assertRaises(pg.CleanupError):
            server.remove(run=run, settle=0)

    def test_health_parsing_is_exact(self):
        row = dict(enabled=True, poller=True, worker=False, pending=1, uncertain=0, ui_unsettled=0, oldest_due_seconds=30)
        self.assertEqual(l3.parse_health("noise\n" + json.dumps(row)), row)
        with self.assertRaises(ValueError):
            l3.parse_health(json.dumps(dict(row, extra=1)))

    def test_cases_cover_the_nine_scenarios_and_map_to_final01_rows(self):
        ids = [c[0] for c in l3.CASES]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(set(ids), {"L3-LAPTOP-DEPLOY", "L3-REBOOT-RECOVERY", "L3-PERSISTENT-DB",
                                    "L3-MISSED-REMINDERS", "L3-DUPLICATE-WORKER", "L3-BACKUP-RESTORE",
                                    "L3-DAILY-RESTORE",    # BL-16: the release daily-restore.sh
                                    "L3-UPGRADE-SESSION",  # the owner's one-approval session, its failure and rollback
                                    "L3-CODE-SESSION",     # a release without a migration, across a device-number change
                                    "L3-M11-UPGRADE",      # e0048 and e0049 in one step, from a filled Milestone 10 database
                                    "L3-R1-M11-UPGRADE",   # e0049 alone, which adds no table, from R1
                                    "L3-M12-UPGRADE",      # e0050 and what follows it, from Milestone 11; the app then changes a schedule
                                    "L3-POLL-UPGRADE",     # e0048 from a filled Milestone 10 database, then lower numbers
                                    "L3-M10-UPGRADE",      # e0045 to e0047 in one step, from a filled Milestone 9 database
                                    "L3-M9-UPGRADE",       # e0044, with rollback, earlier payments and morning history
                                    "L3-M8-UPGRADE",       # e0043, with rollback and the original routine
                                    "L3-M7-UPGRADE",       # the release that adds e0042, with a failure and rollback
                                    "L3-RENEWAL",          # two approvals in a row for one release
                                    "L3-RELEASE-UPGRADE"})  # BL-08: the installed e0035 schema reaches this release
        plan = (REPO / "docs/engineering/FINAL-01.md").read_text()
        for _, fn, rows, _ in l3.CASES:
            self.assertTrue(fn.__doc__)
            for row in rows:
                self.assertIn(row.split("-")[0], ("OPS", "REM"))
                self.assertIn(row, plan.replace("OPS-01/02", "OPS-01 OPS-02"))
        self.assertEqual([c[3] for c in l3.CASES].count(True), 1)   # only the deployment case exports a checkout

    def test_renewal_and_code_only_cases_start_at_the_newest_schema(self):
        stages = l3.rehearse_module()["STAGES"]
        self.assertEqual(l3.NEWEST, len(stages) - 1)
        files = [name for name, _, _ in stages[l3.NEWEST].chain(REPO)]
        self.assertEqual([path.name for path in pg.Postgres(m12=True).migration_files()[-len(files):]], files)

    def test_without_docker_every_case_is_not_run(self):
        lines = []
        with mock.patch.object(l3.pgmod, "docker_ready", return_value="docker unavailable (test)"), \
                mock.patch.object(l3, "L3Env", side_effect=AssertionError("no environment without Docker")):
            code = l3.run(l3.CASES, out=lambda *a, **k: lines.append(a[0]))
        self.assertEqual(code, 3)
        self.assertTrue(lines[-1].startswith(f"0/{len(l3.CASES)} passed, 0 failed, {len(l3.CASES)} not run"))

    def test_leftovers_of_this_run_fail_and_other_runs_are_only_noted(self):
        class FakeEnv:
            def __init__(self, keep_on_failure=False):
                self.pg = mock.Mock(name="pg")
                self.pg.name, self.pg.volume = "dincharya-l3test-mine", "dincharya-l3test-mine-data"
                self.shared, self.cleanup_error, self.failed = {}, None, False
            up = boot = close = lambda self: None

        case = [("L3-X", lambda env: None, ("OPS-05",), False)]
        for left, code in ((["dincharya-l3test-mine"], 1), (["dincharya-l3test-other"], 0), ([], 0)):
            with self.subTest(left=left), mock.patch.object(l3.pgmod, "docker_ready", return_value=None), \
                    mock.patch.object(l3, "L3Env", FakeEnv), mock.patch.object(
                        l3, "scoped_inventory", return_value=dict(containers=left, volumes=[], restore_scratches=[])):
                self.assertEqual(l3.run(case, out=lambda *a, **k: None), code)

    def test_backup_and_verify_binds_the_capture_to_the_restore_plan(self):
        state = (({"slot": ["id"]}, {"slot": [1, "d"]}, {"seq": "1"}), {"history_sha256": HEX})
        seen = {}

        def reader(container, role):
            self.assertEqual(role, "personal_backup")
            return lambda statement: "t" if statement in ("SCHEMA", "SENDING") else json.dumps(state[1])

        def verify_restore(plan, output, passphrase):
            seen["plan"], seen["passphrase"] = plan, passphrase
            record = (Path(plan["archive_root"]) / f"{plan['archive_sha256']}.capture.json").read_bytes()
            seen["record"] = json.loads(record)
            self.assertEqual(sha256(record).hexdigest(), plan["capture_sha256"])
            return dict(inventory_equal=True, history_equal=True, tables=60, rows=3)

        R = dict(reader=reader, SCHEMA_RELEASE="SCHEMA", SENDING="SENDING", inventory=lambda live: state[0],
                 _ciphertext=lambda root, digest: None, SCOPE_RELEASE="parked release capture",
                 verify_restore=verify_restore)
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            os.chmod(d, 0o700)
            (d / "cert.pem").write_bytes(b"cert")
            (d / "key.pem").write_bytes(b"key")
            out = l3.backup_and_verify("c1", d / "work", d / "op", lambda *a: b'{"ciphertext_sha256":"%s"}' % HEX.encode(),
                                       REV, (d / "cert.pem", d / "key.pem", b"pw"), rehearse=R)
        self.assertEqual(out["archive_sha256"], HEX)
        self.assertEqual(seen["passphrase"], b"pw")
        self.assertEqual(seen["record"]["scope"], "parked release capture")
        self.assertEqual(seen["record"]["fingerprints"], {"slot": [1, "d"]})
        self.assertEqual(seen["plan"]["recipient_sha256"], sha256(b"cert").hexdigest())
        self.assertLessEqual(seen["plan"]["expires"] - seen["plan"]["opens"], 7200)

    def test_backup_refuses_a_database_that_changed_during_the_archive(self):
        counter = iter(range(10))
        R = dict(reader=lambda c, r: (lambda s: "t" if s in ("S", "N") else "{}"), SCHEMA_RELEASE="S", SENDING="N",
                 inventory=lambda live: ({}, {"slot": [next(counter), "x"]}, {}), _ciphertext=lambda *a: None,
                 SCOPE_RELEASE="x", verify_restore=lambda *a: self.fail("restore after a changed capture"))
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            os.chmod(d, 0o700)
            (d / "c").write_bytes(b"c")
            with self.assertRaises(l3.Fail):
                l3.backup_and_verify("c1", d / "w", d, lambda *a: b'{"ciphertext_sha256":"%s"}' % HEX.encode(), REV,
                                     (d / "c", d / "c", b"p"), rehearse=R)


class CaseResources(unittest.TestCase):
    """Review of 479f7b2: a container a case creates (the L3-DAILY-RESTORE target) is tracked as this run's own."""

    def test_a_leftover_case_resource_is_this_runs_cleanup_failure(self):
        class FakeEnv:
            def __init__(self, keep_on_failure=False):
                self.pg = mock.Mock(name="pg"); self.pg.name, self.pg.volume = "dincharya-l3test-pg", "dincharya-l3test-v"
                self.shared, self.cleanup_error, self.failed = {}, None, False
            up = boot = close = lambda self: None

        def case(env):
            env.resources.append("dincharya-l3test-restore-x")

        lines = []
        with mock.patch.object(l3.pgmod, "docker_ready", return_value=None), mock.patch.object(l3, "L3Env", FakeEnv), \
                mock.patch.object(l3, "scoped_inventory", return_value=dict(
                    containers=["dincharya-l3test-restore-x"], volumes=[], restore_scratches=[])):
            code = l3.run([("L3-X", case, ("OPS-04",), False)], out=lambda *a, **k: lines.append(a[0]))
        self.assertEqual(code, 1)
        self.assertTrue(any(line.startswith("PASS  L3-X") for line in lines), lines)     # the case itself passed
        self.assertIn("1/2 passed, 1 failed", lines[-1])                                 # + CLEANUP:inventory

    def test_the_restore_case_checks_removal_by_id(self):
        source = Path(l3.__file__).read_text()
        self.assertIn('["docker", "rm", "-f", "-v", target]', source)
        self.assertIn('raise Fail(f"restore target {name} was not removed', source)


class Attended(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        os.chmod(self.dir, 0o700)
        self.config = dict(revision=REV, env_file="/home/o/env", custody_sha256=HEX, operator_root=str(self.dir / "root"),
                           db_container=HEX, recipient_pem="/home/o/r.pem", recipient_sha256=HEX,
                           recovery_key="/home/o/k.pem", recovery_key_sha256=HEX, evidence=str(self.dir / "ev"),
                           probe_title="L3 probe")
        self.config_path = self.write("config.json", json.dumps(self.config).encode())
        self.probe = dict(head=REV, clean=True, host="daemon-1")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, data, mode=0o600):
        path = self.dir / name
        path.write_bytes(data)
        os.chmod(path, mode)
        return path

    def plan(self, now=1000):
        raw = att.render(self.config_path, 2, now=now, probe=self.probe)
        return self.write("plan.json", raw), sha256(raw).hexdigest(), raw

    def test_plan_is_deterministic_and_lists_every_step_with_its_rows(self):
        _, digest, raw = self.plan()
        self.assertEqual(raw, att.render(self.config_path, 2, now=1000, probe=self.probe))
        plan = json.loads(raw)
        self.assertEqual([s["id"] for s in plan["steps"]], att.ORDER)
        rows = {r for s in plan["steps"] for r in s["rows"]}
        self.assertEqual(rows, {"OPS-01", "OPS-02", "OPS-04", "OPS-05", "REM-08"})
        self.assertIn("scripts/daily-host.sh " + REV, json.dumps(plan))
        self.assertEqual(plan["expires"] - plan["opens"], 7200)
        self.assertEqual(set(att.TABLE), set(att.ORDER))

    def test_approved_plan_verifies(self):
        path, digest, _ = self.plan()
        plan, got = att.verify(path, digest, now=1500, probe=self.probe)
        self.assertEqual((got, plan["config"]), (digest, self.config))

    def test_verify_rejects_config_revision_mismatch_and_extended_window(self):
        _, _, raw = self.plan()
        for changed, expected in ((dict(revision="d" * 40), "command revision"),
                                  (dict(expires=1000 + att.MAX_WINDOW + 1), "approved window")):
            data = l3.canonical(dict(json.loads(raw), **changed))
            path = self.write("different.json", data)
            with self.assertRaisesRegex(att.Refused, expected):
                att.verify(path, sha256(data).hexdigest(), now=1500, probe=dict(self.probe, head=changed.get("revision", REV)))

    def test_stop_and_database_must_match_the_actual_daily_host_command(self):
        ctx = self.context()
        with mock.patch.object(att.subprocess, "run") as run:
            def inspect(root, db):
                binds = [dict(source=root, type="bind", target="/run/daily")]
                return [mock.Mock(stdout=json.dumps(dict(services=dict(operator=dict(volumes=binds))))),
                        mock.Mock(stdout=db)]

            run.side_effect = inspect(self.config["operator_root"], HEX)
            att.check_target(ctx)
            run.side_effect = inspect("/somewhere/else", HEX)
            with self.assertRaisesRegex(att.Refused, "STOP directory"):
                att.check_target(ctx)
            run.side_effect = inspect(self.config["operator_root"], "b" * 64)
            with self.assertRaisesRegex(att.Refused, "database differs"):
                att.check_target(ctx)

    def test_a_daily_approval_is_accepted_but_the_attended_window_still_bounds_the_run(self):
        ctx = self.context()
        now = int(time.time())
        def approval(start, end):
            rule = dict(owner=11, bot=12, bot_username="l3_bot", revision=REV, host=ctx.plan["host"], profile="daily",
                        start=start, end=end, commands=[])
            self.write("root/approval.json", json.dumps(rule).encode())

        for days in (7, 35):
            approval(now - 5, now - 5 + days * 86400)
            att.check_window(ctx, 1200)
        with self.assertRaisesRegex(att.Refused, "remaining"):
            att.check_window(ctx, ctx.plan["expires"] - now + 1)
        approval(now - 5, now + 2000)
        with self.assertRaisesRegex(att.Refused, "7 or 35 days"):
            att.check_window(ctx, 1200)
        approval(now + 900 - 604800, now + 900)
        with self.assertRaisesRegex(att.Refused, "remaining"):
            att.check_window(ctx, 1200)
        rule = json.loads((Path(self.config["operator_root"]) / "approval.json").read_bytes())
        self.write("root/approval.json", json.dumps(dict(rule, start=now + 300, end=now + 300 + 604800)).encode())
        with self.assertRaisesRegex(att.Refused, "approval opens at .* IST; run the same command after that"):
            att.check_window(ctx, 1200)

    def test_a5_text_matches_the_daily_approval_and_the_six_hour_window(self):
        a5 = next(s for s in att.steps(self.config) if s["id"] == "A5-START")
        self.assertFalse([c for c in a5["checks"] if "ends within the plan" in c])
        self.assertIn("daily approval is open", a5["checks"][0])
        self.assertEqual(att.MAX_WINDOW, 6 * 3600)

    def test_a_journal_scrub_that_expires_inside_the_window_is_refused_before_the_reboot(self):
        ctx, day = self.context(), 24 * 3600
        journal = Path(self.config["operator_root"]).parent / "journal"
        journal.mkdir(mode=0o700)
        for age, accepted in ((0, True), (60, False)):
            scrubbed = (ctx.plan["expires"] - day - age) * 10**9
            path = journal / "segments.json"
            path.write_text(json.dumps(dict(scrubbed_ns=scrubbed)))
            path.chmod(0o600)
            if accepted:
                att.check_scrub(ctx, {"/run/daily-journal": str(journal)})
            else:
                with self.assertRaisesRegex(att.Refused, "scrub expires"):
                    att.check_scrub(ctx, {"/run/daily-journal": str(journal)})

    def test_the_guard_parks_the_runtime_at_the_end_of_the_window_without_its_driver(self):
        ctx = self.context()
        ctx.stop_file.parent.mkdir(exist_ok=True)
        ctx.stop_file.unlink(missing_ok=True)
        ctx.plan["expires"] = time.time() + 1
        att.start_guard(ctx)
        self.assertFalse(ctx.stop_file.exists())
        self.assertNotEqual(os.getsid(ctx.guard.pid), os.getsid(0))
        self.assertEqual(ctx.guard.wait(15), 0)
        self.assertEqual(ctx.stop_file.stat().st_mode & 0o777, 0o600)

    def test_the_guard_ends_with_the_driver_once_stop_is_back(self):
        ctx = self.context()
        ctx.stop_file.parent.mkdir(exist_ok=True)
        ctx.stop_file.unlink(missing_ok=True)
        ctx.plan["expires"] = time.time() + 600

        def step(ctx, progress=None):
            ctx.stop_required = True
            att.start_guard(ctx)
            raise RuntimeError("interrupted")

        with mock.patch.object(att, "_execute", side_effect=step), self.assertRaises(RuntimeError):
            att.execute(ctx)
        self.assertTrue(ctx.stop_file.exists())
        self.assertIsNotNone(ctx.guard.poll())

    def test_waits_follow_the_wall_clock_when_it_is_stepped_back(self):
        now = [1000.0]

        def pause(seconds):   # the wall clock loses 3 % of the elapsed time
            now[0] += seconds * 0.97

        l3.wall_sleep(360, clock=lambda: now[0], pause=pause)
        self.assertGreaterEqual(now[0], 1360)
        l3.wall_sleep(-5, clock=lambda: now[0], pause=mock.Mock(side_effect=AssertionError))
        self.assertIs(self.context().sleep, l3.wall_sleep)

    def test_telegram_probe_joins_the_actual_reservation_and_parks_before_owner_input(self):
        ctx = self.context()
        ctx.child = mock.Mock()
        ctx.child.poll.return_value = None
        ctx.sleep = mock.Mock()
        ctx.health = mock.Mock(return_value=dict(worker=False, pending=1, oldest_due_seconds=25))
        ctx.start_host = mock.Mock(return_value=ctx.child)
        ctx.wait_health = mock.Mock(return_value=dict(poller=True, worker=True, uncertain=0))
        now = att.datetime.now(l3.IST)
        due = int((now + att.timedelta(minutes=13)).replace(second=0, microsecond=0).timestamp())
        live = mock.Mock(side_effect=[f"pending|{due - 360}\npending|{due}",
                                     "cancelled|0||\nsent|1|14|15", "1"])
        ctx.reader = lambda: live

        def answer(prompt, expected):
            if expected == "removed":
                ctx.stop_file.unlink()
            if expected == "yes":
                self.assertTrue(ctx.stop_file.exists())

        ctx.confirm = answer
        with mock.patch.object(att, "check_window"), mock.patch.object(att, "check_target"), \
                mock.patch.object(att, "datetime") as clock:
            clock.now.return_value = now
            result = att.a7_delivery_missed(ctx)
        self.assertEqual(result["journal_sent"], 1)
        sql = live.call_args.args[0]
        self.assertIn("journal_delivery_reservation r USING(operation)", sql)
        self.assertIn(f"r.starts)={due}", sql)
        self.assertIn("r.minutes=0 AND r.attempt=1", sql)
        self.assertIn("j.chat=14 AND j.message=15", sql)

    def test_refusals(self):
        path, digest, _ = self.plan()
        cases = [
            (None, {}, "owner approval required"),
            ("0" * 64, {}, "does not match"),
            (digest, dict(now=1000 + 7200), "outside the approved window"),
            (digest, dict(probe=dict(self.probe, clean=False)), "checkout differs"),
            (digest, dict(probe=dict(self.probe, head="c" * 40)), "checkout differs"),
            (digest, dict(probe=dict(self.probe, host="other")), "Docker daemon differs"),
        ]
        for approval, kw, reason in cases:
            with self.subTest(reason=reason):
                with self.assertRaisesRegex(att.Refused, reason):
                    att.verify(path, approval, **{"now": 1500, "probe": self.probe, **kw})
        self.write("config.json", json.dumps(dict(self.config, probe_title="L3 other")).encode())
        with self.assertRaisesRegex(att.Refused, "configuration changed"):
            att.verify(path, digest, now=1500, probe=self.probe)

    def test_run_without_approval_executes_nothing(self):
        path, _, _ = self.plan(now=None)
        out = []
        with mock.patch.dict(os.environ, {att.APPROVAL_ENV: ""}), \
                mock.patch.object(att, "execute", side_effect=AssertionError("executed without approval")):
            self.assertEqual(att.main_run(path, None, out=lambda m, **k: out.append(m)), 3)
            self.assertEqual(att.main_run(path, "f" * 64, out=lambda m, **k: out.append(m)), 3)
        self.assertTrue(all(line.startswith("REFUSED (not run)") for line in out))
        self.assertFalse((self.dir / "ev").exists())

    def test_configuration_must_be_private_and_exact(self):
        self.write("loose.json", json.dumps(self.config).encode(), mode=0o644)
        with self.assertRaisesRegex(att.Refused, "owner-only"):
            att.load_config(self.dir / "loose.json")
        self.write("short.json", json.dumps({k: v for k, v in self.config.items() if k != "evidence"}).encode())
        with self.assertRaisesRegex(att.Refused, "fields"):
            att.load_config(self.dir / "short.json")
        self.write("rel.json", json.dumps(dict(self.config, env_file="env")).encode())
        with self.assertRaisesRegex(att.Refused, "absolute"):
            att.load_config(self.dir / "rel.json")

    def context(self):
        _, digest, raw = self.plan(now=int(time.time()) // 3600 * 3600)
        (self.dir / "root").mkdir(mode=0o700, exist_ok=True)
        ctx = att.Context(json.loads(raw), digest, out=lambda *a, **k: None)
        ctx.boot = lambda: self.boot
        return ctx

    def table(self, calls, fail=None):
        def step(name):
            def fn(ctx, progress=None):
                calls.append(name)
                if name == fail:
                    raise RuntimeError("boom")
                if name == "A2-PERSISTENCE-BASELINE":
                    return dict(boot_id=ctx.boot())
                if name == "A3-REBOOT":
                    return att.a3_reboot(ctx, progress)
                return {}
            return fn
        return {name: step(name) for name in att.ORDER}

    def test_execution_pauses_for_a_real_reboot_and_resumes(self):
        self.boot, calls = "boot-1", []
        ctx = self.context()
        self.assertEqual(att.execute(ctx, self.table(calls)), 3)
        self.assertEqual(calls, att.ORDER[:4])
        self.assertEqual(att.execute(self.context(), self.table(calls)), 3)   # same boot: still paused
        self.boot = "boot-2"
        self.assertEqual(att.execute(self.context(), self.table(calls)), 0)
        self.assertEqual(calls[-6:], att.ORDER[3:])
        report = json.loads((self.dir / "ev" / "l3-attended-report.json").read_text())
        self.assertEqual(report["steps"]["A3-REBOOT"]["boot_id_after"], "boot-2")

    def test_failure_recreates_stop_and_resume_restarts_from_a5(self):
        self.boot, calls = "boot-1", []
        progress = dict(plan_sha256=None, done=att.ORDER[:6], results={"A2-PERSISTENCE-BASELINE": {"boot_id": "x"}})
        ctx = self.context()
        progress["plan_sha256"] = ctx.digest
        ctx.save(progress)
        self.assertEqual(att.execute(ctx, self.table(calls, fail="A7-DELIVERY-MISSED")), 1)
        self.assertEqual(calls, ["A5-START", "A6-DUPLICATE-WORKER", "A7-DELIVERY-MISSED"])
        self.assertTrue((self.dir / "root" / "STOP").exists())
        saved = json.loads((self.dir / "ev" / "progress.json").read_text())
        self.assertEqual(saved["results"]["A7-DELIVERY-MISSED"]["status"], "FAIL")

    def test_evidence_of_another_plan_is_refused(self):
        self.boot = "b"
        ctx = self.context()
        ctx.save(dict(plan_sha256="0" * 64, done=[], results={}))
        with self.assertRaisesRegex(att.Refused, "different plan"):
            att.execute(ctx, self.table([]))

    def test_interrupt_at_probe_parks_runtime_and_refuses_probe_replay(self):
        self.boot = "boot-2"
        ctx = self.context()
        ctx.save(dict(plan_sha256=ctx.digest, done=att.ORDER[:5], results={}))
        table = self.table([])

        def live(ctx):
            ctx.child = mock.Mock()
            return {}

        table["A5-START"] = live
        table["A7-DELIVERY-MISSED"] = mock.Mock(side_effect=KeyboardInterrupt)
        with self.assertRaises(KeyboardInterrupt):
            att.execute(ctx, table)
        self.assertTrue(ctx.stop_file.exists())
        ctx.stop_file.unlink()  # simulate a detached runtime with STOP absent
        with self.assertRaisesRegex(att.Refused, "probe already started"):
            att.execute(self.context(), table)
        self.assertTrue(ctx.stop_file.exists())

    def test_terminal_hangup_parks_detached_runtime(self):
        # Real signals in a subprocess. All personal operations are replaced.
        program = """
import os, signal, sys
from pathlib import Path
from unittest import mock
from tools.l2test import l3attended as att
ctx = mock.Mock()
ctx.create_stop.side_effect = Path(sys.argv[1]).touch
att.verify = lambda *_: ({}, "digest")
att.Context = lambda *_args, **_kwargs: ctx
att._execute = lambda *_: os.kill(os.getpid(), signal.SIGHUP)
raise SystemExit(att.main_run(None, "digest"))
"""
        stop = self.dir / "STOP"
        result = subprocess.run([os.sys.executable, "-B", "-c", program, str(stop)], cwd=REPO,
                                capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertTrue(stop.exists())

    def test_resume_never_prompts_to_remove_stop_while_old_worker_is_running(self):
        ctx = self.context()
        ctx.create_stop()
        ctx.health = lambda: dict(poller=False, worker=True, uncertain=0)
        ctx.confirm = mock.Mock()
        with mock.patch.object(att, "check_target"), self.assertRaisesRegex(att.Refused, "ownership"):
            att.a5_start(ctx)
        ctx.confirm.assert_not_called()
        self.assertTrue(ctx.stop_file.exists())

    def test_duplicate_compose_failure_is_not_ownership_evidence(self):
        ctx = self.context()
        ctx.child = mock.Mock()
        ctx.child.poll.return_value = None
        ctx.start_host = mock.Mock()
        ctx.start_host.return_value.wait.return_value = 1
        ctx.health = lambda: dict(poller=True, worker=True)
        log = ctx.evidence / "host-duplicate.log"
        log.write_text("Compose configuration failed\n")
        with self.assertRaisesRegex(att.Refused, "release refusal"):
            att.a6_duplicate(ctx)
        log.write_text("Daily release stopped: Exception\n")
        self.assertTrue(att.a6_duplicate(ctx)["release_refusal"])

    def test_private_template_reads_only_git_and_cannot_overwrite(self):
        target = self.dir / "worksheet.json"
        with mock.patch.object(att, "probe_source", side_effect=AssertionError):
            att.write_template(target)
            with self.assertRaises(FileExistsError):
                att.write_template(target)
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        config = json.loads(target.read_text())
        self.assertEqual(set(config), att.CONFIG_FIELDS)
        self.assertRegex(config["revision"], r"^[a-f0-9]{40}$")
        with self.assertRaises(att.Refused):
            att.load_config(target)

    def test_failed_progress_write_parks_before_propagating(self):
        self.boot = "boot-2"
        ctx = self.context()
        ctx.save(dict(plan_sha256=ctx.digest, done=att.ORDER[:5], results={}))
        table = self.table([])
        ctx.save = mock.Mock(side_effect=OSError("disk full"))

        def live(ctx):
            ctx.child = mock.Mock()
            return {}

        table["A5-START"] = live
        with self.assertRaisesRegex(OSError, "disk full"):
            att.execute(ctx, table)
        self.assertTrue(ctx.stop_file.exists())


if __name__ == "__main__":
    unittest.main()
