"""FINAL-02 boot-path regressions found by audit before any grant was spent (offline; no QEMU, no guest).

B1 venv interpreter started through an outside link loses the venv; B2 the gate's PID 1 environment read needs
CAP_SYS_PTRACE in the bounded units; B3 an in-unit poweroff kills the sealed journey; B4 sysfs rtc name is
'<driver> <device>'; B5 -cpu host hides invtsc; P1 runuser needs a PAM session; P2 the unit timeout includes
the gate's time; P3 benign watchdog lines.
"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from tests.test_uat_vm_clock_qualification import HOST, NONCE, good, kmsg
from tools.uat.isolated import clock_qualification as cq, timeshift, vm_bootstrap as vm

UNITS = Path(vm.__file__).parent / "vm_bootstrap_install"


class VenvInterpreter(unittest.TestCase):
    """B1, reproduced with a real venv of the running interpreter."""
    def setUp(self):
        self.top = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.top)
        subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(self.top / "venv")], check=True,
                       capture_output=True)
        self.link = self.top / "install/runtime-python"
        self.link.parent.mkdir()
        self.link.symlink_to(self.top / "venv/bin/python")

    def prefix(self, executable):
        return subprocess.run([executable, "-I", "-c", "import sys; print(sys.prefix)"], capture_output=True,
                              text=True, check=True).stdout.strip()

    def test_the_outside_link_loses_the_venv_and_the_resolved_interpreter_keeps_it(self):
        self.assertNotEqual(self.prefix(str(self.link)), str(self.top / "venv"))   # the defect
        chosen = vm.runtime_interpreter(self.link)
        self.assertEqual(chosen, str(self.top / "venv/bin/python"))
        self.assertEqual(self.prefix(chosen), str(self.top / "venv"))

    def test_refuses_a_link_that_is_not_a_venv_interpreter(self):
        self.link.unlink()
        self.link.symlink_to(sys.executable if not (Path(sys.executable).parent.parent / "pyvenv.cfg").exists()
                             else "/usr/bin/true")
        with self.assertRaises(vm.BootstrapBlocked):
            vm.runtime_interpreter(self.link)
        self.link.unlink()
        self.link.symlink_to("venv/bin/python")
        with self.assertRaises(vm.BootstrapBlocked):
            vm.runtime_interpreter(self.link)

    def test_child_is_started_with_the_resolved_interpreter(self):
        source = Path(vm.__file__).read_text().split("def child", 1)[1].split("\n    def ", 1)[0]
        self.assertIn("runtime_interpreter()", source)
        self.assertNotIn("'runtime-python'", source)


class UnitCapabilities(unittest.TestCase):
    def test_both_units_allow_the_gates_service_manager_environment_read(self):
        """B2: /proc/1/environ needs PTRACE_MODE_READ; PID 1's capabilities exceed the bounded set."""
        for name in ("dincharya-uat-ready.service", "dincharya-uat-journey.service"):
            line = [l for l in (UNITS / name).read_text().splitlines() if l.startswith("CapabilityBoundingSet=")]
            self.assertEqual(len(line), 1, name)
            caps = line[0].split("=", 1)[1].split()
            self.assertIn("CAP_SYS_PTRACE", caps, name)
            self.assertNotIn("CAP_AUDIT_WRITE", caps, name)   # P1 is solved without PAM, not with more privilege
            self.assertIn("NoNewPrivileges=yes", (UNITS / name).read_text())


class DirectIdentity(unittest.TestCase):
    def test_postgres_commands_never_use_runuser(self):
        self.assertFalse("/usr/sbin/runuser" in Path(vm.__file__).read_text())


class ServiceBudget(unittest.TestCase):
    def test_elapsed_counts_from_process_start(self):
        ticks = os.sysconf("SC_CLK_TCK")
        now = time.clock_gettime(time.CLOCK_BOOTTIME)
        stat = Path(tempfile.mkdtemp()) / "stat"
        self.addCleanup(shutil.rmtree, stat.parent)
        fields = ["S"] + ["0"] * 18 + [str(int((now - 12) * ticks))] + ["0"] * 10
        stat.write_text("123 (python3 (x)) " + " ".join(fields))
        self.assertAlmostEqual(vm.service_elapsed(stat), 12, delta=1.5)
        self.assertGreaterEqual(vm.service_elapsed(), 0.0)

    def test_deadline_is_reduced_by_the_gate_time(self):
        backend = vm.GuestBackend()
        with mock.patch.object(vm, "service_elapsed", return_value=40.0):
            backend.begin(280)
        self.assertAlmostEqual(backend.deadline - time.monotonic(), 240, delta=1)


class HostShutdownWitness(unittest.TestCase):
    """Without the guest's own poweroff request, a sealed report whose shutdown then fails (no SuccessAction, a
    hang, a reset) is refused by the host: exactly one guest-initiated QMP SHUTDOWN is required."""
    def test_sealed_evidence_without_one_guest_shutdown_is_refused(self):
        drives = {"/r/root.qcow2": False, "/r/input.raw": True, "/r/evidence.raw": False}
        process = mock.Mock(pid=4242)
        process.poll.return_value = 0
        request = {"phase": "in-horizon", "nonce": "n" * 24, "binding": "b" * 64}
        good = {"pid": 4242, "drives": dict(sorted(drives.items())), "shutdown": "guest-shutdown", "events": ["SHUTDOWN"]}
        evidence = Path(tempfile.mkdtemp()) / "evidence.raw"
        self.addCleanup(shutil.rmtree, evidence.parent)
        evidence.write_bytes(b"sealed" + bytes(100))
        self.assertEqual(timeshift.witness_exit(process, 0, evidence, request, good, drives)["exit_status"], 0)
        for qmp in (None, {}, good | {"shutdown": None, "events": []}, good | {"shutdown": "guest-reset"},
                    good | {"shutdown": "host-qmp-quit"}, good | {"events": ["SHUTDOWN", "SHUTDOWN"]}):
            with self.subTest(qmp), self.assertRaises(vm.target.TargetRefused):
                timeshift.witness_exit(process, 0, evidence, request, qmp, drives)


class ClockChecks(unittest.TestCase):
    def test_sysfs_rtc_name_with_device_is_the_cmos_rtc(self):
        """B4: name_show prints '<driver> <device>' (this host: 'rtc_cmos PNP0B00:00')."""
        for name in ("rtc_cmos 00:00", "rtc_cmos PNP0B00:00", "rtc_cmos"):
            record = cq.check("in-horizon", dict(good(), rtc_name=name), *HOST, boot_seconds=90, kernel_log=kmsg(),
                              nonce=NONCE)
            self.assertTrue(record["qualified"], name)
        for name in ("rtc-efi rtc-efi.0", "rtc_cmosx 00:00", ""):
            with self.subTest(name), self.assertRaisesRegex(cq.Unqualified, "CMOS RTC"):
                cq.check("in-horizon", dict(good(), rtc_name=name), *HOST, boot_seconds=90, kernel_log=kmsg(),
                         nonce=NONCE)

    def test_every_guest_cpu_exposes_invariant_tsc(self):
        """B5: QEMU's migratable host model filters invtsc, so the guest never gets nonstop_tsc."""
        argvs = [cq.qemu_argv("/usr/bin/qemu", "/owner/overlay.qcow2", "out-of-horizon"),
                 cq.sealed_qemu_argv("/usr/bin/qemu", "/r/root.qcow2", "/in.raw", "/r/e.raw", "in-horizon",
                                     qmp="/q.sock", bios="/b.bin")]
        for argv in argvs:
            self.assertEqual(argv[argv.index("-cpu") + 1], "host,+invtsc")
        self.assertIn('"-cpu", "host,+invtsc"', Path(timeshift.__file__).read_text())
        self.assertNotIn('"-cpu", "host",', Path(timeshift.__file__).read_text())

    def test_benign_watchdog_lines_are_not_instability(self):
        benign = ["clocksource: Long readout interval, skipping watchdog check: cs_nsec: 1 wd_nsec: 2",
                  "clocksource: timekeeping watchdog on CPU1: hpet retried 2 times before success"]
        record = cq.check("in-horizon", good(), *HOST, boot_seconds=90, kernel_log=kmsg(benign), nonce=NONCE)
        self.assertTrue(record["qualified"])
        for bad in ("clocksource: timekeeping watchdog on CPU1: Marking clocksource 'tsc' as unstable because "
                    "the skew is too large:", "tsc: Marking TSC unstable due to clocksource watchdog"):
            with self.subTest(bad), self.assertRaisesRegex(cq.Unqualified, "watchdog"):
                cq.check("in-horizon", good(), *HOST, boot_seconds=90, kernel_log=kmsg([bad]), nonce=NONCE)


if __name__ == "__main__":
    unittest.main()
