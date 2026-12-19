# Owner-only guest build-copy installer

Source package only. No guest build, VM access, boot, native acceptance or
privileged action has been performed. The owner must independently verify the
prepared runtime image SHA-256 `ca9989dc7db1ac09397a79e58d326ab616c205c89592053aec88761196fe80ab`,
create a new standalone disposable build copy, and establish that its boot is
networkless with only loopback. The original runtime and failed historical
copies remain untouched. The installer refuses an existing installation and
requires a root-owned mode-0600 `/etc/dincharya-uat-build-copy.json` in the
separately verified build guest. Its schema is:

```json
{"copy_id":"<32 lowercase hex characters>","runtime_sha256":"ca9989dc7db1ac09397a79e58d326ab616c205c89592053aec88761196fe80ab","purpose":"disposable-build-copy"}
```

This marker is an owner attestation, not an independent proof of image custody.
Provisioning execution and the VM clock acceptance remain separately gated.

Prepare two separate reviewed staging trees on the owner side, both containing
regular files only (no symlinks, aliases, private data or credentials). The
bootstrap tree is the complete reviewed source export containing the installer,
units and guest bootstrap. The input tree is the complete independently
reviewed commit export plus the required pinned public fixtures. For each tree
generate a manifest in a separate directory using the following owner-side
command. It produces a mapping of every relative POSIX file path to SHA-256 and
refuses links or nonregular files. Review both manifests against the source and
asset inventories and retain the actual manifest hashes with the release record.

```bash
python3 -B - "$reviewed_tree" "$separate_manifest" <<'PY'
import hashlib
import json
from pathlib import Path
import sys
root = Path(sys.argv[1]).resolve(strict=True)
output = Path(sys.argv[2]).resolve()
assert not output.is_relative_to(root)
entries = {}
for path in sorted(root.rglob("*")):
    assert not path.is_symlink()
    if path.is_dir():
        continue
    assert path.is_file() and path.stat().st_nlink == 1
    with path.open("rb") as handle:
        entries[path.relative_to(root).as_posix()] = hashlib.file_digest(handle, "sha256").hexdigest()
assert entries
with output.open("x") as handle:
    json.dump(entries, handle, sort_keys=True, separators=(",", ":"))
PY
sha256sum "$separate_manifest"
```

## Procedure (every privileged step is owner-run; nothing here is executed by tests)

All subcommands are `python3 -B install.py <mode>` from the reviewed source tree.
Stop at the first nonzero exit or unexpected output and follow the rollback section.

### 1. Runtime inventory (new, H03-07)

Before installation the owner supplies a runtime inventory for `/opt/python312`,
the prepared venv and `/opt/pg17`. Generate it in the verified build guest. This
executes nothing from the runtime trees. Review the JSON, then pin its SHA-256
with the release record:

```bash
python3 -B "$reviewed_source/tools/uat/isolated/vm_bootstrap_install/install.py" inventory \
  --root /opt/python312 --root "$prepared_venv" --root /opt/pg17 > "$inventory"
sha256sum "$inventory"
```

The inventory (schema version 2; version 1 files are refused) is a map of every path to type, uid/gid,
mode and, for files, SHA-256, size, `st_dev`, `st_ino` and `st_nlink`. It also pins:

- the SHA-256 of each system shared library that the ELF dependencies (PT_INTERP, DT_NEEDED,
  RPATH/RUNPATH with `$ORIGIN`, then the pinned `ld.so.cache`, then default directories) resolve to
  outside those trees, following the DT_NEEDED closure of each system library;
- the dynamic linker configuration: `/etc/ld.so.cache`, `/etc/ld.so.conf` and every
  `/etc/ld.so.conf.d/*` file (root-owned, not writable, one link); `/etc/ld.so.preload` must be absent;
- a `loadable` list of every ELF or `.so`-named object under the roots (Python extension modules,
  libpq, PostgreSQL pkglibdir and extension modules), and `external` pins for NSS modules
  (`libnss_*.so*` in the system library directories), the `gconv` directories, `/etc/nsswitch.conf`
  and any `/usr` link target used by a link inside the roots.

Generate the inventory in place on the sealed image: `st_ino` is compared exactly, so a restore that
renumbers inodes needs a new inventory. Verification (installer, readback and every boot) requires the
exact file set, root ownership, no group/world-writable or setuid/setgid entry, links confined to the
roots or pinned `/usr` targets, every dependency resolved inside the verified trees or to a pinned
system library, no hard link whose links are not all inside the roots, and no `LD_*`, `GCONV_PATH`,
`LOCPATH`, `NLSPATH`, `HOSTALIASES`, `RESOLV_HOST_CONF` or `PYTHON*` path variable in the verifying
process or in PID 1. The installer and readback also refuse any `Environment*=` line or `LD_` text in
the journey and ready units. See `docs/engineering/VM-INTEGRITY-01.md` for the residual list.

### 2. Pre-install residual scan and removal (read-only, then owner decision)

```bash
python3 -B install.py residual > residual.json   # clusters, unlocked passwords, keys, sudoers.d, cron/at/timers
```

`clean: true` is required before installation. A residual cluster is removed only by an
explicit owner decision, using the system identifier recorded in the v3 evidence:

```bash
python3 -B install.py remove-residual --cluster /path/to/cluster --system-id 1234567890123456789 --copy-id <32 hex> \
    --control-sha256 <control_sha256 from the residual scan>
```

It runs only inside the owner-authorized disposable build copy: the root-owned, mode 0600 marker
`/etc/dincharya-uat-build-copy.json` must carry exactly the supplied `--copy-id` (the same marker `install`
requires), the guest must be a QEMU/KVM VM with only `lo`. It refuses a symlinked or protected path, a
directory that is not a PostgreSQL 17 data directory (TC03-C V-6: `PG_VERSION` is `17`, the initdb directory and
file structure is present, `global/pg_control` is exactly 8192 bytes with a valid CRC-32C, pg_control version 1700,
a 17.x catalog version and a valid state, zero padding), a cluster with a `postmaster.pid`, any authenticated
system identifier that differs from the supplied value, a control file whose SHA-256 differs from the
`control_sha256` the read-only `residual` scan recorded for that cluster, any mount point (from `/proc/self/mountinfo`) at or below the cluster, and any entry
below it on another filesystem (checked before anything is deleted). Removal is descriptor based with
`O_NOFOLLOW`: symbolic links are unlinked, never followed. Re-run `residual` afterwards.

### 3. Install and hardening

After independent review and explicit owner approval of provisioning, invoke only inside the
root console of the verified build guest. The prepared runtime venv path is an explicit owner pin.
The inventory is verified completely BEFORE the interpreter is executed. The guest `postgres` identity
is dedicated to the isolated cluster; the host launcher identity `dincharya-vm-time` is separate.

```bash
python3 -B "$reviewed_source/tools/uat/isolated/vm_bootstrap_install/install.py" install \
  --copy-id "$verified_copy_id" \
  --source "$reviewed_source" \
  --source-manifest "$source_manifest" --source-manifest-sha256 "$source_manifest_sha256" \
  --input-manifest "$input_manifest" --input-manifest-sha256 "$input_manifest_sha256" \
  --runtime-inventory "$inventory" --runtime-inventory-sha256 "$inventory_sha256" \
  --python "$prepared_venv_python"
```

Expected stdout is one JSON object with status `installed-not-executed`, runtime, manifest and
inventory hashes, checked runtime versions, unit hashes and copy ID. The same record is
`/opt/dincharya-uat/installation.json`. Installation masks interaction, network/time/SSH agents and
default PostgreSQL/swap services, locks interactive credentials, removes guest SSH keys, disables
fstab swap and installs `no-kvmclock` in the guest GRUB configuration. The readiness unit (60 s)
re-verifies the pinned inventory at every boot before mounting inputs, then the journey unit (300 s)
runs; neither unit is started by the installer.

### 4. Readback (read-only; nonzero exit on any deviation)

```bash
python3 -B install.py readback > readback.json
```

Checks: installation record, unit hashes (installed and bootstrap copy), journey enabled and ready
not enabled directly, every mask pointing to `/dev/null`, no swap, no SSH host keys, `.ssh`
directories or authorized_keys, all passwords locked, no residual clusters, no foreign
sudoers.d/cron/at/timer entries, GRUB drop-in and every generated `linux` line with `no-kvmclock`,
empty state and input directories, the bootstrap tree against its source manifest, and the
runtime inventory re-verified from `installation.json`. Retain `readback.json` with the release record.

### 5. Sealing

1. `umount /mnt 2>/dev/null; systemctl poweroff` in the guest (the units have not run).
2. On the host, with the VM stopped: `qemu-img info --output=json IMAGE` must show format `qcow2`
   and no `backing-filename`/`full-backing-filename`; record `sha256sum IMAGE`.
3. Make the image root-owned and not writable by the launch account, with every parent root-owned
   and not group/world-writable, one hard link, so `timeshift.protected_artifact` accepts it
   (`chown root:root IMAGE; chmod 0644 IMAGE`; same for the input image).
4. Use the SHA-256 from step 2 as `--image-sha256` for `clock_qualification.py run` and the
   time-shift plan. The firmware (`-bios`, the reviewed SeaBIOS image) is likewise a root-owned, one-link,
   hash-pinned artifact (`--bios`, `--bios-sha256`). `clock_qualification.py run` always runs both phases
   (there is no `--phase`). Never boot the sealed image itself: every boot uses a fresh overlay.

### Rollback

On any installer failure, partial output, nonzero status, failed readback or missing qualification
evidence: quarantine the build copy; do not start or re-run its units or re-enter the installer, and
never modify the preserved runtime. Restore by creating a NEW owner-controlled copy from the
independently reverified original runtime under a new approved provisioning attempt (re-verify the
original image hash first). Do not delete historical failed image copies. A successful installation
is only a provisioning candidate; no future-date boot or native acceptance is authorized by it.

## TC03-C corrections (V-1 to V-7)

* Units start under the distribution interpreter (`/usr/bin/python3 -I -S -B .../runtime_gate.py <mode>`), never under
  `runtime-python`. The gate verifies the recorded bootstrap interpreter hash, the pinned source manifest, the full
  runtime inventory and its coverage, writes a one-shot attestation under `/run`, and only then `execve`s the runtime
  with a fixed environment. `failure-cleanup` zeroes the evidence without any runtime.
* Readback evaluates the effective systemd configuration: exactly one fragment in `/etc/systemd/system`, every
  drop-in in every search path (including prefix and type-wide directories), exact `ExecStart`/`ExecStopPost`, no
  `Environment*`, and (live, via `systemctl show`) the loaded fragment, drop-ins and commands.
* `no-kvmclock` is an exact kernel command line token (GRUB lines and the guest kernel log); the kernel log is
  bracketed by sequence 0 (`Linux version`) and a nonce-bound end sentinel written by the guest.
* See `docs/engineering/TC03-C-VM.md`.
