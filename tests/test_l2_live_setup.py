import importlib.util
import json
import stat
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("l2_live_setup", ROOT / "scripts" / "l2-live-setup.py")
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


class LiveSetupTests(unittest.TestCase):
    def test_writes_private_files_in_the_format_live_mode_reads(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = setup.save(Path(tmp) / "creds", "123456:synthetic", "@ExampleTestBot", "42", "f" * 32, "S" * 10)
            self.assertEqual(stat.S_IMODE(d.stat().st_mode), 0o700)
            for name in ("bot.key", "telethon.json"):
                self.assertEqual(stat.S_IMODE((d / name).stat().st_mode), 0o600)
            self.assertEqual((d / "bot.key").read_text().strip(), "123456:synthetic")
            self.assertEqual(json.loads((d / "telethon.json").read_text()),
                             {"api_id": 42, "api_hash": "f" * 32, "string_session": "S" * 10,
                              "bot_username": "ExampleTestBot"})

    def test_rejects_a_malformed_token(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(SystemExit):
            setup.save(Path(tmp) / "creds", "not-a-token", "b", "1", "h", "s")


if __name__ == "__main__":
    unittest.main()
