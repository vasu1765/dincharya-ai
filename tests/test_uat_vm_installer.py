"""Mocked guest installer tests; no system commands are executed."""
import json
import stat
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from tools.uat.isolated.vm_bootstrap_install import install as installer


class InstallerTests(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "source"
        self.source.mkdir()
        self.file = self.source / "example.py"
        self.file.write_text("pass\n")
        self.manifest = self.root / "manifest.json"
        self.manifest.write_text(json.dumps({"example.py": installer.digest(self.file)}))

    def test_manifest_and_tree(self):
        value = installer.checked_manifest(self.manifest, installer.digest(self.manifest))
        installer.verify_tree(self.source, value)
        self.file.write_text("changed")
        with self.assertRaises(installer.Refused):
            installer.verify_tree(self.source, value)

    def test_manifest_hash_mismatch(self):
        with self.assertRaises(installer.Refused):
            installer.checked_manifest(self.manifest, "a" * 64)

    def test_manifest_duplicate_traversal_and_missing(self):
        for raw in ('{"../escape":"' + "a" * 64 + '"}',
                    '{"x":"' + "a" * 64 + '","x":"' + "a" * 64 + '"}'):
            self.manifest.write_text(raw)
            with self.assertRaises(installer.Refused):
                installer.checked_manifest(self.manifest, installer.digest(self.manifest))
        with self.assertRaises(installer.Refused):
            installer.verify_tree(self.source, {"absent": "a" * 64})

    def test_tree_rejects_symlink(self):
        (self.source / "alias").symlink_to(self.file)
        with self.assertRaises(installer.Refused):
            installer.verify_tree(self.source, {"example.py": installer.digest(self.file)})

    def test_build_marker_nonroot_and_wrong_copy(self):
        marker = self.root / "marker"
        marker.write_text("{}")
        marker.chmod(0o600)
        with patch.object(installer.os, "geteuid", return_value=1000), patch.object(installer, "run") as runner:
            with self.assertRaises(installer.Refused):
                installer.trusted_marker("a" * 32, marker)
            runner.assert_not_called()
        with patch.object(installer.os, "geteuid", return_value=0), patch.object(installer, "run") as runner:
            with self.assertRaises(installer.Refused):
                installer.trusted_marker("a" * 32, marker)
            runner.assert_not_called()

    def test_native_command_failure_sanitized(self):
        with patch.object(installer.subprocess, "run", side_effect=installer.subprocess.TimeoutExpired("command", 30)):
            with self.assertRaisesRegex(installer.Refused, "^guest command failed: command$"):
                installer.run(["command"])

    def test_units_exact_order_deadline_and_no_reentry(self):
        artifacts = Path(installer.__file__).parent
        ready = (artifacts / installer.UNIT_NAMES[0]).read_text()
        journey = (artifacts / installer.UNIT_NAMES[1]).read_text()
        self.assertIn("TimeoutStartSec=60", ready)
        self.assertIn("TimeoutStartSec=300", journey)
        self.assertIn("Requires=dincharya-uat-ready.service", journey)
        self.assertIn("After=dincharya-uat-ready.service", journey)
        self.assertIn("runtime_gate.py failure-cleanup", journey)
        for unit, command in ((ready, "ready"), (journey, "journey")):
            self.assertIn("OnFailure=poweroff.target", unit)
            self.assertIn("Before=", unit)
            self.assertIn("Restart=no", unit)
            self.assertIn("KillMode=control-group", unit)
            self.assertIn("NoNewPrivileges=yes", unit)
            self.assertIn("ExecStart=/usr/bin/python3 -I -S -B ", unit)  # trusted bootstrap, never the runtime
            self.assertNotIn("runtime-python", unit)
            self.assertIn("runtime_gate.py " + command, unit)

    def test_source_input_mismatch_stops_before_runtime_probe(self):
        source = {"tools/uat/isolated/vm_bootstrap.py": "a" * 64}
        inputs = {"tools/uat/isolated/vm_bootstrap.py": "b" * 64,
                  "tools/uat/isolated/timeshift.py": "c" * 64}
        args = SimpleNamespace(copy_id="a" * 32, source_manifest=self.manifest,
                               source_manifest_sha256="a" * 64, input_manifest=self.manifest,
                               input_manifest_sha256="b" * 64, source=self.source, python=Path("/opt/python"))
        with (patch.object(installer, "trusted_marker"),
              patch.object(installer, "checked_manifest", side_effect=[source, inputs]),
              patch.object(installer, "verify_tree"), patch.object(installer, "runtime_probe") as runtime):
            with self.assertRaisesRegex(installer.Refused, "manifest differs"):
                installer.install(args)
        runtime.assert_not_called()

    def test_install_stops_before_mutation_on_bootstrap_pin_failure(self):
        args = SimpleNamespace(copy_id="a" * 32, source_manifest=self.manifest,
                               source_manifest_sha256=installer.digest(self.manifest),
                               input_manifest=self.manifest, input_manifest_sha256=installer.digest(self.manifest),
                               source=self.source, python=Path("/opt/python"))
        with patch.object(installer, "trusted_marker"), patch.object(installer, "runtime_probe") as runtime, \
             patch.object(installer, "ROOT", self.root / "destination"):
            with self.assertRaises(installer.Refused):
                installer.install(args)
            runtime.assert_not_called()
            self.assertFalse((self.root / "destination").exists())


class PostgresTree(TestCase):
    def setUp(self):
        self.top = Path(self.enterContext(TemporaryDirectory())).resolve() / "pg17"
        (self.top / "bin").mkdir(parents=True, mode=0o755)
        self.top.chmod(0o755)
        self.binary = self.top / "bin" / "pg_controldata"
        self.binary.write_text("#!/bin/sh\n")
        self.binary.chmod(0o755)
        self.uid = installer.os.getuid()
        # Precondition, not a weakened check: root_owned_tree requires every ancestor to be owned by root or the
        # tree owner and not writable by others (root-owned sticky directories excepted). Under a user-namespace
        # uid mapping the temporary directory's ancestors can belong to an unmapped uid, in which case ancestor
        # ownership cannot be established and the outcome of these tests would be vacuous: skip, explicitly.
        for ancestor in self.top.parents:
            info = ancestor.stat()
            established = info.st_uid in (0, self.uid) and (not info.st_mode & 0o022 or
                                                            (info.st_uid == 0 and info.st_mode & stat.S_ISVTX))
            if not established:
                self.skipTest(f"ancestor ownership cannot be established here: {ancestor} is uid {info.st_uid}, "
                              f"mode {oct(info.st_mode & 0o7777)}")

    def test_owned_unwritable_tree_accepted(self):
        installer.root_owned_tree(self.top, owner=self.uid)

    def test_writable_setuid_or_escaping_entries_refused(self):
        for mode in (0o775, 0o757, 0o4755, 0o2755):
            self.binary.chmod(mode)
            with self.subTest(mode=oct(mode)), self.assertRaises(installer.Refused):
                installer.root_owned_tree(self.top, owner=self.uid)
        self.binary.chmod(0o755)
        (self.top / "bin" / "escape").symlink_to("/etc")
        with self.assertRaises(installer.Refused):
            installer.root_owned_tree(self.top, owner=self.uid)

    def test_foreign_owner_refused(self):
        with self.assertRaises(installer.Refused):
            installer.root_owned_tree(self.top, owner=self.uid + 1)
