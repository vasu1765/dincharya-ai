"""scripts/vm-tsc-calibration.py: judging and reporting, with a stand-in for QEMU."""
import contextlib
import io
import json
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/vm-tsc-calibration.py"
KERNEL = "[    0.000000] Linux version 6.1.0-29-amd64 (debian)\r\n"
END = "[    0.020000] Calibrating delay loop (skipped)\r\n"


def console(outcome="", before="0.016000", after="0.000031"):
    line = f"[    0.000000] tsc: Fast TSC calibration {outcome}\r\n" if outcome else ""
    return KERNEL + line + f"[    {before}] tsc: Detected 2304.035 MHz processor\r\n[    {after}] clocksource: tsc-early\r\n" + END


class Calibration(unittest.TestCase):
    def setUp(self):
        self.module = runpy.run_path(str(SCRIPT))
        self.space = self.module["main"].__globals__
        self.space["host_offset"] = lambda: 0.0

    def test_the_step_is_measured_with_or_without_a_logged_outcome(self):
        judge = self.module["judge"]
        self.assertEqual(judge(console("failed").encode()), ("failed", 15969))
        self.assertEqual(judge(console("using PIT", "0.000000", "0.000010").encode()), ("passed", 0))
        self.assertEqual(judge(console("", "0.016000").encode()), ("not_logged", 15969))
        self.assertEqual(judge(console("", "0.000000", "0.000010").encode()), ("not_logged", 0))

    def test_a_boot_without_the_kernel_or_the_pair_is_never_clean(self):
        for text in ("", KERNEL + END, console("failed").replace("6.1.0-29", "6.1.0-30")):
            self.assertEqual(self.module["judge"](text.encode()), ("unreadable", None))

    def test_a_stepping_host_clock_is_reported_and_not_accepted(self):
        with mock.patch.dict(self.space, host_offset=mock.Mock(side_effect=[0.0, 0.0, -1.25, -1.25, -1.25])):
            code, _, text = self.report(console("using PIT", "0.000000", "0.000010"))
        self.assertEqual(code, 1)
        self.assertIn("ONE CPU: CLEAN\nHOST CLOCK: STEPPING", text)

    def report(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "qemu"
            fake.write_text("#!/bin/sh\ncat <<'X'\n" + text + "X\n")
            fake.chmod(0o700)
            out, logs = io.StringIO(), Path(tmp) / "logs"
            with mock.patch.dict(self.space, QEMU=str(fake)), contextlib.redirect_stdout(out), \
                    mock.patch("sys.argv", ["x", "--boots", "2", "--host-seconds", "0", "--logs", str(logs)]):
                code = self.module["main"]()
            self.assertEqual(len(list(logs.iterdir())), 4)
            return code, json.loads(out.getvalue().splitlines()[0]), out.getvalue()

    def test_every_boot_reports_and_keeps_its_log(self):
        code, one, text = self.report(console("", "0.000000", "0.000010"))
        self.assertEqual((code, one["boots"], one["stepped_back"], one["unreadable"]), (0, 2, 0, 0))
        self.assertIn("ONE CPU: CLEAN", text)
        for bad in (console("failed"), "qemu: could not start\n"):
            code, one, text = self.report(bad)
            self.assertEqual(code, 1)
            self.assertIn("ONE CPU: NOT CLEAN", text)


if __name__ == "__main__":
    unittest.main()
