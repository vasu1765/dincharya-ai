# FS-18 Authority journal integrity

Purpose: specify the authenticated, append-only local authority journal, its segmented format, independent tip pinning, key replacement and the manual integrity scrub.

Sources: `docs/REC001B_AUTHORITY_JOURNAL.md`, `docs/REC001C_JOURNAL_HARDENING.md`, `docs/PERF001_SEGMENTED_JOURNAL.md`, `docs/M2_JOURNAL_REPLACEMENT.md`, `docs/M2_OPERATIONAL_RELEASE.md` (custody and `scrub`), `docs/OPS003_LOCAL_CHECKPOINTS.md`; code `dincharya/authority_journal.py`, `segmented_journal.py`, `journal_replay_index.py`, `journal_replacement.py`, `operational_custody.py`, `checkpoint_pg.py` (`scrub_parked`, `health`), `scripts/rehearse-release-migration.py` (`scrub`).

Highest evidence level: **E3 Synthetic native** for the segmented journal migrated and used through delivery and exact restored activation (REC-006, `docs/PERF001_SEGMENTED_JOURNAL.md`; implementation `9c48ba32c02d4b186648a28555bf6560d356fa84`; REC-006 `e798d909e4a577ccc20aea1120f7e8deec25bc25`). Benchmarks are on Acer WSL with synthetic files. Real independent head custody, physical power-loss durability and a real-data journal are unqualified (E4 and E5 not reached).

Related: [FS-17](FS-17-authority-lifecycle.md), [FS-19](FS-19-backup-recovery.md), [FS-14](FS-14-duplicate-prevention.md), [FS-20](FS-20-runtime-lifecycle.md).

Register mapping: SEC-01, SEC-03 (R), OPS-04 and OPS-05 (M; the journal tip and scrub underpin backup continuity and recovery).

## Format and guarantees

| Item | Implemented behaviour |
| --- | --- |
| Records | Canonical sorted ASCII JSON, at most 32 KiB, HMAC-SHA256 tag with a 32-byte key, previous-record digest chain, no free text or secrets. |
| Legacy journal | `journal.log`, `head.json`, `checkpoint.json`, `writer.lock`; hard bounds 100,000 records and 128 MiB; reopen validates linear history. |
| Segmented journal | Immutable sealed segments (4,096 records or 8 MiB), authenticated manifest binding segments, boundary digests and a replay Merkle root; derived replay index with membership and absence proofs. |
| Append order | Segment fsync, durable index transaction, atomic manifest publication with directory fsync, independent tip compare-and-swap and readback. |
| Independent tip | Exact stream, generation, sequence, record digest and epoch kept in separate custody (`FileHeadCustody`); detects valid-prefix rollback, stale tip and fork. |
| Failure posture | Never silently truncates, repairs or advances the independent pin; ambiguous I/O poisons the writer until inspection. |

## FS-18.1 Authenticated append-only history

| Field | Content |
| --- | --- |
| Requirement identifier | FS-18.1 |
| Purpose | Keep tamper-evident, ordered evidence of grants, approvals, deliveries, checkpoints, epochs and activations. |
| Supported commands and natural-language inputs | None in Telegram. Library calls: `AuthorityJournal.create/open/read/inspect`, `SegmentedJournal.create/open`, `begin`, `finish`, `reminder_outcome`, `checkpoint`, `renew_epoch`. |
| Preconditions | Owner-only 0700 directory, 0600 regular non-hard-linked files, exclusive writer lock (`flock`), a 32-byte key, for runtime use an independent tip. |
| Business rules | Typed events and phases (`intent`, `commit`, `abort`, `outcome`, `checkpoint`, `epoch`, `activate`). Operation UUIDs, grant versions, approvals, checkpoint UUIDs, attempt identities and epochs cannot be reused. Delivery key is rule UUID, UTC start and offset; a maximum of five attempts; sent and uncertain keys stay fenced across epochs. Healthy reopen checks the active segment and file identities; a bit error in an unread historical block may surface only in a scrub. |
| Step-by-step process flow | Validate next record and transition, append and fsync, publish head atomically, (segmented) publish manifest, compare-and-swap the independent tip, read it back. |
| Relevant state transitions | See diagram. |
| Approval requirements | None for appends; migration and replacement need owner-approved plans. |
| Expected outcomes | Any truncation, reorder, fork, wrong key or noncanonical byte fails the next read. |
| Error handling | `TrustedHeadError`, `TrustedHeadRequired`, `HeadMismatchError`, `AuthenticationError`, `TruncatedRecordError`, `AppendIndeterminate`, `WriterLocked`, `DuplicateOperation`. The runtime stops. |
| Edge cases | Crash after record fsync and before head: valid extra record with old head fails verification (not accepted as authority). Crash after atomic head replacement: record present though the caller got no return. Legacy journals can be migrated offline with the exact independent tip into a fresh destination (`migrate_offline`); source stays for fenced inspection. |
| Database impact | Each journaled mutation has a matching `beta.journal_intent` and `beta.journal_operation` row in PostgreSQL (0019, 0020, 0025). |
| Implementation paths | `dincharya/authority_journal.py`, `dincharya/segmented_journal.py`, `dincharya/journal_replay_index.py`, `dincharya/journal_operations.py`. |
| Associated automated tests | `tests/test_authority_journal.py` (22), `tests/test_segmented_journal.py` (10), `tests/test_journal_operations.py`, `tests/test_recovery_inspection.py`; benchmarks `tests/benchmark_authority_journal.py`, `tests/benchmark_segmented_journal.py`; native `tests/journal_native_interrupt.sql`, `tests/journal_archive_verify.sql`. |
| Manual acceptance examples | Offline on a copy: flip one byte in a sealed segment and run the scrub; expect failure and no repair. |
| Known limitations | No retention, compaction or deletion; rollback of both journal and independent tip is undetectable by the library; no power-loss qualification; one million records took 741 s to scrub (single observation). |
| Evidence level | E3. |

## FS-18.2 Scrub and its schedule

| Field | Content |
| --- | --- |
| Requirement identifier | FS-18.2 |
| Purpose | Re-authenticate the complete history and index so a bit error or tamper in unread blocks is found. |
| Supported commands and natural-language inputs | `python3 -B scripts/rehearse-release-migration.py scrub <container> <operator root> <journal> <tip> <journal custody>` (host-side, added at commit `a950e3803e596061ed7387a18331477c90101499`; never rebuilds or advances the tip). Library: `SegmentedJournal.scrub(path, key, trusted_head=..., rebuild=False)`; `checkpoint_pg.scrub_parked`. `rebuild=True` rebuilds the derived cache only. |
| Preconditions | Parked service (STOP), exact independent tip. |
| Business rules | The manifest records `scrubbed_ns`. **Writes are fenced when the last full scrub is older than 24 hours** (`TrustedHeadRequired("Full authority history scrub is due")`), and runtime gates fail accordingly. The `custody` check reports scrub age and requires it current. **Scrub is manual**: nothing schedules it; the attended checklist says to schedule the required scrub within 24 hours while the service is parked. The independent tip must be unchanged by the scrub. |
| Step-by-step process flow | Read tip, scrub every record and index root, require tip unchanged, print epoch, new scrub time and head digest. |
| Relevant state transitions | scrub current to due after 24 hours; due to current after a passing scrub. |
| Approval requirements | Attended, within an authorized session. |
| Expected outcomes | Fresh `scrubbed_ns`; health reports `journal_scrub_required` otherwise. |
| Error handling | Mismatched tip, authentication failure or tip change aborts; health reports `journal_unconfirmed`. |
| Edge cases | After moving an archive, use the independently pinned head and a full scrub before accepting new filesystem metadata. A large scrub needs separate planning (18 s at 100,000 records). |
| Database impact | None. |
| Implementation paths | `dincharya/segmented_journal.py: scrub`, `dincharya/checkpoint_pg.py: scrub_parked, health`, `scripts/rehearse-release-migration.py: scrub, custody`. |
| Associated automated tests | `tests/test_release_rehearsal.py` (scrub subcommand), `tests/test_segmented_journal.py`, `tests/test_operational_adapters.py`. |
| Manual acceptance examples | Attended: run `scrub`, then `custody`, expect `scrub_current` true. |
| Known limitations | No scheduler or timer exists; an unattended host will fence writes after 24 hours. |
| Evidence level | E2/E3 (tooling and synthetic); real-host execution not documented. |

## FS-18.3 Key replacement before activation

| Field | Content |
| --- | --- |
| Requirement identifier | FS-18.3 |
| Purpose | Replace a journal authentication key that may have been exposed, while the database is parked and no authority was journaled. |
| Supported commands and natural-language inputs | `scripts/daily-cutover.py baseline`, `genesis`, `prepare-replacement`, `commit`, `finish` per `docs/M2_JOURNAL_REPLACEMENT.md`. |
| Preconditions | Exactly one finalized cutover, zero starts, unchanged cursor, zero journaled authority mutations, reservations or profiles; migration 0031 applied; two verified encrypted recovery points. |
| Business rules | Quarantine the old journal, key and tip outside runtime mounts; new stream UUID and separate mount; owner approves the exact `replacement-review.json` (fields `old_final`, `old_stream`, `pre_archive`, `post_archive`, `new_stream`, `plan_sha256`, `operation`); the first operation on the new stream is the cutover intent. |
| Step-by-step process flow | As the 4 numbered steps in the source document. |
| Relevant state transitions | old stream retired, new stream genesis, cutover finalized. |
| Approval requirements | Exact owner approval of review and plan digests. |
| Expected outcomes | Same scheduling epoch, new key. |
| Error handling | Refuses outside scope (`PreActivationReplacement`, `assert_replacement_stream`). |
| Edge cases | A journal that already authorized work needs a different recovery review. |
| Database impact | Migration `0031_pre_activation_key_replacement.sql`. |
| Implementation paths | `dincharya/journal_replacement.py`, `dincharya/planned_cutover.py`. |
| Associated automated tests | `tests/test_planned_cutover.py`; native `tests/native_journal_replacement.py`. |
| Manual acceptance examples | Attended only. |
| Known limitations | Operational incident record only; real replacement outcome is not documented in the base commit. |
| Evidence level | E3 (synthetic native replacement). |

```mermaid
stateDiagram-v2
    [*] --> Healthy: open, tip equals independent pin
    Healthy --> ScrubDue: 24 hours since last full scrub
    ScrubDue --> Healthy: manual scrub passes (tip unchanged)
    Healthy --> Indeterminate: crash around append or manifest
    Indeterminate --> Inspected: close writer, read-only inspect
    Healthy --> Failed: tamper, truncation, fork, stale tip
    Failed --> Inspected
    Inspected --> Healthy: only through reviewed recovery, never auto-repair
```

## Verification classes

Mocked: ephemeral keys, file-backed fake custody. Deterministic: tamper, rollback, fork and SIGKILL boundary tests (including three real SIGKILL boundaries). Synthetic native: REC-006. Actual-data rehearsal: none documented. Live: none.

## Open inconsistencies

1. `docs/REC001C_JOURNAL_HARDENING.md` quotes bounds of 100,000 records and 128 MiB for the legacy journal; `docs/PERF001_SEGMENTED_JOURNAL.md` benchmarks 1,000,000 records for the segmented one. Different formats, not a conflict.
2. The 24-hour scrub fence was confirmed by the coordinator and code (`segmented_journal.py` lines about `scrubbed_ns`); no document names an owner-approved scrub cadence beyond "within 24 hours".
3. `checkpoint_pg.scrub_parked` is called only by tests; the production entry is the `scrub` subcommand of the release runner.
