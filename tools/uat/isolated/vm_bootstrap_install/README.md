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

After independent review and explicit owner approval of provisioning, invoke
only inside the root console of the verified build guest, with the two
manifest files and trusted reviewed bootstrap source available. The prepared
runtime venv path is an explicit owner pin because the recorded smoke evidence
does not identify its path. The installer validates the CPython, wheel and
PostgreSQL pins rather than rebuilding the base. The guest's `postgres` system
identity is dedicated to the isolated cluster. The host launcher identity
`dincharya-vm-time` is separate. Its explicit mapping to the generic
`dincharya-uat-vm` runbook identity and all host artifact ownership, parent
permissions and exact execution authorization must be independently reviewed
and applied by the external owner launcher.

```bash
python3 -B "$reviewed_source/tools/uat/isolated/vm_bootstrap_install/install.py" \
  --copy-id "$verified_copy_id" \
  --source "$reviewed_source" \
  --source-manifest "$source_manifest" --source-manifest-sha256 "$source_manifest_sha256" \
  --input-manifest "$input_manifest" --input-manifest-sha256 "$input_manifest_sha256" \
  --python "$prepared_venv_python"
```

Expected stdout is one JSON object with status `installed-not-executed`,
runtime/manifest hashes, checked runtime versions, unit hashes and copy ID.
The same record is installed at `/opt/dincharya-uat/installation.json`.
Review unit and installed source hashes. The readiness unit has a 60-second
deadline and the journey unit a 300-second deadline; failure orders poweroff.
Neither unit is started by the installer. The units deliberately share the guest mount namespace for the readiness input mount. Their capability bounding set excludes clock-setting authority. The installer masks interaction,
network/time/SSH agents and default PostgreSQL/swap services, locks interactive
credentials, removes guest SSH keys, disables fstab swap and installs
`no-kvmclock` in the guest GRUB configuration. It refuses unexplained residual
database directories, and the boot readiness checks remain authoritative.
Verify no unexplained smoke clusters or guest credentials remain before sealing.
The owner retains the complete Debian signed package index and runtime build
provenance, wheel hashes, clock watchdog investigation and sealed image hash.
Those independently verified records cannot be reconstructed from this source.

Rollback on any installer failure, partial output, nonzero status or missing
qualification evidence: quarantine the new build copy; do not start or re-run
its units, reenter the installer, or modify the preserved runtime. Restore by
creating a new owner-controlled copy from the independently reverified original
runtime under a new approved provisioning attempt. Do not delete historical
failed image copies. A successful installation is only a provisioning candidate;
no actual future-date boot or native acceptance is authorized by it.
