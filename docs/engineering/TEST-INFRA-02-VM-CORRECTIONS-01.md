# TEST-INFRA-02-VM-CORRECTIONS-01

Branch `development/m2-tic02-vm-corrections`, base `9bc2288` (frozen VM package `194b0f1` + VM-INTEGRITY-01
`bc47372` + R-1 reconciliation). Source and offline tests only: no native installation, deletion, sudo, QEMU, KVM,
PostgreSQL, Docker or network. The prepared runtime pin `ca9989dc...fe80ab` is untouched.

Existing VM review budget: the single consolidated TEST-INFRA-COMPLETION-02 review is consumed; this package requires one further independent review authorization before acceptance.

The Codex reviewer's raw text is not in the repository. Each item below was derived by reading the base code against
the bounded mandatory scope. Line numbers refer to the base commit `9bc2288`. All regression tests are in
`tests/test_uat_vm_corrections_01.py` (35 tests). Verified: with `tools/` restored to `9bc2288`, 27 of the new tests
fail and 43 error (the new APIs do not exist); all pass after the fix.

## Correction scope

### V-1 Independent final-completion witness and evidence invalidation

* Current behaviour: the host trusted the guest's own seal plus `process.poll() == 0`.
* Defects: (a) `timeshift.py:533` ignored the exit status returned by `wait()`; only a later `poll()` was consulted, and
  nothing fingerprinted the evidence at the moment of exit, so bytes changed between exit and acceptance were not
  detected. (b) `timeshift.py:545` (`run_guests`) and `clock_qualification.py:353` retain the phase directory after an
  unconfirmed exit with the evidence intact, including a possibly sealed report that could later be accepted by a
  manual read. Failure, timeout and kill did not invalidate evidence, only removed the directory when reaped.
* Fix: `timeshift.witness_exit` (wait status and poll both exactly 0, bool and floats refused, evidence SHA-256 taken at
  exit) and `confirm_witness` (evidence byte-identical and binding recomputed from the artifacts afterwards).
  `invalidate_evidence` zeroes the evidence file, only inside the directory this run created (lstat identity), via
  `O_NOFOLLOW`; it runs in the `finally` of both host drivers for success and failure alike (evidence is single use),
  including when media is retained.
* Tests: `test_v1_witness_needs_wait_status_and_poll_both_zero`, `..._evidence_changed_after_witnessed_exit_is_refused`,
  `..._clock_run_wait_status_not_zero_refused_even_if_poll_says_zero`,
  `..._retained_media_after_unconfirmed_exit_never_holds_acceptable_evidence`,
  `..._run_guests_zeroes_retained_evidence_on_unconfirmed_exit_and_after_failure`,
  `..._invalidate_never_follows_symlink_or_foreign_directory`.

### V-2 Exact runtime inventory and dependency coverage

* Current behaviour: VM-INTEGRITY-01 verifies every entry, dependency, loader file, dlopen scope and hard link of the
  pinned roots, at install and every boot.
* Defects: (a) no check tied the executed binaries to the inventory. `/opt/dincharya-uat/runtime-python` and
  `/opt/pg17/bin/{initdb,pg_ctl,pg_controldata,psql,createdb,postgres}` were run by the guest (`vm_bootstrap.py:146`
  verified the roots only), so a runtime whose interpreter or PostgreSQL tools resolve outside the pinned roots would
  pass verification and run unpinned; the installer's `_interpreter_checks` only covered the interpreter, at install time.
  (b) `runtime_inventory.py:84,109` used `str(...)` coercion for mode and digest fields, so non-string JSON values
  (for example the integer 1234 as mode) satisfied the pin regexes.
* Fix: `runtime_inventory.check_coverage` requires the interpreter (resolved) and each PostgreSQL tool (resolved) to be a
  regular, executable file recorded in the inventory inside a pinned root; called from `GuestBackend.runtime` (every boot),
  `install.runtime_probe` and readback. Pin rows and schema require exact `str` types.
* Tests: `V2Coverage` (covered pass, interpreter/tool outside the inventory, missing or non-executable tool, ready phase
  runs the check, exact string types).

### V-3 Strict clock types and complete kernel log

* Current behaviour: `check` used truthiness and permissive container checks; the log analyser split with
  `str.splitlines`.
* Defects: `clock_qualification.py:173` accepted any truthy `no_kvmclock` (1, "yes"); `protocol` 2.0 and a float
  `guest_rtc` passed (`_finite` accepts floats, line 78); `cpu_flags` and `available_clocksources` elements were not
  type checked and unknown or duplicate flags were accepted; host clock pairs were not shape checked. Log: `KMSG`
  (line 59) used `\d`, which accepts non-ASCII digits and leading zeros; `splitlines` (line 139) breaks on U+2028, form
  feed and NEL so a message could be split into pseudo records; a final record lacking its newline (truncated tail) and a
  continuation line before the first record were accepted.
* Fix: exact types (`type(...) is`), `no_kvmclock is True`, string lists with no duplicates and flags within the known
  set, `guest_rtc` int only, host pairs exactly two numbers; strict ASCII canonical record regex, `split('\n')`,
  mandatory trailing newline, no leading continuation. Sequence gaps, duplicates and reordering were already refused
  and stay covered.
* Tests: `test_v3_exact_json_types_and_key_sets`, `..._kernel_log_contiguity_and_truncation`,
  `..._unicode_separator_inside_a_message_is_data_not_a_record_break`.

### V-4 Exact QEMU, media and phase bindings

* Current behaviour: media were hashed once before the run; the seal bound only phase, nonce, cluster and report.
* Defects: `timeshift.py:387` (`launch_request`) and `clock_qualification.py:328` bound nothing about argv or media
  into the request; `run_guests` never re-verified media after the guest ran; `clock_qualification.run`
  (line 300) did not apply `protected_artifact`, link count or hash checks to QEMU and qemu-img and
  duplicated the argv builder without checking it against `timeshift.qemu_argv`; the clock overlay hash was never taken.
* Fix: `media_digests`, `phase_binding` (argv, QEMU, qemu-img, image, input and overlay SHA-256, phase, RTC base,
  evidence size) written as the mandatory `binding` field of both launch frames (guest validates its format); the seal
  gains `request_sha256`, so the sealed record covers the binding. After exit the host recomputes the binding from
  the artifacts and the canonical argv and requires equality (also re-checks the overlay backing chain in `run_guests`).
  The clock driver requires its argv to equal `timeshift.validate_argv`, applies `protected_artifact`, one-link and pin
  checks to QEMU and qemu-img, and `run_guests` refuses media that differ from the pins before boot.
* Tests: `V4BindingAndPhaseIdentity` (request and seal binding codec, binding sensitivity, media modified during the
  run, non-canonical argv, tool protection, pin refusal).

### V-5 Distinct phase cluster identities

* Current behaviour: `run_guests` refused repeated identifiers; the clock driver did not.
* Defect: `clock_qualification.run` (line 315) returned records without comparing `system_identifier` between phases,
  so a reused or replayed cluster would qualify both phases.
* Fix: distinctness check per run in the clock driver, binding each identifier to its phase (the seal and report already
  bind phase and nonce); `run_guests` keeps its check, now as a phase-keyed map.
* Tests: `V5DistinctClusters` (clock reuse refused, distinct accepted, `run_guests` reuse refused).

### V-6 Residual deletion limited to the authorized build copy

* Current behaviour: `remove_residual` required root and a matching control-file identifier only.
* Defects: `install.py:401` had no trusted build marker or copy id, so it could run on any guest; line 416
  `os.path.ismount` misses bind mounts and nested mounts, and line 417 `shutil.rmtree` removed everything below,
  including other filesystems mounted or bind-mounted inside.
* Fix: `remove_residual(cluster, system_id, copy_id, ...)` runs the same `check_marker` as install (regular, not a
  symlink, root-owned, mode 0600, exact content binding the copy id and runtime pin), the disposable-VM and no-NIC check,
  refuses any `/proc/self/mountinfo` mount point at or below the cluster, does a dry run proving every entry shares the
  cluster's `st_dev`, then removes descriptor-based with `O_NOFOLLOW`, re-checking `st_dev` per entry, unlinking
  symlinks without following. The CLI requires `--copy-id`.
* Tests: `V6ResidualScope` (marker trust and binding, guest check, nested mounts including escaped paths, filesystem
  crossing, symlinks not followed, CLI). Coordinator note: the owner procedure text must add `--copy-id`.

### V-7 Exact service symlink, manifest and interpreter readback

* Defects: `install.py:468` accepted any symlink at `multi-user.target.wants/dincharya-uat-journey.service`
  (target unchecked) and did not look for the units enabled elsewhere; the installed input manifest, file modes and
  `runtime-python` link were never read back; `installation.json` (line 437 check) was accepted without an exact key
  set and did not record the interpreter.
* Fix: the enable link must be a symlink whose target is exactly `/etc/systemd/system/dincharya-uat-journey.service`,
  with no other `*.wants`/`*.requires` entry for either unit; new checks `installed_manifests` (both manifests match
  their recorded pin, the input manifest covers the source manifest and `timeshift.py`, all four installed metadata files
  mode 0444) and `runtime_python_link` (`runtime-python` is a symlink to exactly the recorded `python`), coverage in the
  runtime check; the record has an exact field set and gains `python`.
* Tests: `V7Readback`.

## Existing tests adjusted (contract changes, none weakened)

`test_uat_vm_host.py`, `test_uat_vm_h03_06.py`: fixtures create real artifact files and pins because the run now
fingerprints them. `test_uat_vm_h03_07.py`: two tests patch the new `check_coverage` alongside `verify`.
`test_uat_vm_installer_ops.py`: remove-residual calls pass a marker, copy id and mountinfo; readback fixture gains the
input manifest, interpreter link, record fields and read-only modes. `test_uat_timeshift.py`, `test_uat_vm_h03_08_09.py`:
request constructors take `binding`.

## Residuals

* Nothing observable by the host distinguishes a guest `poweroff` from a guest reboot or triple fault under
  `-no-reboot` (all exit 0); that needs QMP `SHUTDOWN` reason events, which would change the canonical argv and cannot
  be validated without native QEMU. The host witness therefore adds exit-status, byte-stability and binding
  evidence, not a QMP event.
* Hashing all four artifacts again after each phase adds I/O to the 900 s budget; native timing is unmeasured.
* Zeroing evidence is best effort; if the write fails the file is unlinked, and failure to do either refuses the run.
* Native-only gates are unchanged: install, residual removal, readback, sealing and KVM/QEMU runs.

## Superseded by TC03-C (independent review of this package)

The independent review found V-1, V-2, V-3, V-4, V-6 and V-7 of this package still defective (V-5 accepted and
unchanged). The corrections, reproduced failures and tests are in `docs/engineering/TC03-C-VM.md` (branch
`development/m2-vm-corr2`). In particular the residual "nothing distinguishes a guest `poweroff` from a reset" above is
closed by the QMP witness, the canonical argv now contains `-bios` and `-qmp`, `remove_residual` takes a
`--control-sha256`, and the units start under a trusted bootstrap gate.
