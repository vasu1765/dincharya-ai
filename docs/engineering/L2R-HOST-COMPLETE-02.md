# L2R-HOST-COMPLETE-02: host completion of the native adapter (source only, FENCED)

Offline only: fake runners, fake guests and temporary roots. No network, Docker, QEMU, systemd, PostgreSQL or Telegram ran and
nothing here is Level 2 evidence. `vmhost.main` still returns 65 for every mode. Tests: `tests/test_uat_l2r_host_complete.py`
(new) plus updates to the native-adapter and supervisor tests.

## What changed

1. **Media before boot** (`NativeVmOps.prepare_media`, called first in `boot`). For each role, refuses any existing
   `root.qcow2` or `evidence.raw` (`lexists`), then through the injected Runner runs `qemu-img create -f qcow2 -F qcow2 -b
   <sealed base> <overlay>`, reads the chain back with `qemu-img info --output=json --backing-chain` and validates it with
   `plan.validate_qcow_chain` (the overlay filename is mapped to the plan path only when the injected `runtime_root` differs),
   then `qemu-img create -f raw <evidence> 65536` (a sparse zero file; `EVIDENCE_BYTES` equals `timeshift.EVIDENCE_BYTES`).
   Ownership: root owner, role group, mode 0660 (`RunMedia` removal requires owner-owned media; QEMU, running as the role user,
   writes through the group; `credential.raw` keeps its own 0440 from custody). Readback checks regular file, one link, mode,
   evidence size and all-zero content.
2. **Database identifier.** CANONICAL: `NativeVmOps.database_id` reads the typed `("app", "cluster")` command through the
   coordinator's own exclusive channel (`self.guest`) and accepts only `{"system_identifier": "[1-9][0-9]{0,19}"}`. The launcher
   `--database-id` mode stays fail-closed (injected typed source only; it would be a second client of an exclusive stream) and
   `NativeVmOps` no longer issues it.
3. **Guest probe.** `supervisor.typed_guest_probe(call)` builds the `HostProbeEnv(guest_probe=...)` hook from the typed
   `("<role>", "probe")` result: `denied` becomes `verified-denied`, anything else or missing stays `unproven`; a failed call is
   `None` (all unproven); a malformed result is refused.
4. **Runner.** One protocol: `vm_native.Runner/Completed/SubprocessRunner` are the supervisor's (`run(argv, *, timeout, env,
   hold=0.0)`). `hold` is forwarded only when non-zero, so a Runner without it still works for every call that does not hold stdin.
   Both `_exec` implementations keep the same checks (argv shape, clean environment, exact `Completed` type, zero exit, size,
   credential scan).
5. **G-1.** `vm/credential_removal.py` and `L2R-G1-EVIDENCE-CONTRACT.md`. `_GuestStack.stop()` re-reads the final identity facts
   then calls the app guest's `teardown`; `teardown()` calls the client guest's. Results are stored in `ops.guest_teardowns`
   with the run nonce; `stack.teardown()` returns `{"status": "uncertain", "credential_removal": <guest-half join, host pending>}`
   and `cleanup_record` attaches the full host-and-guest join as `record["credential_removal"]`. `stop()` still reports
   `secrets: "unverified"`, so `e2e.cleanup_ok` stays False. `postflight` reuses the identity read taken just before teardown
   (the client may be gone afterwards).
6. **Fence.** Unchanged; tests extended (every mode, no construction of `NativeVmOps`, no reach to `credential_removal`).

## Native-only facts (not proven here)

* `qemu-img create` and `info` output on the Acer, qcow2 chain JSON shape, group-write access of the QEMU role user to media
  created by root, sparse evidence file behavior on tmpfs, the guest's framing of the 65536-byte evidence medium.
* Real guest `cluster`, `probe` and `teardown` answers (the parallel guest work); the probe guest needs its own channel because
  the coordinator's stream is exclusive; no code here wires `typed_guest_probe` into `role_main` (the CLI is fenced).
* Guest `credential_files` and `processes` are expected `uncertain` until a root-run unstage and ptrace privilege exist.
* The full join exists only after the VMs stop; adopting it into the aggregate needs a reviewed reporting change.

## Blockers

* G-1 adoption requires independent review of the contract (and the questions listed in it) before `secrets` or `teardown`
  may report removal; `e2e.cleanup_ok` and `l2r_acceptance` are deliberately untouched.
* `OfflineJourney` still calls `recovery.finish` rather than `cleanup_record`; wiring remains part of the single fence-lifting change.
