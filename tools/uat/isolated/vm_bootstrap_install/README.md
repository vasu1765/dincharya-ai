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

The inventory is a map of every path to type, uid/gid, mode and SHA-256, plus
the SHA-256 of each system shared library that the ELF dependencies (PT_INTERP,
DT_NEEDED, RPATH/RUNPATH with `$ORIGIN`) resolve to outside those trees. Verification (installer
and every boot) requires the exact file set, root ownership, no group/world-writable or
setuid/setgid entry, links confined to the roots or `/usr`, every dependency resolved inside
the verified trees or to a pinned system library, and no `/etc/ld.so.preload`. It does not model
`ld.so.cache`, `dlopen` without DT_NEEDED or hard-link aliases outside the roots.

### 2. Pre-install residual scan and removal (read-only, then owner decision)

```bash
python3 -B install.py residual > residual.json   # clusters, unlocked passwords, keys, sudoers.d, cron/at/timers
```

`clean: true` is required before installation. A residual cluster is removed only by an
explicit owner decision, using the system identifier recorded in the v3 evidence:

```bash
python3 -B install.py remove-residual --cluster /path/to/cluster --system-id 1234567890123456789
```

It refuses a symlinked or protected path, a directory that is not a cluster, a cluster with a
`postmaster.pid` and any control-file identifier that differs from the supplied value. Re-run
`residual` afterwards.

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
   time-shift plan. Never boot the sealed image itself: every boot uses a fresh overlay.

### Rollback

On any installer failure, partial output, nonzero status, failed readback or missing qualification
evidence: quarantine the build copy; do not start or re-run its units or re-enter the installer, and
never modify the preserved runtime. Restore by creating a NEW owner-controlled copy from the
independently reverified original runtime under a new approved provisioning attempt (re-verify the
original image hash first). Do not delete historical failed image copies. A successful installation
is only a provisioning candidate; no future-date boot or native acceptance is authorized by it.
