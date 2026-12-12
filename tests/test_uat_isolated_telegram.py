"""UAT-ISOLATED-01 offline tests for the isolated Telegram adapter logic and configuration (no network)."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.uat.isolated import target as tgt  # noqa: E402
from tools.uat.isolated.telegram import config, logic  # noqa: E402

REV, MAN = "a" * 40, "b" * 64


class ConfigTests(unittest.TestCase):
    def make(self, **kw):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, d, True)
        base = dict(bot_username=config.BOT_USERNAME, pinned_bot_id=10, pinned_user_id=20, token_path=d / "t",
                    deny_pins_path=d / "deny.json", window_minutes=30, approved_revision=REV, approved_manifest_sha256=MAN)
        return config.AdapterConfig(**{**base, **kw}), d

    def test_valid_and_refusals(self):
        cfg, d = self.make()
        self.assertTrue(config.validate(cfg, home=d / "h", repo=ROOT))
        for kw in (dict(bot_username="dincharya_personal_bot"), dict(bot_username="other_bot"), dict(pinned_bot_id=0),
                   dict(pinned_user_id=10), dict(window_minutes=0), dict(window_minutes=500),
                   dict(approved_revision="abc"), dict(approved_manifest_sha256="z" * 64)):
            c, _ = self.make(**kw)
            with self.subTest(kw=kw), self.assertRaises(tgt.TargetRefused):
                config.validate(c, home=d / "h", repo=ROOT)

    def test_token_path_inside_repo_or_state_refused(self):
        home = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, home, True)
        for path in (ROOT / "token", home / ".local/state/x/token", home / ".dincharya-uat/token"):
            cfg, _ = self.make(token_path=path)
            with self.subTest(path=str(path)[-30:]), self.assertRaises(tgt.TargetRefused):
                config.validate(cfg, home=home, repo=ROOT)

    def test_token_file_mode_is_stat_only(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, d, True)
        f = d / "token"
        f.write_text("synthetic")
        f.chmod(0o640)
        with self.assertRaises(tgt.TargetRefused):
            config.token_file_mode_ok(f)
        f.chmod(0o600)
        self.assertTrue(config.token_file_mode_ok(f))


class LogicTests(unittest.TestCase):
    def update(self, mid, reply_to, **kw):
        return {"chat_id": 1, "from_id": 9, "is_bot": True, "message_id": mid, "reply_to": reply_to, "date": 1.5,
                "text": "Use a daily or weekly rule, every year on MM-DD", **kw}

    def test_fresh_per_turn_correlation_and_no_unknown_reply_resolution(self):
        c = logic.Correlator(chat_id=1, bot_id=9)
        c.send(1, 100, 0.0, "unknown")
        for bad in (self.update(101, None), self.update(101, 99), self.update(99, 100), self.update(101, 100, chat_id=2),
                    self.update(101, 100, from_id=8), self.update(101, 100, is_bot=False)):
            self.assertIsNone(c.receive(bad, 1.0))
        self.assertIsNone(c.receive(self.update(101, 100), 99.0))  # outside the reply window
        self.assertEqual(len(c.unresolved), 7)
        self.assertEqual(c.turns[1].state, "awaiting")
        self.assertEqual(c.receive(self.update(102, 100), 2.0).reply_id, 102)
        self.assertIsNone(c.receive(self.update(103, 100), 3.0))  # a late reply cannot resolve a closed turn
        c.send(2, 200, 4.0, "read")
        with self.assertRaises(RuntimeError):
            c.send(3, 300, 5.0, "read")

    def test_callback_uuid_exact_match(self):
        u = uuid4()
        self.assertTrue(logic.callback_matches(f"confirm/{u}", "confirm", u))
        for data in (f"confirm/{uuid4()}", f"cancel/{u}", f"confirm/{str(u).upper()}", f"confirm/{u}/x", f"confirm/{str(u)[:-1]}",
                     None, f" confirm/{u}", "confirm/"):
            with self.subTest(data=data):
                self.assertFalse(logic.callback_matches(data, "confirm", u))

    def test_exact_dates_and_times(self):
        self.assertTrue(logic.check_exact_datetime("Rent on 01 December 2027 at 09:00 IST", "2027-12-01", "09:00"))
        self.assertTrue(logic.check_exact_datetime("Rent 2027-12-01 9:00 AM", "2027-12-01", "09:00"))
        self.assertFalse(logic.check_exact_datetime("Rent on 01 December 2026 at 09:00", "2027-12-01", "09:00"))
        self.assertFalse(logic.check_exact_datetime("Rent on 01 December 2027 at 19:00", "2027-12-01", "09:00"))
        self.assertFalse(logic.check_exact_datetime("Rent 2027-12-01 at 09:00:30x 109:00", "2027-12-01", "10:00"))

    def test_reply_classes(self):
        u = str(uuid4())
        self.assertEqual(logic.classify_text("anything", [f"confirm/{u}", f"cancel/{u}"]), "preview")
        self.assertEqual(logic.classify_text("anything", [f"cancel/{u}"]), "malformed-controls")
        self.assertEqual(logic.classify_text("Use a daily or weekly rule, every year on MM-DD"), "unknown")
        self.assertEqual(logic.classify_text("zzz nothing recognisable"), "unclassified")

    def test_ledger_tracks_edits_and_deletions(self):
        led = logic.Ledger()
        self.assertEqual(led.observe(1, "a"), "new")
        self.assertEqual(led.observe(1, "a"), "unchanged")
        self.assertTrue(led.verdict_valid(1))
        self.assertEqual(led.observe(1, "b", edit_date=5), "edited")
        self.assertFalse(led.verdict_valid(1))
        led.observe(2, "x")
        self.assertEqual(led.reconcile([2, 3], [3]), [2])  # a short fetch is detected, never truncated by zip
        self.assertFalse(led.verdict_valid(2))

    def test_bounded_retrieval_declared_before_fetch(self):
        for kw in (dict(max_rows=0, max_polls=1, deadline_s=1, poll_interval_s=1), dict(max_rows=10**6, max_polls=1, deadline_s=1, poll_interval_s=1),
                   dict(max_rows=5, max_polls=100, deadline_s=1, poll_interval_s=1), dict(max_rows=5, max_polls=1, deadline_s=0, poll_interval_s=1)):
            with self.assertRaises(ValueError):
                logic.RetrievalPlan(**kw)
        plan = logic.RetrievalPlan(max_rows=10, max_polls=3, deadline_s=30, poll_interval_s=2)
        self.assertEqual(plan.request_limit(), 11)
        self.assertEqual(plan.check(11, 1, 1), "refuse-overflow")
        self.assertEqual(plan.check(3, 4, 1), "refuse-deadline")
        self.assertEqual(plan.check(3, 1, 31), "refuse-deadline")
        self.assertEqual(plan.check(3, 1, 1), "ok")

    def test_no_uncertain_retry(self):
        p = logic.SendPolicy()
        self.assertTrue(p.may_send(1))
        self.assertFalse(p.may_send(1, "timeout-uncertain"))
        self.assertTrue(p.may_send(2))

    def test_no_automatic_abort_of_unrelated_context(self):
        self.assertEqual(logic.abort_decision(None, 3, False), "none")
        self.assertEqual(logic.abort_decision(2, 3, True), "halt-and-report")
        self.assertEqual(logic.abort_decision(3, 3, False), "halt-and-report")
        self.assertEqual(logic.abort_decision(3, 3, True), "abort-own-context")


if __name__ == "__main__":
    unittest.main()
