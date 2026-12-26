"""Test-run configuration: defaults are the production values and each override works."""
import ssl
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from dincharya.attended_operator import ECHO_BIND, RELAY, relay_settings
from dincharya.attended_runtime import telegram_test_tls
from dincharya.daily_live import DailyTelegram, pg_settings, telegram_settings


class Settings(unittest.TestCase):
    def test_defaults_unchanged(self):
        self.assertEqual(telegram_settings({}), ("https://api.telegram.org", None))
        self.assertEqual(pg_settings({}), dict(host="db", dbname="dincharya_personal_candidate"))   # port left to libpq
        self.assertEqual(relay_settings({}), (RELAY, ECHO_BIND))
        self.assertEqual((RELAY, ECHO_BIND), ("http://relay:5678/webhook/m2g-lunar", ("0.0.0.0", 8080)))

    def test_overrides(self):
        env = {"DINCHARYA_TELEGRAM_API_BASE": "https://localhost:9443/", "DINCHARYA_TELEGRAM_CA_FILE": "/x/ca.pem",
               "DINCHARYA_PG_HOST": "/tmp/sock", "DINCHARYA_PG_PORT": "5999", "DINCHARYA_PG_DBNAME": "scratch",
               "DINCHARYA_RELAY_URL": "http://127.0.0.1:1/hook", "DINCHARYA_RELAY_ECHO": "127.0.0.1:18080"}
        self.assertEqual(telegram_settings(env), ("https://localhost:9443", "/x/ca.pem"))
        self.assertEqual(pg_settings(env), dict(host="/tmp/sock", port=5999, dbname="scratch"))
        self.assertEqual(relay_settings(env), ("http://127.0.0.1:1/hook", ("127.0.0.1", 18080)))

    def test_the_release_process_ignores_ambient_overrides(self):
        """Review of 2fec9f8: only the harness launcher (TEST_ENVIRON) may redirect the bot token, trust or database."""
        from unittest.mock import patch
        import dincharya.daily_live as live
        ambient = {"DINCHARYA_TELEGRAM_API_BASE": "https://elsewhere.invalid", "DINCHARYA_TELEGRAM_CA_FILE": "/x/ca.pem",
                   "DINCHARYA_PG_HOST": "elsewhere.invalid", "DINCHARYA_PG_PORT": "1", "DINCHARYA_PG_DBNAME": "other"}
        with patch.dict("os.environ", ambient), patch.object(live, "TEST_ENVIRON", None):
            self.assertEqual(live.telegram_settings(), ("https://api.telegram.org", None))
            self.assertEqual(live.pg_settings(), dict(host="db", dbname="dincharya_personal_candidate"))
        with patch.object(live, "TEST_ENVIRON", ambient):
            self.assertEqual(live.pg_settings(), dict(host="elsewhere.invalid", port=1, dbname="other"))
        import dincharya.attended_operator as operator
        relay = {"DINCHARYA_RELAY_URL": "http://elsewhere.invalid/hook", "DINCHARYA_RELAY_ECHO": "0.0.0.0:1"}
        with patch.dict("os.environ", relay), patch.object(operator, "TEST_ENVIRON", None):
            self.assertEqual(operator.relay_settings(), (RELAY, ECHO_BIND))
        with patch.object(operator, "TEST_ENVIRON", relay):
            self.assertEqual(operator.relay_settings(), ("http://elsewhere.invalid/hook", ("0.0.0.0", 1)))
        self.assertNotIn("os.environ", Path(live.__file__).read_text())

    def test_the_launcher_refuses_ambient_overrides_and_keeps_its_release_target(self):
        """Review of 2fec9f8: DINCHARYA_PG_* bypassed provision()'s ambient-PG refusal."""
        source = (Path(__file__).resolve().parents[1] / "dincharya/daily_launcher.py").read_text()
        self.assertIn('if any(name.startswith(("PG","DINCHARYA_PG_")) for name in os.environ):', source)
        self.assertIn('settings={"port":5432,**pg_settings(),"user":role,', source)
        import dincharya.daily_live as live
        from unittest.mock import patch
        with patch.object(live, "TEST_ENVIRON", None):
            self.assertEqual({"port": 5432, **live.pg_settings()},
                             dict(host="db", port=5432, dbname="dincharya_personal_candidate"))   # pinned target

    def test_only_the_harness_launcher_sets_test_overrides(self):
        from tools.l2test import runner
        self.assertIn('daily_live.TEST_ENVIRON = {k: v for k, v in os.environ.items() if k.startswith("DINCHARYA_")}',
                      runner.LAUNCHER)
        self.assertIn('if k.startswith("DINCHARYA_PG_")]:\n    del os.environ[name]', runner.LAUNCHER)
        self.assertIn("attended_operator.TEST_ENVIRON = personal_history.TEST_ENVIRON = daily_live.TEST_ENVIRON",
                      runner.LAUNCHER)

    def test_no_release_module_reads_a_test_override_from_its_environment(self):
        root = Path(__file__).resolve().parents[1] / "dincharya"
        for name in ("daily_live.py", "attended_operator.py", "personal_history.py", "daily_launcher.py"):
            source = (root / name).read_text().split('\nif __name__=="__main__":')[0]   # child env: from _child_env
            for override in ("DINCHARYA_TELEGRAM", "DINCHARYA_PG_", "DINCHARYA_RELAY", "DINCHARYA_ASTRO_SITE"):
                self.assertNotRegex(source, r"os\.environ[^\n]*" + override, (name, override))

    def test_astro_site_reaches_the_child_environment_only_when_set(self):
        from unittest.mock import patch
        from dincharya.personal_history import _child_env
        import dincharya.personal_history as history
        with patch.dict("os.environ", {"DINCHARYA_ASTRO_SITE": "/ambient"}), patch.object(history, "TEST_ENVIRON", None):
            self.assertEqual(_child_env(), {"TZ": "UTC", "OPENBLAS_NUM_THREADS": "1"})   # ambient is ignored
        with patch.object(history, "TEST_ENVIRON", {"DINCHARYA_ASTRO_SITE": "/x"}):
            self.assertEqual(_child_env()["DINCHARYA_ASTRO_SITE"], "/x")

    def test_plain_http_telegram_base_refused(self):
        with self.assertRaises(ValueError):
            telegram_settings({"DINCHARYA_TELEGRAM_API_BASE": "http://localhost:1"})

    def test_client_follows_the_configured_base(self):
        approval = SimpleNamespace(bot=123, profile="daily")
        token = "123:" + "a" * 30
        default = DailyTelegram(None, token, approval, None, lambda: False)
        self.assertEqual(default.base, "https://api.telegram.org/bot" + token + "/")
        custom = DailyTelegram(None, token, approval, None, lambda: False, "https://localhost:9443")
        self.assertEqual(custom.base, "https://localhost:9443/bot" + token + "/")

    def test_test_tls_keeps_verification_on(self):
        with tempfile.TemporaryDirectory() as d:
            key, crt = Path(d, "k.pem"), Path(d, "c.pem")
            run = subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key),
                                  "-out", str(crt), "-subj", "/CN=test-ca", "-days", "1"], capture_output=True)
            if run.returncode:
                self.skipTest("openssl unavailable")
            ctx = telegram_test_tls(crt)
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(ctx.check_hostname)
        self.assertGreaterEqual(ctx.minimum_version, ssl.TLSVersion.TLSv1_2)


if __name__ == "__main__":
    unittest.main()
