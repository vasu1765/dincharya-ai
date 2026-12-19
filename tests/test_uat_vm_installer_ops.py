"""Installer residual scan, residual removal and post-install readback against a fake root (no commands)."""
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from tools.uat.isolated.vm_bootstrap_install import install as installer

SYSID = 1234567890123456789
COPY = "a" * 32


def write(root, path, text="", mode=None):
    target = Path(root) / path.lstrip("/")
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        target.unlink()  # installed files are read-only; a test rewrite replaces them
    target.write_text(text)
    if mode is not None:
        target.chmod(mode)
    return target


def pg_control_bytes(sysid=SYSID, state=1, control_version=1700, catalog=202406281, crc_at=296, fill=0x5A):
    """Real pg_control layout: system identifier, versions, state, deterministic body, CRC-32C, zero padding."""
    body = bytearray(sysid.to_bytes(8, installer.sys.byteorder) + control_version.to_bytes(4, installer.sys.byteorder)
                     + catalog.to_bytes(4, installer.sys.byteorder) + state.to_bytes(4, installer.sys.byteorder))
    body += bytes((fill + i) % 251 + 1 for i in range(crc_at - len(body)))
    data = bytes(body) + installer.crc32c(bytes(body)).to_bytes(4, installer.sys.byteorder)
    return data + bytes(installer.PG_CONTROL_FILE_BYTES - len(data))


def cluster(root, path, sysid=SYSID, pid=False):
    write(root, path + "/PG_VERSION", "17\n")
    top = Path(root) / path.lstrip("/")
    for name in installer.CLUSTER_DIRECTORIES + ("base/1",):
        (top / name).mkdir(parents=True, exist_ok=True)
    for name in installer.CLUSTER_FILES:
        if name not in ("PG_VERSION", "global/pg_control"):
            write(root, path + "/" + name, "")
    (top / "global" / "pg_control").write_bytes(pg_control_bytes(sysid))
    if pid:
        write(root, path + "/postmaster.pid", f"{os.getpid()}\n")


def control_sha(root, path):
    return installer.hashlib.sha256((Path(root) / path.lstrip("/") / "global" / "pg_control").read_bytes()).hexdigest()


class Residual(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        write(self.root, "/etc/passwd", "root:x:0:0:r:/root:/bin/bash\npostgres:x:100:100::/nonexistent:/usr/sbin/nologin\n"
                                        "ubuntu:x:1000:1000::/home/ubuntu:/bin/bash\n")
        write(self.root, "/etc/shadow", "root:!:1:::::\npostgres:*:1:::::\nubuntu:!:1:::::\n")
        (self.root / "var/lib/dpkg/info").mkdir(parents=True)
        write(self.root, "/var/lib/dpkg/info/sudo.list", "/etc/sudoers.d/README\n")
        write(self.root, "/var/lib/dpkg/info/cron.list", "/etc/cron.d/e2scrub_all\n/etc/cron.d/.placeholder\n")
        write(self.root, "/etc/sudoers.d/README", "doc")
        write(self.root, "/etc/cron.d/e2scrub_all", "x")
        write(self.root, "/etc/cron.d/.placeholder", "x")

    def test_installer_residual_clean_base_reports_clean(self):
        report = installer.residual(self.root)
        self.assertTrue(report["clean"], report)

    def test_installer_residual_finds_clusters_and_credentials(self):
        cluster(self.root, "/var/lib/postgresql/17/main", pid=True)
        cluster(self.root, "/srv/old", sysid=42)
        write(self.root, "/etc/shadow", "root:$6$abc:1:::::\nubuntu:!:1:::::\nempty::1:::::\npostgres:*:1:::::\n")
        write(self.root, "/home/ubuntu/.ssh/authorized_keys", "ssh-ed25519 AAAA")
        write(self.root, "/etc/ssh/ssh_host_ed25519_key", "k")
        write(self.root, "/etc/sudoers.d/90-cloud-init-users", "ubuntu ALL=(ALL) NOPASSWD:ALL")
        write(self.root, "/etc/cron.d/custom", "* * * * * root x")
        write(self.root, "/etc/systemd/system/mine.timer", "[Timer]")
        write(self.root, "/var/spool/cron/crontabs/root", "x")
        report = installer.residual(self.root)
        self.assertFalse(report["clean"])
        found = {c["path"]: c for c in report["clusters"]}
        self.assertEqual(set(found), {"/var/lib/postgresql/17/main", "/srv/old"})
        self.assertEqual(found["/var/lib/postgresql/17/main"]["system_identifier"], str(SYSID))
        self.assertTrue(found["/var/lib/postgresql/17/main"]["pid_alive"])
        self.assertEqual(report["unlocked_accounts"], ["empty", "root"])
        self.assertEqual(report["authorized_keys"], ["/home/ubuntu/.ssh/authorized_keys"])
        self.assertEqual(report["ssh_host_keys"], ["/etc/ssh/ssh_host_ed25519_key"])
        self.assertEqual(report["sudoers_d"], ["/etc/sudoers.d/90-cloud-init-users"])
        self.assertEqual(report["scheduled_jobs"], ["/etc/cron.d/custom", "/etc/systemd/system/mine.timer",
                                                    "/var/spool/cron/crontabs/root"])
        json.dumps(report)

    def test_installer_residual_scan_does_not_write_or_execute(self):
        before = sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*"))
        with patch.object(installer.subprocess, "run") as run:
            installer.residual(self.root)
        run.assert_not_called()
        self.assertEqual(before, sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*")))


class RemoveResidual(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.cluster = self.root / "var/lib/postgresql/17/main"
        cluster(self.root, str(self.cluster.relative_to(self.root).as_posix()))
        self.control = control_sha(self.root, "/var/lib/postgresql/17/main")
        self.other = self.root / "srv/other"
        cluster(self.root, "/srv/other", sysid=77)
        self.marker = write(self.root, "/marker.json", json.dumps(
            {"copy_id": COPY, "runtime_sha256": installer.RUNTIME_SHA, "purpose": "disposable-build-copy"}), 0o600)
        self.mountinfo = write(self.root, "/mountinfo", "1 0 8:1 / / rw - ext4 /dev/vda1 rw\n")

    def remove(self, path=None, sysid=str(SYSID), copy_id=COPY, **kw):
        return installer.remove_residual(path or self.cluster, sysid, copy_id,
                                         kw.pop('control', self.control), require_root=False, marker=self.marker,
                                         owner=os.getuid(), guest_check=lambda: None, mountinfo=self.mountinfo, **kw)

    def test_installer_remove_residual_matching_identifier_removes_only_that_cluster(self):
        self.assertEqual(self.remove()["removed"], str(self.cluster))
        self.assertFalse(self.cluster.exists())
        self.assertTrue(self.other.exists())

    def test_installer_remove_residual_refusals_leave_cluster(self):
        (self.cluster / "postmaster.pid").write_text("1\n")
        for name, call in (("running", lambda: self.remove()),):
            with self.subTest(name), self.assertRaises(installer.Refused):
                call()
        (self.cluster / "postmaster.pid").unlink()
        for sysid in ("1234567890123456788", "abc", "", "12"):
            with self.subTest(sysid=sysid), self.assertRaises(installer.Refused):
                self.remove(sysid=sysid)
        link = self.root / "link"
        link.symlink_to(self.cluster)
        for path in (link, self.root / "missing", Path("relative/main"), Path("/etc"), Path("/proc/1")):
            with self.subTest(path=str(path)), self.assertRaises(installer.Refused):
                self.remove(path)
        (self.cluster / "global/pg_control").unlink()
        with self.assertRaises(installer.Refused):
            self.remove()
        self.assertTrue(self.cluster.exists())

    def test_installer_remove_residual_requires_root_by_default(self):
        with patch.object(installer.os, "geteuid", return_value=1000), self.assertRaises(installer.Refused):
            installer.remove_residual(self.cluster, str(SYSID), COPY, 'a' * 64)
        self.assertTrue(self.cluster.exists())


class Readback(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.uid = os.getuid()
        base = self.root / "opt/dincharya-uat"
        write(self.root, "/opt/dincharya-uat/bootstrap/tools/uat/isolated/vm_bootstrap.py", "x")
        units = {}
        for name in installer.UNIT_NAMES:
            data = (Path(installer.__file__).parent / name).read_text()
            write(self.root, f"/opt/dincharya-uat/bootstrap/tools/uat/isolated/vm_bootstrap_install/{name}", data)
            unit = write(self.root, f"/etc/systemd/system/{name}", data, 0o644)
            units[name] = installer.digest(unit)
        source = {p.relative_to(base / "bootstrap").as_posix(): installer.digest(p)
                  for p in (base / "bootstrap").rglob("*") if p.is_file()}
        manifest = write(self.root, "/opt/dincharya-uat/source-manifest.json", json.dumps(source), 0o444)
        inputs = write(self.root, "/opt/dincharya-uat/input-manifest.json",
                       json.dumps(source | {"tools/uat/isolated/timeshift.py": "c" * 64}), 0o444)
        inventory = write(self.root, "/opt/dincharya-uat/runtime-inventory.json", "{}", 0o444)
        record = {"status": "installed-not-executed", "runtime_sha256": installer.RUNTIME_SHA, "copy_id": "a" * 32,
                  "unit_sha256": units, "source_manifest_sha256": installer.digest(manifest),
                  "input_manifest_sha256": installer.digest(inputs), "runtime": {}, "python": "/opt/venv/bin/python",
                  "runtime_inventory_sha256": installer.digest(inventory),
                  "bootstrap_python": "/usr/bin/python3.12", "bootstrap_python_sha256": "e" * 64}
        write(self.root, "/opt/dincharya-uat/installation.json", json.dumps(record), 0o444)
        (base / "runtime-python").symlink_to("/opt/venv/bin/python")
        wants = self.root / "etc/systemd/system/multi-user.target.wants"
        wants.mkdir(parents=True)
        (wants / installer.UNIT_NAMES[1]).symlink_to(f"/etc/systemd/system/{installer.UNIT_NAMES[1]}")
        for name in installer.MASKS:
            (self.root / "etc/systemd/system" / name).symlink_to("/dev/null")
        write(self.root, "/proc/swaps", "Filename Type Size Used Priority\n")
        write(self.root, "/etc/fstab", "UUID=x / ext4 defaults 0 1\n# dincharya-uat disabled /swap none swap sw 0 0\n")
        write(self.root, "/etc/passwd", "root:x:0:0:r:/root:/bin/bash\npostgres:x:100:100::/nonexistent:/usr/sbin/nologin\n")
        write(self.root, "/etc/shadow", "root:!:1:::::\npostgres:*:1:::::\n")
        write(self.root, "/etc/default/grub.d/99-dincharya-uat.cfg", installer.GRUB_DROPIN)
        write(self.root, "/boot/grub/grub.cfg", "menuentry 'x' {\n  linux /vmlinuz root=/dev/vda1 ro no-kvmclock\n}\n")
        (self.root / "var/lib/dincharya-uat").mkdir(parents=True)
        (self.root / "mnt/dincharya-uat-input").mkdir(parents=True)
        (self.root / "var/lib/dpkg/info").mkdir(parents=True)
        self.verify, self.coverage = Mock(), Mock()
        loader = patch.object(installer.runtime_inventory, "load", side_effect=self.fake_load)
        self.enterContext(loader)

    def fake_load(self, path, pin):
        # Real hash pin semantics, schema validation is covered by the H03-07 tests.
        if installer.runtime_inventory.file_sha256(path) != pin:
            raise installer.runtime_inventory.InventoryRefused("hash differs")
        return {}

    def run_readback(self):
        return installer.readback(self.root, verify_runtime=self.verify, owner=self.uid, coverage=self.coverage,
                                  bootstrap_check=lambda: ("/usr/bin/python3.12", "e" * 64))

    def failed(self, result):
        return sorted(name for name, check in result["checks"].items() if not check["ok"])

    def test_installer_readback_clean_install_passes(self):
        result = self.run_readback()
        self.assertEqual(self.failed(result), [])
        self.assertTrue(result["ok"])
        self.verify.assert_called_once()

    def mutations(self):
        base = self.root
        return {
            "unit_hashes": lambda: (base / "etc/systemd/system" / installer.UNIT_NAMES[0]).write_text("tampered"),
            "unit_environment": lambda: (base / "etc/systemd/system" / installer.UNIT_NAMES[1]).write_text(
                "[Service]\nEnvironment=LD_PRELOAD=/x\n"),
            "enabled_state": lambda: (base / "etc/systemd/system/multi-user.target.wants" / installer.UNIT_NAMES[1]).unlink(),
            "masked_units": lambda: (base / "etc/systemd/system/ssh.service").unlink(),
            "swap": lambda: write(base, "/proc/swaps", "h\n/swap file 1 0 -2\n"),
            "ssh_keys_absent": lambda: write(base, "/etc/ssh/ssh_host_rsa_key", "k"),
            "passwords_locked": lambda: write(base, "/etc/shadow", "root:$6$x:1:::::\npostgres:*:1:::::\n"),
            "no_residual_clusters": lambda: cluster(base, "/var/lib/postgresql/17/main"),
            "no_foreign_sudoers_or_schedules": lambda: write(base, "/etc/sudoers.d/90-x", "x"),
            "grub_configuration": lambda: write(base, "/boot/grub/grub.cfg", "  linux /vmlinuz ro\n"),
            "empty_state_directories": lambda: write(base, "/var/lib/dincharya-uat/ready", "x"),
            "bootstrap_source_tree": lambda: write(base, "/opt/dincharya-uat/bootstrap/extra.py", "x"),
            "installation_record": lambda: write(base, "/opt/dincharya-uat/installation.json", "{}"),
        }

    def test_installer_readback_each_deviation_fails_its_check(self):
        for name in self.mutations():
            with self.subTest(name):
                self.setUp()
                self.mutations()[name]()
                result = self.run_readback()
                self.assertFalse(result["ok"])
                self.assertIn(name, self.failed(result))

    def test_installer_readback_runtime_inventory_failure_and_unpinned_swap_fstab(self):
        self.verify.side_effect = installer.runtime_inventory.InventoryRefused("changed")
        self.assertIn("runtime_inventory", self.failed(self.run_readback()))
        self.setUp()
        write(self.root, "/etc/fstab", "/swapfile none swap sw 0 0\n")
        self.assertIn("swap", self.failed(self.run_readback()))
        self.setUp()
        write(self.root, "/opt/dincharya-uat/runtime-inventory.json", "{\"x\":1}")
        self.assertIn("runtime_inventory", self.failed(self.run_readback()))

    def test_installer_readback_cli_exits_nonzero_on_deviation(self):
        with patch.object(installer, "readback", return_value={"ok": False, "checks": {}}), \
                patch("builtins.print"):
            self.assertEqual(installer.main(["readback"]), 1)
        with patch.object(installer, "readback", return_value={"ok": True, "checks": {}}), patch("builtins.print"):
            self.assertEqual(installer.main(["readback"]), 0)
