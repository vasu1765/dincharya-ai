# TEST-INFRA-COMPLETION-02 — consolidated owner procedure

This single procedure covers every owner action for:

- the hybrid launchers;
- the VM;
- clock qualification;
- Telegram L2R;
- L1 regression;
- final evidence.

It supersedes the HYBRID-03 section 4 procedure.

**Rules**
- Each step is an owner action. Stop at the first STOP, nonzero exit or
  mismatch, and preserve every directory.
- Steps marked **[P]** are privileged provisioning. Steps marked **[N]** are
  native execution. Each needs its own exact owner approval, naming the step,
  the exact commit and the exact digests. Nothing in this document grants any
  approval.
- Live Dincharya remains under STOP. The personal bot, personal account and
  production data are never used.
- No step here asks an agent to see a credential.

## Preconditions

- **Packages are reviewed.** The consolidated Codex review in
  [TEST-INFRA-COMPLETION-02-REVIEW](TEST-INFRA-COMPLETION-02-REVIEW.md) has
  accepted each package, or its findings are resolved.
- **Packages are adopted.** Each package to be run natively has been adopted
  at an exact commit:
  - hybrid and VM: `development/m2-vm-bootstrap-01`;
  - L2R: `development/m2-tic02-l2r-integration`, or the native-adapter branch
    once reviewed;
  - lunar successor: `development/m2-lunar-successor-01`;
  - worker: `development/m2-worker-recovery-01`.
- **Branch divergence is resolved.** R-1 is the remote
  `development/m2-vm-bootstrap-01` at `96391e2`, which has diverged from the
  local branch. Resolve it by an owner decision before any push. Nothing has
  been pushed.

## A. Hybrid coordinator launchers (HYBRID-04)

**A0. Billing attestation (owner, no tooling).**
- In both subscription accounts, confirm that paid overage is disabled: Claude
  "extra usage" and ChatGPT credits or auto-reload.
- Record the date in the release record.
- This is the H03-01 residual: local controls cannot enforce it. Unattended
  or scheduled dispatch stays blocked in every case.

**A1. Verify the source handoff** (no tests, no agents):

```bash
cd ~/dincharya-m2-bootstrap-01
PY="$HOME/venvs/m2-context-safe/bin/python"
"$PY" -B tools/hybrid/owner_qualification.py --manifest docs/engineering/HYBRID-04-HANDOFF.json \
  --manifest-sha256 "$HYBRID04_SHA256" verify
```

`HYBRID04_SHA256` comes from the handoff message, not from the repository.

**A2. Create the dedicated subscription state and log in** (owner, interactive,
subscription only):

```bash
python3 -I tools/hybrid/launchers/make_policy.py init-auth
CODEX_HOME=$HOME/.local/share/dincharya-hybrid/auth/codex codex login              # ChatGPT sign-in only
CLAUDE_CONFIG_DIR=$HOME/.local/share/dincharya-hybrid/auth/claude claude           # then /login with claude.ai
```

- Never choose an API-key login.
- The launchers refuse a state directory that holds an API key, an API-key
  helper, a provider or base-URL setting, or file permissions wider than 0600.

**A3. [P] Install the launchers** outside the repository, root-owned:

```bash
sudo install -d -o root -g root -m 0755 /usr/local/libexec/dincharya-hybrid
sudo install -o root -g root -m 0755 tools/hybrid/launchers/agent_launcher.py \
  tools/hybrid/launchers/test_launcher.py /usr/local/libexec/dincharya-hybrid/
sudo install -o root -g root -m 0644 tools/hybrid/launchers/hybrid_sandbox.py /usr/local/libexec/dincharya-hybrid/
python3 -I tools/hybrid/launchers/make_policy.py > "$HOME/hybrid-policy.draft.json"
# Review: protocol 2, the exact CLI files and read-only binds, both auth_dir values, and the hosts list.
sudo install -o root -g root -m 0644 "$HOME/hybrid-policy.draft.json" /usr/local/libexec/dincharya-hybrid/policy.json
```

- Compare the three source hashes with the HYBRID-04 manifest.
- Run A3 again after any Codex or Claude update. Pinning binds the exact CLI
  bytes, and the binding check will otherwise refuse.

**A4. Boundary self-check** (no inference):
1. Run both launchers' `binding` operation and record both `content_sha256`
   values.
2. Run `--version` through each role, passing `HYBRID_BINDING_FINGERPRINT`
   from the matching binding.

Both must exit 0.

**A5. [N] Synthetic qualification.** This uses live subscription inference:
at most two Codex implementations and three short Claude requests. There is no
paid fallback.

```bash
"$PY" -B tools/hybrid/owner_qualification.py --manifest docs/engineering/HYBRID-04-HANDOFF.json \
  --manifest-sha256 "$HYBRID04_SHA256" qualify \
  --agent-launcher /usr/local/libexec/dincharya-hybrid/agent_launcher.py \
  --test-launcher /usr/local/libexec/dincharya-hybrid/test_launcher.py
```

- Expect `PASS: HYBRID-02 synthetic qualification <commit>`, followed by the
  two `Qualified … launcher binding` lines.
- Pass those two values as `--agent-binding` and `--test-binding` to every
  later `dincharya_hybrid.py run`.
- During A5, also confirm the two H03-01 behaviours that could not be checked
  offline:
  - Codex's internal bubblewrap works inside the implementer boundary;
  - an API-key login is refused by `forced_login_method` and `forceLoginMethod`.

## B. VM installation, hardening and sealing (TEST-INFRA-02-VM)

Follow `tools/uat/isolated/vm_bootstrap_install/README.md` exactly. Reuse the
prepared VM: create a build copy from the independently re-verified original
image, and never modify the original or rebuild it.

1. **[P]** Run `install.py inventory` against the prepared runtime, review the
   inventory, and record its SHA-256.
2. **[P]** Run `install.py residual` (read-only). Decide, as owner, whether to
   run `remove-residual --cluster … --system-id …`. It removes only a stopped
   cluster whose identifier matches.
3. **[P]** Run `install.py install` with the reviewed source, the manifests,
   the inventory and its digest, and the prepared venv interpreter. Expect
   status `installed-not-executed`.
4. **[P]** Run `install.py readback > readback.json`. It must exit 0. Retain
   the JSON.
5. **[P]** Seal:
   1. Power the guest off with the units not run.
   2. On the host, confirm `qemu-img info` shows qcow2 with no backing file.
   3. Record `sha256sum`.
   4. Make the image root-owned with mode 0644, one hard link and trusted
      parents. Do the same for the input image.
6. **Rollback:** on any failure, quarantine the build copy and start a new
   provisioning attempt from the re-verified original. Never re-enter the
   installer on a failed copy.

## C. [N] Future-date clock qualification

Run on the sealed image only, under the launcher account and containment.
Each phase runs serially (out-of-horizon RTC 2030-07-15T03:30:00Z, then
in-horizon 2031-08-03T03:30:00Z), with no retry and no change to the host clock:

```bash
python3 -B -m tools.uat.isolated.clock_qualification run --qemu "$QEMU" --qemu-img "$QEMU_IMG" \
  --image "$SEALED" --image-sha256 "$SEALED_SHA" --input-image "$INPUT" --input-sha256 "$INPUT_SHA" \
  --run-root "$EMPTY_PRIVATE_DIR"
```

PASS requires all of the following, with no warning suppressed:

- a sealed, self-exited result;
- clocksource `tsc` with `constant_tsc` and `nonstop_tsc`;
- a positive monotonic clock;
- SQL, Python, realtime and RTC within 2 s of each other;
- a complete, contiguous kernel log with no watchdog, unstable-clock or skew
  line.

A watchdog line is a FAIL to investigate, never something to filter out.
The time-shift Adhika run (`NATIVE-TIMESHIFT.md`) follows only after both
phases pass.

## D. Telegram L2R infrastructure

1. **Dedicated synthetic identities only.**
   - Create a test bot that is **not** the personal bot, and a test user account.
   - Fill the identity configuration accepted by `provision.parse_identity_config`:
     - bot id and username;
     - test-user id;
     - `api_id`;
     - `api.telegram.org`;
     - MTProto DC;
     - two distinct public IPv4 endpoint pins.
   - Deny-pin overlap and personal-identity markers are refused.
2. **[P] Guest provisioning.** For each role, install `provision.guest_files(role, cfg)`
   with `provision.Installer` into a sealed guest build copy. Keep its readback
   JSON, then seal the image as in B.5.
   - The guest image needs systemd 252 or later, for the fw_cfg credential
     import that carries the run binding.
3. **[P] Host provisioning.**
   - Install the host units from `provision.host_files` and the run tree from
     `provision.provision_run_tree`, then run `verify_run_tree`.
   - Run `verify_unit_readback` against the `systemctl show` output for both role
     units, and the over-limit probe plan.
4. **[P] Credential injection (dedicated test credentials only).**
   - Write each role's credential medium per `custody` and the C1 credential
     plan:
     - the app guest receives only the test bot token;
     - the client guest receives only the test-user session material.
   - Values never go on argv or in the environment, and are never shown to an
     agent.
   - The run binding is generated per run by the host. It is not a credential
     and is not on the credential disk.
5. **Native adapter gate.** Native L2R needs the reviewed
   `L2R-NATIVE-ADAPTER-01` (`vm_native.NativeVmOps` and the guest handler
   factory). The single fence-lifting change named in its record requires
   independent review and an exact owner grant. Until then, `vmhost.main`
   exits 65.

## E. [N] Automated L1 regression

The owner does not run individual functional interactions. The runners drive
every case.

- **Civil:** render and run the frozen civil plan at the adopted candidate
  (`plan --plan-mode civil-functional --candidate …`), under its exact grant.
- **Lunar:**
  - The frozen lunar plan expired at 2026-12-19T18:30Z, so do not run it.
  - After LUNAR-SUCCESSOR-01 is independently reviewed and adopted, render
    `plan --plan-mode lunar-functional` at the adopted candidate and check the
    approval digest.
  - Execute only on an IST date from **2026-12-21 to 2027-01-02** inclusive.
  - Before any L2R lunar case runs, update the L2R lunar expectations,
    `NATIVE-TELEGRAM.md` line 174 and `tests/test_l1l2_corrections.py` to the
    successor window.
- **Worker recovery:**
  - Commit the sanitized OD-27 G4-retry, G5 and G6 reports first.
  - Then, under a separate exact grant, run the post-lease-expiry receipt case
    described in `docs/evidence/l1l2/WORKER-RECOVERY-OFFLINE-01.md`.
  - Do not repeat consumed grants.

## F. [N] Automated L2R (all mandatory cases)

1. **Admission.** Under the shared lock, run `admission.admit(store, runtime_fd, selector, …)`.
   The startup gate refuses while any interrupted run left residue.
2. **Execution.** Run the 24-case manifest v5 profiles serially (`main`,
   `fault-presend`, `fault-unknown-outcome`):
   - `L2-FOREIGN-ACTOR` remains an offline negative;
   - the fault profiles kill the worker after transport and before settlement,
     then recover against the same disposable cluster.
3. **Acceptance.** Run `l2r_acceptance.accept(profiles, manifest, binding)`.
   PASS requires all of the following:
   - every case is present, in order;
   - SQL, journal, bot and client receipts agree;
   - there is no duplicate user-visible delivery;
   - the kill falls inside the window;
   - recovery runs on the same cluster;
   - every profile has a clean store cleanup record and a clean `cleanup_profile`
     record.

   Any other result is NOT-PASSED.

## G. Evidence verification and cleanup

- Verify every sealed or aggregate evidence digest against the run binding.
- Confirm the following:
  - credential media and run-binding files are zeroized and removed;
  - QEMU, the connectors and the role units have stopped, with witnessed
    cgroups;
  - no orphan runtime directory remains;
  - the recovery fence is closed.
- For an interrupted run, use `cleanup.owner_confirm_cleanup` only when its
  unit and process witnesses are recorded.
- Commit only sanitized reports.
- States are recorded per package as: source-complete → independently reviewed
  → environment-qualified → native-accepted.
