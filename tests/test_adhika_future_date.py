"""Offline checks of scripts/adhika-future-date.py and the emulated clock rule. No guest or container is started."""
import json
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest import mock

from tests.test_uat_vm_clock_qualification import NONCE, good, kmsg
from tools.uat.isolated import clock_qualification as clocks

SCRIPT = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/adhika-future-date.py"), run_name="adhika_test")
VALUES = {"phase": "in-horizon", "nonce": NONCE, "epoch": "1.5", "binding": "0" * 64}


class FutureDate(unittest.TestCase):
    def judge(self, sample, log=None):
        """One finished 'normal-shaped' in-horizon boot; the application report is stubbed, the clock checks are real."""
        log = log or kmsg()
        request = {key: VALUES[key] for key in ("phase", "nonce", "binding")} | {"host_epoch": 1.5}
        clock = dict(request, operation="clock-qualification")
        pins = dict(fixture_index_sha256="a", case_manifest_sha256="b", migration_chain_sha256="c")
        result = {"system_identifier": "1", "clock_report": clocks.guest_report(clock, "1", sample, log),
                  "request": dict(request, **pins), "report": {}}
        ts = SCRIPT["ts"]
        with mock.patch.object(clocks, "REQUIRED_TSC_FLAGS", SCRIPT["EMULATED_TSC_FLAGS"]), \
             mock.patch.object(ts, "_fixture_index", return_value=("a",)), mock.patch.object(ts, "_case_manifest", return_value="b"), \
             mock.patch.object(ts, "_migration_chain"), mock.patch.object(ts, "plan_digest", return_value="c"), \
             mock.patch.object(ts, "validate_report", return_value={"results": ["cases"]}):
            return SCRIPT["judge"]("in-horizon", VALUES, SCRIPT["MARK"] + json.dumps(result),
                                   (1798000000.0, 10.0), (1798000100.0, 110.0), 0)

    def test_emulation_changes_only_the_flag_that_tcg_cannot_provide(self):
        hardware = good()
        emulated = dict(hardware, cpu_flags=sorted(set(hardware["cpu_flags"]) - {"nonstop_tsc"}))
        self.assertEqual(self.judge(emulated)["cases"], ["cases"])
        with self.assertRaisesRegex(ValueError, "emulated guest"):
            self.judge(hardware)
        for changed in (dict(emulated, cpu_flags=["tsc"]), dict(emulated, clocksource="hpet"),
                        dict(emulated, postgres=emulated["postgres"] + 3)):
            with self.subTest(changed=changed), self.assertRaises(clocks.Unqualified):
                self.judge(changed)
        lines = kmsg().split("\n")
        lines[5] = lines[5].replace(lines[5].split(",")[2], "999999999", 1)
        with self.assertRaisesRegex(clocks.Unqualified, "backwards"):
            self.judge(emulated, "\n".join(lines))

    def test_guest_is_emulated_and_has_no_network_disk_or_monitor(self):
        for phase in SCRIPT["PHASES"]:
            argv = SCRIPT["argv"](phase, "/x/guest.gz", dict(VALUES, phase=phase))
            self.assertEqual([argv[argv.index(o) + 1] for o in ("-accel", "-icount", "-nic", "-monitor", "-smp")],
                             ["tcg", "shift=1,sleep=on", "none", "none", "1"])
            self.assertFalse({"-drive", "-netdev", "-virtfs", "-enable-kvm"} & set(argv))
            rtc = argv[argv.index("-rtc") + 1]
            self.assertTrue(rtc.startswith("base=" + ("utc" if phase == "normal" else clocks.PHASE_RTC[phase]) + ",clock=vm"))

    def test_a_missing_repeated_failed_or_unfinished_guest_result_is_refused(self):
        line = SCRIPT["MARK"] + '{"error": "boom"}\n'
        for console, status, reason in ((line, "timeout", "power off"), ("", 0, "missing"), (line * 2, 0, "repeated"),
                                        (line, 0, "boom"), (SCRIPT["MARK"] + '{"refused": {"results": ["x"]}}', 0, "x")):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                SCRIPT["judge"]("in-horizon", VALUES, console, (0, 0), (1, 1), status)

    def test_the_guest_filesystem_archive_unpacks(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder, "root")
            (root / "bin").mkdir(parents=True)
            (root / "init").write_bytes(b"abc")
            (root / "bin/sh").symlink_to("/init")
            SCRIPT["pack"](root, Path(folder, "guest.gz"))
            import gzip
            data = gzip.decompress(Path(folder, "guest.gz").read_bytes())
            names, at = [], 0
            while not names or names[-1] != "TRAILER!!!":
                self.assertEqual(data[at:at + 6], b"070701")
                size, length = int(data[at + 54:at + 62], 16), int(data[at + 94:at + 102], 16)
                names.append(data[at + 110:at + 109 + length].decode())
                at += -(-(110 + length) // 4) * 4
                at += -(-size // 4) * 4
            self.assertEqual(sorted(names), ["TRAILER!!!", "bin", "bin/sh", "dev/console", "init"])


if __name__ == "__main__":
    unittest.main()
