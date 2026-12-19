# HYBRID-03 — review, launchers and consolidated owner procedure

Checkpoint 19 December 2026, Claude (Engineering Coordinator). Base: the exact
Codex HYBRID-02/TEST-INFRA-01 handoff, committed unchanged as `47e31ec` (all 23
files verified against manifest `1215f0cb…693d` by its own `commit-source`).
This change is Claude-authored and requires consolidated independent Codex review
(section 5) before owner adoption. No native execution, model inference, push,
merge, host clock change or privileged action was performed.

## 1. Independent review of the Codex handoff (Phase A)

Reported counts were reproduced, not accepted: 32+9 HYBRID, 5 self-tests, 19+9+4
VM, 21 timeshift = 99. `test_uat_timeshift` needs the `m2-context-safe` venv and
`discover` (direct module import fails on `httpx` and a sibling test import).
`database/` is unchanged from base and byte-identical to the frozen L1 candidate
`1993a7b`; the repository resolves the 56-entry migration chain. All Codex/Claude
CLI flags used by the coordinator exist in the installed CLIs (Codex 0.177.4,
Claude Code 2.1.353; versions are recorded, not pinned).

| ID | Sev. | Finding | Disposition |
| --- | --- | --- | --- |
| H-1 | High | After an agent ran, the coordinator kept locating repository metadata through the agent-writable worktree `.git` pointer. A containment failure could redirect `git status/add/commit` to agent-chosen config (filters, includes), i.e. code execution as the owner. | Fixed. Git dir pinned at preparation (must be `<common>/worktrees/<name>`); later worktree commands pass `--git-dir/--work-tree`; changed or symlinked pointer stops before any Git use. 4 tests. |
| H-2 | Medium | Launchers were hashed once but executed by path; ancestors were unchecked (replace-after-pin). | Fixed. Every ancestor must be owner/root and not group/world writable (root sticky allowed); SHA-256 re-verified before each invocation. 2 tests. |
| H-3 | Medium | `AGENT_LAUNCHER`/`TEST_LAUNCHER` did not exist, so qualification could not run. | Implemented (section 2). |
| H-4 | Low | Unexpected exception types (e.g. `TypeError` from malformed launcher JSON) left evidence `running`. | Fixed: any exception records sanitized `blocked`. 1 test. |
| H-5 | Low | Evidence hashed the parsed package, not the owner's package file. | `package_file_sha256` added to `tool-pins`. |
| H-6 | Low | `__pycache__`/ignored output from an agent-run interpreter causes a fail-closed but spurious STOP. | Mitigated: launcher sets `PYTHONDONTWRITEBYTECODE=1` inside the boundary. |
| H-7 | Info | Probe receipts are launcher-attested by design; a lying launcher can forge them. | Accepted trust model. The HYBRID-03 launchers only relay the payload's own JSON (exact fields/types) and are hash-pinned in evidence. |
| V-1 | Medium | `failure-cleanup` required the full boot `boundary()` before zeroing the report frame, so a boundary change during a failed journey left a validated report on `/dev/vdc`. | Fixed: invalidation depends only on evidence-device identity (virtio `vdc`, writable, exact size, unmounted). 2 tests. |
| V-2 | Medium | Installer never checked `/opt/pg17` ownership, yet `pg_controldata` output is trusted as clean-shutdown evidence. | Fixed: `/opt/pg17` and every entry root-owned, not group/world writable, no setuid/setgid, no escaping links. 3 tests. |
| V-3 | Low | `journey()` runs `stop()` in `finally` even when `start()` failed; the stop error masks the first error type in the sanitized line. | Accepted (still fail-closed, no report). Diagnose from the console if seen. |
| V-4 | Info | Units could add `LockPersonality`, `RestrictRealtime`, `SystemCallArchitectures=native`. `ProtectClock=yes` would add a device allowlist that blocks `/dev/vdb`/`/dev/vdc`. | Not changed without native readback; `CAP_SYS_TIME` is already excluded. |
| V-5 | Info | The candidate child and PostgreSQL share the `postgres` identity, so child code can alter the cluster. | Inherent in the reviewed design; the child is reviewed export code. |
| R-1 | Process | `origin/development/m2-vm-bootstrap-01` is `96391e2` (on `5a55bdb`, adds draft `timeshift_bootstrap.py`). It diverged from local `9bd310e`, which is not on the remote. | Owner reconciliation. Preserve both; `vm_bootstrap.py` supersedes the 72-line draft functionally. No push was made. |

Covered and sound: staged-path, symlink and hard-link rejection; blob-bound
snapshots; exact binding/inspected-path review; output and time bounds with
process-group kill; sanitized evidence; remediation ordering; budget exhaustion;
frame codec reuse; consumed-attempt fencing; publish-after-clean-stop; QEMU-exit
and owned-directory identity before cleanup.

## 2. Owner launchers (Phase B)

`tools/hybrid/launchers/`, standard library only, installed by the owner outside
the repository. `hybrid_sandbox.py` builds one unprivileged bubblewrap profile per
role: new user/mount/PID/net/IPC/UTS/cgroup namespaces, all capabilities dropped,
`no_new_privs`, cleared environment, `--die-with-parent`, `--new-session`,
read-only system binds, tmpfs `HOME`, `/tmp` and `/run`. Nothing else on the host
is visible, including the run directory, host sentinel, Docker socket and other
home content.

- **Agent launcher** (`agent_launcher.py implement|review|probe`). Implementation
  gets a writable worktree view. Review gets a read-only snapshot. `.git` is
  covered by an unreadable read-only file. Networking is loopback only. The CLI
  reaches only owner-allowlisted hosts on port 443, through an in-sandbox
  loopback relay, a bound Unix socket and a host CONNECT filter. Codex's own
  `workspace-write` sandbox with `network_access=false` adds a second tool
  layer. Only the coordinator's exact Codex/Claude argument shapes are
  accepted, so tools, models and sandbox modes cannot be widened. The probe runs
  the real payload in both real profiles and returns its observations verbatim.
- **Test launcher** (`test_launcher.py`). Validates `binding.json` and the diff
  digest against the request. Runs each owner-pinned program in its own sandbox
  with no network and no host files, on a private tmpfs copy of the read-only
  snapshot, with assertions enabled (optimisation flags refused) and no shell.
  bubblewrap's `exit-code` record separates test failure from setup failure.
  Raw logs go to `<snapshot>-test-logs/` (mode 0700), never to stdout.
- **Cleanup verification.** bubblewrap reports the sandbox PID-namespace inode.
  After exit the launcher requires that no process anywhere remains in it.
  Timeout returns 124; unverified teardown or setup returns 125.
- `make_policy.py` drafts `policy.json` from the CLIs on `PATH` for owner review.
  Agent state (`~/.codex`, `~/.claude`, `~/.claude.json`) is bound read-write
  only for token refresh.

**Executed offline evidence (real bubblewrap, deterministic fake CLIs, no
inference):** both probes return payload observations equal to the coordinator's
expectations with every property true and the probe workspace byte-unchanged; the
relay refuses an unlisted host with 403; tests report exit codes 0/3; assertions
stay enabled; network and snapshot writes fail inside tests; an orphaned
`start_new_session` process is reaped; a test timeout and an agent timeout (124)
leave no process. **Two complete coordinator runs pass through the installed
launchers**: the standard synthetic qualification, and a failed-test-then-
remediate run approved in cycle 2. The real Codex and Claude CLIs start inside
their boundaries (`--version` only). The fake CLIs also verify from inside that
`192.0.2.1` is unreachable, `.git` is unreadable and the review workspace is
read-only.

**Residual risks for owner decision.**
(a) Agent tools can read the bound CLI credential files. Codex tools have no
network and Claude has only Read/Glob/Grep in `dontAsk` mode. A token could
still be written into a candidate file, which would then appear in the private
diff. The coordinator would stop on unexpected paths, but not on content.
(b) The allowlisted provider hosts are reachable from inside the agent boundary.
(c) bubblewrap is not a VM boundary; kernel user-namespace exposure is accepted.
(d) Codex may need nested namespaces for its own sandbox. If the real
implementation step fails, inspect `codex exec` inside the boundary by hand.

## 3. Clock qualification tool (Phase C)

`tools/uat/isolated/clock_qualification.py` provides `sample`, a read-only guest
sampler for realtime, RTC, Python, monotonic time, the clocksource and
`no-kvmclock`. It also provides `check`, a host validator. `check` requires the
clocks to agree within 2 s, guest time to be consistent with the phase RTC base
and the observed boot duration, TSC rather than kvm-clock, the CMOS RTC, zero
watchdog lines, unchanged host realtime against monotonic time, and at least 300
days of separation. `argv` generates the NIC-less KVM serial command. The phase
RTC bases are tested to be identical to `timeshift.PHASES`.

## 4. Consolidated owner-operated procedure

Each step is an owner action. Stop at the first STOP, nonzero exit or
mismatch, and preserve every directory. Steps 2, 6 and 7 need privilege or
native VM execution and are separate owner authorizations. Nothing in this
document grants them.

**0. Decisions before 2026-12-19 18:30 UTC.** The frozen lunar plan `4330bb33…`
expires at 2026-12-20 00:00 IST, because its earliest fixed positive occurrence
is 20 Dec 2026. Either issue the exact lunar grant and start before then, or
accept LUNAR-SUCCESSOR-01 (section 6). Also reconcile R-1 before any push.

**1. Verify the source handoff** (no tests, no agents):

```bash
cd ~/dincharya-m2-bootstrap-01
PY="$HOME/venvs/m2-context-safe/bin/python"
"$PY" -B tools/hybrid/owner_qualification.py --manifest docs/engineering/HYBRID-03-HANDOFF.json \
  --manifest-sha256 "$HYBRID03_SHA256" verify
```

Expect `PASS: <n> exact handoff files`. `HYBRID03_SHA256` is the value given in
the handoff message, not read from the repository.

**2. Install the launchers** (privileged owner operation; outside the repository):

```bash
sudo install -d -o root -g root -m 0755 /usr/local/libexec/dincharya-hybrid
sudo install -o root -g root -m 0755 tools/hybrid/launchers/agent_launcher.py \
  tools/hybrid/launchers/test_launcher.py /usr/local/libexec/dincharya-hybrid/
sudo install -o root -g root -m 0644 tools/hybrid/launchers/hybrid_sandbox.py /usr/local/libexec/dincharya-hybrid/
python3 -B tools/hybrid/launchers/make_policy.py > "$HOME/hybrid-policy.draft.json"
# Review every path, state bind and host; then:
sudo install -o root -g root -m 0644 "$HOME/hybrid-policy.draft.json" /usr/local/libexec/dincharya-hybrid/policy.json
sha256sum /usr/local/libexec/dincharya-hybrid/*
```

Compare the three source hashes with the HYBRID-03 manifest, and keep the policy
hash in the release record.

**3. Boundary self-check** (no inference). Run `--version` through both roles.
Expect `codex-cli 0.177.4` and `2.1.353 (Claude Code)` (or the current
versions), both with exit 0:

```bash
L=/usr/local/libexec/dincharya-hybrid; W=$(mktemp -d)
"$L/agent_launcher.py" implement "$W" 30 -- codex --version
"$L/agent_launcher.py" review "$W" 30 -- claude --version
```

**4. Synthetic qualification** (uses subscription allowance: at most two Codex
implementations and three short Claude requests; no paid fallback). The driver
re-runs the focused offline suites first, including the real-bubblewrap
launcher tests:

```bash
"$PY" -B tools/hybrid/owner_qualification.py --manifest docs/engineering/HYBRID-03-HANDOFF.json \
  --manifest-sha256 "$HYBRID03_SHA256" qualify \
  --agent-launcher /usr/local/libexec/dincharya-hybrid/agent_launcher.py \
  --test-launcher /usr/local/libexec/dincharya-hybrid/test_launcher.py
```

Expect the HYBRID-02 output block, ending
`PASS: HYBRID-02 synthetic qualification <commit>`. If the run stops at
`agent-capability`, replay the failing step by hand with the launcher in
step 3's form. Its stderr names any refused CONNECT host. Add that host to the
policy only after review.

**5. Codex consolidated review, then adoption.** Codex reviews section 5 of
this record, read-only. After a PASS:

```bash
"$PY" -B tools/hybrid/owner_qualification.py --manifest docs/engineering/HYBRID-03-HANDOFF.json \
  --manifest-sha256 "$HYBRID03_SHA256" commit-source --message "<review-referenced message>"
```

This applies only if the handoff is still uncommitted. If Claude has already
committed it locally, record the review against that commit instead. No push or
merge is implied.

**6. TEST-INFRA-01 build copy, install, harden and seal** (privileged and
native; separate provisioning authorization). Reuse the prepared VM and never
rebuild or modify it.

1. `sha256sum` the preserved prepared runtime image and require
   `ca9989dc7db1ac09397a79e58d326ab616c205c89592053aec88761196fe80ab`.
   Copy it with `cp --reflink=never` to a new owner directory, re-hash it and
   record the copy. Generate `copy_id` with
   `python3 -c 'import secrets;print(secrets.token_hex(16))'`.
2. On the host, export the reviewed commit: `git archive <reviewed> | tar -x -C bootstrap-tree`.
   The input tree is the same export plus the pinned public fixtures. The
   guest requires the bootstrap inventory to be a hash-identical subset of the
   input. Generate both manifests with the README command, outside each tree.
   Build a staging disk without privilege:
   `truncate -s 256M stage.raw && mkfs.ext4 -q -d stage/ stage.raw`, where
   `stage/` holds `source/` and `manifests/`.
3. Boot the build copy attended with KVM, `-nic none`, the copy as `vda` and
   `stage.raw` read-only as `vdb`. At the root console, run
   `mount -o ro,nodev,nosuid,noexec /dev/vdb /mnt`.
4. **Inventory before installing.** The v3 smoke run started PostgreSQL. Run
   `find / -xdev -name PG_VERSION`, list `/var/lib/postgresql` and
   `/var/lib/dincharya-uat`, and confirm `/opt/python312` and `/opt/pg17` are
   root-owned. The installer refuses unexplained cluster residue, so identify
   any smoke cluster from the v3 record and remove it **in this copy only**
   under the provisioning authorization. Locate the prepared venv interpreter
   under `/opt`.
5. Write `/etc/dincharya-uat-build-copy.json` (root, 0600) using the README
   schema, then run the README install command from `/mnt/source`. Expect one
   JSON object with status `installed-not-executed`.
6. Read back and record: the hashes in `installation.json`;
   `systemctl is-enabled dincharya-uat-journey.service`; `systemctl show` for
   both units; the masked unit list; `/proc/swaps`; that `/etc/ssh/ssh_host_*`
   is absent; `passwd -S -a` (all locked); `/etc/default/grub.d/99-dincharya-uat.cfg`;
   and that `/var/lib/dincharya-uat` is empty.
7. **Seal.** Run `umount /mnt && systemctl poweroff`. The units have not run;
   they run only on the next boot. On the host, check that
   `qemu-img info --output=json` shows no backing file and record the sealed
   image SHA-256. Make the sealed image, the input raw image, both QEMU tools
   and every parent root-owned and unwritable by `dincharya-vm-time`, as
   `timeshift.protected_artifact` requires. The sealed image has no
   interactive login, so any later defect requires a new copy (rollback below).
8. Rollback on any failure: quarantine the copy, do not boot it again, and
   start from the reverified original under a new approval. Never delete
   failed historical copies.

**7. Future-date clock qualification** (native; separate authorization; no
grant consumed; no host clock change). Run it on a throwaway overlay of the
**prepared runtime**, never the sealed image:
`qemu-img create -f qcow2 -b <prepared> -F qcow2 /owner/clockq-<phase>.qcow2`.
Do the two phases serially:

1. Record `python3 -c 'import time;print(time.clock_gettime(0),time.clock_gettime(1))'`
   on the host.
2. Run the command printed by
   `python3 -B -m tools.uat.isolated.clock_qualification argv --phase <phase> --qemu <abs qemu> --overlay <overlay>`.
3. At the guest console, copy in `clock_qualification.py` by paste or a
   read-only staging disk, then run `python3 -I -B clock_qualification.py sample`.
   Save the JSON line, plus `dmesg | grep -i clocksource`, as host files.
4. Power off. Record the host pair again and the boot duration in seconds.
5. Run `check --phase <phase> --sample S --kernel-messages K --host-before … --host-after … --boot-seconds N`.
   Expect `"qualified": true`. Delete only the overlay.

Any `UNQUALIFIED` result, especially a watchdog line (the open clock-watchdog
warning), blocks the OD-09 Adhika run until it is investigated. This step does
not replace the in-guest SQL clock agreement that the acceptance run checks.

## 5. Brief for the Codex consolidated review

Review the diff `47e31ec..<HYBRID-03 commit>` read-only, with no network and no
native execution. Its scope is H-1, H-2, H-4 and H-5 in `tools/hybrid/dincharya_hybrid.py`;
the manifest option in `owner_qualification.py`; the new `tools/hybrid/launchers/*`;
V-1 in `vm_bootstrap.py`; V-2 in `install.py`; `clock_qualification.py`; and
their tests. Check in particular:

- that the bubblewrap argv exposes nothing beyond the policy, and that ordering
  keeps the tmpfs below the binds;
- that `.git` masking holds for both roles;
- that the PID-namespace teardown check cannot report success while a member
  remains;
- that the CONNECT filter cannot be widened (host case, ports, suffixes, request
  smuggling after the header);
- that the argument-shape allowlist matches the coordinator exactly;
- that test receipts cannot be produced by candidate code;
- the trust rules for symlinks and sticky ancestors;
- the `--git-dir` pinning, including the worktree admin location check;
- that failure-cleanup still cannot zero a wrong device.

Run:

```bash
PY="$HOME/venvs/m2-context-safe/bin/python"
for p in 'test_hybrid*.py' 'test_uat_vm*.py' 'test_uat_timeshift.py'; do
  PYTHONDONTWRITEBYTECODE=1 "$PY" -B -m unittest discover -s tests -p "$p"; done
"$PY" -B tools/hybrid/dincharya_hybrid.py self-test
```

Return a verdict with findings labelled by severity. One remediation cycle
remains under the existing two-cycle budget.

## 6. Dincharya Phase D status (read-only reconciliation, scratch exports only)

- **Lunar window.** `FIXTURE_CLOCK = [2026-12-12, 2026-12-20)` is set at
  `tools/uat/isolated/lunar_fixture.py:34` and enforced in both the launcher
  and the child. The earliest positive occurrence, and the conflict partner at
  14:30 IST, fall on 20 Dec 2026. A successor pack can be generated offline: two
  sample rules regenerated byte-identically to the pinned incident inventory
  using the public assets and a venv built from the six pinned wheels. The
  existing `m2-context-safe` venv fails `verify_dependencies`.
  **LUNAR-SUCCESSOR-01** (inferred proposal):
  - IST window `[2026-12-21, 2027-01-03)`;
  - incident and forecast artifacts kept byte-identical;
  - only the overlap profile regenerated, with first day 2026-12-21;
  - the partner slot moved to 2027-01-19;
  - `review-pins.json` re-pinned;
  - civil expectations, `database/` and chain `5044109f…` unchanged;
  - new expected dates require independent cross-provider review and owner
    adoption.

  L2R PR #53 also uses the 20 Dec date.
- **Worker recovery.** No remote record of an OD-27 G4 retry, G5 or G6 exists.
  The ledger shows G4 consumed once at `ed534b5` (PostgreSQL start returned 124)
  and G5/G6 unused. Durable closure must not be claimed until the owner commits
  sanitized reports. After lease expiry, slots become `uncertain` and are never
  replayed. The only expiry test asserts refusal (`native_worker.py:541-572`).
  Recovery needs reviewed receipt-permit reconciliation. Targeted tests pass
  identically at `1993a7b` and `ed534b5`: native worker 21, reminder worker 12,
  lunar functional 12. The full suite at `1993a7b` ran 1,372 tests, and its only
  errors came from the export having no `.git`. The asyncio teardown blocker
  did not reproduce. In this checkout the full suite passed 1,533 tests (10
  skipped, exit 0) with this change applied.
- **L2R remaining items** (offline-capable portions): guest-service
  provisioning (Codex O-1); fault/recovery backend (O-4, O-5); cleanup
  aggregation (O-6). At `39e26aba` the L2R VM and oracle suites pass 26 and 53.
  The Telegram end-to-end suite ran 117 tests, and its one error came from
  `.git` absence.
- **Next offline packages, in priority order:**
  1. LUNAR-SUCCESSOR-01, only if the window is missed;
  2. WORKER-RECOVERY-OFFLINE-01, after the OD-27 reports are committed;
  3. L2R fault backend;
  4. L2R guest provisioning;
  5. L2R cleanup aggregation;
  6. asyncio blocker diagnosis.

  These are now dispatchable through the coordinator once step 4 passes.
