# TEST-INFRA-02-VM — Track B (VM testing infrastructure)

Checkpoint 19 December 2026, Sonnet implementation engineer, base `13238f5`, branch
`development/m2-tic02-vm`. Source and offline tests only. No VM, QEMU, KVM, PostgreSQL, Docker,
network, privileged command or host clock change was run. The prepared runtime pin
`ca9989dc7db1ac09397a79e58d326ab616c205c89592053aec88761196fe80ab` is untouched and nothing in this
package can modify the original image. `database/` and the migrations are unchanged.

## 1. Findings

| ID | Finding | Disposition | Tests (`tests/`) |
| --- | --- | --- | --- |
| H03-06 | A failed guest could leave acceptable evidence (kill after publish, no ExecStopPost, OnFailure poweroff giving exit 0). | Fixed. Evidence has a fourth frame, the completion seal (section 2). The host requires a self-exited QEMU (status 0) and a seal matching the report bytes, nonce and cluster witness. Cleanup zeroes report and seal. | `test_uat_vm_h03_06.py`: `test_h03_06_report_without_seal_refused`, `..._seal_binds_report_nonce_and_cluster`, `..._zeroed_seal_or_report_refused`, `..._qemu_not_self_exited_zero_refused_even_when_sealed`, `..._layout_regions_are_disjoint_and_fill_the_image`, `..._seal_written_only_after_stop_and_report_readback_then_poweroff`, `..._no_seal_when_stop_or_publish_fails`, `..._seal_failure_blocks_poweroff`, `..._poweroff_failure_invalidates_seal_and_report`, `..._invalidate_zeroes_report_and_seal...`, `..._backend_seal_reads_back_and_invalidates_on_mismatch`, `..._run_guests_requires_exit_before_sealed_read_and_keeps_no_partial_set`; `test_uat_vm_h03_08_09.py`: `test_h03_06_host_timeout_kills_qemu...`, `..._unconfirmed_exit_retains_owned_media`, `..._killed_or_nonzero_exit_is_refused_even_with_sealed_evidence`, `..._unsealed_evidence_refused` |
| H03-07 | `runtime_probe` executed the venv interpreter as root before verifying the trees. | Fixed. New `runtime_inventory.py` (stdlib ELF reader); installer verifies the SHA-pinned inventory before any runtime execution; `installation.json` pins it; the ready phase re-verifies it each boot within its 60 s budget before mount, PG tools or the child. | `test_uat_vm_h03_07.py` (17 tests, `test_h03_07_*`); gaps (ld.so.cache, dlopen, hard links, loader environment) closed by VM-INTEGRITY-01 (`docs/engineering/VM-INTEGRITY-01.md`, `test_uat_vm_integrity_01.py`, 24 tests) |
| H03-08 | Clock qualification was permissive (optional watchdog log, any non-kvm clocksource, no SQL clock). | Fixed. `check` requires exact `tsc` that is available, `constant_tsc` and `nonstop_tsc`, `0 < monotonic <= monotonic_end`, SQL/Python/realtime/RTC agreement, and a mandatory complete kernel log (records from sequence 0, contiguous, begins at `Linux version`, command line present, no watchdog/unstable/skew lines). The log argument can no longer be omitted. | `test_uat_vm_h03_08_09.py`: `test_h03_08_*` (clocksource, flags, monotonic, agreement, log completeness, watchdog, report digest, clock journey); `test_uat_vm_clock_qualification.py` updated to the new sample (protocol 2) |
| H03-09 | Qualification was not bound to an exact image, a tool-created overlay, or safe QEMU arguments. | Fixed. `clock_qualification.py run` verifies image and input SHA-256, requires `protected_artifact`, creates the overlay itself (never pre-existing), parses `qemu-img info --backing-chain` JSON, builds argv only from `[A-Za-z0-9_./-]` absolute normalized paths (no comma, control character, relative path or `..`), uses no shell, and removes only its own media after a verified exit. | `test_uat_vm_h03_08_09.py`: `test_h03_09_*` (argv, chain parsing, full run, hash mismatch, dirty inputs, wrong chain) |
| Installer | residual / remove-residual / readback / README. | Added (section 4). | `test_uat_vm_installer_ops.py` (10 tests, `test_installer_*`) |

## 2. Evidence layout and the seal (H03-06)

The 65,536-byte image is unchanged in size. Offsets: request 0, witness 4096, report 8192
(49,152 bytes, formerly 57,344), seal 61440 (4096). Codec users updated consistently:
`timeshift.record_report/seal_frame/record_seal/read_seal/read_sealed_evidence/read_phase_evidence`,
and `vm_bootstrap` (staged read, publish, seal, invalidate). Guest order:
`stop` (clean control-file state verified) -> `publish` (readback) -> `seal` (readback) -> `poweroff`.
A failure after the seal and before poweroff leaves truthful evidence of a completed journey.

Residual trust: the seal is guest-written. It defends against partial, stale and failed-journey evidence
rather than a compromised guest; the boundary is the sealed, hash-pinned image.

## 3. Automated clock qualification on the sealed image (no login)

A distinct launch frame `{"operation":"clock-qualification","phase","nonce","host_epoch"}` is handled
by the same sealed `vm_bootstrap` journey. It carries no input pins and runs no fixtures, migrations or
Adhika cases. The guest: fresh cluster, socket-only start, `clock_timestamp()` from the `postgres` database
(cluster identity checked against `pg_control_system()`), Python/realtime/RTC/monotonic/clocksource/CPU flags,
clean stop, the complete `/dev/kmsg` log (zlib+base64 inside the report), publish, seal, poweroff.

```bash
python3 -B -m tools.uat.isolated.clock_qualification run --qemu Q --qemu-img I \
  --image SEALED.img --image-sha256 H --input-image INPUT.raw --input-sha256 H --run-root EMPTY_PRIVATE_DIR
```

Under the launcher account and OD-09-style containment (`_check_host_boundary`), per phase and serially (out-of-horizon
then in-horizon, no retry): hash the image and input, require `protected_artifact`; `mkdir 0700` a phase directory; `qemu-img
create -f qcow2 -F qcow2 -b <abs image>`; verify the chain from `qemu-img info` JSON; create the zero 65,536-byte evidence
media; write the launch frame; record host (realtime, monotonic); start the 3-drive argv (same layout as `timeshift.qemu_argv`)
with the phase RTC base; wait within the 420 s phase cap and 900 s overall; require self-exit; read via
`read_sealed_evidence`; `validate_report`; `check` with host pairs and the measured boot time; remove only the owned directory
(identity-checked) after a verified exit, retain it on an unconfirmed exit. All qemu and qemu-img calls go through
`SubprocessRunner.tool/start`, injectable in tests. The attended `sample` (now with `--psql-socket`) and `check` remain.

Design deviation: the clock request needs the same pinned input image as the normal journey because the ready unit mounts and
verifies `/dev/vdb`; the host tool therefore takes `--input-image`/`--input-sha256`. A flaw in the adopted design was not found.

## 4. Installer, readback, seal and rollback

`install.py` is now `install | residual | remove-residual | readback | inventory`. `install` additionally requires
`--runtime-inventory` and `--runtime-inventory-sha256`. `residual` (read-only; parses `passwd`, `shadow`, dpkg lists and
`global/pg_control`, executes nothing) reports clusters (`PG_VERSION`, `postmaster.pid`, `pg_control` identifier), unlocked or
empty password accounts, authorized_keys and `.ssh`, SSH host keys, non-dpkg `sudoers.d` entries and non-dpkg cron/at/timer
files. `remove-residual` removes one stopped cluster whose control-file identifier equals the owner value. `readback` prints JSON
and exits nonzero on any failed check (list in the README). Procedure, sealing and rollback: `tools/uat/isolated/vm_bootstrap_install/README.md`.

## 5. Existing tests changed (contract, not weakened)

`test_uat_timeshift.py::test_raw_protocol_round_trip...` now also writes the seal (one added line); `test_uat_vm_bootstrap.py`
journey and ready call-order lists gain `seal` and `runtime`; `test_uat_vm_clock_qualification.py` fixtures follow the stricter
sample and the mandatory log.

## 6. Remaining native-only gates

Owner generation and review of the runtime inventory; independent hash of the build guest; the actual install, residual removal,
readback and sealing; the sealed image hash; native KVM/QEMU runs of `clock_qualification.py run` (TSC availability and watchdog
behavior on the real host); `ld.so.cache`, dlopen and hard-link coverage were formerly non-goals and are now in inventory schema version 2 (VM-INTEGRITY-01; native-only residuals listed there); integration with the OD-09
launcher and exact authorizations; independent review of this package. Acer remains under STOP.

## 7. Corrections

The independent review required changes (V-1 to V-7). They are specified and tested in
`docs/engineering/TEST-INFRA-02-VM-CORRECTIONS-01.md`. Contract changes to this document's text: the launch frames
carry a `binding` field and the seal a `request_sha256` field; `remove-residual` requires `--copy-id`; `readback`
adds `installed_manifests` and `runtime_python_link`; `installation.json` records `python`.
