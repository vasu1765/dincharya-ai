# Diff of daily-restore.experimental.sh against scripts/daily-restore.sh (base HEAD 8e12b24)

**NOT EXECUTED. EXPERIMENTAL. NOT AUTHORITATIVE.** Raw `diff -u` output: `original.diff` (77 lines; 49 added, 4 removed lines).
"Orig N" = line N of `scripts/daily-restore.sh` (36 lines); "Exp N" = line N of the experimental copy (81 lines).

## SHA-256

| File | SHA-256 |
|---|---|
| `scripts/daily-restore.sh` (original, untouched) | `b85904a4ed3b10bb176179b50037e7e8929f0dfa149795da40ecb35f2fc9f1bc` |
| `database/experimental/stage1/recovery/daily-restore.experimental.sh` | `02c2cc81165b53be7f6bd1bcb146253d3ea2094150d84ffeb474c08976be119a` |

`bash -n` on the experimental copy: exit 0 (syntax only; the script was not run).

## Changes (12)

| # | Orig | Exp | Change | Reason |
|---|---|---|---|---|
| 1 | 2 | 2-9 | Comment "Restore rehearsal only..." replaced by an EXPERIMENTAL banner listing the validator functions relied on. | Mark the copy non-authoritative; record the function contract. |
| 2 | before 5 | 12-13 (EXP-1) | New gate: refuse unless `RESTORE_EXPERIMENTAL_ALLOW=disposable-only`. | Explicit opt-in for experimental disposable runs. |
| 3 | before 5 | 14-17 (EXP-2) | New: `tdb=${EXP_TARGET_DB:?}`; must match `^rh_disposable_[a-z0-9_]{1,40}$`; refuse if the lowercase name contains personal, dincharya, candidate, prod, live or template. | Remove the hard-coded personal DB name default (orig 20, 34, 35); never default a target; deny real-looking names. |
| 4 | before 5 | 18-24 (EXP-3) | New required env: `EXP_VALIDATOR_SQL`, `EXP_VALIDATOR_SHA256`, `EXP_MIGRATION_SQL`, `EXP_MIGRATION_SHA256`; hashes must be 64 hex; files must be regular, non-symlink. | The validator and migration SQL are sent to the target, so they must be pinned by independently supplied hashes. |
| 5 | 20 | 40 | `sql()` uses `-d "$tdb"` instead of `-d dincharya_personal_candidate`. | Change 3. |
| 6 | after 20 | 41-42 (EXP-4) | New check `current_database() == $tdb`. | Fail closed if the connection reaches a different database. |
| 7 | after 30 | 53-57 (EXP-5) | Copy validator and migration into `$tmp` and verify their SHA-256 (orig 25-30 archive copy/digest check unchanged and before it). | Hash the exact private copies later executed (same pattern as the archive, orig 27-30). |
| 8 | 34 | 61 | `pg_restore -e -1 ... -d "$tdb"` instead of the personal name. | Change 3. |
| 9 | 35 (part) | 62-70 (EXP-6) | Inserted BEFORE the fence: `sql < validator.sql` (creates schema `e0034_restore`, fails if present); create `e0034_restore.archive_binding`; `install_fence_precondition('beta')`; `record_validation('beta','pre_fence')`; bind that evidence row to `$digest`; refuse (exit 1) if the violation count is not 0. | Review blocker 3: validate before the fence can disable future overlaps. Evidence is committed in its own transaction so it survives a refusal. |
| 10 | 35 | 71-73 (EXP-7) | Bare `BEGIN; REVOKE ...; SELECT beta.fence_restore(); COMMIT` replaced by the same transaction plus a DO check that refuses (42501) unless a zero-violation `pre_fence` row bound to this `$digest` exists with `occurrence_sha256 = occurrence_digest('beta')`. The REVOKE target is `"$tdb"`. | Validated fence. The fence trigger (change 9) enforces the evidence a second time. `fence_with_validation` is deliberately not used: it would write a second, unbound pre_fence row and roll back its own evidence on refusal. |
| 11 | after 36 | 75-78 (EXP-8) | After the unchanged `enabled == 0` check (Exp 74): `sql < migration.sql`; `record_validation('beta','post_fence')` must return 0. | The guard requires post-fence evidence on the 0034 layout, so the consolidated migration is applied under the fence. |
| 12 | after 36 | 79-81 (EXP-9) | `activation_guard('beta')` run; refuse with message on failure; re-assert `enabled == 0`. | Activation guard before any authority enabling. The original never enables authority, and neither does this copy. |

Unchanged original lines (relative order preserved): 1, 3-4, 5-10 (args, regex), 11-19 (docker inspect isolation check), 21-22
(empty-schema checks), 23-26 (tmpfs, mktemp, trap), 27-30 (archive authentication), 31 (openssl), 32 (pg_restore -l), 33 (personal_*
role creation), 34 (restore, db name only), 36 (`enabled == 0`).

## Functions relied on

Validator (`database/experimental/stage1/restore/e0034_restore_validator.sql`): `e0034_restore.install_fence_precondition(arch)`,
`record_validation(arch, stage)`, `occurrence_digest(arch)`, `activation_guard(arch)`, tables `validation_run`.
Migration (not yet visible; `database/experimental/stage1/migration/` did not exist when this was written): provides the 0034 layout
and a `beta.check_activation_plan` that calls `e0034_restore.activation_guard('beta')`. Any name mismatch must be reconciled.

## Notes and open points

- Order: no original step was reordered. New steps are inserted at the points named above; only orig 35 was split (REVOKE+fence kept together).
- `personal_*` role names (orig 33) are kept: they are archive roles, not database names.
- `archive_binding` is script-local; the validator has no archive-digest column. Proposal: add one to `validation_run`.
- Pre-fence violations refuse BEFORE fencing (stricter than the validator, which allows fencing for containment). The target is discarded.
- The validator file runs its own BEGIN/COMMIT. A migration with its own transaction control is applied as-is, not wrapped.
- Applying the migration and enabling authority beyond the guard are outside the original's scope and need review.
