"""FINAL-02 guest installer corrections, reproduced offline against a Debian 12 shaped tree.

The first attended preparation stopped in provision-guest.sh with the installer's generic BLOCKED line. Inspection of
every stage against a standard Debian 12 runtime prepared by the v3 automation found these blockers."""
import io
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr
from unittest import mock

from tools.uat.isolated.vm_bootstrap_install import install, runtime_inventory


def write(root, path, text="x"):
    target = Path(root) / path.lstrip("/")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)
    return target


def link(root, path, destination):
    target = Path(root) / path.lstrip("/")
    target.parent.mkdir(parents=True, exist_ok=True)
    os.symlink(destination, target)


class DebianTimerEnablement(unittest.TestCase):
    """Blocker 1: deb-systemd-helper enable symlinks are in no dpkg list and were reported as foreign schedules."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        write(self.root, "/etc/passwd", "root:x:0:0:root:/root:/bin/bash\n")
        write(self.root, "/etc/shadow", "root:!:1:::::\n")
        units = ["/lib/systemd/system/apt-daily.timer", "/lib/systemd/system/logrotate.timer",
                 "/usr/lib/systemd/system/fstrim.timer"]
        write(self.root, "/var/lib/dpkg/info/apt.list", units[0] + "\n")
        write(self.root, "/var/lib/dpkg/info/logrotate.list", units[1] + "\n")
        write(self.root, "/var/lib/dpkg/info/util-linux.list", "/lib/systemd/system/fstrim.timer\n")
        for unit in units:
            write(self.root, unit, "[Timer]")
        for name, target in (("apt-daily.timer", units[0]), ("logrotate.timer", units[1]),
                             ("fstrim.timer", "/usr/lib/systemd/system/fstrim.timer")):
            link(self.root, "/etc/systemd/system/timers.target.wants/" + name, target)

    def test_package_timer_enablement_is_not_foreign(self):
        report = installer_residual(self.root)
        self.assertEqual(report["scheduled_jobs"], [])
        self.assertTrue(report["clean"], report)

    def test_unowned_timers_and_renamed_links_are_still_foreign(self):
        write(self.root, "/etc/systemd/system/mine.timer", "[Timer]")
        write(self.root, "/opt/x/evil.timer", "[Timer]")
        link(self.root, "/etc/systemd/system/timers.target.wants/evil.timer", "/opt/x/evil.timer")
        link(self.root, "/etc/systemd/system/timers.target.wants/other.timer", "/lib/systemd/system/apt-daily.timer")
        link(self.root, "/etc/systemd/system/timers.target.wants/rel.timer", "../../../../lib/systemd/system/rel.timer")
        report = installer_residual(self.root)
        self.assertEqual(report["scheduled_jobs"], [
            "/etc/systemd/system/mine.timer", "/etc/systemd/system/timers.target.wants/evil.timer",
            "/etc/systemd/system/timers.target.wants/other.timer", "/etc/systemd/system/timers.target.wants/rel.timer"])

    def test_the_exception_covers_only_timer_enablement_links(self):
        """Review finding: an unowned cron link to a packaged file, a package timer linked outside
        timers.target.wants, and a local schedule override of a package timer must all stay foreign."""
        write(self.root, "/var/lib/dpkg/info/coreutils.list", "/usr/bin/true\n")
        write(self.root, "/usr/bin/true", "elf")
        link(self.root, "/etc/cron.daily/true", "/usr/bin/true")
        link(self.root, "/etc/systemd/system/multi-user.target.wants/apt-daily.timer",
             "/lib/systemd/system/apt-daily.timer")
        write(self.root, "/etc/systemd/system/apt-daily.timer.d/override.conf", "[Timer]\nOnCalendar=minutely")
        link(self.root, "/etc/systemd/system/timers.target.wants/x.timer", "/lib/systemd/system/sub/../x.timer")
        report = installer_residual(self.root)
        self.assertEqual(report["scheduled_jobs"], [
            "/etc/cron.daily/true", "/etc/systemd/system/apt-daily.timer.d/override.conf",
            "/etc/systemd/system/multi-user.target.wants/apt-daily.timer",
            "/etc/systemd/system/timers.target.wants/x.timer"])

    def test_user_and_type_wide_timer_schedules_are_foreign(self):
        """Review finding: user-level timers below the top level, user drop-ins and type-wide timer.d drop-ins."""
        write(self.root, "/etc/passwd", "root:x:0:0::/root:/bin/bash\nuatadmin:x:1000:1000::/home/uatadmin:/bin/bash\n")
        write(self.root, "/root/.local/share/systemd/user/timer.d/all.conf", "[Timer]")
        write(self.root, "/home/uatadmin/.local/share/systemd/user/x.timer", "[Timer]")
        (self.root / "elsewhere").mkdir()
        (self.root / "root/.config/systemd").mkdir(parents=True)
        os.symlink(self.root / "elsewhere", self.root / "root/.config/systemd/user")
        write(self.root, "/home/uatadmin/.config/systemd/user/apt-daily.timer.d/override.conf", "[Timer]")
        write(self.root, "/home/uatadmin/.config/systemd/user/timers.target.wants/mine.timer", "[Timer]")
        write(self.root, "/etc/systemd/system/timer.d/all.conf", "[Timer]")
        write(self.root, "/etc/systemd/user/timer.d/all.conf", "[Timer]")
        jobs = installer_residual(self.root)["scheduled_jobs"]
        for path in ("/home/uatadmin/.config/systemd/user/apt-daily.timer.d/override.conf",
                     "/home/uatadmin/.config/systemd/user/timers.target.wants/mine.timer",
                     "/etc/systemd/system/timer.d/all.conf", "/etc/systemd/user/timer.d/all.conf",
                     "/root/.local/share/systemd/user/timer.d/all.conf",
                     "/home/uatadmin/.local/share/systemd/user/x.timer", "/root/.config/systemd/user"):
            self.assertIn(path, jobs)

    def test_a_package_shipped_override_is_not_foreign(self):
        write(self.root, "/var/lib/dpkg/info/pkg.list", "/etc/systemd/system/fstrim.timer.d/pkg.conf\n")
        write(self.root, "/etc/systemd/system/fstrim.timer.d/pkg.conf", "[Timer]")
        self.assertEqual(installer_residual(self.root)["scheduled_jobs"], [])


def installer_residual(root):
    with mock.patch.object(install, "find_clusters", return_value=[]):
        return install.residual(root)


class RuntimeReadableByPostgres(unittest.TestCase):
    """Blocker 2: the v3 venv was created under umask 077; the journey runs it as the postgres user."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        self.venv = self.root / "venv"
        (self.venv / "bin").mkdir(parents=True)
        (self.venv / "lib/site-packages/psycopg").mkdir(parents=True)
        (self.venv / "lib/site-packages/psycopg/__init__.py").write_text("")
        (self.venv / "bin/activate").write_text("")
        (self.venv / "bin/tool").write_text("#!/bin/sh\n")
        os.symlink("/usr/bin/python3", self.venv / "bin/python")
        for path in self.venv.rglob("*"):
            if not path.is_symlink():
                path.chmod(0o700 if path.is_dir() or path.name == "tool" else 0o600)
        self.venv.chmod(0o700)

    def modes(self):
        return {p.relative_to(self.venv).as_posix(): stat.S_IMODE(p.lstat().st_mode)
                for p in self.venv.rglob("*") if not p.is_symlink()}

    def test_private_runtime_becomes_readable_without_any_write_bit(self):
        install.share_runtime([str(self.venv)], owner=os.getuid())
        modes = self.modes()
        self.assertEqual(modes["lib/site-packages/psycopg/__init__.py"], 0o644)
        self.assertEqual(modes["bin/tool"], 0o755)
        self.assertEqual(modes["lib/site-packages"], 0o755)
        self.assertEqual(stat.S_IMODE(self.venv.stat().st_mode), 0o755)
        self.assertFalse(any(m & 0o022 for m in modes.values()))
        install.share_runtime([str(self.venv)], owner=os.getuid())      # idempotent
        self.assertEqual(modes, self.modes())

    def test_never_changes_a_private_multiply_linked_file(self):
        os.link(self.venv / "bin/activate", self.root / "outside")
        with self.assertRaisesRegex(install.Refused, "multiply linked"):
            install.share_runtime([str(self.venv)], owner=os.getuid())

    def test_refuses_group_writable_setuid_or_foreign_entries(self):
        (self.venv / "bin/tool").chmod(0o4755)
        with self.assertRaises(install.Refused):
            install.share_runtime([str(self.venv)], owner=os.getuid())
        (self.venv / "bin/tool").chmod(0o775)
        with self.assertRaises(install.Refused):
            install.share_runtime([str(self.venv)], owner=os.getuid())
        with self.assertRaises(install.Refused):
            install.share_runtime([str(self.venv)], owner=os.getuid() + 1)

    def test_provision_shares_the_runtime_before_pinning_the_inventory(self):
        order = []
        args = mock.Mock(copy_id="ab" * 16, python=Path("/opt/dincharya-timeshift-venv/bin/python"),
                         runtime_inventory=self.root / "inventory.json")
        with mock.patch.object(install, "trusted_marker"), \
                mock.patch.object(install, "residual", return_value={"clusters": [], "sudoers_d": [],
                                                                      "scheduled_jobs": []}), \
                mock.patch.object(install, "share_runtime", side_effect=lambda r: order.append(("share", r))), \
                mock.patch.object(install.runtime_inventory, "build",
                                  side_effect=lambda r: order.append(("inventory", r)) or {}), \
                mock.patch.object(install, "install", return_value={}), \
                mock.patch.object(install, "readback", return_value={"ok": True, "checks": {}}):
            install.provision(args)
        roots = ["/opt/python312", "/opt/pg17", "/opt/dincharya-timeshift-venv"]
        self.assertEqual(order, [("share", roots), ("inventory", roots)])


class GrubTokenExactlyOnce(unittest.TestCase):
    """Blocker 3: the prepared runtime already boots with no-kvmclock; appending it to _DEFAULT doubled it on normal
    entries and missed recovery entries, so the exactly-once readback could never pass."""

    def lines(self, linux, default):
        script = (f'GRUB_CMDLINE_LINUX="{linux}"\nGRUB_CMDLINE_LINUX_DEFAULT="{default}"\n' + install.GRUB_DROPIN +
                  'echo "linux /vmlinuz root=UUID=x ro ${GRUB_CMDLINE_LINUX} ${GRUB_CMDLINE_LINUX_DEFAULT}"\n'
                  'echo "linux /vmlinuz root=UUID=x ro single ${GRUB_CMDLINE_LINUX}"\n')
        shell = shutil.which("dash") or "/bin/sh"
        return subprocess.run([shell, "-c", script], capture_output=True, text=True, check=True).stdout.splitlines()

    def test_wildcard_arguments_are_kept_literal(self):
        normal, _ = self.lines("init=/bin/* no-kvmclock", "quiet")
        self.assertIn("init=/bin/*", normal.split())

    def test_every_generated_line_has_the_token_exactly_once(self):
        cases = (("", "quiet"), ("no-kvmclock", "quiet"), ("console=ttyS0,115200n8", "quiet no-kvmclock"),
                 ("no-kvmclock console=ttyS0", "no-kvmclock quiet"), ("no-kvmclock no-kvmclock", ""))
        for linux, default in cases:
            for line in self.lines(linux, default):
                self.assertEqual(line.split().count("no-kvmclock"), 1, (linux, default, line))
                self.assertNotIn("no-kvmclockx", line)

    def test_other_tokens_are_preserved(self):
        normal, recovery = self.lines("console=ttyS0,115200n8 no-kvmclock", "quiet")
        self.assertIn("console=ttyS0,115200n8", normal.split())
        self.assertIn("quiet", normal.split())
        self.assertIn("console=ttyS0,115200n8", recovery.split())

    def test_the_dropin_is_sourced_after_the_runtimes_own_dropins(self):
        """Attempt 2: the prepared runtime ships grub.d/99-dincharya-uat.cfg (no-kvmclock, console=ttyS0) and
        init-select.cfg. grub-mkconfig sources grub.d/*.cfg in glob order; ours must come last and keep the console."""
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory)
        prior = {"99-dincharya-uat.cfg":
                 'GRUB_CMDLINE_LINUX_DEFAULT="$GRUB_CMDLINE_LINUX_DEFAULT no-kvmclock console=ttyS0,115200n8"\n',
                 "init-select.cfg": '# init-select\n', "10-other.cfg": 'GRUB_CMDLINE_LINUX="$GRUB_CMDLINE_LINUX no-kvmclock"\n'}
        for name, text in prior.items():
            (directory / name).write_text(text)
        (directory / Path(install.GRUB_DROPIN_PATH).name).write_text(install.GRUB_DROPIN)
        script = ('GRUB_CMDLINE_LINUX=""\nGRUB_CMDLINE_LINUX_DEFAULT="quiet"\n'
                  f'for x in {directory}/*.cfg; do echo "SOURCED $(basename "$x")" >&2; . "$x"; done\n'
                  'echo "linux /vmlinuz ro ${GRUB_CMDLINE_LINUX} ${GRUB_CMDLINE_LINUX_DEFAULT}"\n'
                  'echo "linux /vmlinuz ro single ${GRUB_CMDLINE_LINUX}"\n')
        shell = shutil.which("dash") or "/bin/sh"
        for collation in ("C", "C.UTF-8", "en_US.UTF-8"):
            done = subprocess.run([shell, "-c", script], capture_output=True, text=True, check=True,
                                  env={"PATH": "/usr/bin:/bin", "LC_ALL": collation})
            order = [line.split()[1] for line in done.stderr.splitlines() if line.startswith("SOURCED ")]
            self.assertEqual(order[-1], Path(install.GRUB_DROPIN_PATH).name, collation)
            normal, recovery = done.stdout.splitlines()
            for line in (normal, recovery):
                self.assertEqual(line.split().count("no-kvmclock"), 1, (collation, line))
            self.assertIn("console=ttyS0,115200n8", normal.split())
        self.assertEqual(install.GRUB_DROPIN_PATH, "/etc/default/grub.d/zz-dincharya-uat.cfg")

    def test_harden_creates_a_missing_dropin_directory(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        source = Path(install.__file__).read_text()
        self.assertIn("grub.parent.mkdir(mode=0o755, exist_ok=True)", source)
        self.assertIn("grub.write_text(GRUB_DROPIN)", source)


class MaskOverPackageAliases(unittest.TestCase):
    """systemctl mask fails on an existing alias link such as an enabled openssh-server's sshd.service."""

    def test_package_aliases_are_removed_masks_kept_and_local_units_refused(self):
        base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, base)
        units = base / "etc/systemd/system"
        units.mkdir(parents=True)
        write(base, "/lib/systemd/system/ssh.service", "[Service]")
        write(base, "/lib/systemd/system/chrony.service", "[Service]")
        write(base, "/var/lib/dpkg/info/openssh-server.list", "/lib/systemd/system/ssh.service\n")
        os.symlink("/lib/systemd/system/ssh.service", units / "sshd.service")
        os.symlink("/dev/null", units / "systemd-timesyncd.service")
        install.clear_mask_targets(units, root=base)
        self.assertFalse((units / "sshd.service").is_symlink())
        self.assertEqual(os.readlink(units / "systemd-timesyncd.service"), "/dev/null")
        for bad in ("/opt/evil.service", "/lib/systemd/system/chrony.service",          # outside / not package-owned
                    "/lib/systemd/system/missing.service", "/lib/systemd/system/../systemd/system/ssh.service"):
            os.symlink(bad, units / "ssh.service")
            with self.assertRaisesRegex(install.Refused, "unexpected unit link"):
                install.clear_mask_targets(units, root=base)
            (units / "ssh.service").unlink()
        (units / "chrony.service").write_text("[Service]")
        with self.assertRaisesRegex(install.Refused, "local unit file"):
            install.clear_mask_targets(units, root=base)

    def test_harden_clears_before_masking(self):
        source = Path(install.__file__).read_text()
        self.assertLess(source.index("    clear_mask_targets()\n"), source.index('run(["/usr/bin/systemctl", "mask", *MASKS])'))


class AccountLocking(unittest.TestCase):
    def test_an_unlocked_system_account_with_a_nologin_shell_is_locked(self):
        """Review finding: hardening skipped it, so the passwords_locked readback could never pass."""
        entry = lambda name, uid, shell: mock.Mock(pw_name=name, pw_uid=uid, pw_shell=shell)
        entries = [entry("root", 0, "/bin/bash"), entry("daemon", 1, "/usr/sbin/nologin"),
                   entry("svc", 120, "/usr/sbin/nologin"), entry("uatadmin", 1000, "/bin/bash"),
                   entry("postgres", 110, "/usr/sbin/nologin"), entry("games", 5, "/bin/sh")]
        shadow = {"root": "$y$x", "daemon": "*", "svc": "$6$set", "uatadmin": "$y$y", "postgres": "!", "games": "*"}
        self.assertEqual(install.accounts_to_lock(entries, shadow), ["root", "svc", "uatadmin", "postgres", "games"])
        self.assertIn("accounts_to_lock(accounts, parse_accounts(Path(\"/\"))[1])", Path(install.__file__).read_text())


class CommandDiagnostics(unittest.TestCase):
    def test_failed_command_names_its_operation_and_status(self):
        with mock.patch.object(install.subprocess, "run",
                               side_effect=subprocess.CalledProcessError(5, ["/usr/bin/systemctl", "mask"])):
            with self.assertRaisesRegex(install.Refused, r"guest command failed: systemctl mask \(exit 5\)"):
                install.run(["/usr/bin/systemctl", "mask", "ssh.service"])


class InstallerDiagnostics(unittest.TestCase):
    """The first stop printed only BLOCKED. The fixed refusal text is now reported (no secrets: installer strings)."""

    def test_refusal_reason_is_printed(self):
        err = io.StringIO()
        with mock.patch.object(install, "provision", side_effect=install.Refused("unresolved guest residues")), \
                redirect_stderr(err):
            code = install.main(["provision", "--copy-id", "ab" * 16, "--source", "/s", "--source-manifest", "/m",
                                 "--source-manifest-sha256", "0" * 64, "--input-manifest", "/i",
                                 "--input-manifest-sha256", "0" * 64, "--runtime-inventory", "/r", "--python", "/p"])
        self.assertEqual(code, 1)
        self.assertIn("BLOCKED: guest installer failed (Refused: unresolved guest residues)", err.getvalue())

    def test_failed_readback_names_its_checks(self):
        err = io.StringIO()
        checks = {"ok": False, "checks": {"grub_configuration": {"ok": False}, "swap": {"ok": True}}}
        args = mock.Mock(copy_id="ab" * 16, python=Path("/opt/v/bin/python"), runtime_inventory=Path("/nonexistent"))
        with mock.patch.object(install, "trusted_marker"), \
                mock.patch.object(install, "residual", return_value={"clusters": [], "sudoers_d": [],
                                                                      "scheduled_jobs": []}), \
                mock.patch.object(install, "share_runtime"), \
                mock.patch.object(install.runtime_inventory, "build", return_value={}), \
                mock.patch("builtins.open", mock.mock_open()), mock.patch.object(Path, "open", mock.mock_open()), \
                mock.patch.object(install, "digest", return_value="0" * 64), \
                mock.patch.object(install, "install", return_value={}), \
                mock.patch.object(install, "readback", return_value=checks), redirect_stderr(err):
            with self.assertRaises(install.Refused):
                install.provision(args)
        self.assertIn("READBACK FAILED: grub_configuration\n", err.getvalue())
        self.assertNotIn("swap", err.getvalue())


if __name__ == "__main__":
    unittest.main()


class InventoryOfAPreparedRuntime(unittest.TestCase):
    """Attempt 2 stopped at `unsupported ELF program header table`: CPython installs relocatable objects
    (config-3.12-*/python.o, ET_REL, no program headers). Behind it, psycopg-binary's bundled libssl names its
    bundled libcrypto sibling without any RPATH of its own (glibc reuses the SONAME the extension already loaded)."""

    def setUp(self):
        self.top = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.top)

    @staticmethod
    def elf(e_type, phnum):
        head = bytearray(64)
        head[:6] = b"\x7fELF\x02\x01"
        head[0x10:0x12] = e_type.to_bytes(2, "little")
        head[0x36:0x3a] = (56 if phnum else 0).to_bytes(2, "little") + phnum.to_bytes(2, "little")
        return bytes(head)

    def test_a_relocatable_object_is_data_and_loadable_types_stay_strict(self):
        obj = self.top / "python.o"
        obj.write_bytes(self.elf(runtime_inventory.ET_REL, 0) + b"relocations")
        self.assertIsNone(runtime_inventory.parse_elf(obj))
        for e_type in (2, 3):  # ET_EXEC, ET_DYN without program headers
            bad = self.top / f"bad{e_type}"
            bad.write_bytes(self.elf(e_type, 0))
            with self.assertRaisesRegex(runtime_inventory.InventoryRefused,
                                        f"unsupported ELF program header table: {bad}$"):
                runtime_inventory.parse_elf(bad)

    def wheel(self):
        import importlib.util
        spec = importlib.util.find_spec("psycopg_binary")
        if spec is None or not spec.submodule_search_locations:
            self.skipTest("psycopg-binary is not installed in the test interpreter")
        package = Path(list(spec.submodule_search_locations)[0])
        libs = package.parent / "psycopg_binary.libs"
        if not libs.is_dir():
            self.skipTest("psycopg-binary has no bundled .libs directory")
        roots = [self.top / name for name in ("a", "b", "c")]
        for root in roots:
            root.mkdir()
        shutil.copytree(package, roots[0] / "psycopg_binary", symlinks=True)
        shutil.copytree(libs, roots[0] / "psycopg_binary.libs", symlinks=True)
        return [str(r) for r in roots], roots[0] / "psycopg_binary.libs"

    def test_the_pinned_psycopg_binary_wheel_builds_and_its_bundled_siblings_are_pinned(self):
        roots, libs = self.wheel()
        manifest = runtime_inventory.build(roots, prefix="")
        crypto = [p for p in manifest["entries"] if Path(p).parent == libs and Path(p).name.startswith("libcrypto")]
        self.assertEqual(len(crypto), 1)
        self.assertIn("sha256", manifest["entries"][crypto[0]])

    def test_a_missing_bundled_sibling_is_still_refused(self):
        roots, libs = self.wheel()
        for path in libs.glob("libcrypto*"):
            path.unlink()
        with self.assertRaisesRegex(runtime_inventory.InventoryRefused,
                                    r"unresolved shared library dependency: libcrypto\S+ \(needed by \S+psycopg_binary"):
            runtime_inventory.build(roots, prefix="")

    def test_a_sibling_reachable_through_no_loading_chain_is_refused(self):
        """Review finding: the libraries are accepted only because the extension module's RPATH chain loads them.
        Without the extension module nothing loads libssl with an RPATH that reaches libcrypto."""
        roots, libs = self.wheel()
        for module in (Path(roots[0]) / "psycopg_binary").glob("_psycopg*.so"):
            module.unlink()
        for library in libs.glob("libpq-*"):
            library.unlink()
        with self.assertRaisesRegex(runtime_inventory.InventoryRefused,
                                    r"unresolved shared library dependency: \S+ \(needed by \S+psycopg_binary\.libs/"):
            runtime_inventory.build(roots, prefix="")

    def test_the_loading_chain_rpath_is_what_resolves_the_sibling(self):
        roots, libs = self.wheel()
        info = runtime_inventory.parse_elf(next(libs.glob("libssl-*")))
        self.assertEqual((info["rpath"], info["runpath"]), ([], []))   # libssl has no search path of its own
        crypto = next(n for n in info["needed"] if n.startswith("libcrypto"))
        self.assertIsNone(runtime_inventory._lookup(crypto, str(libs), info, (), {}))
        self.assertEqual(runtime_inventory._lookup(crypto, str(libs), info, (), {}, inherited=(str(libs),)),
                         str(libs / crypto))
        runpath = dict(info, runpath=["/nowhere"])                       # RUNPATH ends inheritance
        self.assertIsNone(runtime_inventory._lookup(crypto, str(libs), runpath, (), {}, inherited=(str(libs),)))


def tiny_elf(needed=(), rpath=None, runpath=None):
    """A minimal ELF64 shared object: one PT_LOAD over the file, a PT_DYNAMIC with DT_NEEDED/DT_RPATH/DT_RUNPATH."""
    import struct
    strings, offsets = b"\0", {}
    for text in list(needed) + [t for t in (rpath, runpath) if t]:
        offsets[text] = len(strings)
        strings += text.encode() + b"\0"
    tags = [(1, offsets[n]) for n in needed]
    tags += [(15, offsets[rpath])] if rpath else []
    tags += [(29, offsets[runpath])] if runpath else []
    dyn_off = 64 + 2 * 56
    str_off = dyn_off + 16 * (len(tags) + 2)
    tags += [(5, str_off), (0, 0)]
    size = str_off + len(strings)
    head = bytearray(64)
    head[:6] = b"\x7fELF\x02\x01"
    struct.pack_into("<HHIQQQIHHHHHH", head, 0x10, 3, 62, 1, 0, 64, 0, 0, 64, 56, 2, 0, 0, 0)
    phdrs = struct.pack("<IIQQQQQQ", 1, 5, 0, 0, 0, size, size, 0x1000)
    phdrs += struct.pack("<IIQQQQQQ", 2, 6, dyn_off, dyn_off, dyn_off, 16 * len(tags), 16 * len(tags), 8)
    return bytes(head) + phdrs + b"".join(struct.pack("<qQ", t, v) for t, v in tags) + strings


class ClosureModel(unittest.TestCase):
    """Review of 111122d: order independence, finite RPATH cycles, $ORIGIN of the opened alias, absolute requests."""

    def setUp(self):
        self.top = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.top)
        self.roots = [self.top / n for n in ("r1", "r2", "r3")]
        for root in self.roots:
            root.mkdir()

    def lib(self, relative, **kw):
        path = self.top / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(tiny_elf(**kw))
        return path

    def build(self):
        return runtime_inventory.build([str(r) for r in self.roots], prefix="")

    def test_a_chain_member_is_accepted_whatever_the_order(self):
        for loader, member in (("r1/a_ext.so", "r1/libs/z_member.so"), ("r1/z_ext.so", "r1/libs/a_member.so")):
            with self.subTest(loader):
                shutil.rmtree(self.roots[0]); self.roots[0].mkdir()
                name = Path(member).name
                self.lib(loader, needed=[name], rpath="$ORIGIN/libs")
                self.lib(member, needed=["libdincharya-fixture-dep.so"])                 # no search path of its own
                self.lib("r1/libs/libdincharya-fixture-dep.so")
                self.build()

    def test_an_in_chain_refusal_is_never_suppressed_by_a_deferred_standalone_one(self):
        """One loader's RPATH reaches the member's dependency; a second loader (RUNPATH: nothing inherited) loads the
        same member, which then cannot resolve it. glibc fails that load, so the build must refuse in either order."""
        names = (("r1/a_good.so", "r1/m_bad.so", "r1/libs/z_member.so"), ("r1/z_good.so", "r1/b_bad.so", "r1/libs/a_member.so"))
        for good, bad, member in names:
            with self.subTest(member):
                shutil.rmtree(self.roots[0]); self.roots[0].mkdir()
                name = Path(member).name
                self.lib(good, needed=[name], rpath="$ORIGIN/libs")
                self.lib(bad, needed=[name], runpath="$ORIGIN/libs")
                self.lib(member, needed=["libdincharya-fixture-dep.so"])                 # no search path of its own
                self.lib("r1/libs/libdincharya-fixture-dep.so")
                with self.assertRaisesRegex(runtime_inventory.InventoryRefused,
                                            r"unresolved shared library dependency: libdincharya-fixture-dep\.so"):
                    self.build()

    def test_rpath_cycles_terminate(self):
        self.lib("r1/x/libdincharya-fixture-p.so", needed=["libdincharya-fixture-q.so"], rpath="$ORIGIN/../y:$ORIGIN/../x")
        self.lib("r1/y/libdincharya-fixture-q.so", needed=["libdincharya-fixture-p.so"], rpath="$ORIGIN/../x:$ORIGIN/../y")
        self.build()

    def test_origin_is_the_directory_of_the_opened_alias(self):
        self.lib("r1/ext.so", needed=["libdincharya-fixture-l.so"], runpath="$ORIGIN/a")       # RUNPATH: nothing is inherited
        self.lib("r1/b/libdincharya-fixture-l.so.1", needed=["libdincharya-fixture-m.so"], rpath="$ORIGIN")   # target directory has no fixture-m
        (self.top / "r1/a").mkdir()
        os.symlink("../b/libdincharya-fixture-l.so.1", self.top / "r1/a/libdincharya-fixture-l.so")
        self.lib("r1/a/libdincharya-fixture-m.so")                                         # glibc: $ORIGIN = r1/a (the alias)
        self.build()

    def test_an_absolute_request_outside_trusted_directories_is_refused(self):
        outside = self.lib("elsewhere/libdincharya-fixture-evil.so")
        self.lib("r1/ext.so", needed=[str(outside)])
        with self.assertRaisesRegex(runtime_inventory.InventoryRefused, "outside trusted directories"):
            self.build()

    def test_dotdot_after_a_symlink_follows_the_kernel_not_the_text(self):
        """Re-check of 27cf280: "$ORIGIN/jump/.." with jump -> elsewhere must search elsewhere/.., not $ORIGIN."""
        outside = self.top / "outside"
        (outside / "deep").mkdir(parents=True)
        self.lib("outside/libdincharya-fixture-m.so")                    # what the loader would open
        self.lib("r1/ext.so", needed=["libdincharya-fixture-m.so"], rpath="$ORIGIN/jump/..")
        os.symlink(outside / "deep", self.top / "r1/jump")
        self.lib("r1/libdincharya-fixture-m.so")                         # textual collapse would pick this
        with self.assertRaisesRegex(runtime_inventory.InventoryRefused, "outside trusted directories"):
            self.build()

    def test_verify_mode_closure_refuses_the_same_escapes(self):
        """verify() runs _closure(..., manifest pins, collect=False) over the verified entries: same search model."""
        self.lib("r1/ext.so", needed=["libdincharya-fixture-m.so"], rpath="$ORIGIN/jump/..")
        (self.top / "r1/jump").mkdir()
        self.lib("r1/libdincharya-fixture-m.so")
        manifest = self.build()                                           # jump is a directory: resolves in r1
        roots, entries = manifest["roots"], manifest["entries"]
        infos = runtime_inventory._infos(entries)
        runtime_inventory._closure(entries, roots, (), {}, infos, dict(manifest["system_libs"]), False)
        (self.top / "outside/deep").mkdir(parents=True)
        self.lib("outside/libdincharya-fixture-m.so")
        (self.top / "r1/jump").rmdir()
        os.symlink(self.top / "outside/deep", self.top / "r1/jump")        # same text, kernel now leaves the tree
        with self.assertRaisesRegex(runtime_inventory.InventoryRefused, "outside trusted directories"):
            runtime_inventory._closure(entries, roots, (), {}, infos, dict(manifest["system_libs"]), False)

    def test_a_system_library_symlink_leaving_the_trusted_directories_is_refused(self):
        system = self.top / "sys"
        system.mkdir()
        self.lib("elsewhere/libdincharya-fixture-s.so.1")
        os.symlink(self.top / "elsewhere/libdincharya-fixture-s.so.1", system / "libdincharya-fixture-s.so")
        self.lib("r1/ext.so", needed=["libdincharya-fixture-s.so"])
        with self.assertRaisesRegex(runtime_inventory.InventoryRefused, "outside trusted directories"):
            runtime_inventory.build([str(r) for r in self.roots], prefix="", system_dirs=(str(system),))

    def test_a_missing_component_before_dotdot_is_unreachable(self):
        """Re-check of 7ac67b4: "missing/.." is not traversable by the kernel, so it reaches nothing."""
        self.lib("r1/libdincharya-fixture-m.so")
        self.lib("r1/ext.so", needed=["libdincharya-fixture-m.so"], rpath="$ORIGIN/missing/..")
        with self.assertRaisesRegex(runtime_inventory.InventoryRefused, "unresolved shared library dependency"):
            self.build()
        target = self.top / "r1/libdincharya-fixture-m.so"
        info = dict(needed=[], rpath=[], runpath=[], interp=None)
        self.assertIsNone(runtime_inventory._lookup(f"{self.top}/r1/missing/../{target.name}", "/", info, (), {}))
        self.assertEqual(runtime_inventory._lookup(str(target), "/", info, (), {}), str(target))

    def test_a_regular_file_before_dotdot_is_unreachable(self):
        """Re-check of e7beedf: realpath collapses "file/.." although the kernel refuses it (ENOTDIR)."""
        self.lib("r1/libdincharya-fixture-m.so")
        (self.top / "r1/plain").write_text("not a directory")
        self.lib("r1/ext.so", needed=["libdincharya-fixture-m.so"], rpath="$ORIGIN/plain/..")
        with self.assertRaisesRegex(runtime_inventory.InventoryRefused, "unresolved shared library dependency"):
            self.build()
        info = dict(needed=[], rpath=[], runpath=[], interp=None)
        self.assertIsNone(runtime_inventory._lookup(f"{self.top}/r1/plain/../libdincharya-fixture-m.so", "/", info, (), {}))
        manifest_free = dict(needed=["libdincharya-fixture-m.so"], rpath=[f"{self.top}/r1/plain/.."], runpath=[],
                             interp=None)
        self.assertIsNone(runtime_inventory._lookup("libdincharya-fixture-m.so", "/", manifest_free, (), {}))
