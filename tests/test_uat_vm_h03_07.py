"""H03-07: prepared runtime integrity is verified before any runtime binary executes."""
import json
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, call, patch

from tools.uat.isolated import vm_bootstrap as vm
from tools.uat.isolated.vm_bootstrap_install import install as installer
from tools.uat.isolated.vm_bootstrap_install import runtime_inventory as inv


def elf(needed=(), runpath=None, rpath=None, interp=None):
    """Minimal ELF64 LE image with PT_LOAD, PT_DYNAMIC, optional PT_INTERP."""
    strings, offsets = b"\0", {}

    def add(text):
        nonlocal strings
        offsets[text] = len(strings)
        strings += text.encode() + b"\0"
        return offsets[text]
    dyn = [(inv.DT_NEEDED, add(n)) for n in needed]
    if runpath is not None:
        dyn.append((inv.DT_RUNPATH, add(runpath)))
    if rpath is not None:
        dyn.append((inv.DT_RPATH, add(rpath)))
    interp_bytes = interp.encode() + b"\0" if interp else b""
    phnum = 2 + bool(interp)
    base = 64 + 56 * phnum
    interp_off = base
    dyn_off = interp_off + len(interp_bytes)
    dyn_size = 16 * (len(dyn) + 2)
    str_off = dyn_off + dyn_size
    dyn.append((inv.DT_STRTAB, str_off))  # vaddr == file offset in the single PT_LOAD
    dyn.append((inv.DT_NULL, 0))
    total = str_off + len(strings)
    head = bytearray(64)
    head[:6] = b"\x7fELF\x02\x01"
    struct.pack_into("<Q", head, 0x20, 64)
    struct.pack_into("<HH", head, 0x36, 56, phnum)
    phdrs = struct.pack("<IIQQQQQQ", inv.PT_LOAD, 5, 0, 0, 0, total, total, 4096)
    phdrs += struct.pack("<IIQQQQQQ", inv.PT_DYNAMIC, 6, dyn_off, dyn_off, dyn_off, dyn_size, dyn_size, 8)
    if interp:
        phdrs += struct.pack("<IIQQQQQQ", inv.PT_INTERP, 4, interp_off, interp_off, interp_off,
                             len(interp_bytes), len(interp_bytes), 1)
    body = b"".join(struct.pack("<qQ", t, v) for t, v in dyn)
    return bytes(head) + phdrs + interp_bytes + body + strings


def ld_cache(entries, legacy=True):
    """Fake glibc ld.so.cache bytes: optional legacy header followed by the new format."""
    strings, offsets = b"", {}
    for text in sorted({t for pair in entries for t in pair}):
        offsets[text] = len(strings)
        strings += text.encode() + b"\0"
    base = 48 + 24 * len(entries)
    new = inv.CACHE_NEW + struct.pack("<II", len(entries), len(strings)) + b"\0" * 20
    new += b"".join(struct.pack("<iIIIQ", 1, base + offsets[k], base + offsets[v], 0, 0) for k, v in entries)
    new += strings
    if not legacy:
        return new
    old = inv.CACHE_OLD + b"\0" + struct.pack("<I", 0)
    return old + b"\0" * (-len(old) % 8) + new


class Tree(TestCase):
    def setUp(self):
        self.top = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.top.chmod(0o755)
        self.sys = self.top / "sys"
        self.sys.mkdir(mode=0o755)
        (self.sys / "libc.so.6").write_bytes(b"system libc")
        self.roots = {}
        for name in ("python312", "venv", "pg17"):
            root = self.top / name
            (root / "bin").mkdir(parents=True, mode=0o755)
            (root / "lib").mkdir(mode=0o755)
            root.chmod(0o755)
            self.roots[name] = root
        (self.roots["pg17"] / "lib" / "libpq.so.5").write_bytes(elf(needed=["libc.so.6"]))
        (self.roots["pg17"] / "bin" / "psql").write_bytes(elf(needed=["libpq.so.5", "libc.so.6"],
                                                             runpath="$ORIGIN/../lib"))
        (self.roots["python312"] / "bin" / "python3.12").write_bytes(elf(needed=["libc.so.6"]))
        (self.roots["venv"] / "bin" / "python").symlink_to(self.roots["python312"] / "bin" / "python3.12")
        (self.roots["venv"] / "lib" / "site.py").write_text("pass\n")
        for path in self.top.rglob("*"):
            if path.is_file() and not path.is_symlink():
                path.chmod(0o755 if path.parent.name == "bin" else 0o644)
        self.owner = os.getuid()
        self.etc = self.top / "etc"
        (self.etc / "ld.so.conf.d").mkdir(parents=True, mode=0o755)
        self.etc.chmod(0o755)
        self.write_etc("ld.so.cache", ld_cache([("libc.so.6", str(self.sys / "libc.so.6"))]))
        self.write_etc("ld.so.conf", b"include /etc/ld.so.conf.d/*.conf\n")
        self.write_etc("ld.so.conf.d/a.conf", (str(self.sys) + "\n").encode())
        self.manifest = self.build()

    def write_etc(self, name, data):
        path = self.etc / name
        path.write_bytes(data)
        path.chmod(0o644)
        return path

    def build(self):
        with patch.object(inv, "REQUIRED_PREFIX", str(self.top)):
            return inv.build([str(r) for r in self.roots.values()], system_dirs=(str(self.sys),),
                             prefix=str(self.top), etc=self.etc)

    def kwargs(self):
        return dict(system_dirs=(str(self.sys),), owner=self.owner, prefix=str(self.top), ancestors=False,
                    link_extra=("/usr",), preload=self.etc / "ld.so.preload", etc=self.etc, env={},
                    init_environ=self.top / "no-init-environ")

    def verify(self, manifest=None, **extra):
        return inv.verify(manifest or self.manifest, **(self.kwargs() | extra))

    def refused(self, manifest=None, **extra):
        with self.assertRaises(inv.InventoryRefused):
            self.verify(manifest, **extra)


class InventoryVerification(Tree):
    def test_h03_07_complete_clean_inventory_verifies_and_pins_system_libs(self):
        summary = self.verify()
        self.assertEqual(self.manifest["system_libs"], {"libc.so.6": inv.file_sha256(self.sys / "libc.so.6")})
        self.assertGreater(summary["entries"], 8)

    def test_h03_07_tampered_missing_and_extra_files_refused(self):
        target = self.roots["venv"] / "lib" / "site.py"
        target.write_text("tampered\n")
        self.refused()
        target.write_text("pass\n")
        self.verify()
        extra = self.roots["pg17"] / "lib" / "extra.so"
        extra.write_text("x")
        self.refused()
        extra.unlink()
        (self.roots["pg17"] / "lib" / "libpq.so.5").unlink()
        self.refused()

    def test_h03_07_writable_setuid_owner_and_special_files_refused(self):
        path = self.roots["pg17"] / "bin" / "psql"
        for mode in (0o775, 0o757, 0o4755, 0o2755):
            path.chmod(mode)
            with self.subTest(mode=oct(mode)):
                self.refused(self.build())  # an owner who pinned an unsafe tree is still refused
        path.chmod(0o755)
        self.verify()
        self.assertRaises(inv.InventoryRefused, inv.verify, self.manifest,
                          **(self.kwargs() | {"owner": self.owner + 1}))

    def test_h03_07_links_must_stay_in_verified_roots(self):
        link = self.roots["venv"] / "bin" / "escape"
        link.symlink_to("/etc/passwd")
        self.refused(self.build())
        link.unlink()
        link.symlink_to(self.top / "sys" / "libc.so.6")
        self.refused(self.build())

    def test_h03_07_ld_so_preload_and_unsafe_ancestors_refused(self):
        preload = self.top / "preload"
        preload.write_text("/evil.so\n")
        self.refused(preload=preload)
        preload.write_text("")  # an empty file is still refused: it must be absent
        self.refused(preload=preload)
        self.top.chmod(0o777)
        self.refused(ancestors=True)
        self.top.chmod(0o755)

    def test_h03_07_deadline_is_enforced(self):
        self.refused(deadline=0.0)

    def test_h03_07_inventory_load_requires_exact_sha256_and_unique_keys(self):
        path = self.top / "inventory.json"
        path.write_text(json.dumps(self.manifest))
        with patch.object(inv, "REQUIRED_PREFIX", str(self.top)):
            with patch.object(inv, "check_schema", return_value=self.manifest):
                self.assertEqual(inv.load(path, inv.file_sha256(path)), self.manifest)
            with self.assertRaises(inv.InventoryRefused):
                inv.load(path, "a" * 64)
            path.write_text('{"version":2,"version":2}')
            with self.assertRaises(inv.InventoryRefused):
                inv.load(path, inv.file_sha256(path))


class SharedLibraryResolution(Tree):
    def test_h03_07_elf_reader_parses_needed_runpath_and_interp(self):
        path = self.top / "probe"
        path.write_bytes(elf(needed=["liba.so", "libb.so"], runpath="$ORIGIN/../lib:/x", interp="/lib64/ld.so"))
        self.assertEqual(inv.parse_elf(path), {"interp": "/lib64/ld.so", "needed": ["liba.so", "libb.so"],
                                               "rpath": [], "runpath": ["$ORIGIN/../lib", "/x"]})
        path.write_bytes(b"#!/bin/sh\n")
        self.assertIsNone(inv.parse_elf(path))

    def test_h03_07_missing_dependency_is_refused(self):
        (self.roots["pg17"] / "bin" / "broken").write_bytes(elf(needed=["libmissing.so.1"]))
        (self.roots["pg17"] / "bin" / "broken").chmod(0o755)
        with self.assertRaises(inv.InventoryRefused):
            self.build()

    def test_h03_07_modified_or_unpinned_system_library_refused(self):
        (self.sys / "libc.so.6").write_bytes(b"replaced libc")
        self.refused()
        (self.sys / "libc.so.6").write_bytes(b"system libc")
        self.verify()
        manifest = json.loads(json.dumps(self.manifest))
        manifest["system_libs"] = {}
        self.refused(manifest)

    def test_h03_07_library_planted_ahead_of_the_verified_tree_is_refused(self):
        # RPATH first: a library found in an unverified directory must never be accepted.
        rogue = self.top / "rogue"
        rogue.mkdir(mode=0o755)
        (rogue / "libpq.so.5").write_bytes(b"x")
        (self.roots["pg17"] / "bin" / "psql").write_bytes(
            elf(needed=["libpq.so.5", "libc.so.6"], rpath=str(rogue)))
        (self.roots["pg17"] / "bin" / "psql").chmod(0o755)
        with self.assertRaises(inv.InventoryRefused):
            self.build()

    def test_h03_07_unsupported_dynamic_string_token_refused(self):
        (self.roots["pg17"] / "bin" / "psql").write_bytes(elf(needed=["libc.so.6"], runpath="/lib/$LIB"))
        (self.roots["pg17"] / "bin" / "psql").chmod(0o755)
        with self.assertRaises(inv.InventoryRefused):
            self.build()


class InstallerOrdering(TestCase):
    def test_h03_07_runtime_probe_verifies_inventory_before_executing_anything(self):
        interpreter = Path("/opt/venv/bin/python")
        manifest = {"stub": True}
        with patch.object(installer.runtime_inventory, "verify", side_effect=installer.runtime_inventory.InventoryRefused("tampered")) as verify, \
                patch.object(installer, "run") as run:
            with self.assertRaises(installer.Refused):
                installer.runtime_probe(interpreter, manifest)
        verify.assert_called_once()
        run.assert_not_called()

    def test_h03_07_probe_runs_only_after_successful_verification(self):
        calls = Mock()
        interpreter = Mock(spec=Path)
        with patch.object(installer.runtime_inventory, "verify", calls.verify), \
                patch.object(installer, "run", calls.run) as run, patch.object(installer, "_interpreter_checks"), \
                patch.object(installer, "root_owned_tree"), patch.object(installer.runtime_inventory, "check_coverage"):
            run.side_effect = [json.dumps({"python": [3, 12, 3], "psycopg_impl": "binary",
                                           "packages": installer.WHEELS}), "postgres (PostgreSQL) 17.11"]
            installer.runtime_probe(interpreter, {"stub": True})
        self.assertEqual(calls.mock_calls[0], call.verify({"stub": True}))
        self.assertEqual([c[0] for c in calls.mock_calls], ["verify", "run", "run"])

    def test_h03_07_install_requires_pinned_inventory_before_probe(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source"
            (source / "tools/uat/isolated/vm_bootstrap_install").mkdir(parents=True)
            names = {"tools/uat/isolated/vm_bootstrap.py": b"a", "tools/uat/isolated/timeshift.py": b"b",
                     "tools/uat/isolated/vm_bootstrap_install/install.py": Path(installer.__file__).read_bytes()}
            for name, data in names.items():
                (source / name).write_bytes(data)
            manifest = {name: installer.digest(source / name) for name in names}
            path = root / "m.json"
            path.write_text(json.dumps(manifest))
            args = SimpleNamespace(copy_id="a" * 32, source=source, source_manifest=path,
                                   source_manifest_sha256=installer.digest(path), input_manifest=path,
                                   input_manifest_sha256=installer.digest(path), python=Path("/opt/p"),
                                   runtime_inventory=root / "none.json", runtime_inventory_sha256="a" * 64)
            with patch.object(installer, "trusted_marker"), patch.object(installer, "runtime_probe") as probe, \
                    patch.object(installer, "ROOT", root / "dest"):
                with self.assertRaises(installer.Refused):
                    installer.install(args)
            probe.assert_not_called()
            self.assertFalse((root / "dest").exists())


class BootVerification(TestCase):
    def test_h03_07_ready_verifies_runtime_before_mount_and_inputs(self):
        backend = Mock(spec=vm.GuestBackend)
        vm.ready(backend)
        self.assertEqual([c[0] for c in backend.mock_calls],
                         ["begin", "boundary", "claim_ready", "source", "runtime", "mount", "inputs", "ready_complete"])

    def test_h03_07_backend_runtime_requires_the_gate_attestation_and_never_verifies_itself(self):
        # TC03-C V-2: the runtime interpreter does not verify the runtime; the trusted gate did, and attested it.
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            pin = "a" * 64
            (root / "installation.json").write_text(json.dumps({"runtime_inventory_sha256": pin}))
            boot = root / "boot_id"
            boot.write_text("boot-1\n")
            attestation = root / "dincharya-uat-gate-ready.json"
            backend = vm.GuestBackend()
            backend.begin(60)
            with patch.object(vm, "INSTALL", root), patch.object(vm, "GATE_RUN", root), patch.object(vm, "BOOT_ID", boot):
                with self.assertRaises(vm.BootstrapBlocked):  # no attestation: the gate did not run
                    backend.runtime()
                good = {"mode": "ready", "runtime_inventory_sha256": pin, "boot_id": "boot-1"}
                for bad in (good | {"mode": "journey"}, good | {"runtime_inventory_sha256": "b" * 64},
                            good | {"boot_id": "boot-0"}, good | {"extra": 1}):
                    attestation.write_text(json.dumps(bad))
                    with self.subTest(bad=bad), self.assertRaises(vm.BootstrapBlocked):
                        backend.runtime()
                attestation.write_text(json.dumps(good))
                backend.runtime()
        self.assertFalse(hasattr(vm, "runtime_inventory"))  # the verifier is not even importable by the runtime side
