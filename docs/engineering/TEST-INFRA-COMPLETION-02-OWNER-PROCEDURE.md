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
| Infrastructure handoff | `development/m2-tic02-handoff` | see review brief | Frozen HYBRID-04 (`99118c6`, parked); VM package plus VM-INTEGRITY-01 plus VM-CORRECTIONS-01; R-1 reconciliation |
| Telegram L2R | `development/m2-tic02-l2r-final` | `70ec901` | Native adapter, supervisor, guest adapters, forwarder, guard, G-1 interfaces, graph proofs; lunar successor-02 integrated |
| Lunar successor | `development/m2-lunar-successor-02` | candidate `6d70b1cb8ac7eb81d6e3a74f535665b048d8c799` | Source and astronomically qualified (Codex); **not adopted** |
| Worker recovery | `development/m2-worker-recovery-02` | `8cd683f` | Offline model aligned to migration SQL; W-04 restart probe prepared |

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
     --system-id … --copy-id <32 hex>`. Removal requires all of:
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
  --image "$SEALED" --image-sha256 "$SEALED_SHA" --input-image "$INPUT" --input-sha256 "$INPUT_SHA" \
  --run-root "$EMPTY_PRIVATE_DIR"
```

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
  - complete and contiguous, with a trailing newline;
  - no watchdog, unstable-clock or skew line.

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
5. **Fence.**
   - `vmhost.main` exits 65 for every mode.
   - Lifting it is the single reviewed change to `vmhost.gate` (see
     `docs/engineering/L2R-NATIVE-COMPLETE-03.md` §2). That change needs
     independent review plus one exact owner grant.

## E. [N] Automated L1 regression

The owner never performs individual functional interactions.

- **Civil.** Run the civil-functional plan at the adopted candidate, under its
  exact grant.
- **Lunar (successor).**
  1. Adopt LUNAR-SUCCESSOR-02 (owner decision). Codex source and astronomical
     qualification is recorded, but it is not adoption.
  2. Render the plan with `plan --plan-mode lunar-functional --candidate
     6d70b1cb8ac7eb81d6e3a74f535665b048d8c799`. The approval digest must be
     `90aa0c4ec9ff1985effd6971c66133f7a58ae62968f3d9b4da7b3ab843fd978b`, and
     the fixture index `72236b1a…fad8`.
  3. Grant exactly that digest.
  4. Execute only on an IST date from **2026-12-21 to 2027-01-02** inclusive.
  - The frozen plan expired at 2026-12-19T18:30Z; never run it.
- **Worker recovery.**
  - Commit the sanitized OD-27 G4-retry, G5 and G6 reports if you hold them.
    Only G1 to G4 exist in the repository.
  - W-04 (`tools/uat/isolated/native_worker_restart.py`) runs only under its
    own exact digest-bound grant, and only after review decides whether it
    must move onto the standard plan approval.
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
4. **Acceptance.** Run `l2r_acceptance.accept`. Until the G-1 evidence
   contract is reviewed and adopted, every native run is **INCOMPLETE** by
   design: `secrets` stays `unverified`.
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
