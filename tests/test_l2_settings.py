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
        self.assertEqual(pg_settings({}), dict(host="db", port=5432, dbname="dincharya_personal_candidate"))
        self.assertEqual(relay_settings({}), (RELAY, ECHO_BIND))
        self.assertEqual((RELAY, ECHO_BIND), ("http://relay:5678/webhook/m2g-lunar", ("0.0.0.0", 8080)))

    def test_overrides(self):
        env = {"DINCHARYA_TELEGRAM_API_BASE": "https://localhost:9443/", "DINCHARYA_TELEGRAM_CA_FILE": "/x/ca.pem",
               "DINCHARYA_PG_HOST": "/tmp/sock", "DINCHARYA_PG_PORT": "5999", "DINCHARYA_PG_DBNAME": "scratch",
               "DINCHARYA_RELAY_URL": "http://127.0.0.1:1/hook", "DINCHARYA_RELAY_ECHO": "127.0.0.1:18080"}
        self.assertEqual(telegram_settings(env), ("https://localhost:9443", "/x/ca.pem"))
        self.assertEqual(pg_settings(env), dict(host="/tmp/sock", port=5999, dbname="scratch"))
        self.assertEqual(relay_settings(env), ("http://127.0.0.1:1/hook", ("127.0.0.1", 18080)))

    def test_astro_site_reaches_the_child_environment_only_when_set(self):
        from unittest.mock import patch
        from dincharya.personal_history import _child_env
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(_child_env(), {"TZ": "UTC", "OPENBLAS_NUM_THREADS": "1"})
        with patch.dict("os.environ", {"DINCHARYA_ASTRO_SITE": "/x"}, clear=True):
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
