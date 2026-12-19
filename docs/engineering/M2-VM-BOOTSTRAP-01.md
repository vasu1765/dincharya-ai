# M2-VM-BOOTSTRAP-01 / M2-L1-FINAL-01

## Engineering checkpoint — 19 December 2026

The Director's owner-launched HYBRID-02 architecture and its automated
[qualification handoff](HYBRID-02.md) are ready for owner operation. VM bootstrap
source work proceeded in parallel, without QEMU, PostgreSQL, guest installation
or native acceptance. The focused source suites passed 41 HYBRID tests, five
retained self-tests, 32 VM guest/installer/host tests and 21 existing timeshift
tests using the existing `~/venvs/m2-context-safe` interpreter (99 total).

- `tools/uat/isolated/vm_bootstrap.py` implements 60-second readiness, a consumed
  journey marker, sealed source/input equality, protected raw media, the fresh
  PostgreSQL 17.11 backend, migration digest validation, router check, staged
  child frame, clean stop, report readback, failure invalidation and poweroff.
- [Owner installer](../../tools/uat/isolated/vm_bootstrap_install/README.md)
  supplies the deterministic guest build-copy installer and ordered systemd
  units. It checks actual prepared-runtime version pins and both inventories,
  configures guest hardening, and enables the journey for a later authorized
  boot. No service or VM has been started.
- `timeshift.py` now enforces the host identity mapping `dincharya-vm-time`,
  root-owned protected executables/media and all parents, and verified QEMU exit
  and owned-directory identity before cleanup. Phase time windows, migration
  bytes, case manifest, guard, and exact external grant remain preserved.

Independent review, verified owner test/agent launchers, actual prepared image
and build provenance, exact venv path, guest service/device/mount readback,
clock-watchdog investigation and the separate owner provisioning/execution
approvals remain open. The prepared VM is unchanged. A source-only pass cannot
establish native mount, systemd, PostgreSQL, KVM or RTC behaviour.

Director assignment, 2026-12-15 IST. Engineering only; no native execution grant. Base PR52 c00015559cc4b79d293541a25a27cf2efd8dae38. Preserve PR52 and PR53; do not merge, rebase or overwrite owner work. Claude developer, Codex independent reviewer, subject to subscription availability and existing OD-20/26 limits. Reconcile local unpushed changes before integration. No paid inference.

## Runtime checkpoint
Owner-reported v3 automated provisioning passed: Debian 12.9, PG17.11, CPython3.12.3, nine runbook-pinned wheels verified against PyPI, pip check, binary psycopg, UTF8 Hindi roundtrip, socket-only SQL server version 170011, SQL/Python delta 0.000745s, loopback, NTP masked, TSC, no failed units, clean PG shutdown. Runtime candidate SHA256 ca9989dc7db1ac09397a79e58d326ab616c205c89592053aec88761196fe80ab. Owner retains image and evidence locally. This is reported infrastructure smoke evidence, not native acceptance or an independently qualified image. Do not re-run v3. Historical signed Debian snapshot 20250112T000000Z supplemented DVD1; record all package hashes, signed indexes, source signature fingerprint, tool pins, inventories and runtime provenance; review deviation. Earlier clock watchdog warnings remain open. Earlier failed copies remain quarantined, not cleanup targets.

## Bootstrap engineering
Implement against tools/uat/isolated/NATIVE-TIMESHIFT.md and existing timeshift code, not a parallel test harness. Inspect actual APIs and manifest before coding. Reuse existing frame codecs, guest_inputs, read_launch_request, record_cluster, run_guest_child. Preserve original runtime candidate; make a separate owner-controlled build copy. Automated, noninteractive first-boot readiness (60s) and journey (300s), ordered before login, no reentry. Read-only raw input /dev/vdb (ro,noload,nodev,nosuid,noexec), exact reviewed export plus public fixtures, unmounted 65536-byte /dev/vdc evidence frames, fresh overlay /dev/vda. Dedicated PG identity; initdb --encoding=UTF8 --auth-local=trust --auth-host=reject; record control-file system ID before start; socket-only listen_addresses='', version and empty schema checks, 56 validated migrations in order psql -X -v ON_ERROR_STOP=1, existing router check, child with assertions enabled. Distinct clusters per phase. Stop PG within 15s and poweroff after report flush, fail closed on errors. Host phase 420s, total 900s, reserve 60s cleanup; verified owned PID exit before deletion. Do not change host time. Actual RTC phase times, 400-day horizon and 300s sunrise guard unchanged.

Provide deterministic owner-invoked installer, offline test suite (malformed frames, missing input, invalid migration chain, boot timeout, PG failure, child failure, report flush and cleanup failures), sanitized evidence and exact rollback instructions. No manual functional actions. No secrets/passwords/raw transcripts in Git. Remove guest interactive credentials, SSH keys and services, network/time agents, swap risk and test DB residue before sealing. Confirm root-owned standalone base/input and parent protections; use actual existing dincharya-vm-time identity with explicit reviewed mapping to generic runbook account. No sudoers/polkit agent grants; shared sudo/docker account is not an independent privileged boundary. External owner authority remains separate. Keep native fences intact. Future-date infrastructure qualification is separate owner-approved scope; compare realtime/SQL/Python/emulated RTC and host monotonic/realtime across two serial KVM-only boots. Clock warning investigation and timing evidence must not be replaced by smoke delta. Independent reviewer must check changed paths, installer, runtime boundary, cleanup, provenance and exact image hash before native acceptance grant.

## Parallel final L1 readiness
Read docs/evidence/l1l2/OD26-REGRESSION.md. Preserve frozen 1993a7b0f120fc62501b74446e1f1d5af0d03cc8 candidate, tree and 56 migration pins. Civil digest 80275dc1f7b684ea5e801e9ab6d9ff08181f89d95f499c307099ebb0079c547d (22 expectations); lunar 4330bb3352ef2e95b15874e23d3903933dbad377d4d68157deb2623adf6e9fdd (13). Independent changed-path review and owner re-adoption required before exact grants. Lunar start strictly before 2026-12-19T18:30Z; otherwise independently qualify and adopt successor fixtures; no host clock change. Reconcile owner-reported OD27 G4 retry/G5/G6 success at ed534b5 with remote ledger before claiming durable closure; no re-run of consumed grants. Autonomous post-lease-expiry worker recovery remains unverified. Unchanged asyncio teardown/full-suite blocker remains open. Do not confuse historical 47 expectations with final candidate acceptance. Preserve PR53 cycle-1 and remaining L2R remediation budget; no Telegram/native run under this assignment.

## Deliverables and gate
Draft changes on isolated branch/worktree, reviewable commits, tests with exact commands and counts, findings and disposition, immutable source/export hashes, proposed owner provisioning plan and separate execution plan. Review independently cross-provider, within remaining approved cycle budget. No production migrations, live bot, personal data, startup, merge, or native acceptance. If quota or deadline blocks progress report exact blocker and retain work; do not substitute same-provider review or silently widen grants.

## Remaining M2 engineering dispatch queue

The [completion ledger](../M2_L1_L2_COMPLETION_LEDGER.md) and
[OD-26 regression record](../evidence/l1l2/OD26-REGRESSION.md) control the exact
existing evidence. Use separate owner-approved package files with a verified
40-character base, disjoint explicit writable paths, immutable test inputs and
bounded focused test commands. Codex subscription implementation and Claude
Sonnet subscription review are the default qualified coordinator pair. Use the
subscription default model and economy of scope, reserving a second cycle only
for actual findings or deterministic test failures. Confirm allowance before
any dispatch; never use a paid fallback or silently reopen consumed budgets.

| Package | Exact starting checkpoint / scope | Focused verification and next gate |
| --- | --- | --- |
| TEST-INFRA-01 | Owner-adopted commit of this handoff. Review guest bootstrap, installer, `timeshift.py` and their changed tests. | Guest/installer/host mocked suite and existing timeshift tests; independent review of exact source, runtime and sealed artifacts before provisioning. Two review cycles maximum within existing budget. |
| M2-L1-FINAL-01 | Frozen `1993a7b0f120fc62501b74446e1f1d5af0d03cc8`. Retain historical export and 56-file chain. | Changed-path civil/lunar and re-adoption checks; preserve 22 civil and 13 lunar expectations. Owner re-adoption and exact grants. If lunar start is outside the pinned window, a separately qualified successor pack is required. |
| M2 worker recovery | Reconcile OD-27 owner-reported retry/G5/G6 at `ed534b5` against the remote ledger before selecting changes. Autonomous recovery after lease expiry is unverified. | Targeted `test_uat_native_worker.py` and `test_reminder_worker.py`; exact archive and recovery evidence, never repeat consumed grants. Read-only reconciliation first, then scope any changed files. |
| L2R remaining remediation | Draft PR #53 cycle-1 `39e26aba1b060f61a2766bda67d24c107fa135ea`. Preserve joint framed adapter and independent SQL/journal oracle. | Guest-service provisioning, fault/recovery backend and cleanup aggregation; focused isolated Telegram tests and consolidated independent review. Two remaining remediation cycles total. No real Telegram or native dispatch under this source assignment. |
| Authorization and L3 | Package E and targeted personal operations remain dependent on completed Level 1/2 engineering and exact owner decisions. | Review existing grant broker and release/custody gates; no broad automatic broker, personal data access or activation. M3 remains gated on complete M2 acceptance. |

These assignments are checkpointed for later exact-path package authoring after
reconciliation of the active branches and owner acceptance. The reviewed base
and immutable test contract must be selected before dispatch; no authorization
or current remote closure is inferred from the historical local ledger.
