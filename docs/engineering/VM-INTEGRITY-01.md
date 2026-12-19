# VM-INTEGRITY-01 — runtime inventory gaps from H03-07

Source and offline tests only (temp trees, crafted ELF files, fake `ld.so.cache` bytes). Base `99118c6`, branch
`development/m2-tic02-vm-integrity`. No VM, native execution, privileged command or image change. The prepared runtime
image, migrations and product code are untouched. Files: `tools/uat/isolated/vm_bootstrap_install/runtime_inventory.py`
(schema version 2), `install.py` (unit-environment checks), `README.md`, `tests/test_uat_vm_integrity_01.py` (24 tests),
adjusted fixtures in `tests/test_uat_vm_h03_07.py` and one added readback mutation in `tests/test_uat_vm_installer_ops.py`.

## Closed

| Gap (TEST-INFRA-02-VM H03-07) | Closure |
| --- | --- |
| Dynamic linker cache | `linker.files` pins `/etc/ld.so.cache`, `ld.so.conf` and every `ld.so.conf.d/*` (SHA-256, root owner, not group/world-writable, `st_nlink` 1, regular files only; extra or missing files refused). `/etc/ld.so.preload` must be absent (an empty file is refused). `ld.so.cache` is parsed (legacy+new layout) and used in glibc order (RPATH, RUNPATH, cache, defaults); a cache hit outside the trusted system directories is refused. Verified by `inventory`, `install` (before any runtime execution), `readback` and each boot readiness check. |
| `LD_*` environment | `verify` refuses `LD_*`, `GCONV_PATH`, `LOCPATH`, `NLSPATH`, `HOSTALIASES`, `RESOLV_HOST_CONF`, `PYTHONPATH/HOME/STARTUP/USERBASE/PLATLIBDIR/EXECUTABLE` in the verifying process and in `/proc/1/environ` (unreadable means refuse). Installer and readback refuse any `Environment`, `EnvironmentFile`, `PassEnvironment`, `UnsetEnvironment` line or `LD_` text in the two units (new readback check `unit_environment`). |
| Dynamically loaded libraries | `loadable` lists every ELF file and every `.so`-named file or link under the roots (Python extension modules in `lib-dynload` and site-packages, libpq, PostgreSQL pkglibdir/extension modules); the set must match exactly. The DT_NEEDED/PT_INTERP closure is now followed transitively through each pinned system library (with `$ORIGIN`, RPATH/RUNPATH, cache). `external` pins NSS modules (`libnss_*.so*` per system lib directory, exact membership), the `gconv` directories (recursive, exact membership), `/etc/nsswitch.conf`, and the targets of links that leave the roots for `/usr`. |
| Hard links outside the runtime root | Each file records `st_dev`, `st_ino`, `st_nlink`. `st_ino`/`st_nlink` are compared exactly. A file with `st_nlink` > 1 is accepted only when the count of inventoried paths sharing its `(st_dev, st_ino)` equals `st_nlink` (every link is inside the roots; the complete root scan is the bounded scan). Pinned system libraries, linker files and external pins must have `st_nlink` 1. |
| Schema | `version` 2 with new keys `linker`, `loadable`, `external`; version 1 inventories are refused by `check_schema` and `load`. Regenerate with `install.py inventory` on the sealed image (inodes are pinned). |

## Native-only or unenumerable residual

- `dlopen` by an absolute path or computed name from code that is inside the roots cannot be enumerated statically; it
  is bounded by the roots being exact and root-owned. Libraries elsewhere that code opens by absolute path are covered only
  if they are system libraries in the DT_NEEDED closure or in the NSS/gconv/link-target pins.
- Other glibc dlopen users: `libidn`, `libcrypt`/PAM modules, the `iconv` module loader beyond `gconv`, locale archives
  (`/usr/lib/locale`), and OpenSSL engines/providers (`/usr/lib/x86_64-linux-gnu/ossl-modules`, `engines-*`) are not pinned;
  extend `external.scopes` (owner-reviewed) if the journey is shown to load them.
- The cache is parsed but its hwcap/flags selection among duplicate entries is approximated (first existing entry);
  every cache-resolved path must still sit in a trusted system directory and is hash-pinned.
- Verification reads files by path after hashing (TOCTOU) and trusts the running kernel; a compromised root or
  kernel is outside scope. `st_dev` is recorded and used for hard-link grouping only, not compared across boots.
- Behavior on the real Debian image (inode stability across restore, `nlink` of real system libraries, a gconv or nsswitch
  layout that differs from the assumed one) is unverified; first native `inventory`, `install` dry review and `readback` are
  owner-run gates. No native execution was performed here.
