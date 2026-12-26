# TEST-INFRA-COMPLETION-02 — consolidated owner procedure (refreshed)

This single procedure covers every owner action for:

- the VM testing infrastructure;
- clock qualification;
- the Telegram L2R infrastructure;
- automated L1 and L2R;
- final evidence and cleanup.

It supersedes the earlier version of this file and HYBRID-03 section 4.

**Rules**

- Each step is an owner action. Stop at the first STOP, nonzero exit or
  mismatch, and preserve every directory.
- **[P]** marks privileged provisioning. **[N]** marks native execution. Each
  needs its own exact owner approval, naming the step, the exact commit and
  the exact digests. Nothing in this document grants an approval.
- Live Dincharya remains under STOP.
- The personal bot, personal account and production data are never used.
- No step asks an agent to see a credential.

## 0. Candidates and preconditions

| Line | Branch | Head | Contents |
| --- | --- | --- | --- |
| Infrastructure handoff | `development/m2-tc03-handoff` | see review brief | Round-2 handoff `4652c67` + TC-03 VM corrections (`2efbfc5`); R-1 reconciliation (ACCEPTED); HYBRID-04 parked |
| Telegram L2R | `development/m2-l2r-tc03` | see review brief | Reviewed `70ec901` + TC03-A1 (T-01..T-05) + TC03-B (G-1) + TC03-A2 (T-06..T-09). **T-05 product blocker open.** |
| Lunar successor | `development/m2-lunar-successor-03` | candidate `bcad59944d917bb855b020ae893835f67549866b` | Astronomy ACCEPTED (round 2); strict review-reference enforcement corrected; **not adopted** |
| Worker recovery | `development/m2-worker-recovery-03` | `a6cfbce` | W-01 accepted; W-02/W-03 re-derived from parsed migration SQL; W-04 on the standard OD-09 gate |

Before any step:

- **Review.** The consolidated independent review in
  [TEST-INFRA-COMPLETION-02-REVIEW](TEST-INFRA-COMPLETION-02-REVIEW.md) has
  accepted the line being used. The VM correction package and the G-1
  contract each need their own review authorization.
- **Push.** Nothing has been pushed. `development/m2-vm-bootstrap-01-reconcile`
  (`0d6b87b`) contains both the local history and the remote `96391e2`.
  Pushing it to `origin/development/m2-vm-bootstrap-01` is a fast-forward. Do
  this only after your decision; never force.

## A. Hybrid coordinator: PARKED

Unattended orchestration is deferred; see
[DEFERRED-ORCHESTRATION](DEFERRED-ORCHESTRATION.md).

- **Do not run** subscription login, launcher install or live qualification:
  the earlier steps A2 to A5.
- The launchers stay unqualified and disabled for real subscription
  credentials.
- Only the offline `owner_qualification.py verify` of
  `HYBRID-04-HANDOFF.json` may be run, to check custody.
  - Run it in a checkout of the frozen revision `99118c6`.
  - The manifest binds the bytes of that revision. Later lines change some of
    its documents, such as this procedure, so it is expected to fail there.
  - Later lines are bound by `TEST-INFRA-COMPLETION-02-MANIFEST.json`
    instead.

## B. [P] VM install, hardening and sealing

Follow `tools/uat/isolated/vm_bootstrap_install/README.md` at the handoff head.
Never modify or rebuild the original prepared runtime; work only on a build
copy created from the re-verified original.

1. **[P] Inventory (schema v2).** Generate it on the sealed build copy, in
   place, because inode numbers are pinned.
   - It covers:
     - `ld.so.cache`;
     - `ld.so.conf` and `ld.so.conf.d`;
     - an absent `ld.so.preload`;
     - every library reachable by dynamic loading;
     - the NSS and gconv scopes;
     - hard-link identities.
   - Review it, and record its SHA-256.
   - If the build copy is restored or moved, regenerate the inventory.
2. **[P] Residual scan.**
   - Run `install.py residual` (read-only).
   - Only if a residual cluster exists, run `remove-residual --cluster …
     --system-id … --copy-id <32 hex> --control-sha256 <from the residual scan's
     clusters[].control>`. Removal requires all of:
     - a genuine PostgreSQL 17 `pg_control` (8192 bytes, valid CRC-32C, control
       version 1700, PG 17 catalog version, zero padding), `PG_VERSION` 17 and
       the initdb layout, with the control digest equal to the scan record. The
       CRC offset and catalog range still need confirming against a real
       17.11 `pg_control` before relying on the scan.
     - the root-owned trusted build marker `/etc/dincharya-uat-build-copy.json`
       with exactly this copy ID;
     - a disposable VM with no NIC;
     - no mount at or below the target;
     - a single filesystem.
3. **[P] Install.** Run `install.py install` with the reviewed source,
   manifests, inventory and interpreter pins. Expect `installed-not-executed`.
   `installation.json` now records `python`.
4. **[P] Readback.** Run `install.py readback > readback.json`; it must exit
   0. It now also checks:
   - the exact enable-link target;
   - `installed_manifests`;
   - `runtime_python_link`;
   - runtime coverage;
   - `unit_environment`.
5. **[P] Seal.**
   1. Power off with the units not run.
   2. Confirm qcow2 with no backing file.
   3. Record the SHA-256.
   4. Make the image root-owned with mode 0644, one hard link and trusted
      parents. Do the same for the input image.
6. **Rollback.** Quarantine any failed copy and start a new attempt from the
   re-verified original.

## C. [N] Future-date clock qualification

Run on the sealed image under the launcher account, serially (out-of-horizon,
then in-horizon), with no retry and no host-clock change:

```bash
python3 -B -m tools.uat.isolated.clock_qualification run --qemu "$QEMU" --qemu-img "$QEMU_IMG" \
  --bios "$BIOS" --bios-sha256 "$BIOS_SHA" \
  --image "$SEALED" --image-sha256 "$SEALED_SHA" --input-image "$INPUT" --input-sha256 "$INPUT_SHA" \
  --run-root "$EMPTY_PRIVATE_DIR"
```

Both phases always run; there is no single-phase option, and a missing or single
phase result can never qualify. Every boot is witnessed over a private QMP socket
bound to the exact QEMU pid and drives: exactly one guest-initiated
`SHUTDOWN` (`guest-shutdown`) is required. Reset, triple fault, host quit,
panic or a missing event refuses. The guest units start through the trusted
bootstrap gate (`/usr/bin/python3 -I -S -B runtime_gate.py`), which verifies the
runtime inventory before the runtime executes. That gate trusts the distribution
interpreter by binary hash only.

PASS requires all of:

- **Exit and evidence:**
  - a host-witnessed exit status 0 with the evidence unchanged after exit;
  - the launch frame binding (argv, tools, image, input, overlay, phase and
    RTC base) recomputed and matched;
  - an unchanged overlay chain.
- **Clock fields:**
  - exact field types;
  - clocksource `tsc` with `constant_tsc` and `nonstop_tsc`;
  - a positive monotonic clock;
  - SQL, Python, realtime and RTC agreeing within 2 s.
- **Clusters:** different cluster system identifiers for the two phases.
- **Kernel log:**
  - complete and contiguous from sequence 0 to the guest-written
    `dincharya-uat: kmsg-end phase=… nonce=…` sentinel, with a trailing newline;
  - exactly one kernel command line, carrying the exact `no-kvmclock` token;
  - no watchdog, unstable-clock or skew line.
- **Artifacts:** each phase result lists every hash (QEMU, qemu-img, firmware,
  image, input, overlay, blank evidence medium) and the QMP shutdown record.

Any failed or unconfirmed phase invalidates its evidence: it is zeroed. A
watchdog line is a FAIL to investigate, never something to filter.

Residual: a guest poweroff cannot be told apart from a reboot or triple fault
under `-no-reboot` without QMP events. Review records this.

## D. Telegram L2R provisioning

1. **Dedicated synthetic identities only.**
   - Create a test bot (never the personal bot) and a test user.
   - Fill the identity configuration accepted by `provision.parse_identity_config`:
     - bot id and username;
     - test-user id;
     - `api_id`;
     - `api.telegram.org`;
     - MTProto DC;
     - two distinct public IPv4 pins.
2. **[P] Guest images.** For each role, install `provision.guest_files(role, cfg)`
   into a sealed guest build copy:
   - app guest:
     - the agent, plus the root **guest guard**;
     - the **Bot API forwarder** with its user;
     - the per-boot local certificate and the loopback `/etc/hosts` entry;
     - the worker drop-in allowing only `127.0.0.1/32`;
   - client guest: the agent and the guard.

   Verify with `provision.verify_guest_unit_readback` for the agent, guard,
   forwarder and worker units. Seal as in B.5.

   Guest requirements:
   - systemd 252 or later, for the fw_cfg run-binding credential;
   - `/usr/bin/openssl`;
   - the `dincharya` package with the pinned certifi under
     `/opt/dincharya-uat-input`.
3. **[P] Host provisioning.**
   - Install `provision.host_files`, including the rendered `bin/vmhost` and
     `bin/connector` launchers, and the run tree.
   - Then run `verify_run_tree` and the host unit readback.
4. **[P] Credential injection (dedicated test credentials only).**
   - Write each role's credential medium per `custody`:
     - the app guest gets only the test bot token;
     - the client guest gets only the test-user session material.
   - Values never go on argv or in the environment, and are never shown to an
     agent.
   - The per-run binding is generated by the host and is not a credential.
5. **Product blocker T-05 (owner decision).** Native L2R cannot run until a
   separately reviewed product assignment provides:
   - a test-only trust anchor or injectable transport for
     `attended_runtime.telegram_tls()`, which today trusts only certifi's
     RECORD-verified bundle, so the worker cannot trust the forwarder;
   - a configurable PostgreSQL unix-socket path in `daily_live`, which today
     connects to `host="db"` over TCP.
   Test infrastructure deliberately leaves product code untouched.
6. **Fence.**
   - `vmhost.main` exits 65 for every mode.
   - Lifting it is the single reviewed change to `vmhost.gate` (see
     `docs/engineering/L2R-NATIVE-COMPLETE-03.md` §2). That change needs
     independent review plus one exact owner grant.

## E. [N] Automated L1 regression

The owner never performs individual functional interactions.

- **Civil.** Run the civil-functional plan at the adopted candidate, under its
  exact grant.
- **Lunar (successor).**
  1. After the Director's disposition of LUNAR-SUCCESSOR-03, adopt it (owner
     decision). The astronomy was accepted in round 2, but that is not adoption.
  2. Render the plan with `plan --plan-mode lunar-functional --candidate
     bcad59944d917bb855b020ae893835f67549866b`. The approval digest must be
     `efe3a600457ec6cbe5d886c2719ed59b906ae4aec9d840e7a07038e2900fcee8`, and
     the fixture index `72236b1a…fad8`. The earlier candidate `6d70b1c` (digest
     `90aa0c4e…`) has the review-enforcement defect; do not grant it.
  3. Grant exactly that digest.
  4. Execute only on an IST date from **2026-12-21 to 2027-01-02** inclusive.
  - The frozen plan expired at 2026-12-19T18:30Z; never run it.
- **Worker recovery.**
  - Commit the sanitized OD-27 G4-retry, G5 and G6 reports if you hold them.
    Only G1 to G4 exist in the repository.
  - W-04 (`tools/uat/isolated/native_worker_restart.py`) has no separate grant.
    It runs only through the standard OD-09 gate: `UAT_ISOLATED_ALLOW` plus
    `UAT_ISOLATED_PLAN_SHA256` equal to its plan's approval digest, consumed
    once by the OD-09 session launcher.
  - Do not repeat consumed grants.

## F. [N] Automated L2R (all mandatory cases)

After review, the fence-lifting change and its exact grant:

1. **Admission.** Run `admission.admit`. The startup gate refuses while any
   residue from an interrupted run remains.
2. **Probe phase.** Credential-free probe guests boot, answer the typed
   `probe`, are stopped and witnessed gone. Only then does the real boot
   proceed.
3. **Execution.** Run the manifest v5 profiles serially: `main`,
   `fault-presend`, `fault-unknown-outcome`. The worker is killed after the
   transport handoff and before settlement, then recovers on the same cluster
   with no resend.
4. **Acceptance.** Run `l2r_acceptance.accept`. Until the corrected G-1 evidence
   contract is independently accepted and adopted, every native run is
   **INCOMPLETE** by design: `secrets` stays `unverified`. The recovery fence
   closes only when the combined host-and-guest credential-removal evidence is
   complete (wipe records for every populated medium, every consumer stopped,
   the entire writable-storage boundary proven); otherwise it stays open.
   - The record still carries the full `credential_removal` join for review:
     6 host witnesses and 6 guest items per role.
   - Host media zeroization alone is never sufficient.

## G. Evidence verification and cleanup

- Verify the sealed and aggregate digests against the run binding.
- Confirm the `cleanup_record`:
  - `clean` status;
  - `recovery_closed`;
  - the `host_witness` record;
  - the `credential_removal` record.
- Confirm that the credential media, bindings, overlays and probe-guest media
  were zeroized and removed, and that no orphan run directory remains.
- For an interrupted run, use `cleanup.owner_confirm_cleanup` only with its
  unit and process witnesses recorded.
- Commit only sanitized reports.
- Record each package's state: source-complete → independently reviewed →
  environment-qualified → native-accepted.
