"""L2 Telegram harness: pure parts offline, plus one Docker-backed run that skips without Docker or postgres:17."""
from datetime import datetime
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo

from tools.l2test import cases, language, lunar, pg, stage
from tools.l2test.botapi import BotApi

REPO = Path(__file__).resolve().parents[1]


class Pure(unittest.TestCase):
    def test_due_minute_is_aligned_and_in_the_future(self):
        due = cases.next_minute_due(55)
        self.assertEqual((due.second, due.microsecond), (0, 0))
        self.assertGreater((due - datetime.now(ZoneInfo("Asia/Kolkata"))).total_seconds(), 55)

    def test_case_ids_follow_the_manifest_where_they_map(self):
        manifest = {c["id"] for c in json.loads((REPO / "tools/uat/isolated/telegram-e2e-manifest.json").read_text())["cases"]}
        mapped = {name for name, _ in cases.CASES if name in manifest}
        self.assertGreaterEqual(len(mapped), 14)
        self.assertTrue(set(cases.ISOLATED) <= {n for n, _ in (*cases.CASES, *lunar.CASES)})

    def test_every_observed_conversation_is_replayed_once(self):
        entries = json.loads((REPO / "tests/corpus/language.json").read_text(encoding="utf-8"))["cases"]
        wanted = [e["id"] for e in entries if e["origin"] == "observed" and e.get("context")] + list(language.WRONG_BEFORE)
        replayed = [turn[1]["id"] for talks in language.conversations().values() for talk in talks for turn in talk if turn[1]]
        self.assertEqual(sorted(set(replayed)), sorted(wanted))
        self.assertEqual(len(replayed), len(set(replayed)))
        self.assertTrue({*language.CONFIRMED, *language.FIRST_OPEN} <= set(replayed))

    def test_stage_files_are_private_and_synthetic(self):
        with tempfile.TemporaryDirectory() as d:
            s = stage.Stage(Path(d) / "run")
            if not (stage.ASSETS / "de440s.bsp").exists():
                self.skipTest("public astronomy assets not present")
            s.write_files(2_000_000_000)
            approval = json.loads((s.root / "approval.json").read_bytes())
            self.assertEqual((approval["owner"], approval["bot"]), (stage.OWNER, stage.BOT))
            for path in (s.root / "approval.json", s.root / "relay.key", s.root / "bot.key"):
                self.assertEqual(path.stat().st_mode & 0o077, 0)
            self.assertTrue(s.token.startswith(f"{stage.BOT}:"))

    def test_bot_api_serves_verified_tls_and_records(self):
        with tempfile.TemporaryDirectory() as d:
            ctx, ca = stage.make_certs(d)
            api = BotApi(ctx, "1:abc", 1, "XBot")
            try:
                client = ssl.create_default_context(cafile=str(ca))
                request = urllib.request.Request(f"{api.base}/bot1:abc/getMe", data=b"{}", method="POST")
                with urllib.request.urlopen(request, context=client, timeout=5) as reply:
                    self.assertTrue(json.load(reply)["result"]["is_bot"])
                api.user_send("hi")
                got = api.get_updates({"offset": 0, "limit": 1, "timeout": 1})["result"]
                self.assertEqual(got[0]["message"]["text"], "hi")
                api.add_fault("drop", contains="x")
                self.assertEqual(api.take_fault("sendMessage", {"text": "ax"}), "drop")
                self.assertIsNone(api.take_fault("sendMessage", {"text": "ax"}))
                with self.assertRaises(urllib.error.URLError):   # an unrelated trust store must reject the test certificate
                    urllib.request.urlopen(request, context=ssl.create_default_context(), timeout=5)
            finally:
                api.close()


@unittest.skipIf(pg.docker_ready(), pg.docker_ready() or "")
class DockerBacked(unittest.TestCase):
    def test_real_worker_serves_help_and_a_civil_schedule(self):
        run = subprocess.run([sys.executable, "-B", str(REPO / "scripts/l2test.py"), "--case", "L2-BIND",
                              "--case", "L2-CIVIL-DAILY-APPROVE"], capture_output=True, text=True, timeout=300,
                             env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn("2/2 passed", run.stdout)


if __name__ == "__main__":
    unittest.main()
