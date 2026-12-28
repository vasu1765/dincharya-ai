"""Offline checks of the FINAL-02 owner automation (scripts/vm-final02.py). Nothing here boots, uses sudo or KVM."""
import contextlib
from tools.uat.isolated import timeshift as ts
import datetime
import importlib.util
import io
import json
import os
import re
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


class Survey(unittest.TestCase):
    def test_survey_is_bounded_never_aborts_and_prints_counts_not_values(self):
        script = final02.SURVEY.replace("$INSTALLER", "/nonexistent/install.py").removesuffix(" && ")
        done = subprocess.run(["sh", "-e", "-c", script + "; echo CHAIN-CONTINUES"], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0)
        self.assertIn("SURVEY-END", done.stdout)
        self.assertIn("CHAIN-CONTINUES", done.stdout)
        self.assertIn("head -c 6000", final02.SURVEY)
        self.assertRegex(done.stdout, r"/proc/cmdline no-kvmclock=\d+ ")

    def test_residue_summary_prints_counts_and_schedule_paths_only(self):
        summary = final02.SURVEY.split("| /usr/bin/python3 -I -S -c ", 1)[1].split(" || true;", 1)[0]
        report = {"clusters": [{"path": "/x", "system_identifier": "1"}], "unlocked_accounts": ["someone"],
                  "authorized_keys": [], "ssh_directories": [], "ssh_host_keys": ["/etc/ssh/k"],
                  "sudoers_d": [], "scheduled_jobs": ["/etc/cron.d/x"], "clean": False}
        done = subprocess.run(["sh", "-c", "/usr/bin/python3 -I -S -c " + summary], input=json.dumps(report),
                              capture_output=True, text=True, check=True)
        self.assertNotIn("someone", done.stdout)
        self.assertIn('"unlocked_accounts": 1', done.stdout)
        self.assertIn('"scheduled_jobs": ["/etc/cron.d/x"]', done.stdout)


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


class BuildVerdict(unittest.TestCase):
    BEGIN, RC = "DCAB_" + "4" * 24, "DCAR_" + "5" * 24
    OK = {"installation": {"status": "installed-not-executed"}, "readback": {"ok": True}}

    TSC = b"SURVEY-BEGIN\r\nTSC constant_tsc=1 nonstop_tsc=1 clocksource=tsc\r\n"

    def captured(self, *tail, tsc=TSC):
        return (self.BEGIN.encode() + b"\r\n" + tsc + json.dumps(self.OK).encode() + b"\r\n" + b"".join(tail))

    def test_json_rc0_and_guest_power_down_pass(self):
        out = self.captured(b"\r\n" + self.RC.encode() + b":0\r\n", b"[ 9.1] reboot: Power down\r\n")
        self.assertEqual(final02.judge_build(out, self.BEGIN, self.RC), self.OK)
        self.assertEqual(final02.judge_build(self.captured(b"reboot: Power down\r\n"), self.BEGIN, self.RC), self.OK)

    def test_reset_after_valid_json_is_refused(self):
        out = self.captured(b"reboot: Restarting system\r\n")
        with self.assertRaisesRegex(final02.Stop, "reset"):
            final02.judge_build(out, self.BEGIN, self.RC)

    def test_late_nonzero_status_is_refused_even_with_valid_json(self):
        out = self.captured(self.RC.encode() + b":1\r\n", b"reboot: Power down\r\n")
        with self.assertRaisesRegex(final02.Stop, "failed in the guest"):
            final02.judge_build(out, self.BEGIN, self.RC)

    def test_a_guest_without_invariant_tsc_stops_before_any_grant(self):
        for tsc in (b"TSC constant_tsc=1 nonstop_tsc=0 clocksource=tsc\r\n", b"", b"xTSC constant_tsc=1 nonstop_tsc=1 \r\n"):
            with self.subTest(tsc):
                with self.assertRaisesRegex(final02.Stop, "invariant TSC"):
                    final02.judge_build(self.captured(b"reboot: Power down\r\n", tsc=tsc), self.BEGIN, self.RC)

    def test_the_tsc_survey_line_is_printed_first(self):
        self.assertLess(final02.SURVEY.index("TSC constant_tsc"), final02.SURVEY.index("residual"))

    def test_missing_power_down_is_refused(self):
        with self.assertRaisesRegex(final02.Stop, "power-down"):
            final02.judge_build(self.captured(), self.BEGIN, self.RC)

    def test_serial_evidence_never_includes_the_login_exchange(self):
        login = b"dincharya-uat login: uatadmin\r\nPassword: s3cret-echoed\r\n"
        kept = final02.evidence_bytes(login + self.BEGIN.encode() + b" rest", self.BEGIN)
        self.assertTrue(kept.startswith(self.BEGIN.encode()))
        self.assertNotIn(b"s3cret", kept)
        self.assertNotIn(b"s3cret", final02.evidence_bytes(login, self.BEGIN))

    def test_until_exit_stops_on_a_nonzero_status_and_returns_at_eof(self):
        read_fd, write_fd = os.pipe()
        proc = mock.Mock(stdout=os.fdopen(read_fd, "rb", buffering=0))
        os.write(write_fd, b"x " + self.RC.encode() + b":2\n")
        serial = final02.Serial(proc)
        pattern = re.escape(self.RC.encode()) + rb":([0-9]+)"
        self.assertIn(b":2", serial.until_exit(pattern, 5))
        os.write(write_fd, b"more")
        os.close(write_fd)
        serial = final02.Serial(proc)
        self.assertEqual(serial.until_exit(pattern, 5), b"more")
        proc.stdout.close()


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
        self.assertEqual(argv[-9:], ["/usr/bin/python3", "-B", "-c", final02.LAUNCHER, "clock",
                                     "--candidate", final02.CANDIDATE, "--media", "/var/x/media.json"])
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
        self.assertIn("host,-kvmclock,+invtsc", argv)  # same invariant TSC as the acceptance boots

    def test_execute_refuses_grants_other_than_the_rendered_digests(self):
        state = dict(self.STATE, step="plans-rendered", plans={"clock_digest": "a" * 64, "adhika_digest": "b" * 64})
        args = mock.Mock(state=None, clock_grant="a" * 64, adhika_grant="c" * 64)
        with mock.patch.object(final02, "preflight"), mock.patch.object(final02, "load_state", return_value=state), \
                mock.patch.object(final02, "run") as run:
            with self.assertRaisesRegex(final02.Stop, "Adhika grant"):
                final02.execute(args)
        run.assert_not_called()



def _local_sudo(rewrite=None):
    """Run what would be `sudo -n ...` as the test user (chown to root is skipped)."""
    def sudo(*argv, **kw):
        argv = [str(a) for a in argv]
        if argv[0] == "chown":
            return
        if rewrite:
            argv = rewrite(argv)
        subprocess.run(argv, check=True, capture_output=True)

    def sudo_out(*argv):
        return subprocess.run([str(a) for a in argv], check=True, capture_output=True, text=True).stdout
    return sudo, sudo_out


@unittest.skipUnless(shutil.which("git"), "git required")
class ServiceCheckout(unittest.TestCase):
    """Attempt 3 stopped at `vm plans` with TargetRefused: the copied checkout lost its executable bits."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        repo = self.tmp / "repo"
        repo.mkdir()
        git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        (repo / "tool.sh").write_text("#!/bin/sh\n")
        (repo / "tool.sh").chmod(0o755)
        (repo / "data.txt").write_text("x\n")
        subprocess.run([*git, "add", "."], check=True)
        subprocess.run([*git, "commit", "-qm", "c"], check=True)
        self.candidate = subprocess.run([*git, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        (self.tmp / "ev").mkdir()
        self.state = {"evidence": str(self.tmp / "ev"), "checkout": str(self.tmp / "stage-checkout"),
                      "candidate": self.candidate}
        self.repo = repo

    def build(self, rewrite=None):
        sudo, sudo_out = _local_sudo(rewrite)
        old = os.umask(0o077)
        try:
            with mock.patch.object(final02, "REPO", self.repo), mock.patch.object(final02, "sudo", sudo), \
                    mock.patch.object(final02, "sudo_out", sudo_out):
                final02.service_checkout(self.state)
        finally:
            os.umask(old)

    def test_the_checkout_keeps_executable_bits_and_is_clean_at_the_candidate(self):
        self.build()
        checkout = Path(self.state["checkout"])
        self.assertEqual(oct((checkout / "tool.sh").stat().st_mode & 0o777), "0o755")
        self.assertEqual(oct((checkout / "data.txt").stat().st_mode & 0o777), "0o644")
        status = subprocess.run(["git", "-C", str(checkout), "status", "--porcelain", "--untracked-files=all"],
                                capture_output=True, text=True).stdout
        self.assertEqual(status, "")
        self.assertFalse((self.tmp / "ev" / "checkout-src").exists())

    def test_the_attempt_3_copy_is_refused_before_the_launcher(self):
        def attempt3(argv):
            return [("--no-preserve=ownership,mode" if a == "--no-preserve=ownership" else a) for a in argv]
        with self.assertRaisesRegex(final02.Stop, "service checkout is not clean: 1 paths differ"):
            self.build(rewrite=attempt3)


class ResumePlans(unittest.TestCase):
    TAG = "20261225T061627Z-fd7e7ac9"

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        paths = final02.attempt_paths(self.TAG)
        stage = Path(paths["stage"])
        self.stage = stage
        self.state = dict(paths, tag=self.TAG, step="provisioned", candidate=final02.CANDIDATE,
                          inputs={"input_raw_sha256": "b" * 64},
                          sealed={"guest_image": str(stage / "sealed/guest.qcow2"),
                                  "input_image": str(stage / "sealed/input.raw"), "guest_image_sha256": "a" * 64,
                                  "input_image_sha256": "b" * 64, "bios_sha256": "c" * 64})
        self.evidence = self.tmp / "ev"
        self.evidence.mkdir()
        self.media = final02.expected_media(self.state)
        self.calls, self.saved = [], []

    def resume(self, state=None, shas=None, ledger="", media=None, local=None, stage_listing="checkout\nsealed\n",
               source=None, rebuild_fails=False, interrupt_swap=False):
        state = json.loads(json.dumps(state or self.state))
        (self.evidence / "media.json").write_text(json.dumps(local or self.media))
        shas = shas or {self.state["sealed"]["guest_image"]: "a" * 64, self.state["sealed"]["input_image"]: "b" * 64,
                        str(final02.RUNTIME): final02.RUNTIME_SHA}
        listing = {str(self.stage): stage_listing}

        def sudo_out(*argv):
            if argv[0] == "cat":
                return json.dumps(media or self.media)
            if argv[0] == "ls":
                return listing.get(str(argv[2]), ledger)
            raise AssertionError(argv)

        def sudo(*argv):
            self.calls.append(("sudo",) + tuple(map(str, argv)))
            names = listing[str(self.stage)].split()
            if argv[:3] == ("mv", "-n", "-T") and str(argv[3]) == state["checkout"]:
                names = [n for n in names if n != "checkout"] + [Path(str(argv[4])).name]
            elif argv[:3] == ("mv", "-n", "-T"):
                if interrupt_swap:
                    raise KeyboardInterrupt
                names = [n for n in names if n != "checkout.next"] + ["checkout"]
            elif argv[0] == "rm":
                names = [n for n in names if n != "checkout.next"]
            listing[str(self.stage)] = "".join(n + "\n" for n in names)
        self.listing = listing

        real_evidence = self.evidence
        patches = [mock.patch.object(final02, name, side_effect=fn) for name, fn in (
            ("sudo_sha", lambda path: shas[str(path)]), ("sudo_out", sudo_out), ("sudo", sudo),
            ("service_checkout", lambda st, dest=None: self.calls.append(("checkout", dest)) or (
                (_ for _ in ()).throw(final02.Stop("service checkout is not clean")) if rebuild_fails else
                listing.__setitem__(str(self.stage), listing[str(self.stage)] + "checkout.next\n"))),
            ("save", lambda st: self.saved.append(json.loads(json.dumps(st)))),
            ("render_plans", lambda st: self.calls.append(("plans",)) or {"clock_digest": "1" * 64,
                                                                          "adhika_digest": "2" * 64}),
            ("packet", lambda st: self.calls.append(("packet",))))]
        patches += [mock.patch.object(final02, n) for n in ("preflight", "no_qemu", "standalone", "run")]
        patches += [mock.patch.object(final02, "out", return_value=""),
                    mock.patch.object(final02, "sha", return_value="c" * 64),
                    mock.patch.object(final02, "read_state", return_value=(
                        source or Path(self.state["evidence"]) / "state.json", state)),
                    mock.patch.object(final02.Path, "read_text", autospec=True,
                                      side_effect=lambda self_, *a, **k: (real_evidence / "media.json").open().read()
                                      if self_.name == "media.json" else open(self_).read())]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        try:
            final02.resume_plans(mock.Mock(state=None))
        finally:
            for patch in reversed(patches):
                patch.stop()
        return state

    def names(self):
        return [c[1] if c[0] == "sudo" else c[0] for c in self.calls]

    def test_resume_builds_beside_then_swaps_keeps_the_refused_checkout_and_renders_both_digests(self):
        state = self.resume()
        fresh = self.state["checkout"] + ".next"
        self.assertEqual(self.names(), ["checkout", "mv", "mv", "plans", "packet"])
        self.assertEqual(self.calls[0], ("checkout", fresh))
        self.assertEqual(self.calls[1][1:5], ("mv", "-n", "-T", self.state["checkout"]))
        self.assertTrue(self.calls[1][5].startswith(self.state["checkout"] + ".refused-"))
        self.assertEqual(self.calls[2][1:], ("mv", "-n", "-T", fresh, self.state["checkout"]))
        self.assertEqual(state["step"], "plans-rendered")
        self.assertEqual(state["plans"], {"clock_digest": "1" * 64, "adhika_digest": "2" * 64})

    def test_a_partial_sibling_from_an_earlier_resume_is_removed_and_rebuilt(self):
        self.resume(stage_listing="checkout\ncheckout.next\nsealed\n")
        self.assertEqual(self.names(), ["rm", "checkout", "mv", "mv", "plans", "packet"])
        self.assertEqual(self.calls[0][1:], ("rm", "-rf", "--one-file-system", self.state["checkout"] + ".next"))

    def test_an_interrupted_swap_is_recorded_before_the_move_and_recovered_from_the_persisted_state(self):
        with self.assertRaises(KeyboardInterrupt):
            self.resume(interrupt_swap=True)
        persisted = self.saved[-1]
        kept = persisted["refused_checkouts"]
        self.assertEqual(len(kept), 1)
        self.assertEqual(Path(kept[0]).parent, self.stage)
        self.assertNotIn("plans", persisted)
        listing = self.listing[str(self.stage)]
        self.assertNotIn("checkout\n", listing.replace("checkout.next\n", ""))   # original moved, new not yet in place
        self.calls.clear()
        state = self.resume(state=persisted, stage_listing=listing)
        self.assertEqual(self.names(), ["rm", "checkout", "mv", "plans", "packet"])   # original is not moved again
        self.assertEqual(state["refused_checkouts"], kept)
        self.assertEqual(state["step"], "plans-rendered")

    def test_a_missing_checkout_without_a_recorded_backup_is_refused(self):
        with self.assertRaisesRegex(final02.Stop, "without a recorded backup"):
            self.resume(stage_listing="sealed\n")
        self.assertNotIn(("plans",), self.calls)

    def test_a_failed_rebuild_leaves_the_original_checkout_in_place(self):
        with self.assertRaisesRegex(final02.Stop, "not clean"):
            self.resume(rebuild_fails=True)
        self.assertEqual(self.names(), ["checkout"])            # nothing moved, no plans

    def test_resume_refuses_anything_but_a_sealed_attempt_of_this_candidate(self):
        other = final02.attempt_paths("20261225T052952Z-4c30875b")
        for change in ({"step": "plans-rendered"}, {"step": "copied"}, {"candidate": "0" * 40}, {"plans": {}},
                       {"consumed": other["consumed"]}, {"checkout": other["checkout"]}, {"tag": "../x"},
                       {"sealed": dict(self.state["sealed"], guest_image="/elsewhere/guest.qcow2")}):
            with self.subTest(change), self.assertRaises(final02.Stop):
                self.resume(state=dict(self.state, **change))
        for source in (self.tmp / "state.json",                      # named or newest: same check
                       Path(final02.attempt_paths("20261225T052952Z-4c30875b")["evidence"]) / "state.json"):
            with self.subTest(source=source), self.assertRaisesRegex(final02.Stop, "evidence directory"):
                self.resume(source=source)
        self.assertEqual(self.calls, [])

    def test_resume_refuses_changed_media_tools_runtime_or_a_used_ledger(self):
        sealed = self.state["sealed"]
        good = {sealed["guest_image"]: "a" * 64, sealed["input_image"]: "b" * 64,
                str(final02.RUNTIME): final02.RUNTIME_SHA}
        bad = [dict(shas=dict(good, **{sealed["guest_image"]: "f" * 64})),
               dict(shas=dict(good, **{sealed["input_image"]: "f" * 64})),
               dict(shas=dict(good, **{str(final02.RUNTIME): "f" * 64})),
               dict(media=dict(self.media, guest_image_sha256="f" * 64)),
               dict(media=dict(self.media, qemu_binary="/tmp/qemu-system-x86_64")),
               dict(local=dict(self.media, qemu_img="/tmp/qemu-img")),
               dict(media={k: v for k, v in self.media.items() if k != "bios"}),
               dict(ledger="x.consumed\n")]
        for kw in bad:
            with self.subTest(kw):
                self.calls.clear()
                with self.assertRaises(final02.Stop):
                    self.resume(**kw)
                self.assertNotIn(("plans",), self.calls)
                self.assertFalse(any(c[:2] == ("sudo", "mv") for c in self.calls))

if __name__ == "__main__":
    unittest.main()


from tools.uat.isolated import clock_qualification as cq, target as ttarget, vm_qualification as vq  # noqa: E402

LAUNCHED = ("tools/uat/isolated/clock_qualification.py", "tools/uat/isolated/vm_qualification.py",
            "tools/uat/isolated/target.py", "tools/uat/isolated/timeshift.py")


def _kernel_log(phase, nonce, extra=(), header=None):
    messages = ["Linux version 6.1.0-test (synthetic)",
                "Command line: BOOT_IMAGE=/vmlinuz ro no-kvmclock console=ttyS0",
                "Kernel command line: BOOT_IMAGE=/vmlinuz ro no-kvmclock console=ttyS0",
                *[f"filler record {i}" for i in range(20)], "clocksource: Switched to clocksource tsc-early",
                "clocksource: Switched to clocksource tsc", *extra, cq.sentinel_text(phase, nonce)]
    lines = [f"6,{i},{1000 * i},-;{m}" for i, m in enumerate(messages)]
    if header is not None:
        lines[5] = header + ";" + messages[5]
    return "\n".join(lines) + "\n"


class DiagnosingLauncher(unittest.TestCase):
    """The service launcher runs the candidate's own invoke(); a refusal names its reason, line, phase and data."""
    PHASE, NONCE = "out-of-horizon", "0123456789abcdef01234567"

    def setUp(self):
        self.originals = (cq._run_phase, cq.check, vq.invoke)
        self.addCleanup(self.restore)
        self.ns = {"__name__": "final02_launcher"}
        exec(final02.LAUNCHER, self.ns)
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.media = self.tmp / "media.json"
        self.media.write_text(json.dumps({"run_root": "/var/x/run"}))

    def restore(self):
        cq._run_phase, cq.check, vq.invoke = self.originals

    def sample(self, **change):
        base = datetime.datetime.fromisoformat(cq.PHASE_RTC[self.PHASE]).replace(
            tzinfo=datetime.timezone.utc).timestamp()
        value = {"protocol": cq.PROTOCOL, "guest_realtime": base + 20.0, "guest_rtc": int(base + 20),
                 "application": base + 20.001, "postgres": base + 20.002, "guest_monotonic": 15.0,
                 "guest_monotonic_end": 15.01, "rtc_name": "rtc_cmos 00:00", "clocksource": "tsc",
                 "available_clocksources": ["tsc", "hpet", "acpi_pm"], "no_kvmclock": True,
                 "cpu_flags": ["constant_tsc", "nonstop_tsc"]}
        return value | change

    def launch(self, value=None, log=None, invoke=None):
        """invoke -> run() -> _run_phase -> check, through the module globals exactly as the candidate calls them."""
        now = 1798000000.0

        def run_phase(ts, name, *rest):
            return cq.check(name, value, (now, 100.0), (now + 40.0, 140.0), 40.0, log, nonce=self.NONCE)
        cq._run_phase = run_phase
        vq.invoke = invoke or (lambda mode, candidate, provisioning: {"records": [cq._run_phase(None, self.PHASE)]})
        self.ns["seen"].clear()           # one invoke per launcher process in service
        cq._run_phase, cq.check = run_phase, self.originals[1]
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = self.ns["main"](["clock", "--candidate", "0" * 40, "--media", str(self.media)])
        return code, stdout.getvalue(), stderr.getvalue()

    def fields(self, stderr):
        return dict(line.split(": ", 1) for line in stderr.splitlines() if ": " in line)

    def line_of(self, text):
        source = Path(cq.__file__).read_text().splitlines()
        return [i for i, line in enumerate(source, 1) if text in line][0]

    def test_the_launched_modules_are_the_candidate_bytes_and_call_the_traced_functions_by_module_global(self):
        for path in LAUNCHED:
            shown = subprocess.run(["git", "-C", REPO, "show", f"{final02.CANDIDATE}:{path}"],
                                   capture_output=True, check=True).stdout
            if path.endswith("/timeshift.py"):
                # The sealed candidate carries a wrong out-of-horizon expectation, corrected here (FINAL-05). It cannot
                # pass acceptance on any host. That expectation, two bot sentences and
                # the capitals of a lunar title are the only permitted differences.
                wrong = b"        assert self.eligible_windows(phase_clock) == []\n"
                self.assertEqual(shown.count(wrong), 1)
                shown = shown.replace(wrong, (
                    b"        # The 400-day horizon already reaches the window's first day but not the forecast: listed, "
                    b"with no selectable day.\n"
                    b"        assert self.eligible_windows(phase_clock) == [(pin, *PROFILE_WINDOW, None)]\n"))
                for old, new in (("Approve the first occurrence only, or automatic future occurrences?",
                                  "Should I schedule only the first date, or later dates automatically too?"),
                                 ("25 Aug 2031 · 09:00 AM IST", "Mon, 25 Aug 2031, 9:00 AM (IST)"),
                                 ('TITLE = "uat adhika"', 'TITLE = "UAT Adhika"')):
                    self.assertEqual(shown.count(old.encode()), 1)
                    shown = shown.replace(old.encode(), new.encode())
            self.assertEqual(shown, (REPO / path).read_bytes(), path)
        source = (REPO / LAUNCHED[0]).read_text()
        self.assertIn("record = _run_phase(ts, name, provisioning, digests, runner, clock, started)", source)
        self.assertIn("result = check(name, value, before, after, after[1] - before[1], log, nonce=", source)
        main = (REPO / LAUNCHED[1]).read_text()
        self.assertIn("choices=('plans', 'clock-plan', 'clock', 'plan', 'run')", main)
        self.assertIn("except (OSError, ValueError, TypeError, target.TargetRefused, clocks.Unqualified, "
                      "subprocess.SubprocessError) as error:", main)
        self.assertIn("print(json.dumps(invoke(args.mode, args.candidate, ts.Provisioning(**media)), sort_keys=True))",
                      main)

    def test_a_qualified_run_prints_exactly_the_candidate_output_and_passes_results_through(self):
        code, out, err = self.launch(self.sample(), _kernel_log(self.PHASE, self.NONCE))
        self.assertEqual((code, err), (0, ""))
        record = json.loads(out)["records"][0]
        self.assertTrue(record["qualified"])
        self.assertEqual(out, json.dumps({"records": [record]}, sort_keys=True) + "\n")

    def test_a_clock_disagreement_names_reason_line_phase_and_the_sample(self):
        code, out, err = self.launch(self.sample(guest_rtc=int(self.sample()["guest_realtime"]) + 5),
                                     _kernel_log(self.PHASE, self.NONCE))
        f = self.fields(err)
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(f["VM qualification blocked"], "Unqualified")
        self.assertEqual(f["reason"], "guest clocks (SQL, Python, realtime, RTC) disagree")
        line = self.line_of("'guest clocks (SQL")
        self.assertEqual(f["raised at"], f"clock_qualification.py:{line} in check")
        self.assertEqual(f["phase"], self.PHASE)
        observation = json.loads(f["observation"])
        self.assertEqual(observation["sample"]["spread"], 5.0)
        self.assertEqual(observation["host"], {"interval": 40.0, "launch_epoch": 1798000000.0, "drift": 0.0})
        self.assertEqual(observation["kernel"]["records"], 26)

    def test_a_refusal_after_a_qualified_phase_names_no_phase_and_carries_no_observation(self):
        def after_phase(mode, candidate, provisioning):
            cq._run_phase(None, self.PHASE)
            ttarget.refuse(True, "clock media differ")
        code, out, err = self.launch(self.sample(), _kernel_log(self.PHASE, self.NONCE), invoke=after_phase)
        f = self.fields(err)
        self.assertEqual((code, out, f["reason"]), (1, "", "clock media differ"))
        self.assertNotIn("phase", f)
        self.assertNotIn("observation", f)

    def test_a_watchdog_refusal_carries_the_kernel_clock_lines(self):
        line = "clocksource: timekeeping watchdog on CPU1: Marking clocksource 'tsc' as unstable because the skew is too large:"
        code, _, err = self.launch(self.sample(), _kernel_log(self.PHASE, self.NONCE, extra=[line]))
        f = self.fields(err)
        self.assertEqual(f["reason"], "clocksource watchdog warnings present")
        self.assertTrue(f["raised at"].endswith(" in analyze_kernel_log"))
        kernel = json.loads(f["observation"])["kernel"]
        self.assertIn(line, kernel["relevant"])
        self.assertEqual(kernel["relevant"][0], "Linux version 6.1.0-test (synthetic)")
        self.assertIsNone(kernel["first_sequence_gap"])
        self.assertEqual(kernel["timestamp_reversals"], {"count": 0, "largest_us": 0, "first": None})

    def test_timestamp_refusal_reports_the_first_pair_and_largest_drop_without_reordering(self):
        log = _kernel_log(self.PHASE, self.NONCE).replace("6,4,4000,-;", "6,4,2960,-;")
        log = log.replace("6,5,5000,-;", "6,5,2700,-;")
        code, out, err = self.launch(self.sample(), log)
        fields = self.fields(err)
        self.assertEqual((code, out, fields["reason"]), (1, "", "kernel log timestamps go backwards"))
        kernel = json.loads(fields["observation"])["kernel"]
        self.assertIsNone(kernel["first_sequence_gap"])
        self.assertEqual(kernel["timestamp_reversals"], {
            "count": 2, "largest_us": 260,
            "first": {"previous_seq": 3, "previous_usec": 3000, "seq": 4, "usec": 2960,
                      "backward_us": 40, "previous_message": "filler record 0", "message": "filler record 1"}})

    def test_reversal_diagnostic_bounds_messages_and_preserves_invalid_stamp_refusals(self):
        log = _kernel_log(self.PHASE, self.NONCE).replace("6,4,4000,-;", "6,4,2960,-;")
        log = log.replace("filler record 1\n", "x" * 600 + "\n")
        _, _, err = self.launch(self.sample(), log)
        first = json.loads(self.fields(err)["observation"])["kernel"]["timestamp_reversals"]["first"]
        self.assertEqual(first["message"], "x" * 120 + "...")
        log = log.replace("6,4,2960,-;", "6,4," + "9" * 4400 + ",-;")
        _, _, err = self.launch(self.sample(guest_rtc=0), log)
        self.assertEqual(self.fields(err)["reason"], "guest clocks (SQL, Python, realtime, RTC) disagree")
        self.assertLess(len(err), 2000)

    def test_an_unexpected_record_header_is_shown_without_the_message(self):
        code, _, err = self.launch(self.sample(), _kernel_log(self.PHASE, self.NONCE, header="6,5,5000,-,caller=T1"))
        f = self.fields(err)
        self.assertEqual(f["reason"], "kernel log record malformed")
        self.assertEqual(json.loads(f["observation"])["kernel"]["malformed_headers"], ["6,5,5000,-,caller=T1"])

    def test_a_failing_observation_never_replaces_the_candidate_refusal(self):
        code, _, err = self.launch(self.sample(protocol="x", guest_rtc=10 ** 350), _kernel_log(self.PHASE, self.NONCE))
        f = self.fields(err)
        self.assertEqual((code, f["VM qualification blocked"], f["reason"]), (1, "Unqualified", "sample values"))
        self.assertEqual(json.loads(f["observation"])["sample"]["guest_rtc"], "out-of-range int")
        log = _kernel_log(self.PHASE, self.NONCE).replace("6,3,3000,-;", "6," + "9" * 4400 + ",3000,-;")
        code, _, err = self.launch(self.sample(guest_rtc=0), log)          # refused before the log is parsed
        f = self.fields(err)
        self.assertEqual((code, f["VM qualification blocked"], f["reason"]), (1, "Unqualified",
                                                                             "guest clocks (SQL, Python, realtime, RTC) disagree"))
        self.assertEqual(json.loads(f["observation"])["kernel"]["first_sequence_gap"], 3)
        code, _, err = self.launch(self.sample(), log)                     # the candidate's own ValueError, as before
        self.assertEqual(self.fields(err)["VM qualification blocked"], "ValueError")
        self.assertNotIn("observation", self.fields(err))
        with mock.patch.dict(self.ns, {"observe": mock.Mock(side_effect=RecursionError)}):
            code, _, err = self.launch(self.sample(guest_rtc=0), _kernel_log(self.PHASE, self.NONCE))
        f = self.fields(err)
        self.assertEqual((f["reason"], json.loads(f["observation"])), (
            "guest clocks (SQL, Python, realtime, RTC) disagree", {"unavailable": "RecursionError"}))

    def test_the_observation_is_bounded(self):
        noisy = [f"tsc: noise {i} " + "x" * 400 for i in range(500)]
        _, _, err = self.launch(self.sample(rtc_name="r" * 500, cpu_flags=["f"] * 100),
                                _kernel_log(self.PHASE, self.NONCE, extra=noisy + ["clocksource: unstable"]))
        observation = json.loads(self.fields(err)["observation"])
        self.assertEqual(len(observation["kernel"]["relevant"]), 60)
        self.assertGreater(observation["kernel"]["relevant_total"], 500)
        self.assertTrue(all(len(x) <= 203 for x in observation["kernel"]["relevant"]))
        self.assertEqual(len(observation["sample"]["rtc_name"]), 83)
        self.assertEqual(len(observation["sample"]["cpu_flags"]), 16)
        self.assertLess(len(err), 20000)

    def test_other_refusals_print_their_reason_and_raising_line_without_an_observation(self):
        def refusing(mode, candidate, provisioning):
            ttarget.refuse(True, "clock media differ")
        _, _, err = self.launch(invoke=refusing)
        f = self.fields(err)
        self.assertEqual((f["VM qualification blocked"], f["reason"]), ("TargetRefused", "clock media differ"))
        self.assertRegex(f["raised at"], r"^test_vm_final02\.py:\d+ in refusing$")      # the caller of refuse()
        self.assertNotIn("observation", f)

        def consumed(mode, candidate, provisioning):
            raise FileExistsError(17, "File exists", "/var/x/consumed/" + "a" * 64 + ".consumed")
        _, _, err = self.launch(invoke=consumed)
        self.assertIn("File exists: '/var/x/consumed/" + "a" * 64 + ".consumed'", self.fields(err)["reason"])

    def test_the_owner_stop_message_carries_the_reason_but_not_the_observation(self):
        stderr = ("VM qualification blocked: Unqualified\nreason: clocksource watchdog warnings present\n"
                  "raised at: clock_qualification.py:204 in analyze_kernel_log\nphase: normal\n"
                  'observation: {"kernel": {}}\n')
        state = dict(Boundaries.STATE, evidence=str(self.tmp))
        with mock.patch.object(final02.subprocess, "run") as runner:
            runner.return_value = subprocess.CompletedProcess([], 1, "", stderr)
            with self.assertRaises(final02.Stop) as stop:
                final02.vm(state, "clock", grant="f" * 64)
        message = str(stop.exception)
        self.assertIn("reason: clocksource watchdog warnings present", message)
        self.assertIn("phase: normal", message)
        self.assertNotIn('{"kernel"', message)
        self.assertIn("observation in vm-clock.stderr.txt", message)
        self.assertEqual((self.tmp / "vm-clock.stderr.txt").read_text(), stderr)


class RenewClock(unittest.TestCase):
    TAG = ResumePlans.TAG
    C1, A1, C2, A2 = "1" * 64, "2" * 64, "3" * 64, "4" * 64

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        patch = mock.patch.object(final02, "EVIDENCE_HOME", self.tmp)
        patch.start()
        self.addCleanup(patch.stop)
        paths = final02.attempt_paths(self.TAG)
        self.stage = Path(paths["stage"])
        Path(paths["evidence"]).mkdir()
        self.state = dict(paths, tag=self.TAG, step="plans-rendered", candidate=final02.CANDIDATE,
                          inputs={"input_raw_sha256": "b" * 64}, plans={"clock_digest": self.C1, "adhika_digest": self.A1},
                          sealed={"guest_image": str(self.stage / "sealed/guest.qcow2"),
                                  "input_image": str(self.stage / "sealed/input.raw"), "guest_image_sha256": "a" * 64,
                                  "input_image_sha256": "b" * 64, "bios_sha256": "c" * 64})
        self.evidence = Path(paths["evidence"])
        for name in ("vm-plans.json", "vm-clock.stderr.txt", "APPROVAL-PACKET.txt"):
            (self.evidence / name).write_text(name)
        self.calls, self.saved = [], []

    def renew(self, state=None, ledger=None, dirs=None, units="", media=None, shas=None, plans=None, fail_render=False, single=False):
        state = json.loads(json.dumps(state or self.state))
        dirs = dict({str(self.stage): ["checkout", "consumed", "run", "sealed"], state["run_root"]: []}, **(dirs or {}))
        ledger = [self.C1 + ".consumed"] if ledger is None else ledger
        (self.evidence / "media.json").write_text(json.dumps(media or final02.expected_media(state)))
        recorded = {"media": media or final02.expected_media(state)}
        shas = shas or {state["sealed"]["guest_image"]: "a" * 64, state["sealed"]["input_image"]: "b" * 64,
                        str(final02.RUNTIME): final02.RUNTIME_SHA}

        def sudo_out(*argv):
            if argv[0] == "cat":
                return json.dumps(recorded["media"])
            raise AssertionError(argv)

        def sudo_names(directory):
            return sorted(ledger if str(directory) == state["consumed"] else dirs.get(str(directory), []))

        def sudo(*argv):
            self.calls.append(tuple(map(str, argv)))
            if argv[0] == "install" and argv[1] == "-m":
                recorded["media"] = json.loads(Path(argv[-2]).read_text())

        def render(st):
            self.calls.append(("render", st["run_root"]))
            if fail_render:
                raise final02.Stop("vm plans failed")
            return plans or {"clock_digest": self.C2, "adhika_digest": self.A2}

        def out(argv, **kw):
            return units if argv[0] == "systemctl" else ""
        patches = [mock.patch.object(final02, name, side_effect=fn) for name, fn in (
            ("sudo_sha", lambda path: shas[str(path)]), ("sudo_out", sudo_out), ("sudo", sudo), ("out", out),
            ("sudo_names", sudo_names), ("render_plans", render), ("save", lambda st: self.saved.append(json.loads(json.dumps(st)))))]
        patches += [mock.patch.object(final02, n) for n in ("preflight", "no_qemu", "standalone", "run")]
        patches += [mock.patch.object(final02, "sha", return_value="c" * 64),
                    mock.patch.object(final02, "read_state", return_value=(self.evidence / "state.json", state))]
        for patch in patches:
            patch.start()
        try:
            final02.renew_clock(mock.Mock(state=None, single_vcpu=single))
        finally:
            for patch in reversed(patches):
                patch.stop()
        return state

    def test_a_consumed_failed_clock_grant_gets_a_fresh_run_root_and_two_new_digests(self):
        state = self.renew()
        fresh = str(self.stage / "run-2")
        self.assertEqual(state["step"], "plans-rendered")
        self.assertEqual(state["plans"], {"clock_digest": self.C2, "adhika_digest": self.A2})
        self.assertEqual(state["run_root"], fresh)
        entry = state["clock_renewals"][0]
        self.assertEqual({k: entry[k] for k in ("consumed_clock_digest", "superseded_adhika_digest",
                                                 "previous_run_root", "run_root", "ledger")},
                         {"consumed_clock_digest": self.C1, "superseded_adhika_digest": self.A1,
                          "previous_run_root": self.state["run_root"], "run_root": fresh,
                          "ledger": [self.C1 + ".consumed"]})
        # The renewal is recorded (without the old plans) before anything privileged changes.
        self.assertEqual(self.saved[0]["step"], "renewing")
        self.assertNotIn("plans", self.saved[0])
        self.assertEqual(self.calls[0], ("install", "-d", "-m", "0700", "-o", final02.ACCOUNT, "-g", final02.ACCOUNT,
                                         fresh))
        # Each media record is replaced atomically: staged beside its destination, then renamed over it.
        self.assertEqual(self.calls[1][-2:], (str(self.evidence / "media.json"), self.state["media"] + ".next"))
        self.assertEqual(self.calls[2], ("mv", "-f", "-T", self.state["media"] + ".next", self.state["media"]))
        self.assertFalse((self.evidence / "media.json.partial").exists())
        self.assertEqual(json.loads((self.evidence / "media.json").read_text())["run_root"], fresh)
        self.assertEqual(self.calls[3], ("render", fresh))
        for name in ("vm-plans.json", "vm-clock.stderr.txt", "APPROVAL-PACKET.txt"):
            self.assertEqual((self.evidence / "renewal-1" / name).read_text(), name)
        text = (self.evidence / "APPROVAL-PACKET.txt").read_text()
        self.assertIn(f"CLOCK_GRANT  {self.C2}", text)
        self.assertIn(f"Supersedes CLOCK_GRANT {self.C1} (consumed, no receipt) and ADHIKA_GRANT {self.A1}", text)

    def refused(self, pattern, **kw):
        with self.assertRaisesRegex(final02.Stop, pattern):
            self.renew(**kw)
        self.assertEqual((self.calls, self.saved), ([], []))

    def test_single_cpu_survives_interrupted_renewal_and_requires_the_same_option(self):
        with self.assertRaisesRegex(final02.Stop, "vm plans failed"):
            self.renew(single=True, fail_render=True)
        interrupted = self.saved[-1]
        self.assertIs(interrupted["single_vcpu"], True)
        with self.assertRaisesRegex(final02.Stop, "recorded CPU selection"):
            self.renew(state=interrupted)
        result = self.renew(state=interrupted, single=True)
        self.assertTrue(result["single_vcpu"])

    def test_the_ledger_must_hold_exactly_the_consumed_clock_grant(self):
        self.refused("grant ledger", ledger=[])                                            # never consumed: execute
        self.refused("grant ledger", ledger=[f"{self.C1}.consumed", f"{self.C1}.clocks.json"])  # a receipt exists
        self.refused("grant ledger", ledger=[f"{self.A1}.consumed", f"{self.C1}.consumed"])    # Adhika was used
        self.refused("grant ledger", ledger=[f"{'9' * 64}.consumed"])
        self.refused("grant ledger", ledger=[f" {self.C1}.consumed"])                     # padded marker name

    def test_a_spent_probe_whose_cleanup_readback_stopped_is_recorded_only_from_its_exact_marker(self):
        root = str(self.stage / "run-2")
        clocks = [self.C1, self.C2]
        state = dict(self.state, run_root=root, before_probe={"consumed": clocks},
                     plans={"clock_digest": self.C2, "adhika_digest": self.A2},
                     clock_renewals=[{"consumed_clock_digest": self.C1, "superseded_adhika_digest": self.A1,
                                      "previous_run_root": self.state["run_root"], "run_root": root}])
        probe = final02.probe_digest(state)
        fresh = {"clock_digest": "5" * 64, "adhika_digest": "6" * 64}
        ledger = sorted(d + ".consumed" for d in (*clocks, probe))
        result = self.renew(state=state, ledger=ledger, plans=fresh, single=True)
        self.assertEqual((result["diagnostics"], result["single_vcpu"]), ([probe], True))
        self.assertEqual(result["run_root"], str(self.stage / "run-3"))
        self.calls, self.saved = [], []
        self.refused("grant ledger", state=state, ledger=sorted(d + ".consumed" for d in (*clocks, "9" * 64)))
        unstarted = {k: v for k, v in state.items() if k != "before_probe"}
        self.refused("grant ledger", state=unstarted, ledger=ledger)

    def test_a_remaining_guest_unit_or_media_and_any_change_to_the_sealed_inputs_are_refused(self):
        self.refused("transient unit", units="dincharya-vm-final02-clock-x.service loaded failed")
        self.refused("is not empty", dirs={self.state["run_root"]: ["out-of-horizon"]})
        self.refused("is not empty", dirs={self.state["run_root"]: [" "]})                # a whitespace-only name
        self.refused("next run root already exists", dirs={str(self.stage): ["run", "run-2"]})
        changed = dict(self.state["sealed"])
        self.refused("sealed guest image differs", shas={changed["guest_image"]: "0" * 64})
        self.refused("media record differs", media=dict(final02.expected_media(self.state), guest_image_sha256="0" * 64))

    def test_only_a_failed_clock_step_of_this_candidate_and_attempt_can_be_renewed(self):
        for change, pattern in (({"step": "provisioned"}, "renew-clock needs"), ({"step": "clock-passed"}, "renew-clock"),
                                ({"clock": {}}, "renew-clock needs"), ({"candidate": "0" * 40}, "another candidate"),
                                ({"consumed": "/elsewhere"}, "state paths differ"),
                                ({"run_root": "/elsewhere/run"}, "renewal record")):
            self.refused(pattern, state=dict(self.state, **change))

    def test_an_interrupted_renewal_resumes_with_its_recorded_run_root_and_never_repeats_a_digest(self):
        with self.assertRaisesRegex(final02.Stop, "vm plans failed"):
            self.renew(fail_render=True)
        interrupted = self.saved[-1]
        self.assertEqual((interrupted["step"], interrupted["run_root"]), ("renewing", str(self.stage / "run-2")))
        self.calls, self.saved = [], []
        state = self.renew(state=interrupted, dirs={str(self.stage): ["run", "run-2"]})
        self.assertEqual(len(state["clock_renewals"]), 1)
        self.assertEqual((state["step"], state["run_root"]), ("plans-rendered", str(self.stage / "run-2")))
        with self.assertRaisesRegex(final02.Stop, "repeat a consumed"):
            self.renew(plans={"clock_digest": self.C1, "adhika_digest": self.A2})

    def test_an_interruption_before_the_media_record_was_saved_still_resumes(self):
        with self.assertRaisesRegex(final02.Stop, "vm plans failed"):
            self.renew(fail_render=True)
        renewing = dict(self.saved[0])                     # step renewing, old run root, new record installed
        self.calls, self.saved = [], []
        state = self.renew(state=renewing, media=final02.expected_media(dict(renewing, run_root=str(self.stage / "run-2"))))
        self.assertEqual(state["run_root"], str(self.stage / "run-2"))

    def test_a_second_renewal_needs_both_consumed_grants_and_uses_the_next_run_root(self):
        first = self.renew()
        self.calls, self.saved = [], []
        ledger = [f"{self.C1}.consumed", f"{self.C2}.consumed"]
        with self.assertRaisesRegex(final02.Stop, "grant ledger"):
            self.renew(state=first, ledger=[f"{self.C2}.consumed"])
        self.calls, self.saved = [], []
        second = self.renew(state=first, ledger=ledger, plans={"clock_digest": "5" * 64, "adhika_digest": "6" * 64})
        self.assertEqual(second["run_root"], str(self.stage / "run-3"))
        self.assertEqual([e["consumed_clock_digest"] for e in second["clock_renewals"]], [self.C1, self.C2])


class ClockDiagnosis(unittest.TestCase):
    def setUp(self):
        self.ns = {"__name__": "diagnostic"}
        exec(final02.LAUNCHER, self.ns)
        for module, name in ((ts, "CPUS"), (vq, "clock_plan"), (cq, "sealed_qemu_argv"),
                             (cq, "check"), (cq, "_run_phase")):
            self.addCleanup(setattr, module, name, getattr(module, name))
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.media = ts.Provisioning(qemu_binary="/qemu", qemu_img="/qemu-img", bios="/firmware",
                                     guest_image="/base", input_image="/input", run_root=self.tmp)

    def test_single_cpu_changes_both_plan_bindings_and_all_commands_without_modifying_checks(self):
        revision = final02.CANDIDATE
        pair = vq.clock_plan(revision, self.media)
        flags = cq.check
        probed = ts._Probed(self.media, "2" * 64, "3" * 64)
        # Render the real migration and fixture plan with synthetic media.
        _, acceptance = ts.render_plan(revision, probed)
        self.ns["single_vcpu"]()
        single, revised = ts.render_plan(revision, probed)
        self.assertNotEqual(acceptance, revised)
        self.assertEqual(single["guest"]["cpus"], 1)
        self.assertIs(cq.check, flags)
        self.assertNotEqual(ts.plan_digest(pair), ts.plan_digest(vq.clock_plan(revision, self.media)))
        self.assertEqual(vq.clock_plan(revision, self.media)["cpus"], 1)
        for phase in ts.PHASES:
            argv = ts.qemu_argv(self.media, phase)
            base = Path(self.tmp) / phase.name
            command = cq.sealed_qemu_argv("/qemu", str(base / "root.qcow2"), "/input",
                                           str(base / "evidence.raw"), phase.name,
                                           qmp=str(base / "qmp.sock"), bios="/firmware")
            self.assertEqual(command, argv)
            self.assertEqual(argv[argv.index("-smp") + 1], "1")
            self.assertEqual(argv[argv.index("-accel") + 1], "kvm")

    def test_probe_consumes_only_its_own_digest_and_never_constructs_a_receipt(self):
        revision = final02.CANDIDATE
        spec = self.ns["diagnostic_plan"](revision, self.media)
        digest = ts.plan_digest(spec)
        with mock.patch.object(final02, "expected_media", return_value=vars(self.media)):
            self.assertEqual(final02.probe_digest({"candidate": revision}), digest)
        root = Path(self.tmp)
        scratch = root / "scratch"
        scratch.mkdir()
        self.media = ts.Provisioning(run_root=str(scratch))
        digest = ts.plan_digest(self.ns["diagnostic_plan"](revision, self.media))
        seen = self.ns["seen"]
        order = []

        def boot(module, name, *rest):
            self.assertTrue((root / (digest + ".consumed")).exists())
            order.append((name, module.CPUS))
            seen.update(sample_refused=True, observation={"kernel": {"timestamp_reversals": {}}})
            if len(order) == 1:
                raise cq.Unqualified("kernel log timestamps go backwards")
            return {"shutdown": "guest-shutdown"}

        with mock.patch.object(vq, "candidate_checkout"), mock.patch.object(ts, "_check_host_boundary"), \
                mock.patch.object(vq, "consumed_dir", return_value=root), mock.patch.object(ts, "probe"), \
                mock.patch.object(ts, "media_digests", return_value={}), mock.patch.object(cq, "_run_phase", boot), \
                mock.patch.dict(os.environ, {vq.environment.ALLOW_ENV: vq.environment.ALLOW_VALUE,
                                             vq.environment.GATE_ENV: digest}), contextlib.redirect_stderr(io.StringIO()):
            result = self.ns["diagnose"](revision, self.media)
            self.assertFalse(result["acceptance"])
            with self.assertRaises(FileExistsError):
                self.ns["diagnose"](revision, self.media)
        self.assertEqual(order, [("normal", 2), ("normal", 1)])
        self.assertFalse(list(root.glob("*.clocks.json")))
