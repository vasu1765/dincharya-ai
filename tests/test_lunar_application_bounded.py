"""Runs tests/test_lunar_application.py in a bounded subprocess so a teardown hang is a FAILURE with a dump, never a
silent stall or a pass. The direct module also runs in normal discovery; this wrapper guarantees a bounded diagnostic."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
LIMIT_S = int(os.environ.get("DINCHARYA_LUNAR_BOUND_S", "180"))


class LunarApplicationBounded(unittest.TestCase):
    def test_module_completes_within_the_bound(self):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONFAULTHANDLER="1",
                   DINCHARYA_LUNAR_TEARDOWN_TIMEOUT_S="30", DINCHARYA_LUNAR_WATCHDOG_S=str(max(LIMIT_S - 20, 10)))
        process = subprocess.Popen([sys.executable, "-B", "-m", "unittest", "tests.test_lunar_application"], cwd=ROOT,
                                   env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                   start_new_session=True)
        try:
            output, _ = process.communicate(timeout=LIMIT_S)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGABRT)  # faulthandler prints every thread stack
            try:
                output, _ = process.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                output, _ = process.communicate()
            self.fail(f"test_lunar_application did not finish in {LIMIT_S}s (HANG, not a pass):\n{output[-6000:]}")
        self.assertEqual(process.returncode, 0, output[-6000:])
        self.assertRegex(output, r"Ran \d+ tests")


if __name__ == "__main__":
    unittest.main()
