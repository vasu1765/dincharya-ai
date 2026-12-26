"""Live-mode dispatch (PERSONAL-L2R live integration closure): case selection, lunar fixture provisioning, cleanup exit.

No Telegram network, no Docker: the Telegram adapter and the disposable environment are fakes at their boundaries;
the dispatcher, selection, prechecks, per-case environment options and exit accounting are the real code."""
import argparse
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools.l2test import cases, live
from tools.l2test import stage as stg

REPO = Path(__file__).resolve().parents[1]
LOCAL_ONLY = ["L2-FOREIGN-ACTOR", "L2-FAULT-KILL-AFTER-SEND", "L2-FAULT-UNKNOWN-OUTCOME", "L2-SLOW-DUPLICATES",
              "L2-DISCONNECT-RESTORE", "L2-LUNAR-PAN15"]
LIVE_18 = ["L2-BIND", "L2-LOOKUP-CIVIL", "L2-LOOKUP-PANCHANG", "L2-CIVIL-DAILY-APPROVE", "L2-CIVIL-WEEKLY-REJECT",
           "L2-CIVIL-YEARLY-APPROVE", "L2-CIVIL-MONTHLY-APPROVE", "L2-PREFERENCE-OFFSETS", "L2-CLARIFY",
           "L2-PAUSE-RESUME", "L2-MODIFY-CANCEL", "L2-DUPLICATE-CALLBACK", "L2-STALE-CALLBACK", "L2-CONFLICT-OVERRIDE",
           "L2-LUNAR-WITHHELD", "L2-REMINDER-DELIVERY", "L2-CRASH-BEFORE-SEND-RESTART", "L2-LUNAR-SCHEDULE"]


def load_script():
    spec = importlib.util.spec_from_file_location("l2test_script_live", REPO / "scripts/l2test.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    return script


class FakeApi:
    """Stands in for LiveApi (Telethon) at the network boundary."""
    made = []

    def __init__(self, creds, token, bot_username):
        self.creds, self.token, self.bot_username, self.closed = creds, token, bot_username, False
        self.me = type("Me", (), {"id": 777000001})()
        FakeApi.made.append(self)

    def close(self):
        self.closed = True

    def finish_presses(self):
        pass


class FakeEnv:
    """Stands in for runner.Env at the Docker boundary; records what the dispatcher asked for."""
    built, fail_cleanup = [], False

    def __init__(self, keep_on_failure=False, live=None, lunar=()):
        self.live, self.lunar, self.shared, self.failed = live, tuple(lunar), {}, False
        self.cleanup_error, self.ran, self.api = None, [], None
        self.proc = type("P", (), {"poll": lambda self: None})()
        self.pg = type("PG", (), {"name": "dincharya-l2test-fake"})()
        FakeEnv.built.append(self)

    def up(self, api=None):
        self.api = api

    def boot(self):
        pass

    def close(self):
        if FakeEnv.fail_cleanup:
            self.cleanup_error = "docker rm -f dincharya-l2test-fake: exit 1"


def stub_cases():
    return [(name, (lambda n: lambda env: env.ran.append(n))(name)) for name, _ in cases.CASES]


class LiveSelection(unittest.TestCase):
    def test_exactly_18_live_cases_and_6_local_only(self):
        self.assertEqual([name for name, _ in live.selection()], LIVE_18)
        self.assertEqual(sorted(live.LIVE_SKIP), sorted(LOCAL_ONLY))
        self.assertEqual(len(cases.CASES), 24)
        self.assertEqual(sorted(LIVE_18 + LOCAL_ONLY), sorted(name for name, _ in cases.CASES))

    def test_requesting_a_local_only_or_unknown_case_live_is_refused(self):
        for name in ("L2-SLOW-DUPLICATES", "L2-DISCONNECT-RESTORE", "L2-NOPE"):
            with self.assertRaises(SystemExit):
                live.selection([name])


class LiveDispatch(unittest.TestCase):
    def setUp(self):
        FakeApi.made, FakeEnv.built, FakeEnv.fail_cleanup = [], [], False
        self.saved = (stg.OWNER, stg.BOT, stg.BOT_USERNAME)
        self.tmp = tempfile.TemporaryDirectory()
        creds = Path(self.tmp.name)
        for name, text in (("bot.key", "123456:synthetic"),
                           ("telethon.json", json.dumps({"api_id": 1, "api_hash": "h", "string_session": "s",
                                                         "bot_username": "ExampleTestBot"}))):
            (creds / name).write_text(text)
            os.chmod(creds / name, 0o600)
        self.args = argparse.Namespace(mode="live", case=None, keep_on_failure=False, credentials=creds)

    def tearDown(self):
        stg.OWNER, stg.BOT, stg.BOT_USERNAME = self.saved
        self.tmp.cleanup()

    def run_live(self, precheck=None):
        script = load_script()
        options = live.prepare(self.args, api_class=FakeApi)
        with mock.patch.object(script, "Env", FakeEnv), mock.patch.object(live, "CASES", stub_cases()), \
                mock.patch.dict(script.PRECHECKS, {"L2-LUNAR-SCHEDULE": precheck or (lambda: None)}):
            return script.run_cases(live.selection(), self.args, **options)

    def test_prepare_binds_the_dedicated_test_identities(self):
        options = live.prepare(self.args, api_class=FakeApi)
        self.assertEqual((stg.OWNER, stg.BOT, stg.BOT_USERNAME), (777000001, 123456, "ExampleTestBot"))
        self.assertTrue(FakeApi.made[0].closed)            # the identity probe session is not left open
        self.assertEqual(options["live"]["token"], "123456:synthetic")

    def test_all_18_run_and_the_lunar_case_gets_the_reviewed_fixture_in_its_own_environment(self):
        self.assertEqual(self.run_live(), 0)
        ran = [n for env in FakeEnv.built for n in env.ran]
        self.assertEqual(sorted(ran), sorted(LIVE_18))
        lunar_envs = [env for env in FakeEnv.built if "L2-LUNAR-SCHEDULE" in env.ran]
        self.assertEqual(len(lunar_envs), 1)
        self.assertEqual(lunar_envs[0].ran, ["L2-LUNAR-SCHEDULE"])
        self.assertEqual(lunar_envs[0].lunar, (cases.LUNAR_PROFILE,))
        self.assertEqual(lunar_envs[0].lunar, cases.ENV_OPTIONS["L2-LUNAR-SCHEDULE"]["lunar"])
        shared = [env for env in FakeEnv.built if env is not lunar_envs[0]]
        self.assertTrue(all(env.lunar == () for env in shared))        # LUNAR-WITHHELD keeps an unpublished database
        for env in FakeEnv.built:
            self.assertEqual(env.live["token"], "123456:synthetic")
            self.assertIsInstance(env.api, FakeApi)                    # a fresh session per environment

    def test_missing_or_expired_lunar_fixture_is_an_explicit_non_pass(self):
        self.assertEqual(self.run_live(precheck=lambda: "the reviewed forecast has 0 selected day(s) ahead"), 3)
        self.assertFalse(any("L2-LUNAR-SCHEDULE" in env.ran for env in FakeEnv.built))
        self.assertTrue(all(env.lunar == () for env in FakeEnv.built))

    def test_delayed_rpc_failure_prevents_a_live_pass(self):
        with mock.patch.object(FakeApi, "finish_presses", side_effect=RuntimeError("late request failure")):
            self.assertEqual(self.run_live(), 1)
        self.assertTrue(all(env.failed for env in FakeEnv.built))

    def test_cleanup_failure_makes_the_live_run_fail(self):
        FakeEnv.fail_cleanup = True
        self.assertEqual(self.run_live(), 1)

    def test_credentials_must_be_private(self):
        os.chmod(self.args.credentials / "bot.key", 0o644)
        with self.assertRaises(SystemExit):
            live.prepare(self.args, api_class=FakeApi)


class LocalDispatchUnchanged(unittest.TestCase):
    def test_local_selection_still_has_all_24_and_cleanup_failure_fails(self):
        script = load_script()
        FakeEnv.built, FakeEnv.fail_cleanup = [], True
        args = argparse.Namespace(mode="offline", case=None, keep_on_failure=False, credentials=None)
        with mock.patch.object(script, "Env", FakeEnv), mock.patch.dict(
                script.PRECHECKS, {"L2-LUNAR-SCHEDULE": lambda: None, "L2-LUNAR-PAN15": lambda: None}):
            all_cases = stub_cases()
            self.assertEqual(len(all_cases), 24)
            self.assertEqual(script.run_cases(all_cases, args), 1)
        FakeEnv.fail_cleanup = False
        self.assertEqual(sorted(n for env in FakeEnv.built for n in env.ran), sorted(n for n, _ in cases.CASES))


if __name__ == "__main__":
    unittest.main()
