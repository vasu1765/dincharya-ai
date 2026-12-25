"""Offline checks of the FINAL-02 owner automation (scripts/vm-final02.py). Nothing here boots, uses sudo or KVM."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from tools.uat.isolated.vm_bootstrap_install import install

REPO = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("vm_final02", REPO / "scripts" / "vm-final02.py")
final02 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(final02)


class Staging(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    def test_manifest_matches_the_readme_procedure_and_refuses_links(self):
        root = self.tmp / "tree"
        (root / "a").mkdir(parents=True)
        (root / "a" / "x.py").write_text("x")
        (root / "y").write_text("y")
        manifest = json.loads(final02.tree_manifest(root))
        self.assertEqual(sorted(manifest), ["a/x.py", "y"])
        self.assertEqual(manifest["y"], final02.sha(root / "y"))
        os.symlink("y", root / "link")
        with self.assertRaises(final02.Stop):
            final02.tree_manifest(root)

    @unittest.skipUnless(shutil.which("mkfs.ext4") and shutil.which("git"), "mkfs.ext4 and git required")
    def test_stage_inputs_exports_exactly_the_candidate_commit(self):
        head = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
        work = self.tmp / "work"
        work.mkdir()
        previous = os.umask(0o077)
        try:
            result = final02.stage_inputs(work, head)
        finally:
            os.umask(previous)
        tracked = subprocess.run(["git", "-C", str(REPO), "ls-tree", "-r", "--name-only", head],
                                 capture_output=True, text=True, check=True).stdout.split()
        manifest = json.loads((work / "stage-tree" / "source.json").read_bytes())
        self.assertEqual(sorted(manifest), sorted(tracked))
        self.assertEqual((work / "stage-tree" / "source.json").read_bytes(),
                         (work / "stage-tree" / "input.json").read_bytes())
        self.assertEqual(result["files"], len(tracked))
        modes = {p.stat().st_mode & 0o777 for p in (work / "export").rglob("*") if p.is_file()}
        self.assertTrue(all(m & 0o044 == 0o044 and not m & 0o022 for m in modes), modes)   # despite umask 077
        self.assertIn("tools/uat/isolated/vm_bootstrap.py", manifest)
        self.assertIn("tools/uat/isolated/timeshift.py", manifest)
        self.assertIn(final02.PROVISION, manifest)
        for name in ("stage.raw", "input.raw"):
            self.assertEqual(final02.sha(work / name), result[name.replace(".", "_") + "_sha256"])

    def test_candidate_must_exist(self):
        with self.assertRaises(final02.Stop):
            final02.export_candidate(REPO, "0" * 40, self.tmp / "none")


class GuestCommand(unittest.TestCase):
    def test_marker_is_exactly_what_the_installer_accepts(self):
        copy_id = "ab" * 16
        path = Path(tempfile.mkdtemp()) / "marker.json"
        self.addCleanup(shutil.rmtree, path.parent)
        path.write_text(final02.marker_json(copy_id))
        path.chmod(0o600)
        install.check_marker(copy_id, marker=path, owner=os.getuid())
        with self.assertRaises(final02.Stop):
            final02.marker_json("not-hex")

    def test_command_is_valid_shell_and_never_contains_a_whole_marker(self):
        begin, rc = "DCAB_" + "1" * 24, "DCAR_" + "2" * 24
        command = final02.guest_command("cd" * 16, "e" * 64, begin, rc)
        subprocess.run(["sh", "-n", "-c", command], check=True)
        self.assertNotIn(begin, command)
        self.assertNotIn(rc, command)
        self.assertIn("/bin/sh /run/provision-guest.sh " + "cd" * 16 + " " + "e" * 64 + " " + "e" * 64, command)
        self.assertLess(command.index("'" + begin[:10] + "'"), command.index("test -x /usr/bin/python3"))
        with self.assertRaises(final02.Stop):
            final02.guest_command("cd" * 16, "bad", begin, rc)

    def test_the_command_runs_the_installer_only_after_the_marker_and_stops_on_failure(self):
        """Execute the command with the guest paths rebased into a scratch root and stub tools."""
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        bindir = root / "bin"
        bindir.mkdir()
        for tool, body in (("dmesg", ""), ("mount", ""), ("umount", ""), ("chmod", "")):
            (bindir / tool).write_text("#!/bin/sh\n" + body + "\n")
            (bindir / tool).chmod(0o755)
        begin, rc = "DCAB_" + "1" * 24, "DCAR_" + "2" * 24
        command = final02.guest_command("cd" * 16, "e" * 64, begin, rc)
        command = command.replace("test -x /usr/bin/python3", "false")        # guest without system Python
        done = subprocess.run(["sh", "-c", command], capture_output=True, text=True,
                              env={"PATH": f"{bindir}:/usr/bin:/bin"}, cwd=root)
        self.assertIn(begin, done.stdout)
        self.assertRegex(done.stdout, rc + r":1")
        self.assertNotIn("provision-guest", done.stdout)


class ProvisionOutput(unittest.TestCase):
    BEGIN = "DCAB_" + "3" * 24

    def serial(self, record):
        return (b"echoed command\r\n" + self.BEGIN.encode() + b"\r\n" + json.dumps(record).encode() + b"\r\n"
                b"[  OK  ] Reached target System Power Off.\r\n")

    def test_accepts_readback_ok_and_uninstalled_journey(self):
        record = {"installation": {"status": "installed-not-executed"}, "readback": {"ok": True, "checks": []}}
        self.assertEqual(final02.parse_provision(self.serial(record), self.BEGIN), record)

    def test_refuses_failed_readback_missing_output_or_wrong_status(self):
        bad = ({"installation": {"status": "installed-not-executed"}, "readback": {"ok": False}},
               {"installation": {"status": "executed"}, "readback": {"ok": True}})
        for record in bad:
            with self.assertRaises(final02.Stop):
                final02.parse_provision(self.serial(record), self.BEGIN)
        with self.assertRaises(final02.Stop):
            final02.parse_provision(b"no marker", self.BEGIN)
        with self.assertRaises(final02.Stop):
            final02.parse_provision(self.BEGIN.encode() + b"\r\nBLOCKED: guest installer failed\r\n", self.BEGIN)


class Boundaries(unittest.TestCase):
    STATE = {"tag": "20261225T000000Z-abcd1234", "candidate": final02.CANDIDATE, "consumed": "/var/x/consumed",
             "run_root": "/var/x/run", "checkout": "/var/x/checkout", "media": "/var/x/media.json",
             "evidence": tempfile.gettempdir()}

    def test_launcher_service_keeps_the_native_timeshift_boundary(self):
        required = {"User=dincharya-vm-time", "SupplementaryGroups=kvm", "DevicePolicy=closed",
                    "DeviceAllow=/dev/kvm rw", "PrivateNetwork=yes", "RestrictAddressFamilies=AF_UNIX",
                    "NoNewPrivileges=yes", "CapabilityBoundingSet=", "ProtectClock=yes", "IPAddressDeny=any",
                    "ProtectHome=yes", "ProtectSystem=strict", "KillMode=control-group", "RuntimeMaxSec=900",
                    "TimeoutStopSec=5s", "SendSIGKILL=yes"}
        self.assertLessEqual(required, set(final02.SERVICE))
        with mock.patch.object(final02.subprocess, "run") as runner:
            runner.return_value = subprocess.CompletedProcess([], 0, json.dumps({"ok": 1}), "")
            self.assertEqual(final02.vm(self.STATE, "clock", grant="f" * 64), {"ok": 1})
        argv = runner.call_args.args[0]
        self.assertEqual(argv[:4], ["sudo", "-n", "systemd-run", "--unit=dincharya-vm-final02-clock-"
                                    + self.STATE["tag"].lower()])
        self.assertIn("--property=ReadWritePaths=/var/x/run /var/x/consumed", argv)
        self.assertIn("--setenv=UAT_ISOLATED_PLAN_SHA256=" + "f" * 64, argv)
        self.assertIn("--setenv=UAT_ISOLATED_ALLOW=disposable-only", argv)
        self.assertEqual(argv[-8:], ["/usr/bin/python3", "-B", "-m", "tools.uat.isolated.vm_qualification", "clock",
                                     "--candidate", final02.CANDIDATE, "--media", "/var/x/media.json"][-8:])
        with mock.patch.object(final02.subprocess, "run") as runner:
            runner.return_value = subprocess.CompletedProcess([], 0, "{}", "")
            final02.vm(self.STATE, "plans")
        self.assertFalse(any("UAT_ISOLATED_PLAN_SHA256" in a for a in runner.call_args.args[0]))

    def test_a_failed_launcher_call_stops(self):
        with mock.patch.object(final02.subprocess, "run") as runner:
            runner.return_value = subprocess.CompletedProcess([], 1, "", "VM qualification blocked: TargetRefused")
            with self.assertRaisesRegex(final02.Stop, "TargetRefused"):
                final02.vm(self.STATE, "run", grant="f" * 64)

    def test_build_boot_is_networkless_with_a_read_only_staging_disk(self):
        argv = final02.build_boot("u", Path("/s/build/copy.qcow2"), Path("/s/build/stage.raw"))
        self.assertIn("--property=ReadWritePaths=/s/build/copy.qcow2", argv)
        self.assertIn("none", argv[argv.index("-nic") + 1])
        self.assertIn("file=/s/build/stage.raw,format=raw,if=virtio,readonly=on", argv)
        self.assertIn("host,-kvmclock", argv)

    def test_execute_refuses_grants_other_than_the_rendered_digests(self):
        state = dict(self.STATE, step="plans-rendered", plans={"clock_digest": "a" * 64, "adhika_digest": "b" * 64})
        args = mock.Mock(state=None, clock_grant="a" * 64, adhika_grant="c" * 64)
        with mock.patch.object(final02, "preflight"), mock.patch.object(final02, "load_state", return_value=state), \
                mock.patch.object(final02, "run") as run:
            with self.assertRaisesRegex(final02.Stop, "Adhika grant"):
                final02.execute(args)
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
