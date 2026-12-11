"""Offline tests for OPS-MAINTENANCE-01. Fakes only: no Docker, database, network or scheduler."""
from datetime import datetime, time as dtime
from io import StringIO
from pathlib import Path
import json
import os
import re
import tempfile
import unittest

import httpx

from dincharya import ops_maintenance as ops
from dincharya.reminders import DeliveryReceipt, DeliveryUncertain, process_batch

ROOT = Path(__file__).resolve().parent.parent
REV, DB = "a" * 40, "b" * 64
NOW = 1_800_000_000
CONF = """
CHECKOUT={d}/checkout
REVISION=%s
COMPOSE_ENV={d}/compose.env
CUSTODY_SHA256=%s
OPERATOR_ROOT={d}/op
DOCKER_ID=11111111-2222-3333-4444-555555555555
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
POLL_SECONDS=1
""" % (REV, "c" * 64, DB, "d" * 64, "e" * 64)


class FakeRunner:
    """Scripted external commands. ``fail`` names a step whose command returns nonzero."""
    def __init__(self, scrubbed_ns=None, fail=(), containers=(), health=None):
        self.calls, self.fail, self.containers = [], set(fail), list(containers)
        self.scrubbed_ns = scrubbed_ns if scrubbed_ns is not None else (NOW - 5) * 10**9
        self.health = health or dict(enabled=True, poller=False, worker=False, pending=0, uncertain=0, ui_unsettled=0, oldest_due_seconds=0)

    def run(self, argv, **kw):
        self.calls.append(argv)
        text = " ".join(argv)
        def out(step, value=""):
            return ops.Result(1 if step in self.fail else 0, "" if step in self.fail else value)
        if "rev-parse" in argv:
            return out("precheck", REV + "\n")
        if "status" in argv:
            return out("precheck")
        if argv[0] == "sha256sum":
            return out("precheck")
        if argv[:2] == ["docker", "info"]:
            return out("precheck", "11111111-2222-3333-4444-555555555555\n")
        if argv[:2] == ["docker", "ps"]:
            return ops.Result(0, self.containers.pop(0) if self.containers else "")
        if "daily-checkpoint.py" in text:
            return out("checkpoint")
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
        (self.d / "op/approval.json").write_text(json.dumps(dict(start=NOW - 100, end=NOW + 10**6, owner=903, bot=904)))
        self.cfg = self.config()
        self.state = ops.State(self.d / "state", echo=False)
        self.state.ensure()
        self.sent = []
        self.notifier = ops.Notifier(self.state, self.sent.append, lambda: NOW)
        self.sleeps = []
        self.mono = [0.0]

    def config(self, **extra):
        text = CONF.format(d=self.d) + "".join(f"{k}={v}\n" for k, v in extra.items())
        return ops.parse_config(text, str(self.d / "maintenance.conf"))

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.mono[0] += seconds

    def maintain(self, runner, cfg=None, **kw):
        return ops.run_maintenance(cfg or self.cfg, runner, ROOT, state=self.state, notifier=self.notifier, clock=lambda: NOW,
                                   sleep=self.sleep, monotonic=lambda: self.mono[0], **kw)

    def stop(self):
        return self.d / "op/STOP"


class DeadlineArithmetic(unittest.TestCase):
    def test_next_start_is_scrub_plus_22_hours_and_expiry_24(self):
        ns = NOW * 10**9
        self.assertEqual(ops.next_latest_start(ns), NOW + 22 * 3600)
        self.assertEqual(ops.scrub_expiry(ns), NOW + 24 * 3600)
        self.assertEqual(ops.scrub_expiry(ns) - ops.next_latest_start(ns), 7200)

    def test_matches_runtime_scrub_limit(self):
        from dincharya.segmented_journal import SCRUB_MAX_AGE_NS
        self.assertEqual(ops.SCRUB_MAX_S * 10**9, SCRUB_MAX_AGE_NS)

    def test_ist_rendering_and_due_rule(self):
        self.assertEqual(ops.iso(0, ops.IST), "1970-01-01 05:30 IST")
        ns = NOW * 10**9
        self.assertTrue(ops.run_is_due(None, NOW, 43200))
        self.assertFalse(ops.run_is_due(ns, NOW + 43199, 43200))
        self.assertTrue(ops.run_is_due(ns, NOW + 43200, 43200))


class ConfigTests(Base):
    def test_rejects_unknown_expansion_relative_and_missing(self):
        for bad in ("BOGUS=1", "CHECKOUT=$HOME/x", "CHECKOUT=relative", "CHECKOUT=/a/../b", "RESTART_MODE=auto"):
            with self.assertRaises(ValueError, msg=bad):
                ops.parse_config(CONF.format(d=self.d) + bad + "\n")
        with self.assertRaises(ValueError):
            ops.parse_config("REVISION=" + REV)

    def test_required_checkpoint_needs_pins(self):
        text = "\n".join(l for l in CONF.format(d=self.d).splitlines() if not l.startswith("PGDUMP_HOST"))
        with self.assertRaises(ValueError):
            ops.parse_config(text)
        ops.parse_config(text + "\nCHECKPOINT=skip\n")

    def test_config_file_must_not_be_world_writable(self):
        path = self.d / "c.conf"
        path.write_text(CONF.format(d=self.d))
        path.chmod(0o666)
        with self.assertRaises(PermissionError):
            ops.load_config(path)
        path.chmod(0o600)
        self.assertEqual(ops.load_config(path).source, str(path))

    def test_example_config_parses_with_placeholders(self):
        text = (ROOT / "ops/maintenance/maintenance.conf.example").read_text().replace("OWNER", "x")
        text = text.replace("REV/", "r/").replace("RECIPIENT", "r")
        ops.parse_config(text)


class DryRun(Base):
    def test_plan_lists_every_step_in_order_without_effects(self):
        out = StringIO()
        ops.print_plan(self.cfg, ROOT, out)
        lines = out.getvalue()
        positions = [lines.index(f". {s}:") for s in ops.STEPS]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("DRY RUN", lines)
        self.assertFalse(self.stop().exists())
        self.assertEqual(list(self.state.dir.iterdir()), [])

    def test_plan_argv_carries_no_secret_material(self):
        out = StringIO()
        ops.print_plan(self.cfg, ROOT, out)
        for forbidden in ("password", "token", "passphrase", ".key"):
            self.assertNotIn(forbidden, out.getvalue().lower().replace("journal.key", ""))
        self.assertNotIn("pgpass", " ".join(" ".join(a) for a in ops.commands(self.cfg, ROOT).values() if a))


class Sequencing(Base):
    def test_success_runs_steps_in_order_records_deadline_and_keeps_stop_without_supervisor(self):
        runner = FakeRunner()
        self.assertEqual(self.maintain(runner), 0)
        self.assertEqual(runner.steps(), ["checkpoint", "backup", "scrub", "health"])
        status = self.state.read()
        self.assertEqual(status["last_result"], "pass")
        self.assertEqual(status["next_latest_start"], ops.next_latest_start(runner.scrubbed_ns))
        self.assertIn("next_latest_start=", self.state.scrub_log.read_text())
        self.assertTrue(self.stop().exists())          # RESTART_MODE=none
        self.assertEqual(self.sent, [])                # no failure, no notice

    def test_each_step_failure_fails_closed_and_notifies_once(self):
        expected = dict(precheck=[], checkpoint=["checkpoint"], backup=["checkpoint", "backup"],
                        scrub=["checkpoint", "backup", "scrub"], health=["checkpoint", "backup", "scrub", "health"])
        for step, ran in expected.items():
            with self.subTest(step=step):
                self.setUp()
                runner = FakeRunner(fail=[step])
                self.assertEqual(self.maintain(runner), 1)
                self.assertEqual(runner.steps(), ran)
                self.assertEqual(self.state.read()["failed_step"], step)
                self.assertEqual(len(self.sent), 1)
                self.assertIn(step, self.sent[0])
                self.assertTrue(self.state.alert.exists())
                if step != "precheck":
                    self.assertTrue(self.stop().exists())

    def test_stale_scrub_output_is_rejected(self):
        runner = FakeRunner(scrubbed_ns=(NOW - 7200) * 10**9)
        self.assertEqual(self.maintain(runner), 1)
        self.assertEqual(self.state.read()["failed_step"], "scrub")

    def test_uncertain_health_fails(self):
        runner = FakeRunner(health=dict(enabled=True, pending=0, uncertain=1, ui_unsettled=0, oldest_due_seconds=0))
        self.assertEqual(self.maintain(runner), 1)
        self.assertEqual(self.state.read()["failed_step"], "health")

    def test_operator_that_never_exits_is_bounded(self):
        runner = FakeRunner(containers=["abc\n"] * 100)
        self.assertEqual(self.maintain(runner), 1)
        self.assertEqual(self.state.read()["failed_step"], "wait_exit")
        self.assertEqual(runner.steps(), [])
        self.assertLessEqual(sum(self.sleeps), 25)

    def test_wait_for_exit_succeeds_once_container_gone(self):
        runner = FakeRunner(containers=["abc\n", "abc\n", ""])
        self.assertEqual(self.maintain(runner), 0)

    def test_failure_blocks_unattended_reruns_until_owner_clears(self):
        self.assertEqual(self.maintain(FakeRunner(fail=["backup"])), 1)
        again = FakeRunner()
        self.assertEqual(self.maintain(again), 3)
        self.assertEqual(again.calls, [])
        self.assertEqual(self.maintain(again, clear_failure=True), 0)

    def test_recent_scrub_is_not_due_unless_forced(self):
        self.assertEqual(self.maintain(FakeRunner()), 0)
        self.stop().unlink()
        quiet = FakeRunner()
        self.assertEqual(self.maintain(quiet), 0)
        self.assertEqual(quiet.calls, [])
        self.assertFalse(self.stop().exists())          # not parked for a not-due run
        self.assertEqual(self.maintain(quiet, force=True), 0)

    def test_notifier_failure_never_masks_maintenance_failure(self):
        def broken(text):
            raise OSError("down")
        self.notifier = ops.Notifier(self.state, broken, lambda: NOW)
        self.assertEqual(self.maintain(FakeRunner(fail=["backup"])), 1)
        self.assertIn("not delivered", self.state.log_path.read_text())

    def test_notice_text_has_no_exception_detail(self):
        self.maintain(FakeRunner(fail=["scrub"]))
        self.assertRegex(self.sent[0], r"^Dincharya maintenance FAILED at step scrub\. STOP remains")

    def test_checkpoint_skip_is_reported_not_silent(self):
        runner = FakeRunner()
        self.assertEqual(self.maintain(runner, self.config(CHECKPOINT="skip")), 0)
        self.assertNotIn("checkpoint", runner.steps())
        self.assertEqual(self.state.read()["checkpoint"], "skip")
        self.assertIn("checkpoint skipped", self.state.log_path.read_text())

    def test_downtime_reminder_note_is_logged(self):
        runner = FakeRunner(health=dict(enabled=True, pending=2, uncertain=0, ui_unsettled=0, oldest_due_seconds=400))
        self.maintain(runner)
        self.assertIn("5 minute lookback", self.state.log_path.read_text())


class RestartRules(Base):
    def supervised(self, **extra):
        cfg = self.config(RESTART_MODE="supervisor", **extra)
        alive = ops.FileLock(self.state.dir / "supervisor.lock")
        self.assertTrue(alive.try_acquire())
        self.addCleanup(alive.release)
        return cfg

    def test_restart_removes_stop_only_when_run_created_it_and_supervisor_alive(self):
        self.assertEqual(self.maintain(FakeRunner(), self.supervised()), 0)
        self.assertFalse(self.stop().exists())

    def test_preexisting_stop_is_never_removed(self):
        self.stop().touch(mode=0o600)
        self.assertEqual(self.maintain(FakeRunner(), self.supervised()), 0)
        self.assertTrue(self.stop().exists())

    def test_no_live_supervisor_leaves_stop(self):
        self.assertEqual(self.maintain(FakeRunner(), self.config(RESTART_MODE="supervisor")), 0)
        self.assertTrue(self.stop().exists())

    def test_failure_never_restarts(self):
        self.assertEqual(self.maintain(FakeRunner(fail=["health"]), self.supervised()), 1)
        self.assertTrue(self.stop().exists())

    def test_replaced_stop_is_not_removed(self):
        identity = ops.create_stop(self.d / "op")
        self.stop().unlink()
        self.stop().touch(mode=0o600)
        os.utime(self.stop(), ns=(1, 1))
        self.assertFalse(ops.remove_own_stop(self.d / "op", identity))
        self.assertTrue(self.stop().exists())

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


class FakeProc:
    def __init__(self, script, clock):
        self.script, self.clock, self.returncode, self.killed = script, clock, None, False

    def poll(self):
        if self.returncode is None and self.script(self):
            self.returncode = self.returncode if self.returncode is not None else 1
        return self.returncode

    def terminate(self):
        self.returncode = -15

    def kill(self):
        self.killed, self.returncode = True, -9

    def wait(self):
        return self.returncode


class SupervisorTests(Base):
    def setUp(self):
        super().setUp()
        self.now = [NOW]
        self.spawned = []
        self.docker_ok = True
        self.runner = FakeRunner()

    def run_supervisor(self, script, cfg=None, halt_after=None, **kw):
        def spawn(argv, cwd):
            proc = FakeProc(lambda p: script(p, len(self.spawned)), self.now)
            self.spawned.append((argv, cwd, proc))
            return proc

        def sleep(seconds):
            self.now[0] += seconds
        halted = lambda: halt_after is not None and len(self.spawned) >= halt_after
        return ops.supervise(cfg or self.config(), self.runner, spawn, ROOT, state=self.state, notifier=self.notifier,
                             clock=lambda: self.now[0], sleep=sleep, halt=halted)

    def test_restarts_bounded_then_installs_stop_and_notifies(self):
        reason = self.run_supervisor(lambda p, n: True, self.config(MAX_RESTARTS=3))
        self.assertEqual(reason, "restart_limit")
        self.assertEqual(len(self.spawned), 4)
        self.assertTrue(self.stop().exists())
        self.assertEqual(len(self.sent), 1)
        self.assertIn("STOP installed", self.sent[0])

    def test_worker_argv_is_the_reviewed_launcher_in_the_release_checkout(self):
        self.run_supervisor(lambda p, n: True, halt_after=1)
        argv, cwd, _ = self.spawned[0]
        self.assertEqual(cwd, str(self.d / "checkout"))
        self.assertEqual(argv[argv.index("scripts/daily-host.sh"):],
                         ["scripts/daily-host.sh", REV, str(self.d / "compose.env"), "daily", "c" * 64])
        self.assertIn("PGPASSWORD", argv)      # ambient PG settings are unset for the launcher, as in activate.sh

    def drive(self, script, cfg=None, halt=lambda: False):
        def spawn(argv, cwd):
            proc = FakeProc(lambda p: script(p, len(self.spawned)), self.now)
            self.spawned.append((argv, cwd, proc))
            return proc
        return ops.supervise(cfg or self.config(), self.runner, spawn, ROOT, state=self.state, notifier=self.notifier,
                             clock=lambda: self.now[0], sleep=lambda s: self.now.__setitem__(0, self.now[0] + s), halt=halt)

    def test_stop_present_prevents_launch(self):
        self.stop().touch(mode=0o600)
        reason = self.drive(lambda p, n: self.fail("spawned"), halt=lambda: self.now[0] > NOW + 20)
        self.assertEqual((reason, self.spawned), ("halted", []))

    def test_stop_during_run_lets_worker_exit_then_no_restart_count(self):
        def script(proc, n):
            if self.now[0] > NOW + 30:
                self.stop().touch(mode=0o600)
            return self.now[0] > NOW + 40          # the operator exits by itself on STOP
        reason = self.drive(script, halt=lambda: self.stop().exists() and self.now[0] > NOW + 60)
        self.assertEqual((reason, len(self.spawned), self.sent), ("halted", 1, []))

    def test_stuck_worker_is_terminated_after_grace_when_stop_appears(self):
        def script(proc, n):
            if self.now[0] >= NOW + 10:
                self.stop().touch(mode=0o600)
            return False
        self.drive(script, self.config(STOP_GRACE_SECONDS=30),
                   halt=lambda: bool(self.spawned) and self.spawned[0][2].returncode is not None)
        self.assertEqual(self.spawned[0][2].returncode, -15)
        self.assertGreaterEqual(self.now[0], NOW + 40)

    def test_window_end_installs_stop_and_stops_supervising(self):
        (self.d / "op/approval.json").write_text(json.dumps(dict(start=NOW - 100, end=NOW - 1, owner=903, bot=904)))
        reason = self.run_supervisor(lambda p, n: True)
        self.assertEqual(reason, "window_ended")
        self.assertEqual(self.spawned, [])
        self.assertTrue(self.stop().exists())

    def test_before_window_start_waits_without_launch(self):
        (self.d / "op/approval.json").write_text(json.dumps(dict(start=NOW + 500, end=NOW + 10**6, owner=903, bot=904)))
        reason = self.drive(lambda p, n: self.fail("spawned"), halt=lambda: self.now[0] >= NOW + 100)
        self.assertEqual((reason, self.spawned), ("halted", []))

    def test_unreadable_approval_fails_closed(self):
        (self.d / "op/approval.json").write_text("{")
        self.drive(lambda p, n: self.fail("spawned"), halt=lambda: self.now[0] > NOW + 20)
        self.assertEqual(self.spawned, [])

    def test_second_supervisor_is_refused(self):
        held = ops.FileLock(self.state.dir / "supervisor.lock")
        self.assertTrue(held.try_acquire())
        self.addCleanup(held.release)
        self.assertEqual(self.run_supervisor(lambda p, n: True), "already_running")
        self.assertEqual(self.spawned, [])

    def test_no_second_worker_while_worker_lock_held(self):
        held = ops.FileLock(self.state.dir / "worker.lock")
        self.assertTrue(held.try_acquire())
        self.addCleanup(held.release)
        self.drive(lambda p, n: self.fail("spawned"), halt=lambda: self.now[0] > NOW + 20)
        self.assertEqual(self.spawned, [])

    def test_wrong_docker_daemon_is_never_started_against(self):
        class Wrong(FakeRunner):
            def run(self, argv, **kw):
                return ops.Result(0, "other-daemon\n")
        self.runner = Wrong()
        self.drive(lambda p, n: self.fail("spawned"), self.config(DOCKER_WAIT_SECONDS=10), halt=lambda: self.now[0] > NOW + 60)
        self.assertEqual(self.spawned, [])

    def test_lock_released_after_worker_exit_so_maintenance_can_take_it(self):
        self.run_supervisor(lambda p, n: True, halt_after=1)
        probe = ops.FileLock(self.state.dir / "worker.lock")
        self.assertTrue(probe.try_acquire())
        probe.release()


class NotifierTests(Base):
    def cfg_with_token(self, token):
        path = self.d / "bot.token"
        path.write_text(token)
        path.chmod(0o600)
        return self.config(TELEGRAM_TOKEN_FILE=path)

    def test_no_token_file_means_local_only(self):
        self.assertIsNone(ops.telegram_sender(self.cfg, None))

    def test_sender_posts_one_fixed_message_to_approved_owner(self):
        seen = []
        client = httpx.Client(transport=httpx.MockTransport(lambda r: (seen.append(r), httpx.Response(200, json=dict(ok=True)))[1]))
        self.addCleanup(client.close)
        ops.telegram_sender(self.cfg_with_token("904:" + "x" * 30), client)("hello")
        self.assertEqual(len(seen), 1)
        self.assertEqual(json.loads(seen[0].content), dict(chat_id=903, text="hello"))
        self.assertTrue(seen[0].url.path.endswith("/sendMessage"))

    def test_token_for_another_bot_or_loose_mode_is_refused(self):
        client = httpx.Client(transport=httpx.MockTransport(lambda r: self.fail("sent")))
        self.addCleanup(client.close)
        with self.assertRaises(ValueError):
            ops.telegram_sender(self.cfg_with_token("999:" + "x" * 30), client)("x")
        cfg = self.cfg_with_token("904:" + "x" * 30)
        cfg.path("TELEGRAM_TOKEN_FILE").chmod(0o644)
        with self.assertRaises(PermissionError):
            ops.telegram_sender(cfg, client)("x")

    def test_token_never_appears_in_log_alert_or_status(self):
        token = "904:" + "S3cretTokenValue1234567"
        cfg = self.cfg_with_token(token)
        client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
        self.addCleanup(client.close)
        self.notifier = ops.Notifier(self.state, ops.telegram_sender(cfg, client), lambda: NOW)
        self.maintain(FakeRunner(fail=["backup"]), cfg)
        for path in self.state.dir.iterdir():
            if path.is_file():
                self.assertNotIn("S3cretToken", path.read_text())

    def test_window_event_notifies(self):
        self.notifier.window_event("approval window ended")
        self.assertEqual(len(self.sent), 1)


class CheckpointWiring(Base):
    def test_run_checkpoint_passes_pinned_inputs_and_ist_clock(self):
        captured = {}
        class Ctx:
            def __init__(self, v): self.v = v
            def __enter__(self): return self.v
            def __exit__(self, *a): return False
        def daily(journal, adapter, **kw):
            captured.update(journal=journal, adapter=adapter, **kw)
            return "x.cms"
        dumps = []
        result = ops.run_checkpoint(self.cfg, open_journal=lambda: Ctx("J"), connect=lambda: Ctx("C"), daily=daily,
                                    adapter_type=lambda c, root, dump: ("adapter", c, root, dump),
                                    dump_type=lambda *a: dumps.append(a) or "dump", now=datetime(2026, 12, 11, 14, 0))
        self.assertEqual(result, "x.cms")
        self.assertEqual(captured["clock"], dtime(3, 30))
        self.assertEqual(captured["certificate_sha256"], "d" * 64)
        self.assertEqual(captured["adapter"][2], self.d / "op")
        self.assertEqual(dumps[0][1], "e" * 64)
        self.assertEqual(dumps[0][4], 5432)

    def test_daily_is_idempotent_and_not_due_before_clock(self):
        from dincharya.checkpoint_pg import daily
        from dincharya.daily_checkpoint import IST
        class Unused:
            def hold_authority_tip(self): raise AssertionError("not due")
        self.assertIsNone(daily(Unused(), None, now=datetime(2026, 12, 11, 3, 0, tzinfo=IST), clock=dtime(3, 30), spool=None,
                                certificate=None, certificate_sha256="0" * 64))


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
    def test_systemd_and_windows_definitions_are_unregistered_templates_with_catch_up_and_one_config(self):
        timer = (ROOT / "ops/maintenance/systemd/dincharya-maintenance.timer").read_text()
        self.assertIn("Persistent=true", timer)
        task = (ROOT / "ops/maintenance/windows/dincharya-maintenance.task.xml").read_text()
        self.assertIn("<StartWhenAvailable>true</StartWhenAvailable>", task)
        self.assertIn("<MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>", task)
        for path in (ROOT / "ops/maintenance").rglob("*"):
            if path.is_file() and path.suffix in (".service", ".xml", ".timer"):
                self.assertIn("--config", path.read_text()) if path.suffix != ".timer" else None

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
