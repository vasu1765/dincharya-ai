"""Regression tests for the five PERSONAL-L2R-FINAL findings (each failed on 85ce9b6) and the bounded suite runner."""
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import types
import unittest
from unittest import mock

from tools.l2test import cases, pg
from tools.l2test.botapi import BotApi
from tools.l2test.runner import Env

REPO = Path(__file__).resolve().parents[1]


class Done:
    def __init__(self, rc=0, out="", err=""):
        self.returncode, self.stdout, self.stderr = rc, out, err


class ReadinessNeedsRealCommunication(unittest.TestCase):   # L2-02
    def test_offline_endpoint_needs_getme_and_getupdates_after_the_start(self):
        api = BotApi.__new__(BotApi)
        api.last_getme = api.last_poll = 0.0
        t0 = time.time()
        self.assertFalse(api.worker_ready(t0))
        api.last_poll = t0 + 1
        self.assertFalse(api.worker_ready(t0), "polling alone, without the identity check, is not readiness")
        api.last_getme = t0 - 5
        self.assertFalse(api.worker_ready(t0), "a request from before the start is not evidence")
        api.last_getme = t0 + 1
        self.assertTrue(api.worker_ready(t0))

    def live_api(self):
        sent = []

        class Client:
            def __init__(self, *a, **k):
                pass
            def start(self):  # real Telethon start() is not a coroutine and prompts interactively: never used
                raise AssertionError("LiveApi must not call client.start()")
            async def connect(self):
                pass
            async def is_user_authorized(self):
                return True
            async def get_me(self):
                return types.SimpleNamespace(id=1)
            async def get_entity(self, name):
                return types.SimpleNamespace(id=2)
            async def send_message(self, bot, text):
                sent.append(text)
            def add_event_handler(self, *a):
                pass
            async def disconnect(self):
                pass

        telethon = types.ModuleType("telethon")
        telethon.TelegramClient = Client
        telethon.events = types.SimpleNamespace(NewMessage=lambda **k: None, MessageEdited=lambda **k: None)
        sessions = types.ModuleType("telethon.sessions")
        sessions.StringSession = lambda s: s
        patcher = mock.patch.dict(sys.modules, {"telethon": telethon, "telethon.sessions": sessions})
        patcher.start()
        self.addCleanup(patcher.stop)
        from tools.l2test.live import LiveApi
        api = LiveApi({"string_session": "x", "api_id": 1, "api_hash": "h"}, "1:abc", "Bot")
        self.addCleanup(api.close)
        return api, sent

    def test_live_endpoint_is_ready_only_after_the_worker_answers(self):
        api, sent = self.live_api()
        t0 = time.time()
        self.assertFalse(api.worker_ready(t0), "nothing was observed from the worker")
        self.assertEqual(sent, ["/help"], "readiness must probe the worker")
        api.record("sendMessage", {"text": "old"}, 1)          # an answer is only evidence if it came after the start
        api.log[0]["t"] = t0 - 1
        self.assertFalse(api.worker_ready(t0))
        time.sleep(0.02)
        api.record("sendMessage", {"text": "help"}, 2)
        self.assertTrue(api.worker_ready(t0))

    def test_wait_ready_does_not_trust_a_timestamp(self):
        api, _ = self.live_api()
        env = Env.__new__(Env)
        env.api, env.proc, env._t0 = api, types.SimpleNamespace(poll=lambda: None), time.time() - 5
        env.worker_log = lambda **k: ""
        api.last_poll = time.time()    # what the old LiveApi initialised: must not count as readiness
        with self.assertRaises(RuntimeError):
            env.wait_ready(timeout=0.5)


class FakeRun:
    def __init__(self, rm_rc=0, present=()):
        self.calls, self.rm_rc, self.present = [], rm_rc, list(present)

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        if cmd[:3] == ["docker", "rm", "-f"]:
            return Done(self.rm_rc, "", "Error: removal failed" if self.rm_rc else "")
        if cmd[:3] == ["docker", "ps", "-a"]:
            return Done(0, "abc123\n" if self.present else "")
        return Done()


class CleanupIsChecked(unittest.TestCase):   # L2-04
    def made(self):
        p = pg.Postgres()
        p.started = True
        return p

    def test_failed_removal_of_a_container_that_remains_raises_with_its_name(self):
        p = self.made()
        with self.assertRaises(pg.CleanupError) as raised:
            p.remove(run=FakeRun(rm_rc=1, present=[1]), settle=0.1)
        self.assertIn(p.name, str(raised.exception))
        self.assertIn("removal failed", str(raised.exception))

    def test_a_container_still_listed_after_a_clean_rm_is_a_failure(self):
        p = self.made()
        with self.assertRaises(pg.CleanupError):
            p.remove(run=FakeRun(rm_rc=0, present=[1]), settle=0.1)

    def test_only_the_runs_own_container_is_ever_named(self):
        p, run = self.made(), FakeRun()
        p.remove(run=run)
        self.assertIn(["docker", "rm", "-f", p.name], run.calls)
        self.assertTrue(p.name.startswith(pg.PREFIX))
        self.assertFalse([c for c in run.calls if c[:2] in (["docker", "volume"], ["docker", "system"], ["docker", "prune"])])
        self.assertEqual(run.calls[0], ["docker", "rm", "-f", p.name])

    def test_volumes_are_a_failure(self):
        p = self.made()
        p.volumes = ["anonymous"]
        with self.assertRaises(pg.CleanupError):
            p.remove(run=FakeRun())

    def test_a_cleanup_failure_fails_the_run(self):
        env = Env.__new__(Env)
        env._closed, env.failed, env.keep, env.cleanup_error = False, False, False, None
        env.proc, env.api, env.relay, env.admin = None, None, None, types.SimpleNamespace(close=lambda: None)
        env.run_dir, env._old = Path(tempfile.mkdtemp()), {}
        env.pg = types.SimpleNamespace(remove=mock.Mock(side_effect=pg.CleanupError("container x still present")))
        env.close()
        self.assertTrue(env.failed)
        self.assertIn("still present", env.cleanup_error)


class FakeEnv:
    """The parts of Env that restart_fenced uses."""

    def __init__(self, cause, before, after, traffic=()):
        self.api = types.SimpleNamespace(mark=lambda: 0, since=lambda m: list(traffic))
        self.proc = types.SimpleNamespace(poll=lambda: 1)
        self._cause, self._after = cause, after
        self.log = "Daily release stopped: Exception\n"

    def start_worker(self):
        pass

    def worker_cause(self, n=None):
        return self._cause

    def worker_log(self, n=None, tail=4000):
        return self.log


class RestartMustBeFencedForTheSpecificReason(unittest.TestCase):   # L2-03
    REASON = ("InvalidTransition", "Unresolved journal operations require inspection")
    GOOD = "dincharya.authority_journal.InvalidTransition: Unresolved journal operations require inspection"

    def run_case(self, cause, after_changes=False, traffic=()):
        before = {"slot": ["a"], "recording_ready": False}
        env = FakeEnv(cause, before, None, traffic)
        state = dict(before, slot=["b"]) if after_changes else before
        with mock.patch.object(cases, "bookkeeping", lambda e: state), mock.patch.object(cases, "sent_count", lambda e, t: 1):
            return cases.restart_fenced(env, "t", before, self.REASON)

    def test_accepts_the_intended_inspection_stop(self):
        self.assertEqual(self.run_case(self.GOOD)[0], 1)

    def test_an_unrelated_startup_exception_is_not_accepted(self):
        for cause in (None, "builtins.Exception: boom", "httpx.ConnectError: refused",
                      "dincharya.authority_journal.InvalidTransition: Approved custody epoch differs from independent tip"):
            with self.subTest(cause=cause), self.assertRaises(cases.Fail):
                self.run_case(cause)

    def test_changed_attempts_or_slots_are_refused(self):
        with self.assertRaises(cases.Fail):
            self.run_case(self.GOOD, after_changes=True)

    def test_any_bot_api_traffic_after_the_restart_is_a_resend(self):
        with self.assertRaises(cases.Fail):
            self.run_case(self.GOOD, traffic=[{"method": "sendMessage"}])


@unittest.skipIf(pg.docker_ready(), pg.docker_ready() or "")
class PostgresReadinessAuthenticates(unittest.TestCase):   # L2-01
    def test_readiness_uses_the_generated_credential_not_a_trusted_loopback(self):
        p = pg.Postgres()
        try:
            p.start()
            self.assertTrue(p.authenticated())
            self.assertFalse(p.authenticated(pw="not-the-generated-credential"))
            self.assertEqual(p.volumes, [], "tmpfs only: no volume may be created")
        finally:
            p.remove()
        gone = subprocess.run(["docker", "ps", "-a", "-q", "--filter", f"name=^{p.name}$"], capture_output=True, text=True)
        self.assertEqual(gone.stdout.strip(), "")


class LunarCaseWindow(unittest.TestCase):
    def test_runs_now_and_reports_not_run_once_the_reviewed_forecast_is_exhausted(self):
        from datetime import datetime
        ist = cases.IST
        self.assertIsNone(cases.lunar_precheck(datetime(2026, 12, 19, 12, 0, tzinfo=ist)))
        self.assertIsNone(cases.lunar_precheck(datetime(2027, 1, 3, 12, 0, tzinfo=ist)))
        reason = cases.lunar_precheck(datetime(2027, 2, 18, 12, 0, tzinfo=ist))
        self.assertIn("0 selected day(s) ahead", reason)
        self.assertIn("incident/purnimanta-11", reason)

    def test_not_run_is_never_a_pass_and_needs_no_docker(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("l2test_script", REPO / "scripts/l2test.py")
        script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(script)
        with mock.patch.dict(script.PRECHECKS, {"L2-LUNAR-SCHEDULE": lambda: "clock window closed"}), \
             mock.patch.object(script, "run_group", side_effect=AssertionError("no environment may start")):
            self.assertEqual(script.main(["--case", "L2-LUNAR-SCHEDULE"]), 3)


class BoundedRunner(unittest.TestCase):
    def run_runner(self, files, *args, timeout=60):
        with tempfile.TemporaryDirectory() as d:
            for name, body in files.items():
                (Path(d) / name).write_text(textwrap.dedent(body))
            return subprocess.run([sys.executable, "-B", str(REPO / "scripts/run-tests.py"), "--tests-dir", d, *args],
                                  capture_output=True, text=True, timeout=timeout)

    def test_timeout_is_a_visible_failure_naming_the_module(self):
        run = self.run_runner({"test_stalls.py": """
            import time, unittest
            class Stall(unittest.TestCase):
                def test_forever(self):
                    time.sleep(120)
            """}, "--timeout", "4")
        self.assertEqual(run.returncode, 2, run.stdout + run.stderr)
        self.assertIn("FAIL: TIMEOUT after 4s while running module test_stalls", run.stdout)

    def test_failures_exit_non_zero_and_passes_exit_zero(self):
        ok = "import unittest\nclass A(unittest.TestCase):\n    def test_a(self): pass\n"
        bad = "import unittest\nclass B(unittest.TestCase):\n    def test_b(self): self.fail('x')\n"
        self.assertEqual(self.run_runner({"test_ok.py": ok}).returncode, 0)
        self.assertEqual(self.run_runner({"test_ok.py": ok, "test_bad.py": bad}).returncode, 1)

    def test_excluded_module_is_not_run_in_process(self):
        ok = "import unittest\nclass A(unittest.TestCase):\n    def test_a(self): pass\n"
        hang = "import time, unittest\nclass H(unittest.TestCase):\n    def test_h(self): time.sleep(120)\n"
        run = self.run_runner({"test_ok.py": ok, "test_hang.py": hang}, "--exclude", "test_hang", "--timeout", "30")
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def test_direct_lunar_sdk_tests_run_only_through_the_bounded_wrapper(self):
        source = (REPO / "scripts/run-tests.py").read_text()
        self.assertIn('EXCLUDED_MODULES = ("test_lunar_application",)', source)
        self.assertTrue((REPO / "tests/test_lunar_application_bounded.py").exists())


if __name__ == "__main__":
    unittest.main()
