"""scripts/with-recovery-key.py: only the CMS prompt is answered, and nothing secret is printed."""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
TARGET = """import getpass, sys, hashlib
import marker
value = getpass.getpass("CMS recovery key passphrase: ")
print(marker.NAME, sys.argv[1:], hashlib.sha256(value.encode()).hexdigest())
"""


class WithRecoveryKey(unittest.TestCase):
    def run_it(self, unwrap):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "target.py").write_text(TARGET)
            (tmp / "marker.py").write_text("NAME = 'release-module'\n")
            (tmp / "unwrap.sh").write_text(unwrap)
            code = ("import runpy,sys; from pathlib import Path; m=runpy.run_path(sys.argv[1])['main'];"
                    "m(sys.argv[3:], Path(sys.argv[2]))")
            return subprocess.run([sys.executable, "-B", "-c", code, str(ROOT / "scripts/with-recovery-key.py"),
                                   str(tmp / "unwrap.sh"), str(tmp / "target.py"), "run", "--plan", "x"],
                                  capture_output=True, text=True, timeout=30)

    def test_the_sealed_value_reaches_the_release_script_and_is_not_shown(self):
        for ending in ("", "\\n", "\\r\\n"):
            with self.subTest(ending=ending):
                done = self.run_it(f"printf 'synthetic-value{ending}'")
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertIn(f"release-module ['run', '--plan', 'x'] {sha256(b'synthetic-value').hexdigest()}", done.stdout)
                self.assertNotIn("synthetic-value", done.stdout + done.stderr)

    def test_a_refusal_by_windows_stops_the_run(self):
        for unwrap in ("exit 1", "true"):
            done = self.run_it(unwrap)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn("did not release", done.stderr)


if __name__ == "__main__":
    unittest.main()
