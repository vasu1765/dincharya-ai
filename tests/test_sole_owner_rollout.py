import subprocess
import sys
import unittest
from pathlib import Path


class SoleOwnerRolloutOfflineTests(unittest.TestCase):
    def test_cutover_can_import_without_live_http_transport(self):
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                """
import sys

sys.modules["httpx"] = None

from dincharya.planned_cutover import plan_bytes
from dincharya.daily_live import httpx

if not callable(plan_bytes):
    raise AssertionError("cutover planning is unavailable")

try:
    httpx.Client
except ModuleNotFoundError as error:
    if error.name != "httpx":
        raise
else:
    raise AssertionError("live HTTP transport is available without httpx")
""",
            ],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
