# FINAL-01 · Disposable clock and Adhika acceptance

## Evidence and host

Use the retained Debian 12.9 v3 runtime at `/var/lib/dincharya-vm-build/auto-20261214T214420Z-e033e9f0/runtime.qcow2`, SHA-256
`ca9989dc7db1ac09397a79e58d326ab616c205c89592053aec88761196fe80ab`. The [runtime checkpoint](M2-VM-BOOTSTRAP-01.md#runtime-checkpoint)
records the guest smoke test. Its prepared Python environment is
`/opt/dincharya-timeshift-venv/bin/python`. On 24 December this checkout could
read the retained build record, but the host denied access to the prepared image
and the account lacked read/write access to the installed host KVM device. QEMU and qemu-img are installed. No privileged build,
sealed-image verification, QEMU boot, native cluster or acceptance result was
obtained here. Keep the original and quarantined copies in place.

Host preflight confirmed `/dev/kvm` is installed and restricted to root and the kvm group.
The existing service account owns group access to the build directory. This session cannot
read the runtime or provision its authorized independent copy. The sealed media and boot
approvals must be derived on that host. Use `c1dc089dfda69fa9d248b2bbe5935b20f79e1b8a` as FINAL.

## One build operation

The one-copy provision scope is approved in [the owner packet](FINAL-01-GRANTS.md). Check the
recorded runtime bytes with `sha256sum -c runtime-copy.sha256` from the retained
v3 evidence directory. Stop on any discrepancy. Use `qemu-img convert -O qcow2 "$RUNTIME" "$NEW_COPY"`
with a new unused path on the approved filesystem. Prepare the [disposable
marker and two manifests](../../tools/uat/isolated/vm_bootstrap_install/README.md)
on this standalone build copy and on the staging disk respectively. Use the
clean reviewed source export for `source/`, place `source.json` and
`input.json` alongside it, and attach that ext4 disk as read-only virtio
`/dev/vdb`. Build the separate raw ext4 acceptance input from the reviewed
source and public fixtures covered by `input.json`.

Stage the checked-in `tools/uat/isolated/vm_bootstrap_install/provision-guest.sh`
as a temporary root-only boot job on the marked copy. The existing offline
builder can invoke this once through a systemd oneshot before login with the
three literal reviewed values substituted for the shell variables below.

```sh
/bin/sh /run/provision-guest.sh "$COPY_ID" "$SOURCE_MANIFEST_SHA256" "$INPUT_MANIFEST_SHA256"
```

The job inventories the existing Python, PostgreSQL and venv trees, validates
runtime versions and dependencies, installs and checks the services, unmounts
staging, and powers off on success. Capture its JSON output, require
`readback.ok=true` and verify guest-initiated poweroff. A failed scan or
readback blocks sealing. Retain the disposable copy for inspection. Follow the
[residual procedure](../../tools/uat/isolated/vm_bootstrap_install/README.md)
only for an identified test cluster on the build copy. Remove temporary
build-only jobs offline before sealing. Check for a standalone qcow2 base
with `qemu-img info --output=json --backing-chain "$NEW_COPY"`. Pin the
sealed copy and raw input with `sha256sum` after all changes.

## Attended automation on the qualified host

Use the [existing service boundary](../../tools/uat/isolated/NATIVE-TIMESHIFT.md)
under `dincharya-vm-time` with KVM access, loopback only, a clean root-owned
checkout and protected media. Keep the private persistent grant directory
outside the empty mode-0700 run root. Set `UAT_ISOLATED_CONSUMED_DIR` to that
directory across all invocations. Supply `MEDIA` as an absolute path to JSON
with string fields `qemu_binary`, `qemu_version`, `qemu_img`, `bios`, `bios_sha256`,
`guest_image`, `guest_image_sha256`, `input_image`, `input_image_sha256`, `run_root`.
Use the actual version for both tools and the sealed image for `guest_image`.
Set `FINAL` to the full reviewed commit. Run from that checkout.

```sh
vm() {
    python3 -B -m tools.uat.isolated.vm_qualification "$1" --candidate "$FINAL" --media "$MEDIA"
}
vm plans
```

The probe renders both exact digests in one owner packet. After approval
supply the two values separately as `CLOCK_GRANT` and `ADHIKA_GRANT`. Stop
on any failure. Each execution consumes its own single-use approval before boot.

```sh
set -e
UAT_ISOLATED_ALLOW=disposable-only UAT_ISOLATED_PLAN_SHA256="$CLOCK_GRANT" vm clock
vm plan
UAT_ISOLATED_ALLOW=disposable-only UAT_ISOLATED_PLAN_SHA256="$ADHIKA_GRANT" vm run
```

The clock run boots normal UTC, July 2030 and August 2031 in order. Require
unique PostgreSQL clusters, a two-second SQL, Python, RTC and realtime spread,
stable TSC, no watchdog warnings, no host time jump, guest shutdown and empty
scratch. Acceptance rechecks the qualified media and starts two new guests.
Require bind, horizon refusal, ordinary mismatch and a positive 25 August 2031
09:00 IST occurrence with exactly one 08:45 reminder. Keep the returned
records and cleanup result. On any uncertain process exit retain its disposable
media until the dedicated service confirms termination. Each boot uses an
isolated overlay and guest RTC. Production horizon and host time stay fixed.

## Offline regression

`python3 -B scripts/run-tests.py -q -p 'test_uat_vm_final.py'` passed six tests,
including a fake QMP peer, serial boots, empty run root, wrong grant, replay,
clock skew, and installer refusal. The broader socket-based peer tests need
a host permitting local Unix sockets. No offline result qualifies real KVM.
