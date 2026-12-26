# FS-17 Authority lifecycle, custody and recovery authority

Purpose: specify what "authority" means (the right to schedule, publish and send), how it is granted, withdrawn, fenced and restored, how the roles are separated, and how the owner stops everything.

Sources: `docs/REC001A_QUALIFIED_AUTHORITY_RECOVERY.md` (design), `docs/REC001B_AUTHORITY_JOURNAL.md`, `docs/REC001B_OWNER_DECISIONS.md`, `docs/REC001C_JOURNAL_HARDENING.md`, `docs/REC006_FRESH_CLUSTER.md`, `docs/INT005_RECOVERY_READINESS.md`, `docs/M2_ATTENDED_RELEASE.md`, `docs/OPS003_LOCAL_CHECKPOINTS.md`, `docs/M2_OPERATIONAL_RELEASE.md`, `docs/M2_PLANNED_CUTOVER.md`, `docs/M2_REMAINING_GATES.md`; code `dincharya/authority_journal.py`, `recovery_inspection.py`, `recovery_activation.py`, `journal_operations.py`, `journal_runtime.py`, `operational_custody.py`, `planned_cutover.py`, `daily_launcher.py`, `scripts/daily-role-setup.py`, `scripts/reviewed-grant-abort.py`; migrations `database/personal/0003`, `0019` to `0026`, `0030`, `0031`, `0032`.

Highest evidence level: **E3 Synthetic native.** Fresh-cluster recovery and activation, receipt reconciliation, stale-grant denial and crash boundaries on disposable PostgreSQL 17 with mocked, local custody (`docs/REC006_FRESH_CLUSTER.md`, `e798d909e4a577ccc20aea1120f7e8deec25bc25`, final archived-grant case `0b8f702589854bdc0c5edebc19925ce758a6bc77`). **Real independent custody (head, key, receipt vault), real host-loss recovery and production recovery approval are not accepted**: `docs/M2_REMAINING_GATES.md` calls actual independent custody and attended recovery provisioning "open".

Related: [FS-18](FS-18-journal-integrity.md) (the journal itself), [FS-19](FS-19-backup-recovery.md), [FS-16](FS-16-owner-approval.md), [FS-20](FS-20-runtime-lifecycle.md), [FS-09](FS-09-forecast-publication.md) (publication grants), [FS-08](FS-08-calendar-qualification.md).

Register mapping: SEC-01, SEC-02, SEC-03 (R), OPS-05 (availability and recovery, M), OPS-06 (expiry, M). Recovery requirements REC-001A/B/C, REC-006 and INT-005 are engineering items, not register items.

## Roles (least privilege)

| Role | Purpose | Notes |
| --- | --- | --- |
| `personal_gateway` | Telegram-facing reads and owner decisions through scoped functions. | Direct `ui_decide*` revoked once journaled (0019). |
| `personal_worker` | Claim and finish reminder slots. | Cannot approve. |
| `personal_operator` | Operate and checkpoint. | |
| `personal_observer` | Read-only `beta.health()`. Observer-only role. | Cannot mutate; used for health and drained-lock checks. |
| `personal_backup` | `pg_dump` and restore reads. | Needs explicit SELECT on every new table (0029 precedent). |
| `personal_journal_attestor` | Attests journal intents before mutation. | Separate from approvers. |
| `personal_lunar_reviewer`, `personal_lunar_publisher` | Grant and publish a lunar profile. | Reviewer and publisher identities stay separate. |
| `personal_cutover_reviewer`, `personal_cutover_executor` | Planned cutover and renewal (0030). | |
| `personal_executor`, `personal_candidate` | Migration and ownership. | Migration-time only. |

Setup helper `scripts/daily-role-setup.py` handles four distinct scoped logins (`personal_gateway`, `personal_worker`, `personal_observer`, `personal_backup`); the attended release also opens the attestor and operator logins. Test roles and old mutation grants must stay out of the target.

## FS-17.1 Authority epochs, grants and withdrawal

| Field | Content |
| --- | --- |
| Requirement identifier | FS-17.1 |
| Purpose | Make every consequential permission explicit, versioned, expiring and revocable, and make a restore unable to resurrect revoked or consumed authority. |
| Supported commands and natural-language inputs | None in Telegram. Operator tools: `scripts/publish-lunar-inventory.py`, `scripts/reviewed-grant-abort.py`, `scripts/daily-cutover.py`, `scripts/rehearse-release-migration.py custody`. |
| Preconditions | Attended session, STOP in place, journal and independent tip provisioned. |
| Business rules | Single authority row with an epoch (`beta.authority`); only the owner and bot recorded there may act. Journal events typed by lifecycle: grant authorization, profile publication, withdrawal, approval consumption, reminder, checkpoint, epoch renewal, recovery activation. A committed or unresolved withdrawal blocks later positive authority and wins over any older profile row. Restored grants never authorize automatically; a grant from before an epoch renewal is denied (`42501`) even if unexpired. A grant is version-numbered (authorization version 1 only; no automated recovery for an expired unpublished grant needs version 2). Journal records alone never justify publication, scheduling or delivery. `beta.fence_restore()` renews the epoch, disables authority, expires pending proposals, cancels pending slots and quarantines `sending` work. Activation of a recovered epoch needs a matching renewed epoch, an exact independent tip, an inspected history and a one-use owner-reviewed activation (`recovery_activation.plan_review`, `stage_activation`, `activate`). |
| Step-by-step process flow | 1. Restore with authority disabled (FS-19). 2. `inspect_recovery` reports unresolved intents, withdrawals, delivered keys and blockers. 3. `plan_review` binds checkpoint, archive and database-head digests to the renewed epoch. 4. Owner authorization over the exact review and expiry. 5. `activate` writes the activation record; one-use temporary permit lifecycle row (0026). |
| Relevant state transitions | See diagram. |
| Approval requirements | Exact owner authorization per grant, publication, recovery and activation ([FS-16](FS-16-owner-approval.md)). Reviewer and publisher are separate technical roles; the owner decision is separate from technical attestations. |
| Expected outcomes | Only the newest owner-authorized recovery generation can activate; older generations and stale epochs stay disabled. |
| Error handling | Missing, stale, divergent or invalid history disables activation (`InvalidTransition`, `TrustedHeadError`, `MissingHistoryError`, `AppendIndeterminate`). Unresolved withdrawals and uncertain deliveries are blockers, never inferred. |
| Edge cases | Pre-activation journal key replacement: a parked database with exactly one finalized cutover and no journaled authority mutation can replace the journal key and stream (`docs/M2_JOURNAL_REPLACEMENT.md`, migration 0031, `dincharya/journal_replacement.py`); a journal that already authorized work needs a different review. A failed lunar grant is resolved by `scripts/reviewed-grant-abort.py` under owner review. |
| Database impact | `beta.authority`, `journal_intent`, `journal_operation`, `cutover_release`, `cutover_progress`, `cutover_final`, `lunar_authorization*` (0016 to 0018, 0032), `recovery_*` objects (0022 to 0026), `beta.fence_restore`. |
| Implementation paths | `dincharya/authority_journal.py`, `dincharya/recovery_inspection.py`, `dincharya/recovery_activation.py`, `dincharya/journal_operations.py`, `dincharya/journal_runtime.py`, `dincharya/planned_cutover.py`, `dincharya/journal_replacement.py`. |
| Associated automated tests | `tests/test_authority_journal.py` (22), `test_segmented_journal.py` (10), `test_recovery_inspection.py`, `test_recovery_activation.py`, `test_journal_operations.py`, `test_journal_runtime.py`, `test_planned_cutover.py`, `test_lunar_approval_contract.py`; native `tests/native_fresh_recovery.sh`, `tests/journal_restore_fence.sql`, `tests/native_planned_cutover.py`, `tests/native_journal_replacement.py`. |
| Manual acceptance examples | Attended and not yet performed on the personal database: after a synthetic restore, confirm authority reports disabled, no enabled rows, one epoch; attempt a publication under an old grant and expect denial. |
| Known limitations | `recovery_activation.owner_tag` uses an ephemeral synthetic HMAC key (isolated candidate); the production owner signature scheme for recovery activation is a separate procedure. Rollback of both journal and trusted head is undetectable by the library alone. Complete host loss always needs fresh owner authorization. No automatic failover. |
| Evidence level | E3 (synthetic, mocked custody). |

## FS-17.2 Custody and separation of failure domains

| Field | Content |
| --- | --- |
| Requirement identifier | FS-17.2 |
| Purpose | Keep the journal key, the independent head, the receipt vault, backup keys and recovery keys in separate protected places so no single loss silently erases or forges history. |
| Supported commands and natural-language inputs | None. Mounts and manifest per `docs/OPS003_LOCAL_CHECKPOINTS.md`; `ops/daily-custody.yaml`. |
| Preconditions | Owner-only directories (mode 0700), regular owner-only files (mode 0600), no hard links. |
| Business rules | `launch.json` (mode 0600, at most 8192 bytes) carries `version`, `revision`, `host`, `approval_sha256`, `epoch`, `expires_at`, `journal_root`, `tip_root`, `receipt_root`; it expires with the approval. `journal.key` (32 bytes) and `receipt.key` (32 bytes) must differ; the independent `head.json` and `custody.lock` sit in the tip root; the roots must not nest. No ambient `PG*` environment. Keys and credentials never enter Git, chat or logs. The recovery private key stays separate from the running operator and routine storage. |
| Step-by-step process flow | `daily-host.sh` verifies mounts and the manifest digest; `daily_launcher.provision` re-verifies and opens the journal against the independent tip. |
| Relevant state transitions | provisioned, verified, bound to window, expired. |
| Approval requirements | Owner approves the exact custody SHA-256 and activation window. |
| Expected outcomes | Runtime starts only with consistent custody, else stops. |
| Error handling | `InvalidTransition("Launch custody ...")`; `scripts/daily-host.sh` exits on mode or digest mismatch. |
| Edge cases | Passfiles are inspected with `lstat`, never opened by the `custody` check; the tip epoch must equal the live epoch. |
| Database impact | None directly. |
| Implementation paths | `dincharya/operational_custody.py` (`private_root`, `FileHeadCustody`, `FileReceiptCustody`), `dincharya/daily_launcher.py`, `scripts/rehearse-release-migration.py custody`. |
| Associated automated tests | `tests/test_operational_adapters.py` (7), `tests/test_release_rehearsal.py`, `tests/test_attended_trust.py`, `tests/test_recovery_activation.py`. |
| Manual acceptance examples | Run the read-only `custody` check and expect pass with tip epoch equal to live epoch and journal scrub age within 24 hours. |
| Known limitations | Actual independent custody and storage durability are unqualified; the synthetic fixtures use local mounts. Google Drive is a separately unqualified off-device option (`scripts/daily-drive-upload.py`). |
| Evidence level | E2 (tooling) and E3 (synthetic). |

## FS-17.3 Emergency STOP and observer-only monitoring

| Field | Content |
| --- | --- |
| Requirement identifier | FS-17.3 |
| Purpose | Let the owner halt all consequential activity instantly without sending Telegram data or changing the schedule. |
| Supported commands and natural-language inputs | Not Telegram. Create the protected file `STOP` in the operator directory (mode 0600 in a 0700 directory), for example `install -m 600 /dev/null "$OPERATOR_ROOT/STOP"`. SIGINT and SIGTERM also stop the loop. |
| Preconditions | Host access. |
| Business rules | STOP is checked by `daily-host.sh` (refuses to start), by `provision`, and every loop iteration through `stopped()` (also checks the approval window); the transport refuses outbound calls when stopped. STOP is applied without waiting for authorization. The owner alone removes STOP, at the exact approval checkpoint. After STOP, wait for the operator to exit, then re-check the observer and both locks; preserve ledgers, ciphertext and journal. Never replay an uncertain attempt. |
| Step-by-step process flow | `touch` STOP; loop exits at the next check; observer (`beta.health()` as `personal_observer`) shows poller and worker off; inspect the paired ledger. |
| Relevant state transitions | running to stopped; stopped to running only on a fresh exact approval. |
| Approval requirements | None to stop; owner approval to release. |
| Expected outcomes | No further sends or writes. |
| Error handling | A failed check or expired window ends the run with a sanitized error (`safe_exception_class`). |
| Edge cases | The compose services use `restart: "no"`; there is no restart loop that could outlive STOP. |
| Database impact | Gate functions refuse after expiry (`journal_live_gate`). |
| Implementation paths | `dincharya/daily_live.py` (`run`, `stopped`), `scripts/daily-host.sh`, `scripts/daily-health.sh`, `dincharya/checkpoint_pg.py` (`health`), `dincharya/beta_observer.py`. |
| Associated automated tests | `tests/test_daily_live_release.py`, `tests/test_attended_operator.py`, `tests/test_supervised_bootstrap.py`; native `tests/run_supervised_daily.sh`, `tests/attended` suites. |
| Manual acceptance examples | While the daily runtime is running in a window, create STOP and confirm it exits within one polling cycle and sends nothing further. |
| Known limitations | STOP cannot cancel an in-flight Telegram request; that outcome is then `uncertain` (see [FS-13](FS-13-reminders.md)). Acer is documented as under STOP at the base commit. |
| Evidence level | E3 (supervised STOP accepted at `624327f684e41dbd52da5c48076ca88c58474821`, `docs/DAILY_RELEASE.md`). |

```mermaid
stateDiagram-v2
    [*] --> Parked: STOP present
    Parked --> Provisioned: custody verified, owner approves exact digests
    Provisioned --> Active: owner removes STOP inside window
    Active --> Parked: STOP created or window expired
    Active --> Fenced: restore or epoch renewal (beta.fence_restore)
    Fenced --> Inspected: inspect_recovery (read-only)
    Inspected --> Reviewed: plan_review bound to checkpoint, archive, tip
    Reviewed --> Active: owner-authorized one-use activation
    Fenced --> Parked: any check fails
```

## Verification classes

Mocked: custody ports, ephemeral keys. Deterministic: journal and activation tests. Synthetic native: REC-006 journey and upgrade. Actual-data rehearsal: none documented. Live: none.

## Open inconsistencies

1. `docs/M2_OWNER_EXIT_DECISIONS.md` and the attended checklist describe an 8-role target (gateway, worker, attestor, operator, backup, observer plus reviewer/publisher); `scripts/daily-role-setup.py` provisions only four. The other logins come from later migrations and attended steps; the full list at activation was not confirmed.
2. The design `REC001A` calls Drive the off-device target and proposes Acer-to-VPS recovery; the owner decisions (`REC001B_OWNER_DECISIONS.md`) approve Drive only after separate qualification, and the attended release accepts local-only custody. Only the owner decisions are authoritative.
3. `docs/M2_REMAINING_GATES.md` row P3/2E says recovery accepted in isolated scope while actual custody is open; consistent but easily misread.
