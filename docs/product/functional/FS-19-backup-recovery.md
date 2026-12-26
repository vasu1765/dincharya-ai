# FS-19 Encrypted backup, restore verification and recovery

Purpose: specify how the personal database is backed up as encrypted ciphertext, how a restore is verified in isolation, how rollback evidence is captured and signed, and how a fresh cluster is recovered with authority fenced.

Sources: `docs/M2_ATTENDED_RELEASE.md`, `docs/M2_OPERATIONAL_RELEASE.md`, `docs/OPS003_LOCAL_CHECKPOINTS.md`, `docs/REC006_FRESH_CLUSTER.md`, `docs/REC001A_QUALIFIED_AUTHORITY_RECOVERY.md`, `docs/INT005_RECOVERY_READINESS.md`, `docs/M2_PLANNED_CUTOVER.md`, `docs/M2_REMAINING_GATES.md`, `docs/M2_COMPLETION_READINESS.md`; code `dincharya/beta_archive.py`, `cms_restore.py`, `daily_checkpoint.py`, `checkpoint_pg.py`, `checkpoint_review.py`, `planned_cutover.py`; scripts `scripts/daily-backup.sh`, `daily-restore.sh`, `daily-retention.py`, `daily-drive-upload.py`, `rem01_rollback_verify.py`, `restore-rem01-rollback.py`, `rehearse-release-migration.py`; `tests/native_fresh_recovery.sh`.

Highest evidence level: **E3 Synthetic native.** Parked read-only PG17 export, interrupted backup fence, independently pinned checkpoint, fenced encrypted restore and signed retention eligibility passed in synthetic native scope (`docs/M2_REMAINING_GATES.md` P6/2G and 2H); REC-006 fresh-cluster recovery at `e798d909e4a577ccc20aea1120f7e8deec25bc25`. **Not accepted:** the schema-0032 restore rehearsal on a copy of the real personal database (Phase A), real independent custody, backup cadence, off-device storage and host-loss recovery. `docs/M2_OPERATIONAL_RELEASE.md` records Phase A as "prepared, awaiting owner authorization"; I found no recorded result. OPS-04 (backup continuity) and OPS-05 (availability and recovery) are class M.

Related: [FS-17](FS-17-authority-lifecycle.md) (authority fencing), [FS-18](FS-18-journal-integrity.md), [FS-20](FS-20-runtime-lifecycle.md), [FS-16](FS-16-owner-approval.md).

Register mapping: OPS-04, OPS-05 (M), SEC-03 (R, restore replay safeguards), REM-08 and OPS-02 (restore must not duplicate sends).

## What is and is not automated

| Capability | Implemented as | Automatic? |
| --- | --- | --- |
| Backup (`pg_dump -Fc` as `personal_backup`, CMS AES-256-GCM encrypt to a pinned recipient certificate, SHA-256 named ciphertext) | `scripts/daily-backup.sh`, `dincharya/beta_archive.py` | **Manual**, attended. No scheduler, timer, cron or systemd unit exists in the repository. |
| Daily checkpoint (one per IST date, bound to the journal) | `dincharya/daily_checkpoint.py: capture`, `checkpoint_pg.daily` | `checkpoint_pg.daily` is called only from tests; nothing invokes it in production. The configured time is an argument the attended operator supplies. |
| Retention (seven newest verified dates, four newest ISO-week representatives) | `daily_checkpoint.retention`, `checkpoint_review.verified_retention`, `scripts/daily-retention.py` (prints candidates by file modification time) | Planning only. **No deletion is performed.** |
| Off-device copy | `scripts/daily-drive-upload.py` (Google Drive, pinned folder) | Unqualified; manual. |
| Restore verification | `scripts/daily-restore.sh`, `scripts/restore-rem01-rollback.py` | Manual, networkless tmpfs scratch only. |
| Key protection | CMS recipient certificate and a separate recovery private key held outside runtime. **DPAPI is not used anywhere in the repository** (no code, script or document refers to it), so any Windows-side key protection is outside the repo. | n/a |

## FS-19.1 Encrypted backup and local checkpoint

| Field | Content |
| --- | --- |
| Requirement identifier | FS-19.1 |
| Purpose | Produce a verified, encrypted, recency-bound recovery point of the personal database while the service is parked. |
| Supported commands and natural-language inputs | `bash scripts/daily-backup.sh --spool <db container id> <private ciphertext dir> <recipient PEM> <PEM sha256>` or the mounted-filesystem form with an owner-approved `findmnt` source; `python3 -B scripts/rehearse-release-migration.py capture ...` for a release capture. Not Telegram. |
| Preconditions | STOP present; no application container, no other backup; database container ID with the pinned PG17 image digest; `/dev/shm` is tmpfs (plaintext dump never touches default `/tmp`); destination not a symlink. For `capture`: no in-flight `sending` slot; journal head equals the independent tip. |
| Business rules | Dump read-only as `personal_backup` (needs SELECT on every table); `pg_restore -l` must parse it; ciphertext is CMS AES-256-GCM with the SHA-256 recorded; a checkpoint record binds the database operation head, ciphertext digest and the previous checkpoint into the journal; a changed or unconfirmed snapshot may leave a local ciphertext but earns no checkpoint; a repeat for the same IST date returns the already-verified ciphertext; retention never deletes. |
| Step-by-step process flow | verify container and mounts, dump to tmpfs, list, encrypt (`seal`), write ciphertext, (checkpoint) observe state twice and compare, append journal checkpoint. |
| Relevant state transitions | no checkpoint, ciphertext without checkpoint, verified checkpoint. |
| Approval requirements | Owner authorization of the exact backup action and finite window ([FS-16](FS-16-owner-approval.md)). |
| Expected outcomes | `<sha256>.cms` plus a journal checkpoint; for `capture`, `<archive>.capture.json` and the legacy `<archive>.rollback-capture.json`. |
| Error handling | Any mismatch (container, image, tmpfs, STOP, poller or worker running, head changed during capture) raises and writes no checkpoint. |
| Edge cases | A partial or interrupted backup is fenced; the previous checkpoint stays authoritative. |
| Database impact | Reads all tables; checkpoint history in `beta` (`bind_checkpoint_history`). |
| Implementation paths | as Sources. |
| Associated automated tests | `tests/test_daily_checkpoint.py` (4), `tests/test_cms_restore.py` (2), `tests/test_beta_archive.py`, `tests/test_daily_drive_upload.py`, `tests/test_release_rehearsal.py` (49), `tests/test_operational_adapters.py`; native `tests/native_operational_checkpoint.py`. The checkpoint contract had 27 focused tests including a real ephemeral CMS round trip (`docs/OPS003_LOCAL_CHECKPOINTS.md`). |
| Manual acceptance examples | Attended: under STOP take a backup into a private spool, confirm the file name equals its SHA-256 and permissions are owner-only. |
| Known limitations | No automatic daily backup, no scheduled checkpoint, no deletion, no off-device qualification; storage durability and independent custody unqualified. The 03:30 maintenance (OPS-03) and seven-day continuity (OPS-04) were not performed. |
| Evidence level | E3 (synthetic data, disposable PG17); E2 for scripts. |

## FS-19.2 Restore verification and signed rollback

| Field | Content |
| --- | --- |
| Requirement identifier | FS-19.2 |
| Purpose | Prove a ciphertext restores to exactly the captured state in isolation, with authority fenced, and give the owner evidence to sign. |
| Supported commands and natural-language inputs | `python3 -B scripts/restore-rem01-rollback.py <plan> <plan sha256>`; `rehearse-release-migration.py rehearse|verify-restore <plan> <sha256>`; `scripts/daily-restore.sh <container> <ciphertext> <sha256> <cert> <key>`. |
| Preconditions | Exact restore-only plan approved by SHA-256 (revision, daemon, finite window, capture and ciphertext digests, recipient PEM, CMS key path, new private output); target is a PG17 container labelled isolated, network `none`, data on tmpfs, no persistent mount, empty of user objects; passphrase on stdin only. |
| Business rules | Decrypt only after the ciphertext digest matches; roles are recreated `NOLOGIN` with synthetic secrets; restore in one transaction; `beta.fence_restore()` runs on the scratch only; `rem01_rollback_verify.py before` and `after` compare catalog markers, table inventory and fingerprints, cluster identity, epoch, checkpoint head, history and cursor against the capture, in read-only transactions, and require disabled authority, a new epoch bound to the original, and no eligible or in-flight work. No signing key is ever created, mounted or read by the runner. The owner signs the emitted payload with an independent Ed25519 key; the legacy 64-byte detached signature and pinned PEM apply and the parked gate verifies it. |
| Step-by-step process flow | (1) decrypt via `cms_restore.decrypt` or `openssl cms` into tmpfs, (2) restore, (3) `before`, (4) fence, (5) `after`, (6) emit `before.json`, `after.json`, `verified-recovery.json` and the archive-named payload, (7) owner review and signature. |
| Relevant state transitions | ciphertext, verified restore, fenced restore, signed. |
| Approval requirements | Owner approves plan digest, reviews the observations and signs. |
| Expected outcomes | PASS lines and unsigned payload only on success; cleanup of the labelled container only. |
| Error handling | Any check or cleanup failure produces no payload. A restore that still shows enabled authority is refused (`daily-restore.sh` requires zero enabled authority after fence). |
| Edge cases | Pre-0033 rollback payload is distinct from the day or checkpoint payload accepted by `RestoreReviews`; the three-field cutover proof is derived afterwards. |
| Database impact | Scratch only; none on the personal database. |
| Implementation paths | `scripts/rem01_rollback_verify.py`, `scripts/restore-rem01-rollback.py`, `dincharya/cms_restore.py`, `dincharya/checkpoint_review.py`. |
| Associated automated tests | `tests/test_rem01_rollback_verifier.py`, `tests/test_cms_restore.py`, `tests/test_sole_owner_rollout.py`, `tests/test_release_rehearsal.py`; native `tests/journal_restore_fence.sql`, `tests/native_planned_cutover_restore.sql`. |
| Manual acceptance examples | Attended Phase A step A4 (not recorded as performed). |
| Known limitations | Restoring a persistent personal database from the archive is a separate production recovery needing its own approval and permit; the restored target stays parked. |
| Evidence level | E3 for the verifier on synthetic data; no E4. |

## FS-19.3 Fenced rollback and fresh-cluster recovery

| Field | Content |
| --- | --- |
| Requirement identifier | FS-19.3 |
| Purpose | Recover onto an independent cluster with authority disabled and no duplicate sends, and roll back a failed migration from the pre-migration archive. |
| Supported commands and natural-language inputs | `REV=<sha> bash tests/native_fresh_recovery.sh journey` and `upgrade` (disposable). Production: `docs/M2_ATTENDED_RELEASE.md` "Emergency STOP and fenced rollback" and the partial-migration procedure in `docs/M2_OPERATIONAL_RELEASE.md`. |
| Preconditions | STOP; both stores, ledgers, ciphertext and current journal and tip preserved; independent target. |
| Business rules | Recreate roles from migrations with independent SCRAM logins; no role memberships or credentials in the archive; restore and epoch fence share one transaction; zero enabled epochs before logins exist; old request origins stay burned; post-archive withdrawals stay fenced; uncertain attempts stay quarantined; a reviewed recovery permit may add exactly one receipt without a second send; a pre-renewal publication grant is denied (`42501`); activation is one-use. An old binary cannot run on the upgraded schema. No automatic failover; the earlier target stays available for fenced inspection. A migration that fails midway is never retried: `migrate` stops, and recovery restores the A1 archive. |
| Step-by-step process flow | see REC-006 and the release document. |
| Relevant state transitions | see FS-17 diagram. |
| Approval requirements | Separate owner production-recovery approval and permit. |
| Expected outcomes | Parked recovered cluster; activation only after owner review. |
| Error handling | Missing history or older tip rejected; divergence stops recovery. |
| Edge cases | Docker unmounts tmpfs custody when its last client exits; the fixture keeps a networkless keeper. |
| Database impact | `beta.fence_restore` (0001, 0020), 0022 to 0026 recovery objects. |
| Implementation paths | `dincharya/recovery_inspection.py`, `dincharya/recovery_activation.py`, `scripts/daily-restore.sh`. |
| Associated automated tests | `tests/test_recovery_inspection.py`, `tests/test_recovery_activation.py`; native `tests/native_fresh_recovery.sh`, `tests/native_fresh_recovery_fence.sql`, `tests/native_recovery_receipt.sh`. |
| Manual acceptance examples | Disposable only; production host-loss recovery is not rehearsed. |
| Known limitations | Real independent custodian, host-loss runbook and production authorization are open (`docs/REC006_FRESH_CLUSTER.md`). |
| Evidence level | E3. |

```mermaid
flowchart TD
  A[STOP present, service parked] --> B[Backup: dump, CMS encrypt, SHA-256]
  B --> C[Capture record + journal checkpoint]
  C --> D[Restore into isolated tmpfs scratch]
  D --> E[Verifier before]
  E --> F[beta.fence_restore on scratch]
  F --> G[Verifier after]
  G --> H[Owner reviews and signs payload]
  H --> I[Only then: separate production recovery approval]
```

## Verification classes

Mocked: fake custody. Deterministic: CMS round trip, retention planning, verifier logic. Synthetic native: backup fence, fenced restore, fresh cluster. Actual-data rehearsal: none recorded. Live: none.

## Open inconsistencies

1. The brief expected DPAPI and encrypted-key handling in this area; the repository contains no DPAPI use. Recorded as not implemented.
2. `docs/M2_REMAINING_GATES.md` says "local operations accepted in synthetic native scope" while production cadence and durability "remain to be verified"; nothing documents a backup schedule.
3. `scripts/daily-retention.py` uses file modification time, whereas `docs/OPS003_LOCAL_CHECKPOINTS.md` says retention uses the journal, not mutable modification times; the Python API (`checkpoint_review.verified_retention`) is the journal-based one, the script is a simpler helper.
4. Phase A status: documents say prepared and awaiting authorization; coordinator brief mentions an actual-data rehearsal. No result record found.
