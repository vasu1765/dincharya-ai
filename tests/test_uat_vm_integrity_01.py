"""VM-INTEGRITY-01: linker cache, dlopen scopes, hard links and loader environment (offline, temp trees)."""
import json
import os
from pathlib import Path
import struct
from unittest.mock import patch

from tests.test_uat_vm_h03_07 import Tree, elf, ld_cache
from tools.uat.isolated.vm_bootstrap_install import install as installer
from tools.uat.isolated.vm_bootstrap_install import runtime_inventory as inv


class Base(Tree):
    def refuse_text(self, text, **extra):
        with self.assertRaises(inv.InventoryRefused) as caught:
            self.verify(**extra)
        self.assertIn(text, str(caught.exception))

    def rebuild(self, **extra):
        with patch.object(inv, "REQUIRED_PREFIX", str(self.top)):
            self.manifest = inv.build([str(r) for r in self.roots.values()], system_dirs=(str(self.sys),),
                                      prefix=str(self.top), etc=self.etc, **extra)
        return self.manifest


class LinkerCache(Base):
    def test_integrity_manifest_is_version_2_and_old_version_refused(self):
        self.assertEqual(self.manifest["version"], 2)
        self.assertEqual(set(self.manifest["linker"]["files"]),
                         {"ld.so.cache", "ld.so.conf", "ld.so.conf.d/a.conf"})
        old = json.loads(json.dumps(self.manifest))
        old["version"] = 1
        with self.assertRaises(inv.InventoryRefused):
            inv.check_schema(old, prefix=str(self.top))
        v1 = {k: old[k] for k in ("version", "roots", "entries", "system_libs")}
        with self.assertRaises(inv.InventoryRefused):
            inv.check_schema(v1, prefix=str(self.top))
        path = self.top / "old.json"
        path.write_text(json.dumps(v1))
        with self.assertRaises(inv.InventoryRefused):
            inv.load(path, inv.file_sha256(path))

    def test_integrity_each_linker_file_change_addition_and_removal_refused(self):
        self.verify()
        for name, data in (("ld.so.cache", ld_cache([("libc.so.6", "/evil/libc.so.6")])),
                           ("ld.so.conf", b"/evil\n"), ("ld.so.conf.d/a.conf", b"/evil\n")):
            with self.subTest(name):
                original = (self.etc / name).read_bytes()
                self.write_etc(name, data)
                self.refuse_text("linker configuration differs")
                self.write_etc(name, original)
                self.verify()
        self.write_etc("ld.so.conf.d/zz.conf", b"/evil\n")
        self.refuse_text("missing or extra files")
        (self.etc / "ld.so.conf.d/zz.conf").unlink()
        (self.etc / "ld.so.conf.d/a.conf").unlink()
        self.refuse_text("missing or extra files")

    def test_integrity_preload_must_be_absent_even_if_empty(self):
        (self.etc / "ld.so.preload").write_text("")
        self.refuse_text("ld.so.preload present", preload=None)

    def test_integrity_unsafe_linker_files_refused(self):
        (self.etc / "ld.so.conf").chmod(0o664)
        self.refuse_text("differs")                      # mode drift
        manifest = self.rebuild()                          # owner pinned the unsafe mode
        self.refuse_text("unsafe", manifest=manifest)
        (self.etc / "ld.so.conf").chmod(0o644)
        os.link(self.etc / "ld.so.conf", self.top / "alias")
        self.refuse_text("differs")
        manifest = self.rebuild()
        self.refuse_text("unsafe", manifest=manifest)
        (self.top / "alias").unlink()
        (self.etc / "ld.so.conf.d/b.conf").symlink_to(self.etc / "ld.so.conf")
        with self.assertRaises(inv.InventoryRefused):
            self.rebuild()
        self.etc.chmod(0o777)
        self.refuse_text("directory is unsafe", manifest=self.manifest)
        self.etc.chmod(0o755)

    def test_integrity_missing_cache_refused_at_build_and_verify(self):
        (self.etc / "ld.so.cache").unlink()
        self.refuse_text("missing or extra")
        with self.assertRaises(inv.InventoryRefused):
            self.rebuild()

    def test_integrity_cache_parser_both_layouts_and_malformed(self):
        pairs = [("liba.so.1", "/lib/liba.so.1"), ("liba.so.1", "/usr/lib/liba.so.1"), ("libb.so", "/lib/libb.so")]
        expected = {"liba.so.1": ["/lib/liba.so.1", "/usr/lib/liba.so.1"], "libb.so": ["/lib/libb.so"]}
        self.assertEqual(inv.parse_ld_cache(ld_cache(pairs, legacy=True)), expected)
        self.assertEqual(inv.parse_ld_cache(ld_cache(pairs, legacy=False)), expected)
        good = ld_cache(pairs, legacy=False)
        for bad in (b"", b"x" * 64, good[:60], good[:-3] + b"\xff\xff\xff", b"ld.so-1.7.0" + b"\0" * 40):
            with self.subTest(bad=bad[:8]), self.assertRaises(inv.InventoryRefused):
                inv.parse_ld_cache(bad)
        huge = bytearray(good)
        struct.pack_into("<I", huge, 20, 2_000_000)
        with self.assertRaises(inv.InventoryRefused):
            inv.parse_ld_cache(bytes(huge))

    def test_integrity_cache_resolves_a_system_library_and_pins_it(self):
        (self.sys / "libz.so.1").write_bytes(b"zlib")
        (self.roots["pg17"] / "bin" / "psql").write_bytes(
            elf(needed=["libpq.so.5", "libc.so.6", "libz.so.1"], runpath="$ORIGIN/../lib"))
        (self.roots["pg17"] / "bin" / "psql").chmod(0o755)
        self.write_etc("ld.so.cache", ld_cache([("libc.so.6", str(self.sys / "libc.so.6")),
                                                ("libz.so.1", str(self.sys / "libz.so.1"))]))
        self.rebuild()
        self.assertIn("libz.so.1", self.manifest["system_libs"])
        self.verify()

    def test_integrity_cache_entry_outside_trusted_directories_refused(self):
        rogue = self.top / "rogue"
        rogue.mkdir(mode=0o755)
        (rogue / "libz.so.1").write_bytes(b"evil")
        (self.roots["pg17"] / "bin" / "psql").write_bytes(elf(needed=["libz.so.1"]))
        (self.roots["pg17"] / "bin" / "psql").chmod(0o755)
        self.write_etc("ld.so.cache", ld_cache([("libz.so.1", str(rogue / "libz.so.1"))]))
        with self.assertRaises(inv.InventoryRefused):
            self.rebuild()


class LoaderEnvironment(Base):
    def test_integrity_loader_environment_refused_in_process_and_service_manager(self):
        self.verify(env={"PATH": "/usr/bin", "HOME": "/root"})
        for key in ("LD_PRELOAD", "LD_LIBRARY_PATH", "LD_AUDIT", "GCONV_PATH", "LOCPATH", "PYTHONPATH"):
            with self.subTest(key):
                self.refuse_text("environment", env={key: "/x"})
        init = self.top / "init-environ"
        init.write_bytes(b"PATH=/usr/bin\0LD_LIBRARY_PATH=/x\0")
        self.refuse_text("service manager", init_environ=init)
        init.write_bytes(b"PATH=/usr/bin\0container=lxc\0")
        self.verify(init_environ=init)
        self.refuse_text("unreadable", init_environ=self.top)   # a directory: fail closed

    def test_integrity_default_environment_is_the_process_environment(self):
        kwargs = self.kwargs()
        del kwargs["env"]
        with patch.dict(os.environ, {"LD_PRELOAD": "/x"}):
            with self.assertRaises(inv.InventoryRefused):
                inv.verify(self.manifest, **kwargs)
        with patch.dict(os.environ, {}, clear=True):
            inv.verify(self.manifest, **kwargs)

    def test_integrity_unit_text_refuses_environment_and_shipped_units_are_clean(self):
        for text in ("[Service]\nEnvironment=LD_PRELOAD=/x\n", "[Service]\nEnvironment=A=B\n",
                     "[Service]\nEnvironmentFile=/etc/x\n", "[Service]\nPassEnvironment=A\n",
                     "[Service]\nExecStart=/usr/bin/env LD_PRELOAD=/x /bin/true\n"):
            with self.subTest(text), self.assertRaises(inv.InventoryRefused):
                inv.check_unit_text(text)
        for unit in installer.UNIT_NAMES:
            inv.check_unit_text((Path(installer.__file__).parent / unit).read_text())


class DynamicLoading(Base):
    def make_modules(self):
        lib_dynload = self.roots["python312"] / "lib" / "lib-dynload"
        lib_dynload.mkdir(mode=0o755)
        (lib_dynload / "_ssl.cpython-312-x86_64-linux-gnu.so").write_bytes(
            elf(needed=["libpq.so.5"], runpath="$ORIGIN/../../../pg17/lib"))
        (self.roots["pg17"] / "lib" / "postgresql").mkdir(mode=0o755)
        (self.roots["pg17"] / "lib" / "postgresql" / "plpgsql.so").write_bytes(
            elf(needed=["libc.so.6"], runpath="$ORIGIN/.."))
        (self.roots["pg17"] / "lib" / "postgresql" / "notes.txt").write_text("not loadable")
        (self.roots["venv"] / "lib" / "ext.abi3.so").write_bytes(b"not even elf")   # name only
        (self.roots["venv"] / "lib" / "bare-elf").write_bytes(elf(needed=["libc.so.6"]))
        for path in self.top.rglob("*"):
            if path.is_dir():
                path.chmod(0o755)
            elif path.is_file() and not path.is_symlink():
                path.chmod(0o755 if path.parent.name == "bin" else 0o644)
        self.rebuild()

    def test_integrity_loadable_objects_are_enumerated_and_resolved(self):
        self.make_modules()
        names = {Path(p).name for p in self.manifest["loadable"]}
        self.assertTrue({"libpq.so.5", "psql", "python3.12", "_ssl.cpython-312-x86_64-linux-gnu.so",
                         "plpgsql.so", "ext.abi3.so", "bare-elf"} <= names)
        self.assertNotIn("notes.txt", names)
        self.assertNotIn("site.py", names)
        self.verify()

    def test_integrity_unlisted_or_edited_loadable_set_refused(self):
        self.make_modules()
        manifest = json.loads(json.dumps(self.manifest))
        manifest["loadable"].remove(next(p for p in manifest["loadable"] if p.endswith("plpgsql.so")))
        self.refuse_text("loadable object set differs", manifest=manifest)
        planted = self.roots["pg17"] / "lib" / "postgresql" / "evil.so"
        planted.write_bytes(elf(needed=["libc.so.6"]))
        planted.chmod(0o644)
        self.refuse_text("missing or extra")
        planted.unlink()
        self.verify()

    def test_integrity_loadable_must_be_a_known_entry(self):
        manifest = json.loads(json.dumps(self.manifest))
        manifest["loadable"] = sorted(manifest["loadable"] + [str(self.roots["pg17"] / "lib" / "nope.so")])
        with self.assertRaises(inv.InventoryRefused):
            inv.check_schema(manifest, prefix=str(self.top))

    def test_integrity_dt_needed_closure_of_system_libraries_is_pinned(self):
        (self.sys / "libssl.so.3").write_bytes(elf(needed=["libcrypto.so.3", "libc.so.6"]))
        (self.sys / "libcrypto.so.3").write_bytes(b"crypto")
        (self.roots["pg17"] / "lib" / "libpq.so.5").write_bytes(elf(needed=["libssl.so.3", "libc.so.6"]))
        (self.roots["pg17"] / "lib" / "libpq.so.5").chmod(0o644)
        self.rebuild()
        self.assertEqual(set(self.manifest["system_libs"]), {"libc.so.6", "libssl.so.3", "libcrypto.so.3"})
        self.verify()
        (self.sys / "libcrypto.so.3").write_bytes(b"swapped")
        self.refuse_text("differs")
        (self.sys / "libcrypto.so.3").write_bytes(b"crypto")
        manifest = json.loads(json.dumps(self.manifest))
        del manifest["system_libs"]["libcrypto.so.3"]
        self.refuse_text("not pinned", manifest=manifest)

    def test_integrity_unresolvable_transitive_dependency_refused_at_build(self):
        (self.sys / "libssl.so.3").write_bytes(elf(needed=["libgone.so.1"]))
        (self.roots["pg17"] / "lib" / "libpq.so.5").write_bytes(elf(needed=["libssl.so.3"]))
        with self.assertRaises(inv.InventoryRefused):
            self.rebuild()

    def test_integrity_system_library_runpath_origin_resolves_and_rogue_origin_refused(self):
        (self.sys / "private").mkdir(mode=0o755)
        (self.sys / "private" / "libhelper.so.1").write_bytes(b"helper")
        (self.sys / "libssl.so.3").write_bytes(elf(needed=["libhelper.so.1"], runpath="$ORIGIN/private"))
        (self.roots["pg17"] / "lib" / "libpq.so.5").write_bytes(elf(needed=["libssl.so.3"]))
        with self.assertRaises(inv.InventoryRefused):      # private/ is not a trusted default directory
            self.rebuild()

    def test_integrity_link_to_out_of_root_file_is_pinned_by_hash(self):
        link = self.roots["venv"] / "bin" / "python-sys"
        link.symlink_to(self.sys / "libc.so.6")
        self.rebuild(link_extra=(str(self.sys),))
        self.assertIn(str(self.sys / "libc.so.6"), self.manifest["external"]["files"])
        self.verify(link_extra=(str(self.sys),))
        manifest = json.loads(json.dumps(self.manifest))
        del manifest["external"]["files"][str(self.sys / "libc.so.6")]
        self.refuse_text("not pinned", manifest=manifest, link_extra=(str(self.sys),))
        (self.sys / "libc.so.6").write_bytes(b"changed")
        self.refuse_text("differs", link_extra=(str(self.sys),))

    def test_integrity_nss_gconv_and_nsswitch_scopes_are_pinned(self):
        (self.sys / "gconv").mkdir(mode=0o755)
        (self.sys / "gconv" / "UTF-16.so").write_bytes(b"gconv")
        (self.sys / "gconv" / "gconv-modules.cache").write_bytes(b"cache")
        (self.sys / "libnss_files.so.2").write_bytes(b"nss")
        self.write_etc("nsswitch.conf", b"hosts: files\n")
        self.rebuild()
        files = {Path(p).name for p in self.manifest["external"]["files"]}
        self.assertEqual(files, {"UTF-16.so", "gconv-modules.cache", "libnss_files.so.2", "nsswitch.conf"})
        self.verify()
        for path, data, text in (
                (self.sys / "libnss_evil.so.2", b"x", "missing or extra"),
                (self.sys / "gconv" / "EVIL.so", b"x", "missing or extra"),
                (self.sys / "gconv" / "UTF-16.so", b"y", "differs"),
                (self.sys / "libnss_files.so.2", b"y", "differs"),
                (self.etc / "nsswitch.conf", b"hosts: dns\n", "differs")):
            with self.subTest(path=path.name):
                original = path.read_bytes() if path.exists() else None
                path.write_bytes(data)
                self.refuse_text(text)
                if original is None:
                    path.unlink()
                else:
                    path.write_bytes(original)
                self.verify()
        (self.sys / "gconv" / "UTF-16.so").unlink()
        self.refuse_text("missing")


class HardLinks(Base):
    def test_integrity_inode_and_link_count_are_recorded(self):
        target = self.roots["pg17"] / "lib" / "libpq.so.5"
        row = self.manifest["entries"][str(target)]
        info = target.stat()
        self.assertEqual((row["dev"], row["ino"], row["nlink"]), (info.st_dev, info.st_ino, 1))
        self.assertNotIn("ino", self.manifest["entries"][str(self.roots["pg17"] / "lib")])

    def test_integrity_hard_links_inside_the_roots_are_allowed(self):
        os.link(self.roots["pg17"] / "lib" / "libpq.so.5", self.roots["venv"] / "lib" / "libpq-copy.so")
        self.rebuild()
        self.assertEqual(self.manifest["entries"][str(self.roots["venv"] / "lib" / "libpq-copy.so")]["nlink"], 2)
        self.verify()

    def test_integrity_hard_link_outside_the_roots_refused(self):
        outside = self.top / "outside-alias"
        os.link(self.roots["pg17"] / "lib" / "libpq.so.5", outside)
        self.refuse_text("differs")                        # nlink changed after inventory
        self.rebuild()                                      # owner pins nlink 2 ...
        self.refuse_text("outside the inventoried roots")   # ... but the second link is not inventoried
        outside.unlink()
        self.refuse_text("differs")

    def test_integrity_hard_link_to_a_system_library_refused(self):
        self.verify()
        os.link(self.sys / "libc.so.6", self.top / "libc-alias")
        self.refuse_text("hard links")
        (self.top / "libc-alias").unlink()
        self.verify()

    def test_integrity_replaced_inode_is_refused(self):
        target = self.roots["venv"] / "lib" / "site.py"
        with open(target, "rb") as holder:               # keeps the old inode allocated
            data = holder.read()
            fresh = target.with_name("fresh")
            fresh.write_bytes(data)
            fresh.chmod(0o644)
            os.replace(fresh, target)
            self.assertNotEqual(target.stat().st_ino, self.manifest["entries"][str(target)]["ino"])
            self.refuse_text("differs")
