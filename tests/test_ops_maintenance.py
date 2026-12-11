"""Offline tests for OPS-MAINTENANCE-01. Fakes only: no Docker, database, network or scheduler.

If the default temporary directory is unusable, run with TMPDIR=/dev/shm.
"""
from datetime import datetime
from hashlib import sha256
from io import StringIO
from pathlib import Path
import importlib.util
import json
import os
import re
import tempfile
import time
import unittest

import httpx

from dincharya import ops_maintenance as ops
from dincharya.reminders import DeliveryUncertain, process_batch

ROOT = Path(__file__).resolve().parent.parent
REV, DB = "a" * 40, "b" * 64
DOCKER = "11111111-2222-3333-4444-555555555555"
# 2027-01-15 08:30 UTC = 14:00 IST, inside the daytime window.
NOW = int(datetime(2027, 1, 15, 8, 30).replace(tzinfo=ops.timezone.utc).timestamp())
CONF = """
CHECKOUT={d}/checkout
REVISION=%s
COMPOSE_ENV={d}/compose.env
CUSTODY_SHA256=%s
APPROVAL_SHA256={approval}
OPERATOR_ROOT={d}/op
DOCKER_ID=%s
DB_CONTAINER=%s
SPOOL_DIR={d}/spool
CERT={d}/cert.pem
CERT_SHA256=%s
JOURNAL={d}/journal
TIP={d}/tip
JOURNAL_CUSTODY={d}/custody
PYTHON=/usr/bin/python3
STATE_DIR={d}/state
PGDUMP_BINARY=/usr/lib/postgresql/17/bin/pg_dump
PGDUMP_SHA256=%s
PGDUMP_PASSFILE={d}/pgpass
PGDUMP_HOST=/run/pg
EXIT_WAIT_SECONDS=20
DOCKER_WAIT_SECONDS=10
POLL_SECONDS=1
""" % (REV, "c" * 64, DOCKER, DB, "d" * 64, "e" * 64)
PARKED = dict(enabled=True, poller=False, worker=False, pending=0, uncertain=0, ui_unsettled=0, oldest_due_seconds=0)


def load_script(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / "scripts" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeRunner:
    """Scripted external commands. ``fail`` names steps whose command returns nonzero."""
    def __init__(self, scrubbed_ns=None, fail=(), ps=None, health=None, docker=DOCKER, checkpoint="checkpoint sealed",
                 authenticated=None):
        self.calls, self.kw, self.fail, self.docker = [], [], set(fail), docker
        self.ps = ps or (lambda: "")
        self.scrubbed_ns = scrubbed_ns if scrubbed_ns is not None else NOW * 10**9 + 1
        self.health = health or dict(PARKED)
        self.checkpoint, self.authenticated = checkpoint, authenticated

    def run(self, argv, **kw):
        self.calls.append(argv)
        self.kw.append(kw)
        text = " ".join(argv)

        def out(step, value=""):
            return ops.Result(1 if step in self.fail else 0, "" if step in self.fail else value)
        if "rev-parse" in argv:
            return out("precheck", REV + "\n")
        if "status" in argv or argv[0] == "sha256sum":
            return out("precheck")
        if argv[:2] == ["docker", "info"]:
            return out("docker", self.docker + "\n")
        if argv[:2] == ["docker", "inspect"]:
            return out("precheck", DB + "\n")
        if argv[:2] == ["docker", "ps"]:
            return ops.Result(0, self.ps())
        if argv[:2] == ["docker", "stop"]:
            return ops.Result(0)
        if "daily-scrub-age.py" in text:
            return ops.Result(0, json.dumps(dict(scrubbed_ns=self.authenticated))) if self.authenticated else ops.Result(1)
        if "daily-checkpoint.py" in text:
            return out("checkpoint", self.checkpoint + "\n")
        if "daily-backup.sh" in text:
            return out("backup")
        if "rehearse-release-migration.py" in text:
            return out("scrub", json.dumps(dict(scrubbed_ns=self.scrubbed_ns)))
        if argv[:2] == ["docker", "exec"]:
            return out("health", json.dumps(self.health))
        raise AssertionError("unexpected command " + text)

    def steps(self):
        names = []
        for argv in self.calls:
            text = " ".join(argv)
            for key, step in (("daily-checkpoint", "checkpoint"), ("daily-backup", "backup"), ("rehearse-release", "scrub"), ("docker exec", "health")):
                if key in text:
                    names.append(step)
        return names


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        os.chmod(self.d, 0o700)
        (self.d / "op").mkdir(mode=0o700)
        self.approve(start=NOW - 100, end=NOW + 10**6)
        self.cfg = self.config()
        self.state = ops.State(self.d / "state", echo=False)
        self.state.ensure()
        self.sent = []
        self.notifier = ops.Notifier(self.state, self.sent.append, lambda: NOW)
        self.now, self.sleeps = [NOW], []

    def approve(self, **kw):
        body = dict(start=NOW - 100, end=NOW + 10**6, owner=903, bot=904)
        body.update(kw)
        (self.d / "op/approval.json").write_text(json.dumps(body))

    def config(self, **extra):
        digest = extra.pop("APPROVAL_SHA256", sha256((self.d / "op/approval.json").read_bytes()).hexdigest())
        text = CONF.format(d=self.d, approval=digest) + "".join(f"{k}={v}\n" for k, v in extra.items())
        return ops.parse_config(text, str(self.d / "maintenance.conf"))

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now[0] += seconds

    def maintain(self, runner, cfg=None, **kw):
        return ops.run_maintenance(cfg or self.cfg, runner, ROOT, state=self.state, notifier=self.notifier, clock=lambda: self.now[0],
                                   sleep=self.sleep, monotonic=lambda: self.now[0], **kw)

    def stop(self):
        return self.d / "op/STOP"

    def supervisor_alive(self):
        alive = ops.FileLock(self.state.dir / "supervisor.lock")
        self.assertTrue(alive.try_acquire())
        self.addCleanup(alive.release)

    def required(self, **extra):
        return self.config(CHECKPOINT="required", **extra)


class DeadlineArithmetic(unittest.TestCase):
    def test_next_start_is_scrub_plus_22_hours_and_expiry_24(self):
        ns = NOW * 10**9
        self.assertEqual(ops.next_latest_start(ns), NOW + 22 * 3600)
        self.assertEqual(ops.scrub_expiry(ns) - ops.next_latest_start(ns), 7200)

    def test_matches_runtime_scrub_limit(self):
        from dincharya.segmented_journal import SCRUB_MAX_AGE_NS
        self.assertEqual(ops.SCRUB_MAX_S * 10**9, SCRUB_MAX_AGE_NS)

    def test_ist_rendering(self):
        self.assertEqual(ops.iso(0, ops.IST), "1970-01-01 05:30 IST")


class Eligibility(Base):
    """Finding 7: deadline-aware eligibility for an hourly trigger."""
    def check(self, scrub_age_h, now=NOW, **status):
        return ops.eligible(self.cfg, status, (now - int(scrub_age_h * 3600)) * 10**9, now)

    def test_daytime_run_after_min_interval(self):
        self.assertEqual(self.check(20)[0], True)
        self.assertEqual(self.check(6)[0], False)

    def test_outside_daytime_window_waits_unless_deadline_near(self):
        night = NOW + 8 * 3600            # 22:00 IST
        self.assertFalse(self.check(14, night)[0])                # 14 h old, night: wait for tomorrow's daytime
        self.assertTrue(self.check(18, night)[0])                 # within LEAD_HOURS (4) of the +22 h point: runs at night

    def test_min_interval_never_suppresses_at_or_past_latest_start(self):
        cfg = self.config(MIN_INTERVAL_HOURS="40")
        for age in (18, 22, 23, 30):
            self.assertTrue(ops.eligible(cfg, {}, (NOW - age * 3600) * 10**9, NOW + 8 * 3600)[0], age)

    def test_no_record_runs_and_required_checkpoint_outstanding_runs(self):
        self.assertTrue(ops.eligible(self.cfg, {}, None, NOW)[0])
        cfg = self.required()
        self.assertTrue(ops.eligible(cfg, {"checkpoint_done_ist_date": "2020-01-01"}, (NOW - 3600) * 10**9, NOW)[0])
        today = datetime.fromtimestamp(NOW, ops.IST).date().isoformat()
        self.assertFalse(ops.eligible(cfg, {"checkpoint_done_ist_date": today}, (NOW - 3600) * 10**9, NOW)[0])

    def test_triggers_are_hourly(self):
        self.assertIn("OnCalendar=hourly", (ROOT / "ops/maintenance/systemd/dincharya-maintenance.timer").read_text())
        self.assertIn("<Interval>PT1H</Interval>", (ROOT / "ops/maintenance/windows/dincharya-maintenance.task.xml").read_text())

    def test_maintenance_uses_authenticated_scrub_over_status(self):
        runner = FakeRunner(authenticated=(NOW - 3600) * 10**9)           # authenticated scrub is recent
        self.state.write({"last_result": "pass", "scrubbed_ns": (NOW - 30 * 3600) * 10**9})   # stale status would force a run
        self.assertEqual(self.maintain(runner), 0)
        self.assertEqual(runner.steps(), [])


class ConfigTests(Base):
    def test_rejects_unknown_expansion_relative_and_missing(self):
        for bad in ("BOGUS=1", "CHECKOUT=$HOME/x", "CHECKOUT=relative", "CHECKOUT=/a/../b", "CHECKPOINT=maybe"):
            with self.assertRaises(ValueError, msg=bad):
                ops.parse_config(CONF.format(d=self.d, approval="f" * 64) + bad + "\n")
        with self.assertRaises(ValueError):
            ops.parse_config("REVISION=" + REV)

    def test_model_mode_and_restart_mode_are_not_configurable(self):       # finding 14
        for key in ("MODEL_MODE=live", "MODEL_MODE=mock", "RESTART_MODE=supervisor"):
            with self.assertRaises(ValueError):
                self.config(**dict([key.split("=")]))
        self.assertEqual(ops.MODEL_MODE, "mock")

    def test_required_checkpoint_needs_pins(self):
        text = CONF.format(d=self.d, approval="f" * 64).replace("PGDUMP_HOST=/run/pg", "")
        with self.assertRaises(ValueError):
            ops.parse_config(text + "CHECKPOINT=required\n")
        ops.parse_config(text)

    def test_config_file_must_not_be_world_writable(self):
        path = self.d / "c.conf"
        path.write_text(CONF.format(d=self.d, approval="f" * 64))
        path.chmod(0o666)
        with self.assertRaises(PermissionError):
            ops.load_config(path)
        path.chmod(0o600)
        self.assertEqual(ops.load_config(path).source, str(path))

    def test_example_config_parses_with_placeholders(self):
        text = (ROOT / "ops/maintenance/maintenance.conf.example").read_text().replace("OWNER", "x")
        ops.parse_config(text.replace("REV/", "r/").replace("RECIPIENT", "r"))

    def test_waits_must_fit_scheduler_limit_and_scheduler_limits_match(self):       # finding 5
        with self.assertRaises(ValueError):
            self.config(EXIT_WAIT_SECONDS="9000")
        self.assertLess(ops.worst_case_seconds(self.cfg), ops.SCHEDULER_LIMIT_SECONDS)
        self.assertIn("PT3H", (ROOT / "ops/maintenance/windows/dincharya-maintenance.task.xml").read_text())
        self.assertIn("TimeoutStartSec=3h", (ROOT / "ops/maintenance/systemd/dincharya-maintenance.service").read_text())


class DryRun(Base):
    def test_plan_lists_every_step_in_order_without_effects(self):        # finding 15
        out = StringIO()
        ops.print_plan(self.cfg, ROOT, out)
        text = out.getvalue()
        positions = [text.index(f". {s}:") for s in ops.STEPS]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("only the configuration file was read", text)
        self.assertNotIn("nothing executed, no file read", text)
        self.assertFalse(self.stop().exists())
        self.assertEqual(list(self.state.dir.iterdir()), [])

    def test_scrub_precedes_checkpoint_in_plan(self):                    # finding 6
        self.assertEqual(ops.STEPS.index("scrub") + 1, ops.STEPS.index("checkpoint"))

    def test_plan_argv_carries_no_secret_material(self):
        out = StringIO()
        ops.print_plan(self.required(), ROOT, out)
        low = out.getvalue().lower()
        for forbidden in ("password", "token", "passphrase"):
            self.assertNotIn(forbidden, low)
        self.assertNotIn("journal.key", low)


class Sequencing(Base):
    def test_success_orders_scrub_first_and_records_deadline(self):       # findings 6, 10
        runner = FakeRunner()
        cfg = self.required()
        self.assertEqual(self.maintain(runner, cfg), 0)
        self.assertEqual(runner.steps(), ["scrub", "checkpoint", "backup", "health"])
        status = self.state.read()
        self.assertEqual((status["last_result"], status["checkpoint"]), ("pass", "sealed"))
        self.assertEqual(status["next_latest_start"], ops.next_latest_start(runner.scrubbed_ns))
        self.assertIn("next_latest_start=", self.state.scrub_log.read_text())
        self.assertEqual(self.sent, [])

    def test_each_step_failure_fails_closed_latches_and_notifies_once(self):
        expected = dict(precheck=[], scrub=["scrub"], checkpoint=["scrub", "checkpoint"], backup=["scrub", "checkpoint", "backup"],
                        health=["scrub", "checkpoint", "backup", "health"])
        for step, ran in expected.items():
            with self.subTest(step=step):
                self.setUp()
                runner = FakeRunner(fail=[step])
                self.assertEqual(self.maintain(runner, self.required()), 1)
                self.assertEqual(runner.steps(), ran)
                self.assertEqual(self.state.read()["failed_step"], step)
                self.assertEqual(len(self.sent), 1)
                self.assertTrue(self.state.fenced())
                self.assertTrue(self.state.alert.exists())

    def test_notice_reports_actual_stop_and_pause_state(self):           # finding 4
        self.maintain(FakeRunner(fail=["precheck"]))
        self.assertIn("STOP absent, maintenance pause absent", self.sent[0])
        self.setUp()
        self.supervisor_alive()
        self.maintain(FakeRunner(fail=["backup"]))
        self.assertIn("STOP absent, maintenance pause present", self.sent[0])

    def test_stale_or_malformed_scrub_timestamps_are_rejected(self):     # finding 10
        for stamp in ((NOW - 600) * 10**9, float(NOW * 10**9 + 1), "x", True):
            with self.subTest(stamp=stamp):
                self.setUp()
                self.assertEqual(self.maintain(FakeRunner(scrubbed_ns=stamp)), 1)
                self.assertEqual(self.state.read()["failed_step"], "scrub")
        self.setUp()
        self.state.write({"last_result": "pass", "scrubbed_ns": NOW * 10**9 + 5})
        self.assertEqual(self.maintain(FakeRunner(scrubbed_ns=NOW * 10**9 + 5), force=True), 1)      # not newer than the last receipt
        self.assertEqual(self.state.read()["failed_step"], "scrub")

    def test_deferred_checkpoint_is_recorded_distinctly_and_not_completed(self):      # finding 10
        runner = FakeRunner(checkpoint="checkpoint deferred")
        self.assertEqual(self.maintain(runner, self.required()), 0)
        status = self.state.read()
        self.assertEqual(status["checkpoint"], "deferred")
        self.assertIsNone(status.get("checkpoint_done_ist_date"))
        self.assertIn("checkpoint=deferred", self.state.scrub_log.read_text())
        self.assertTrue(ops.eligible(self.required(), status, status["scrubbed_ns"], NOW + 3600)[0])    # next due run performs it

    def test_checkpoint_output_must_be_one_of_the_two_known_results(self):
        self.assertEqual(self.maintain(FakeRunner(checkpoint="whatever"), self.required()), 1)

    def test_health_requires_parked_runtime(self):                       # finding 9
        for field in ("poller", "worker"):
            with self.subTest(field=field):
                self.setUp()
                health = dict(PARKED, **{field: True})
                self.assertEqual(self.maintain(FakeRunner(health=health)), 1)
                self.assertEqual(self.state.read()["failed_step"], "health")
        self.setUp()
        self.assertEqual(self.maintain(FakeRunner(health=dict(PARKED, uncertain=1))), 1)

    def test_health_runs_under_bash_not_sh(self):
        argv = ops.commands(self.cfg, ROOT)["health"]
        self.assertEqual(argv[-2:], ["bash", "-s"])

    def test_operator_that_never_exits_is_bounded(self):
        runner = FakeRunner(ps=lambda: "abcdef123456\n")
        self.assertEqual(self.maintain(runner), 1)
        self.assertEqual(self.state.read()["failed_step"], "wait_exit")
        self.assertEqual(runner.steps(), [])

    def test_wait_for_exit_succeeds_once_container_gone(self):
        seq = ["abcdef123456\n", "abcdef123456\n", ""]
        runner = FakeRunner(ps=lambda: seq.pop(0) if seq else "")
        self.assertEqual(self.maintain(runner), 0)

    def test_failure_blocks_reruns_until_owner_clears_then_not_before(self):     # finding 4
        self.assertEqual(self.maintain(FakeRunner(fail=["backup"])), 1)
        again = FakeRunner()
        self.assertEqual(self.maintain(again), 3)
        self.assertEqual(again.calls, [])
        self.assertEqual(self.maintain(again, acknowledge_interrupted=True), 3)   # wrong acknowledgement for a failure
        self.assertEqual(self.maintain(again, clear_failure=True), 0)
        self.assertFalse(self.state.fenced())
        self.assertEqual(self.maintain(again), 0)

    def test_interrupted_run_is_a_durable_fence_needing_acknowledgement(self):   # finding 4
        self.state.write({"last_result": "running"})
        runner = FakeRunner()
        self.assertEqual(self.maintain(runner), 3)
        self.assertEqual(self.maintain(runner, clear_failure=True), 3)
        self.assertEqual(runner.calls, [])
        self.assertEqual(self.maintain(runner, acknowledge_interrupted=True), 0)
        self.assertEqual(self.state.read()["last_result"], "cleared")

    def test_acknowledgement_clears_pause_but_never_stop(self):
        self.stop().touch(mode=0o600)
        self.state.pause.create()
        self.state.write({"last_result": "failed"})
        self.assertEqual(self.maintain(FakeRunner(), clear_failure=True), 0)
        self.assertFalse(self.state.pause.present())
        self.assertTrue(self.stop().exists())

    def test_docker_not_ready_defers_without_latching(self):             # finding 13
        runner = FakeRunner(docker="other")
        self.assertEqual(self.maintain(runner), 4)
        self.assertFalse(self.state.fenced())
        self.assertEqual(self.sent, [])
        self.assertFalse(self.stop().exists() or self.state.pause.present())

    def test_docker_not_ready_past_latest_start_alerts_but_does_not_latch(self):
        self.state.write({"last_result": "pass", "scrubbed_ns": (NOW - 23 * 3600) * 10**9})
        self.assertEqual(self.maintain(FakeRunner(docker="other")), 4)
        self.assertEqual(len(self.sent), 1)
        self.assertFalse(self.state.fenced())

    def test_recent_scrub_is_not_due_unless_forced(self):
        self.state.write({"last_result": "pass", "scrubbed_ns": (NOW - 3600) * 10**9})
        quiet = FakeRunner()
        self.assertEqual(self.maintain(quiet), 0)
        self.assertEqual([c for c in quiet.calls if c[0] != "docker" and "daily-scrub-age" not in " ".join(c)], [])
        self.assertFalse(self.stop().exists() or self.state.pause.present())
        self.assertEqual(self.maintain(quiet, force=True), 0)

    def test_notifier_failure_never_masks_maintenance_failure(self):
        def broken(text):
            raise OSError("down")
        self.notifier = ops.Notifier(self.state, broken, lambda: NOW)
        self.assertEqual(self.maintain(FakeRunner(fail=["backup"])), 1)
        self.assertIn("not delivered", self.state.log_path.read_text())

    def test_notice_text_has_no_exception_detail(self):
        self.maintain(FakeRunner(fail=["scrub"]))
        self.assertRegex(self.sent[0], r"^Dincharya maintenance FAILED at step scrub\. STOP ")

    def test_checkpoint_skip_is_reported_not_silent(self):
        runner = FakeRunner()
        self.assertEqual(self.maintain(runner), 0)
        self.assertNotIn("checkpoint", runner.steps())
        self.assertEqual(self.state.read()["checkpoint"], "skipped")
        self.assertIn("checkpoint skipped", self.state.log_path.read_text())

    def test_downtime_reminder_note_is_logged(self):
        self.maintain(FakeRunner(health=dict(PARKED, pending=2, oldest_due_seconds=400)))
        self.assertIn("5 minute lookback", self.state.log_path.read_text())

    def test_precheck_pins_release_docker_and_database(self):            # finding 11
        self.assertEqual(self.maintain(FakeRunner(fail=["precheck"])), 1)
        runner = FakeRunner()
        self.setUp()
        self.maintain(runner)
        self.assertTrue(any(c[:2] == ["docker", "inspect"] and DB in c for c in runner.calls))


class ParkingRules(Base):
    """Finding 1: STOP is an owner-only latch; maintenance parks a supervised runtime with its own pause."""
    def test_there_is_no_automation_path_that_removes_stop(self):
        self.assertFalse(hasattr(ops, "remove_own_stop"))
        source = (ROOT / "dincharya/ops_maintenance.py").read_text()
        self.assertNotRegex(source, r"STOP[^\n]*\.unlink|unlink\(\)[^\n]*STOP")

    def test_supervised_run_uses_pause_and_clears_only_it(self):
        self.supervisor_alive()
        self.assertEqual(self.maintain(FakeRunner()), 0)
        self.assertFalse(self.state.pause.present())
        self.assertFalse(self.stop().exists())

    def test_supervised_run_never_touches_a_preexisting_stop(self):
        self.supervisor_alive()
        self.stop().touch(mode=0o600)
        inode = self.stop().stat().st_ino
        self.assertEqual(self.maintain(FakeRunner()), 0)
        self.assertEqual(self.stop().stat().st_ino, inode)

    def test_unsupervised_run_installs_stop_and_leaves_it_for_the_owner(self):
        self.assertEqual(self.maintain(FakeRunner()), 0)
        self.assertTrue(self.stop().exists())
        self.assertFalse(self.state.pause.present())

    def test_pause_changed_by_someone_else_is_not_cleared_and_run_fails(self):
        self.supervisor_alive()
        runner = FakeRunner()
        original = runner.run

        def swap(argv, **kw):
            if argv[:2] == ["docker", "exec"]:
                self.state.pause.clear_owner()
                self.state.pause.create()            # a different nonce
            return original(argv, **kw)
        runner.run = swap
        self.assertEqual(self.maintain(runner), 1)
        self.assertEqual(self.state.read()["failed_step"], "restart")
        self.assertTrue(self.state.pause.present())

    def test_pause_is_cleared_last_after_status_is_durably_recorded(self):
        self.supervisor_alive()
        seen = []
        original = self.state.pause.clear_if_mine
        self.state.pause.clear_if_mine = lambda token: (seen.append(self.state.read()["last_result"]), original(token))[1]
        self.assertEqual(self.maintain(FakeRunner()), 0)
        self.assertEqual(seen, ["pass"])

    def test_failure_keeps_pause_in_place(self):
        self.supervisor_alive()
        self.assertEqual(self.maintain(FakeRunner(fail=["health"])), 1)
        self.assertTrue(self.state.pause.present())

    def test_pause_is_exclusive_private_and_nonce_checked(self):
        token = self.state.pause.create()
        self.assertIsNone(self.state.pause.create())
        self.assertEqual(self.state.pause.path.stat().st_mode & 0o777, 0o600)
        self.assertFalse(self.state.pause.clear_if_mine((token[0], "wrong")))
        self.assertTrue(self.state.pause.clear_if_mine(token))

    def test_create_stop_is_exclusive_and_private(self):
        self.assertIsNotNone(ops.create_stop(self.d / "op"))
        self.assertIsNone(ops.create_stop(self.d / "op"))
        self.assertEqual(self.stop().stat().st_mode & 0o777, 0o600)


class LockTests(Base):
    def test_second_maintenance_run_is_refused(self):
        held = ops.FileLock(self.state.dir / "maintenance.lock")
        self.assertTrue(held.try_acquire())
        self.addCleanup(held.release)
        runner = FakeRunner()
        self.assertEqual(self.maintain(runner), 75)
        self.assertEqual(runner.calls, [])

    def test_lock_is_exclusive_and_releases(self):
        a, b = ops.FileLock(self.d / "l"), ops.FileLock(self.d / "l")
        self.assertTrue(a.try_acquire())
        self.assertFalse(b.try_acquire())
        a.release()
        self.assertTrue(b.try_acquire())
        b.release()

    def test_maintenance_waits_for_running_worker_lock(self):
        worker = ops.FileLock(self.state.dir / "worker.lock")
        self.assertTrue(worker.try_acquire())
        self.addCleanup(worker.release)
        self.assertEqual(self.maintain(FakeRunner()), 1)
        self.assertEqual(self.state.read()["failed_step"], "wait_exit")


class RunnerGuard(unittest.TestCase):
    """Finding 5: process-group termination and staging cleanup, with real subprocesses."""
    def test_timeout_kills_the_whole_group_and_removes_plaintext_staging(self):
        with tempfile.TemporaryDirectory() as tmp:
            staging, pidfile = Path(tmp) / "shm", Path(tmp) / "pid"
            staging.mkdir()
            script = 'mkdir "$0/dincharya-daily.XYZ"; echo secret > "$0/dincharya-daily.XYZ/dump"; sleep 60 & echo $! > "$1"; wait'
            runner = ops.SubprocessRunner(None, staging=staging)
            began = time.monotonic()
            result = runner.run(["bash", "-c", script, str(staging), str(pidfile)], timeout=1, cleanup_staging=True)
            self.assertEqual(result.rc, 255)
            self.assertLess(time.monotonic() - began, 20)
            self.assertEqual(list(staging.iterdir()), [])
            pid = int(pidfile.read_text())
            time.sleep(0.2)
            with self.assertRaises(ProcessLookupError):
                os.kill(pid, 0)

    def test_environment_is_a_whitelist(self):
        runner = ops.SubprocessRunner(None)
        os.environ["PGPASSWORD"] = "leak"
        try:
            out = runner.run(["env"]).out
        finally:
            del os.environ["PGPASSWORD"]
        self.assertNotIn("PGPASSWORD", out)

    def test_backup_step_requests_staging_cleanup(self):
        base = Base("setUp")
        base.setUp()
        runner = FakeRunner()
        base.maintain(runner)
        backup = [kw for c, kw in zip(runner.calls, runner.kw) if "daily-backup.sh" in " ".join(c)][0]
        self.assertTrue(backup["cleanup_staging"])


class FakeProc:
    def __init__(self, script):
        self.script, self.returncode = script, None

    def poll(self):
        if self.returncode is None and self.script(self):
            self.returncode = 1
        return self.returncode

    def terminate(self):
        self.returncode = -15

    def kill(self):
        self.returncode = -9

    def wait(self):
        return self.returncode


class SupervisorTests(Base):
    def setUp(self):
        super().setUp()
        self.spawned = []
        self.runner = FakeRunner()

    def drive(self, script, cfg=None, halt=lambda: False, runner=None):
        def spawn(argv, cwd):
            proc = FakeProc(lambda p: script(p, len(self.spawned)))
            self.spawned.append((argv, cwd, proc))
            return proc
        return ops.supervise(cfg or self.cfg, runner or self.runner, spawn, ROOT, state=self.state, notifier=self.notifier,
                             clock=lambda: self.now[0], sleep=lambda s: self.now.__setitem__(0, self.now[0] + s), halt=halt)

    def idle(self, limit=20):
        return lambda: self.now[0] > NOW + limit

    def test_restart_budget_is_persisted_then_latches_stop_and_notifies(self):       # finding 12
        cfg = self.config(MAX_RESTARTS="3")
        self.assertEqual(self.drive(lambda p, n: True, cfg), "restart_limit")
        self.assertEqual(len(self.spawned), 4)
        self.assertTrue(self.stop().exists())
        self.assertEqual(len(self.sent), 1)
        self.stop().unlink()                         # owner removes STOP; the latch still holds
        self.assertEqual(self.drive(lambda p, n: True, cfg), "restart_latched")
        self.assertEqual(len(self.spawned), 4)
        ops.Budget(self.state.dir).clear()           # owner clears the latch
        self.assertEqual(self.drive(lambda p, n: True, cfg), "restart_limit")

    def test_budget_survives_supervisor_restart_and_is_per_approval(self):
        cfg = self.config(MAX_RESTARTS="3")
        self.drive(lambda p, n: True, cfg, halt=lambda: len(self.spawned) >= 3)
        self.assertEqual(ops.Budget(self.state.dir).read(cfg["APPROVAL_SHA256"])["failures"], 2)
        self.assertEqual(ops.Budget(self.state.dir).read("f" * 64)["failures"], 0)

    def test_healthy_run_resets_the_budget(self):
        cfg = self.config(MAX_RESTARTS="3", HEALTHY_SECONDS="100")
        def script(proc, n):
            return self.now[0] >= self.began + (200 if n == 3 else 1)
        self.began = NOW
        def marking(p, n):
            if p.returncode is None and getattr(p, "t0", None) is None:
                p.t0 = self.now[0]
            return self.now[0] >= p.t0 + (200 if n == 3 else 1)
        self.drive(marking, cfg, halt=lambda: len(self.spawned) >= 4 and self.spawned[3][2].returncode is not None)
        self.assertEqual(ops.Budget(self.state.dir).read(cfg["APPROVAL_SHA256"])["failures"], 1)

    def test_worker_argv_is_the_reviewed_launcher_pinned_to_mock(self):             # findings 12/14
        self.drive(lambda p, n: True, halt=lambda: len(self.spawned) >= 1)
        argv, cwd, _ = self.spawned[0]
        self.assertEqual(cwd, str(self.d / "checkout"))
        self.assertEqual(argv[argv.index("scripts/daily-host.sh"):],
                         ["scripts/daily-host.sh", REV, str(self.d / "compose.env"), "daily", "c" * 64])
        self.assertIn("DINCHARYA_MODEL_MODE=mock", argv)
        self.assertIn("PGPASSWORD", argv)

    def test_stop_pause_and_failed_maintenance_each_prevent_launch(self):            # findings 1, 4
        for name in ("stop", "pause", "failed", "running"):
            with self.subTest(name=name):
                self.setUp()
                if name == "stop":
                    self.stop().touch(mode=0o600)
                elif name == "pause":
                    self.state.pause.create()
                else:
                    self.state.write({"last_result": name})
                self.drive(lambda p, n: self.fail("spawned"), halt=self.idle())
                self.assertEqual(self.spawned, [])

    def test_pause_during_run_parks_the_worker_and_verifies_exit(self):             # findings 1, 3
        stopped = []
        runner = FakeRunner(ps=lambda: "" if stopped or not self.spawned else "abcdef123456\n")
        original = runner.run
        def run(argv, **kw):
            if argv[:2] == ["docker", "stop"]:
                stopped.append(argv)
            return original(argv, **kw)
        runner.run = run
        def script(proc, n):
            if self.now[0] > NOW + 10 and not self.state.pause.present():
                self.state.pause.create()
            return bool(stopped)
        self.drive(script, runner=runner, halt=lambda: bool(self.spawned) and self.spawned[0][2].returncode is not None)
        self.assertTrue(stopped and "abcdef123456" in stopped[0])
        self.assertFalse(self.stop().exists())

    def test_existing_operator_container_blocks_launch(self):                       # finding 3
        runner = FakeRunner(ps=lambda: "abcdef123456\n")
        self.drive(lambda p, n: self.fail("spawned"), runner=runner, halt=self.idle())
        self.assertEqual(self.spawned, [])
        self.assertIn("already exists", self.state.log_path.read_text())

    def test_container_that_will_not_stop_installs_stop_and_reports_stuck(self):    # finding 3
        runner = FakeRunner(ps=lambda: "" if not self.spawned else "abcdef123456\n")
        reason = self.drive(lambda p, n: self.now[0] > NOW + 5, runner=runner)
        self.assertEqual(reason, "worker_stuck")
        self.assertTrue(self.stop().exists())
        self.assertEqual(len(self.sent), 1)

    def test_approval_digest_mismatch_never_launches(self):                         # findings 2, 8
        cfg = self.config(APPROVAL_SHA256="9" * 64)
        self.drive(lambda p, n: self.fail("spawned"), cfg, halt=self.idle())
        self.assertEqual(self.spawned, [])

    def test_window_expiring_while_waiting_for_docker_never_launches(self):         # finding 2
        self.approve(end=NOW + 4)
        cfg = self.config()
        ready = {"n": 0}
        class Slow(FakeRunner):
            def run(s, argv, **kw):
                if argv[:2] == ["docker", "info"]:
                    ready["n"] += 1
                    return ops.Result(0, (DOCKER if self.now[0] >= NOW + 6 else "other") + "\n")
                return super().run(argv, **kw)
        reason = self.drive(lambda p, n: self.fail("spawned"), cfg, runner=Slow(), halt=lambda: self.now[0] > NOW + 60)
        self.assertEqual(self.spawned, [])
        self.assertEqual(reason, "window_ended")
        self.assertTrue(self.stop().exists())

    def test_expiry_while_worker_runs_parks_it_and_installs_stop(self):             # finding 2
        self.approve(end=NOW + 20)
        cfg = self.config()
        runner = FakeRunner(ps=lambda: "" if not self.spawned or self.spawned[0][2].returncode is not None else "abcdef123456\n")
        reason = self.drive(lambda p, n: False, cfg, runner=runner)
        self.assertEqual(reason, "window_ended")
        self.assertEqual(self.spawned[0][2].returncode, -15)
        self.assertTrue(self.stop().exists())

    def test_stuck_worker_is_terminated_after_grace_when_stop_appears(self):
        def script(proc, n):
            if self.now[0] >= NOW + 10:
                self.stop().touch(mode=0o600)
            return False
        self.drive(script, self.config(STOP_GRACE_SECONDS="30"), halt=lambda: bool(self.spawned) and self.spawned[0][2].returncode is not None)
        self.assertEqual(self.spawned[0][2].returncode, -15)
        self.assertGreaterEqual(self.now[0], NOW + 40)

    def test_stop_during_run_lets_worker_exit_without_counting_a_failure(self):
        def script(proc, n):
            if self.now[0] > NOW + 30:
                self.stop().touch(mode=0o600)
            return self.now[0] > NOW + 40
        reason = self.drive(script, halt=lambda: self.stop().exists() and self.now[0] > NOW + 60)
        self.assertEqual((reason, len(self.spawned), self.sent), ("halted", 1, []))
        self.assertEqual(ops.Budget(self.state.dir).read(self.cfg["APPROVAL_SHA256"])["failures"], 0)

    def test_before_window_start_and_unreadable_approval_fail_closed(self):
        self.approve(start=NOW + 500)
        self.drive(lambda p, n: self.fail("spawned"), self.config(), halt=self.idle(100))
        (self.d / "op/approval.json").write_text("{")
        self.drive(lambda p, n: self.fail("spawned"), halt=self.idle(100))
        self.assertEqual(self.spawned, [])

    def test_second_supervisor_and_second_worker_are_refused(self):
        held = ops.FileLock(self.state.dir / "supervisor.lock")
        self.assertTrue(held.try_acquire())
        self.assertEqual(self.drive(lambda p, n: True), "already_running")
        held.release()
        worker = ops.FileLock(self.state.dir / "worker.lock")
        self.assertTrue(worker.try_acquire())
        self.addCleanup(worker.release)
        self.drive(lambda p, n: self.fail("spawned"), halt=self.idle())
        self.assertEqual(self.spawned, [])

    def test_wrong_docker_daemon_is_never_started_against(self):
        self.drive(lambda p, n: self.fail("spawned"), runner=FakeRunner(docker="other"), halt=self.idle(60))
        self.assertEqual(self.spawned, [])

    def test_lock_released_after_worker_exit_so_maintenance_can_take_it(self):
        self.drive(lambda p, n: True, halt=lambda: len(self.spawned) >= 1)
        probe = ops.FileLock(self.state.dir / "worker.lock")
        self.assertTrue(probe.try_acquire())
        probe.release()


class NotifierTests(Base):
    def cfg_with_token(self, token, **extra):
        path = self.d / "bot.token"
        path.write_text(token)
        path.chmod(0o600)
        return self.config(TELEGRAM_TOKEN_FILE=path, **extra)

    def client(self, handler):
        client = httpx.Client(transport=httpx.MockTransport(handler))
        self.addCleanup(client.close)
        return client

    def test_no_token_file_means_local_only(self):
        self.assertIsNone(ops.telegram_sender(self.cfg, None))

    def test_sender_posts_one_message_to_the_digest_approved_owner(self):             # finding 8
        seen = []
        client = self.client(lambda r: (seen.append(r), httpx.Response(200, json=dict(ok=True)))[1])
        ops.telegram_sender(self.cfg_with_token("904:" + "x" * 30), client)("hello")
        self.assertEqual(json.loads(seen[0].content), dict(chat_id=903, text="hello"))

    def test_substituted_approval_with_another_owner_is_refused(self):                # finding 8
        cfg = self.cfg_with_token("904:" + "x" * 30)           # digest pinned to the genuine approval
        self.approve(owner=777)                                 # attacker keeps the bot id, changes the recipient
        client = self.client(lambda r: self.fail("sent"))
        with self.assertRaises(ValueError):
            ops.telegram_sender(cfg, client)("x")

    def test_token_for_another_bot_or_loose_mode_is_refused(self):
        client = self.client(lambda r: self.fail("sent"))
        with self.assertRaises(ValueError):
            ops.telegram_sender(self.cfg_with_token("999:" + "x" * 30), client)("x")
        cfg = self.cfg_with_token("904:" + "x" * 30)
        cfg.path("TELEGRAM_TOKEN_FILE").chmod(0o644)
        with self.assertRaises(PermissionError):
            ops.telegram_sender(cfg, client)("x")

    def test_token_never_appears_in_log_alert_or_status(self):
        cfg = self.cfg_with_token("904:" + "S3cretTokenValue1234567")
        client = self.client(lambda r: httpx.Response(500))
        self.notifier = ops.Notifier(self.state, ops.telegram_sender(cfg, client), lambda: NOW)
        self.maintain(FakeRunner(fail=["backup"]), cfg)
        for path in self.state.dir.iterdir():
            if path.is_file():
                self.assertNotIn("S3cretToken", path.read_text())

    def test_window_event_notifies(self):
        self.notifier.window_event("approval window ended")
        self.assertEqual(len(self.sent), 1)


class CheckpointWiring(Base):
    def test_script_runs_release_code_only_and_imports_nothing_from_tooling(self):    # finding 11
        source = (ROOT / "scripts/daily-checkpoint.py").read_text()
        self.assertNotIn("sys.path", source)
        self.assertNotIn("ops_maintenance", source)
        argv = ops.commands(self.required(), ROOT)["checkpoint"]
        self.assertIn("--operator-root", argv)
        self.assertNotIn("--config", argv)

    def test_checkpoint_and_scrub_age_use_release_pythonpath_and_cwd(self):
        runner = FakeRunner(authenticated=(NOW - 3600) * 10**9)
        self.maintain(runner, self.required(), force=True)
        checkout = str(self.d / "checkout")
        for call, kw in zip(runner.calls, runner.kw):
            text = " ".join(call)
            if "daily-checkpoint.py" in text or "daily-scrub-age.py" in text or "rehearse-release" in text:
                self.assertEqual((kw["cwd"], kw["python_path"]), (checkout, checkout))

    def test_run_passes_pinned_inputs_and_ist_clock(self):
        module = load_script("daily-checkpoint")
        args = module.parser().parse_args(["--operator-root", "/o", "--journal", "/j", "--tip", "/t", "--journal-custody", "/c",
                                           "--spool", "/s", "--cert", "/x.pem", "--cert-sha256", "d" * 64, "--clock", "03:30",
                                           "--pgdump", "/pg", "--pgdump-sha256", "e" * 64, "--passfile", "/pw", "--host", "/run/pg",
                                           "--port", "5432"])
        captured, dumps = {}, []
        class Ctx:
            def __init__(self, v): self.v = v
            def __enter__(self): return self.v
            def __exit__(self, *a): return False
        def daily(journal, adapter, **kw):
            captured.update(adapter=adapter, **kw)
            return "x.cms"
        result = module.run(args, open_journal=lambda: Ctx("J"), connect=lambda: Ctx("C"), daily=daily,
                            adapter_type=lambda c, root, dump: ("adapter", c, root, dump),
                            dump_type=lambda *a: dumps.append(a) or "dump", now=datetime(2026, 12, 11, 14, 0))
        self.assertEqual(result, "x.cms")
        self.assertEqual((captured["clock"].hour, captured["clock"].minute), (3, 30))
        self.assertEqual(captured["certificate_sha256"], "d" * 64)
        self.assertEqual(dumps[0][1], "e" * 64)

    def test_daily_returns_none_before_the_ist_gate(self):
        from datetime import time as dtime
        from dincharya.checkpoint_pg import daily
        from dincharya.daily_checkpoint import IST
        class Unused:
            def hold_authority_tip(self): raise AssertionError("not due")
        self.assertIsNone(daily(Unused(), None, now=datetime(2026, 12, 11, 3, 0, tzinfo=IST), clock=dtime(3, 30), spool=None,
                                certificate=None, certificate_sha256="0" * 64))

    def test_scripts_compile_and_scrub_age_is_read_only(self):
        for name in ("daily-checkpoint.py", "daily-scrub-age.py", "ops-maintenance.py"):
            compile((ROOT / "scripts" / name).read_text(), name, "exec")
        source = (ROOT / "scripts/daily-scrub-age.py").read_text()
        self.assertNotIn(".scrub(", source)
        self.assertNotIn("sys.path", source)


class MissedReminderPolicy(unittest.TestCase):
    """Documents and pins existing behaviour. No catch-up code was added."""
    def test_claim_cancels_pending_older_than_lookback_and_never_resends_sending(self):
        sql = (ROOT / "database/personal/0017_lunar_scope_hardening.sql").read_text()
        self.assertIn("UPDATE beta.slot SET state='cancelled' WHERE state='pending' AND due<now()-a.lookback", sql)
        sql1 = (ROOT / "database/personal/0001_civil.sql").read_text()
        self.assertIn("state='uncertain',lease=NULL,deadline=NULL WHERE state='sending' AND deadline<=clock_timestamp()", sql1)
        self.assertIn("s.state='pending' AND s.due<=now()", sql1)

    def test_cutover_pins_five_minute_lookback(self):
        self.assertIn("a.lookback<>interval '5 minutes'", (ROOT / "database/personal/0031_pre_activation_key_replacement.sql").read_text())

    def test_uncertain_transport_outcome_is_never_resent(self):
        class Repo:
            def __init__(self): self.finished = []
            def claim(self, now, limit): return [type("C", (), dict(delivery_id=1, worker_token="t", payload={}))()]
            def finish(self, claim, outcome, now, receipt=None): self.finished.append(outcome); return True
        class Transport:
            calls = 0
            def send(self, payload):
                Transport.calls += 1
                raise RuntimeError("timeout")
        repo = Repo()
        with self.assertRaises(DeliveryUncertain):
            process_batch(repo, Transport(), lambda: None)
        self.assertEqual((Transport.calls, repo.finished), (1, ["uncertain"]))

    def test_documented_policy_names_lookback_and_downtime(self):
        text = (ROOT / "docs/OPS_MAINTENANCE.md").read_text()
        self.assertIn("5 minute", text)
        self.assertIn("cancelled", text)


class ArtifactTests(unittest.TestCase):
    def test_scheduler_definitions(self):
        task = (ROOT / "ops/maintenance/windows/dincharya-maintenance.task.xml").read_text()
        self.assertIn("<StartWhenAvailable>true</StartWhenAvailable>", task)
        self.assertIn("<MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>", task)
        for name in ("dincharya-maintenance", "dincharya-supervisor"):          # finding 13
            self.assertIn("-u @WSL_USER@", (ROOT / f"ops/maintenance/windows/{name}.task.xml").read_text())
        for path in (ROOT / "ops/maintenance").rglob("*"):
            if path.suffix in (".service", ".xml"):
                self.assertIn("--config", path.read_text())

    def test_systemd_start_limits_are_in_unit_section_and_terminal_exits_do_not_restart(self):    # finding 12/13
        text = (ROOT / "ops/maintenance/systemd/dincharya-supervisor.service").read_text()
        unit = text.split("[Service]")[0]
        self.assertIn("StartLimitBurst=", unit)
        self.assertIn("StartLimitIntervalSec=", unit)
        self.assertRegex(text, r"RestartPreventExitStatus=78 79")
        for name in ("dincharya-supervisor.service", "dincharya-maintenance.service"):
            self.assertNotRegex((ROOT / "ops/maintenance/systemd" / name).read_text(), r"(?m)^After=docker\.service")

    def test_cli_maps_terminal_reasons_to_excluded_exit_codes(self):
        self.assertIn('"restart_limit": 78', (ROOT / "scripts/ops-maintenance.py").read_text())
        self.assertIn('"worker_stuck": 79', (ROOT / "scripts/ops-maintenance.py").read_text())

    def test_power_report_script_only_reads(self):
        text = (ROOT / "scripts/report-power-settings.ps1").read_text()
        self.assertIsNone(re.search(r"powercfg(?:\.exe)?\s+/(?:change|setacvalueindex|setdcvalueindex|setactive|hibernate|h\b|x\b)", text, re.I))
        self.assertIn("/q", text)

    def test_wrappers_are_thin_and_use_no_forbidden_tools(self):
        for name in ("daily-maintenance.sh", "daily-supervisor.sh"):
            text = (ROOT / "scripts" / name).read_text()
            self.assertIn("ops-maintenance.py", text)
            self.assertNotRegex(text, r"orkestra|systemctl|crontab|schtasks")


if __name__ == "__main__":
    unittest.main()
