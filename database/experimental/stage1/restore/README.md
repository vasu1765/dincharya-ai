# Stage 1 restore validator (experimental)

**Status: NOT EXECUTED. NON-AUTHORITATIVE.** No SQL or script in this directory or in `tests/experimental_stage1/restore/` has been
run. Nothing here is a migration, nothing touches `database/personal`, and no evidence from it may be cited as proof until the
rehearsal is run on a disposable PostgreSQL 17 target under written authorization. Synthetic data only; no personal database, archive,
credential or provider home is read.

## Purpose (independent review blocker 3)

`fence_restore()` (0020:28-41) disables future enabled occurrences. If the first overlap validation ran after it, an invalid future
overlap authorization would disappear before anyone looked at it. `e0034_restore_validator.sql` creates schema `e0034_restore`:

| Object | Role |
|---|---|
| `violations(arch)` | Read-only validator over an archive-loaded schema (`beta` on a real target). Covers elapsed and future rows. Fails closed on missing evidence tables or columns. |
| `record_validation(arch, stage)` | Immutable evidence row for `pre_fence`, `post_fence`, `activation` (violation count, epoch, layout, occurrence digest). |
| `fence_with_validation(arch)` | Records `pre_fence` evidence, then calls the unchanged `<arch>.fence_restore()` in the same transaction. |
| `install_fence_precondition(arch)` | Trigger on `recovery_epoch_fence`: a bare `fence_restore()` is refused (42501) unless the latest `pre_fence` evidence matches the current occurrence digest. The fence row is inserted before any row is disabled, so refusal precedes disabling. |
| `activation_guard(arch)` | Refuses (42501) unless: fenced and disabled; pre-fence evidence exists, preceded the fence and recorded **zero** violations on every run; post-fence evidence on the 0034 layout is clean; a fresh recheck is clean. |
| `grant_backup_read`, `backup_gaps` | Backup-role SELECT grant helper and gap report (missing SELECT, write privilege present). |

Violation kinds: `unauthorized_overlap` and `orphan_stamp` with reasons `no_grant`, `generation_mismatch`, `stamp_mismatch`,
`offer_not_consumed`, `digest_mismatch`, `journal_intent_missing`, `journal_marker_missing`; and `evidence_missing`.

## Ordering the restore must follow

`pg_restore` -> install validator + `install_fence_precondition` -> `fence_with_validation` (pre-fence, then fence) -> apply missing
migrations 0033, experimental 0034 under the fence -> `record_validation(...,'post_fence')` -> activation through
`activation_guard`. Pre-fence violations are never cleared by fencing, disabling or re-validation; the only remedy is discarding the
target and restoring a different authenticated archive.

## Contract assumed from the (not yet written) experimental 0034 migration

- `occurrence.generation integer` (incremented on every false->true transition) and `occurrence.override_offer uuid` (server stamp).
- `override_offer(id, epoch, state, digest, operation)`.
- `override_pair(offer, ord, new_rule, new_starts, new_occurrence, new_generation, partner_occurrence, partner_generation,
  partner_starts, partner_ends)`. The architecture document (C1) does not list the generation columns; they must be added.
- The offer digest must equal the validator's recomputed pair-set digest (`pair_canon` text); the real `override-v2` preimage must be
  reconciled with it. Accepting journal outcomes are listed in `accepting_outcomes()` and must match the real marker values.
- Journal binding object keys `offer_id`, `digest_sha256`, `decision = accept_override`; events `approval_consumption` or
  `occurrence_review`.
- 0034 must `GRANT SELECT` on every new table and sequence to `personal_backup` and call `activation_guard('beta')` from the replaced
  `beta.check_activation_plan`.

## Running (only after separate authorization)

`tests/experimental_stage1/restore/run_rehearsal.sh` refuses without `RESTORE_REHEARSAL_ALLOW`, a target named
`rh_disposable_*` (never a personal name), a typed confirmation, a loopback or socket host, an empty database and a cluster free of
personal databases and roles. It pins the real 0032/0033 file hashes against `docs/daily-release.sha256` (read-only) and compares
the PASS label set with `EXPECTED_LABELS.txt`. Archives are scratch schemas created inside the target; the real migrations are not applied.
