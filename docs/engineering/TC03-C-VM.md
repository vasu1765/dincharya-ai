# TC03-C-VM: mandatory VM corrections (V-1 to V-7)

Branch `development/m2-vm-corr2`, base `9bf3a88` (TEST-INFRA-02-VM-CORRECTIONS-01). Source and offline tests only: no
VM boot, installation, sudo, QEMU, KVM, PostgreSQL or residual deletion on the real system; the prepared runtime image is
untouched. V-5 (distinct phase cluster identities) was ACCEPTED by the independent review and is unchanged (its code
and tests are byte-identical; only test fixtures were adapted to the new argv and log contracts).

VM review allocation consumed; this package is prepared for the Project Director's disposition, not an automatic review.

## Method and evidence

Each defect was reproduced against `9bf3a88` with a counterexample script that uses only the base API
(`probe_base.py`, run in a detached worktree of `9bf3a88`). Verbatim output:

```
V-1 exit status 0 alone is the witness (a guest reset/triple fault under -no-reboot also exits 0): ACCEPTED (defect reproduced) 
V-1 canonical argv has no QMP shutdown channel: ACCEPTED (defect reproduced) 
V-2 ready unit starts under runtime-python, which then verifies its own runtime: ACCEPTED (defect reproduced) 
V-2 GuestBackend.runtime verifies in-process under the runtime interpreter: ACCEPTED (defect reproduced) 
V-3(a) kernel log lacking no-kvmclock: ACCEPTED (defect reproduced) records=30
V-3 control: full log with the watchdog warning -> refused (correct)
V-3(b) truncated log that omitted the later watchdog warning: ACCEPTED (defect reproduced) records=30
V-3 grub readback substring match ('xno-kvmclock'): ACCEPTED (defect reproduced) 
V-4 clock run accepts one phase alone: ACCEPTED (defect reproduced) phases=['in-horizon']
V-4 final record omits material artifact hashes: ACCEPTED (defect reproduced) keys=['clocksource', 'elapsed_from_rtc_base', 'host_drift_seconds', 'host_separation_days', 'kernel_records', 'phase', 'qualified', 'spread_seconds', 'system_identifier', 'watchdog_lines']
V-4 media digests omit the firmware/BIOS: ACCEPTED (defect reproduced) 
V-6 control file is 72 bytes: 8-byte id + zeros, no CRC, no version
V-6 8-byte identifier file (garbage tail, wrong version, no structure) authorises removal: ACCEPTED (defect reproduced) {'removed': '/tmp/tmpr8ixjbig/var/lib/postgresql/17/main', 'system_identifier': '1234567890123456789'}
V-7 baseline ok = True
V-7 drop-in replacing ExecStart + LD_PRELOAD: ACCEPTED (defect reproduced) ok=True
```

The regression tests are in `tests/test_uat_vm_tc03c.py` (47 tests) and import the corrected API, so on `9bf3a88` the
module fails at import (`ImportError`/missing `qmp_witness`, `runtime_gate`, `qualification_verdict`...); the
counterexamples above are the base-behaviour reproduction. Contract changes to older tests (not weakened): fixtures gain
the firmware file, the per-phase QMP double (`tests/qmp_fake.py`: a real unix-socket QMP server for the clock driver, a
record stub where QEMU is a Mock), the end sentinel and `nonce` in kernel logs, real pg_control bytes and cluster
structure, real unit text and the new record fields. One test moved: `test_v2_ready_phase_runs_the_coverage_check` is
replaced by the gate tests (coverage now runs in the gate). `test_h03_07_backend_runtime_refuses_hash_or_tree_mismatch`
is replaced by an attestation test that also asserts the runtime side no longer imports the verifier.

Regression commands (venv `$HOME/venvs/m2-context-safe`):

* `python -B -m unittest discover -s tests -p 'test_uat_vm*.py'` : 211 tests OK (165 before, minus 1 replaced, plus 47)
* `... -p 'test_uat_timeshift.py'` : 21 OK
* full suite `unittest discover -s tests` : 1737 tests OK, 10 skipped (1691 before + 46 net)
* `python3 scripts/check-safe-source.py <changed files>` : see the commit message

## V-1 QMP shutdown evidence

* Reviewer finding: a successful QEMU exit and a sealed report do not independently establish a successful guest
  shutdown.
* Reproduced: `witness_exit` accepted a bare exit status 0 (reset, triple fault under `-no-reboot` and `poweroff` all
  exit 0); the canonical argv had no QMP channel.
* Corrected: new `qmp_witness.py`. Canonical argv (`timeshift.qemu_argv`, `clock_qualification.sealed_qemu_argv`, and
  therefore `validate_argv`/approval) adds `-qmp unix:<phase dir>/qmp.sock,server=on,wait=off` after `-monitor none`
  (path under 100 bytes). The host connects after `Popen`, binds the connection to the QEMU pid with `SO_PEERCRED`,
  negotiates `qmp_capabilities`, and requires `query-block` to list exactly the overlay (rw), input (ro) and evidence (rw)
  files. A reader thread records events until QEMU closes the socket. `verify_shutdown` accepts exactly one
  `SHUTDOWN` with `data == {"guest": true, "reason": "guest-shutdown"}` (strict types) and refuses `RESET`, a
  `guest-reset` shutdown (reboot/triple fault), host-initiated quit, `GUEST_PANICKED`, `STOP`, duplicates, extra keys,
  any other event, a connection lost without shutdown, oversized or malformed streams. `witness_exit` now requires the
  QMP record (pid equals `process.pid`, drives equal the canonical drives, one shutdown) in addition to wait status 0,
  poll 0 and the evidence fingerprint; both host drivers (`run_guests`, clock `run`) use it and close the socket in
  `finally`. Only `SHUTDOWN` and `RTC_CHANGE` events are tolerated.
* Tests: `V1QmpShutdownEvidence` (real unix-socket QMP server), `V1ClockRunQmp`.
* Native boundary: real QEMU event stream and reasons (a triple fault may be reported as `guest-reset`; any unlisted
  event kind is refused, which is deliberately strict and unmeasured), socket creation timing and `SO_PEERCRED` under the
  service sandbox are untested natively. The attended serial variant `clock_qualification.qemu_argv` is a manual
  console aid and is not a qualification path.

## V-2 Trusted bootstrap before the runtime

* Reviewer finding: the guest executed its runtime Python before inventory verification.
* Reproduced: both units used `ExecStart=/opt/dincharya-uat/runtime-python ...`; `GuestBackend.runtime` called
  `runtime_inventory.verify` inside that interpreter.
* Corrected: new `vm_bootstrap_install/runtime_gate.py` (stdlib only). Units start
  `/usr/bin/python3 -I -S -B .../runtime_gate.py ready|journey` and `ExecStopPost=... failure-cleanup`. The gate: checks
  the running interpreter against the installation record (`bootstrap_python` resolved path and
  `bootstrap_python_sha256`, recorded at install after root-owned/unwritable checks of every ancestor); checks itself and
  `runtime_inventory.py` against the pinned source manifest; verifies the whole inventory (entries, dependencies, loader
  files, dlopen scopes, hard links) and `check_coverage` for the interpreter and PostgreSQL tools; writes a one-shot
  `/run/dincharya-uat-gate-<mode>.json` (O_EXCL; inventory pin and boot id); then `execve`s the runtime with a fixed
  environment (no `LD_*`, no `PYTHON*`). `failure-cleanup` zeroes the report and seal regions of `/dev/vdc` itself.
  `GuestBackend.runtime` now only requires that attestation and no longer imports the verifier.
* Tests: `V2TrustedBootstrap` (gate order, inventory/coverage failure never execs, interpreter/gate/module pins,
  fixed environment, once per boot, cleanup, unit texts), `BootVerification`, `V2Coverage`.
* Native boundary and honest limit: the distribution Python and its libraries are trusted by hash of the interpreter
  binary only (the gate cannot verify the libraries it itself loads; `-I -S` minimises them). The reviewer's remaining
  concerns about computed dlopen paths, PAM, locale and OpenSSL providers are covered only as far as the existing inventory
  v2 scopes cover them; whether native startup loads anything outside them is unmeasured until a native run.

## V-3 Exact no-kvmclock and bounded kernel log

* Reviewer finding: probes accepted (a) a log lacking the no-kvmclock command-line evidence and (b) a truncated log that
  omitted a later watchdog warning. The earlier watchdog warnings remain refused, never suppressed.
* Reproduced: both accepted (above), and the GRUB readback accepted `xno-kvmclock` by substring.
* Corrected: `analyze_kernel_log(text, phase, nonce)` requires exactly one `Command line:` record whose whitespace
  tokens contain `no-kvmclock` exactly once and no `clocksource=` other than `tsc`; sequence numbers contiguous from 0
  with a `Linux version` first record and non-decreasing timestamps; the LAST record is the guest-written sentinel
  `dincharya-uat: kmsg-end phase=<phase> nonce=<nonce>` (written to `/dev/kmsg` by `collect_kernel_log`, read up to and
  including it), unique and bound to this phase and nonce; the clocksource switch history may not mention `kvm-clock`
  and must end on `tsc`. `check(..., nonce=)` requires the nonce (attended CLI `--nonce`). Readback requires the exact
  token once on every generated `linux` line.
* Tests: `V3KernelLogEvidence`, plus the adapted `V3StrictClockFields` and ClockRules.
* Native boundary: actual `/dev/kmsg` read semantics (record boundaries, a sentinel race with later messages), the
  real kernel's `Command line:` record format and the clocksource switch messages on the Acer kernel are unmeasured.

## V-4 Complete hashes, mandatory two phases

* Reviewer finding: final evidence omits material artifact hashes and the CLI permits individual phase runs.
* Reproduced: `run(phases=['in-horizon'])` returned one qualified record; the record had no artifact hashes and the
  digests had no firmware.
* Corrected: `Provisioning` gains `bios`/`bios_sha256`; probe/`run` require a root-owned, one-link, pinned firmware
  file; the canonical argv passes `-bios <path>`; `media_digests` covers QEMU, qemu-img, firmware, image and input;
  `phase_binding` also covers the overlay hash and the hash of the all-zero evidence medium (`ensure_blank_evidence`
  before the request is written); `run_guests` checks the plan's QEMU and qemu-img hashes against the artifacts it
  hashes. Every result carries `artifacts`, `overlay_sha256`, `evidence_blank_sha256`, `binding`, `shutdown` and
  `qmp_events` (`artifact_record`). `clock_qualification.run` accepts only the exact phase list (the `--phase` option is
  gone) and `qualification_verdict` refuses a single, missing, reordered, unqualified, cluster-repeating, hash-incomplete
  or shutdown-less result; `run_guests` requires both phases in order (`require_two_phases`).
* Tests: `V4CompleteHashesAndTwoPhases`, adapted V4 and `AutomatedRun`.
* Native boundary: other ROM images QEMU may load from its data directory (for example `kvmvapic.bin`) are not
  separately hashed; the reviewed SeaBIOS image and `-bios` path with this QEMU build are unmeasured natively.

## V-6 Genuine PostgreSQL cluster before residual removal

* Reviewer finding: an eight-byte system identifier alone does not establish a genuine, intended cluster.
* Reproduced: a 72-byte file (identifier plus filler, no CRC, no version) in a directory without the initdb structure
  authorised removal.
* Corrected: `parse_pg_control` validates exactly 8192 bytes, a CRC-32C (Castagnoli, check value 0xE3069283) matching the
  bytes before it at a single aligned offset with only zero padding after, `pg_control_version` 1700, a 17.x catalog
  version and a valid state. `check_cluster_structure` requires `PG_VERSION` `17`, the initdb directories and config
  files and `base/1`. `remove_residual` additionally takes `--control-sha256`: the digest of the control file that the
  read-only `residual` scan recorded (`clusters[].control`), so removal is bound to the owner-recorded cluster state as
  well as the identifier. `residual` reports `system_identifier` only from an authenticated control file.
* Tests: `V6GenuineCluster` (real-format bytes with correct CRC; each corruption refused), adapted fixtures.
* Native boundary: the CRC offset is found as the single aligned offset with a valid CRC and zero tail (the struct size
  is not hard-coded) and the catalog range 202406000-202412999 is an assumption; both must be confirmed against a real PG
  17.11 `pg_control` natively before relying on the scan. No real removal was performed.

## V-7 Effective systemd configuration

* Reviewer finding: a synthetic drop-in replacing ExecStart and setting LD_PRELOAD still produced `ok=True`.
* Reproduced: above (`ok=True`).
* Corrected: `effective_unit` requires exactly one fragment, in `/etc/systemd/system` (a copy in any other search
  directory, including `system.control`, `transient` and `/run`, refuses), merges the fragment and every drop-in from all
  13 search paths and the unit, prefix and type-wide drop-in directories in systemd order (empty assignment resets list
  keys). `check_effective_unit` requires the exact reviewed `ExecStart` (and `ExecStopPost` for the journey unit), no
  `ExecStartPre/Post/Stop/Reload/Condition`, no `Environment`, `EnvironmentFile`, `PassEnvironment`,
  `UnsetEnvironment`, no `LD_`, and no effective change relative to the fragment except the distribution's
  `TimeoutAbortSec`. `check_show` validates the live manager (`systemctl show`: fragment, no drop-ins, empty
  environment, argv); readback runs it natively through `systemctl_show`. The installer checks the unit source command
  before copying. Readback also verifies the recorded bootstrap interpreter.
* Tests: `V7EffectiveSystemdConfiguration` (drop-in trees in every location, shadow fragments, edited ExecStart with
  matching hashes, environment keys, the harmless distribution drop-in, `systemctl show` text).
* Native boundary: `systemctl show` output format and the distribution drop-in set on the real guest are unmeasured.

## Other

* Ancestor-ownership test: `PostgresTree` (`test_uat_vm_installer.py`) now states its precondition and skips, with the
  offending ancestor in the reason, only when the temporary directory's ancestor ownership cannot be established (for
  example an unmapped uid in a user namespace); `root_owned_tree` itself is unchanged.
* Installation record gains `bootstrap_python` and `bootstrap_python_sha256`; the owner procedure must add
  `--control-sha256` to `remove-residual`, `--bios/--bios-sha256` to the clock run and `bios`/`bios_sha256` to
  provisioning. (Coordinator note: `TEST-INFRA-COMPLETION-02-*.md` was deliberately not edited.)
* All native gates are unchanged: install, residual removal, readback, sealing and KVM/QEMU runs.

## VM-03-01: guest reaped after QMP handshake failure; dual kernel command-line records

* Reproduced on 2efbfc5 with a real child process standing in for QEMU (a sleeping Python process whose QMP socket
  answered garbage or nothing): `python -B -m unittest discover -s tests -p 'test_uat_vm_corrections_03.py'` gave
  `AssertionError: unexpectedly None : guest stand-in still running after handshake failure` (both variants); the
  phase directory was retained but the guest kept running.
* Fix: `timeshift.reap_process` (terminate, wait `REAP_SECONDS`, kill, wait; bounded) is used by `run_guests` and by
  `clock_qualification._run_phase` before any media removal. Evidence is still invalidated (zeroed) first and media
  is retained when the guest cannot be confirmed gone. Existing host tests now expect `terminate` before `kill`.
* V-3: `analyze_kernel_log` accepts one `Command line:` and one `Kernel command line:` record when identical, still
  requires exactly one `no-kvmclock` token, and refuses repeated or differing records.
* Regression: `tests/test_uat_vm_corrections_03.py` (8 tests) passes; vm 219, timeshift 21, full suite 1745 OK
  (10 skipped). No native VM execution.
