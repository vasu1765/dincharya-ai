# M2 conflict override: authorization packet (revision 3)

**No migration is executed and no implementation is authorized until final design authorization by the PM and owner.** Base `da4784e`. Design: `M2_CONFLICT_OVERRIDE_ARCHITECTURE.md` rev 3 (Codex REDESIGN verdict, 9 findings, binding).

## Migration contract: `database/personal/0034_conflict_override.sql` (next number, 0001..0033 contiguous; final lineage check at start)

- **Tables.** New `beta.override_offer`, `beta.override_pair`, `beta.occurrence_review`. Column `occurrence.override_offer` (server-assigned). Offers/pairs immutable except `offered`->terminal and one `new_occurrence` fill.
- **Indexes/constraints.** Replaced, same names: `beta_active_start` (`0001:48`), `beta_active_duration` (`0011:15`), both gaining `AND override_offer IS NULL`. Kept: `occurrence_pkey`, `UNIQUE(rule,starts)`, slot constraints. New: `beta_enabled_starts`, `beta_enabled_range`, one-open-offer unique indexes, `UNIQUE(rule,candidate_starts)` on reviews. `journal_intent` event CHECK replaced (`0020:85`) to add `occurrence_review`.
- **New functions/triggers.** `enumerate_candidates`, `plan_override`, offer creation, `ui_override_details`, journal binding/decide/replay for series and occurrence review, `override_guard` (BEFORE INSERT/UPDATE), id-fill AFTER trigger, immutability triggers, `override_invariant_violations()`.
- **Replaced only via 0034 (CREATE OR REPLACE, same signature; no historical file is edited):** `materialize_candidate` and `project_candidates` (`0011:130,150`), `project_lunar` (`0011:241`), `project_generic_lunar_scope_base` (from `0015:217`, renamed `0017:126`), `project_lunar_members` (`0015:153`), `journal_replay_decision` (`0025:14`), `check_activation_plan` (`0024:66`). Not replaced: `ui_decide`, `ui_decide_v2`, `decide`, `apply_change`, `roll_forward`, `fence_restore`.
- **Grants/ownership.** Objects owned by `personal_executor`; SECURITY DEFINER with pinned `search_path`; EXECUTE on offer/details/journal/replay to `personal_gateway` only; no table DML to any application role; `SELECT` on new tables to `personal_backup` (else `pg_dump` fails); internal decision functions granted to nobody.
- **Journal.** `approval_consumption` gains `accept_override` (offer id, digest, version); new event `occurrence_review` (accept_override|skip). Python and recovery readers, role map and release hash list ship before any offer is issued; old readers reject the new records.
- **Application.** `dincharya/daily_review.py` (planner-based preview, `ovr/ovd/ovs/ovo` callbacks <=46 bytes, details paging), `dincharya/journal_runtime.py`, `journal_operations.py`, `authority_journal.py`, `daily_live.py` (status list of withheld reviews, notices), `scripts/daily-restore.sh`, `docs/daily-release.sha256`, `tests/native_fresh_recovery.sh`.
- **Recurring review.** Rolling projection withholds only the conflicting occurrence, upserts one review, one notice keyed `(rule,candidate_starts)`; owner may approve (fresh offer bound to review, rule revision, row ids), skip, or modify (civil); never auto-approved.
- **Upgrade compatibility.** 0034 runs under advisory `18890421` with writers stopped; existing rows keep NULL stamps and native constraints; plain confirmation unchanged and returns `conflict`. Pre-0034 archives restore, then 0034 is applied under the fence before activation.
- **Backup/restore.** Invariant over all enabled pairs (elapsed included) called by restore, by `check_activation_plan`, and by bulk loads. It is NOT a substitute for the authenticated recovery chain.
- **Rollback limits.** Preferred: disable offers, keep schema, guard, invariant, readers. Physical downgrade only with app stopped, target fenced, invariant reviewed, zero enabled stamped rows (elapsed included), journal-preserving plan. Irreversible: committed overlaps, sent reminders, `accept_override` records, burned request/proposal/offer identities. Otherwise restore from backup.

## D1-D6 in one line each

- D1: civil once/daily/weekly/yearly, monthly and annual lunar (generic, paired, legacy) and supported modification (civil replace, cancel); no new lunar editing; lunar limits documented separately.
- D2: `ovr/<uuid>` 40-byte server-resolved ticket bound to owner, bot, preview message, proposal, revision, epoch, expiry, operation; digest server-side.
- D3: SQL policy preserved (interior point not a conflict; identical start and duration overlap block); preview, planner, guard use it.
- D4: later conflict -> withhold that occurrence, one notice, explicit approve/skip/modify, bound to occurrence and disclosed pairs.
- D5: shared read-only enumerator replaces project internals through 0034; replay distinguishes accept, reject, override.
- D6: resume or recreation never inherits approval; undisclosed conflict fails closed; fresh offer needed.

## Unresolved (not claimed complete)

- H1 paired lunar granularity (batch-atomic review kept; owner decision).
- H2 notice delivery channel unverified.
- H3 resume has no fresh-review path.
- H4 database default isolation unverifiable offline.
- H5 pair cap 50 and page size 10 need confirmation.
- Findings 3, 7, 9 PARTIAL; 6 others RESOLVED-BY-DESIGN, pending native proof.

## Acceptance (native files under `tests/`)

`conflict_override_acceptance.sql`, `_guard.sql` (insert/update/disable/re-enable), `_identity.sql` (modify, replace, recreate), `_recurrence.sql`, `_concurrent.sql` + `_verify.sql` (queued worker vs override; RR refused), `_journal.sql`, `_restore.sql`, `_elapsed_pair.sql`, `_lunar_equivalence.sql` (all four paths), `_upgrade.sql`; offline `test_conflict_override.py` plus extensions of the journal, review and disclosure tests. Red before, green after; existing native suites stay green; Codex independent review, max two cycles.

## Implementation sequence (each step gated by PM)

1 Final design authorization. 2 Journal readers and release list. 3 Red tests. 4 Enumerator extraction, behavior-preserving. 5 Schema, guard, invariant (offers disabled). 6 Series and replace override. 7 Recurring review and notice. 8 Restore and activation changes. 9 Application interfaces. 10 Independent review.
