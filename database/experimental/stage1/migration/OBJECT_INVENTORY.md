# e0034 object inventory

NOT EXECUTED. NON-AUTHORITATIVE. "Owner" is the single file holding the authoritative definition; database owner role is
`personal_executor` for every object. "Supersedes" lists historical (database/personal) definitions changed in the live
database and stream-level definitions that were collapsed (see MIGRATION_DECISIONS.md). Counts come from `check_overlaps.py`.

## Historical objects changed (5, plus one extension)

| Object | Historical definition | New owner | How |
|---|---|---|---|
| function `beta.project_candidates(beta.proposal,boolean)` | 0011_duration.sql:150-166 | e0034_03 | CREATE OR REPLACE, same signature, delegates to `civil_materialize` |
| function `beta.journal_replay_decision(bigint,bigint,uuid,bigint,boolean)` | 0025_journal_callback_replay.sql:14-32 | e0034_04 | CREATE OR REPLACE, stored decision must equal replayed decision |
| function `beta.check_activation_plan(uuid,jsonb)` | 0024_reviewed_recovery_activation.sql:66-92 | e0034_05 | CREATE OR REPLACE, 0024 body plus the activation guard call |
| unique index `beta_active_start` | 0001_civil.sql:48 | e0034_05 | dropped and recreated, same name, `AND override_offer IS NULL` |
| exclusion constraint `beta_active_duration` | 0011_duration.sql:15-16 | e0034_05 | dropped and recreated, same name, `AND override_offer IS NULL` |
| table `beta.occurrence` (extension) | 0001:44-47, 0011:10-14 | e0034_01 | + `generation`, + `override_offer` (not a supersession) |

## Types, tables, indexes, schema

| Object | Owner file | Supersedes (stream-level) |
|---|---|---|
| schema `e0034_restore` | e0034_00 | R:20 |
| type `beta.civil_plan_row` | e0034_01 | P:59-65 anonymous TABLE |
| type `beta.override_pair_row` | e0034_01 | none |
| table `beta.override_offer` | e0034_01 | JO:25-41 (extended) |
| table `beta.override_pair` | e0034_01 | JO:60-73, PRO:43-49 (extended) |
| table `beta.override_retry` | e0034_01 | JO:95-98 (same) |
| table `e0034_restore.validation_run` | e0034_00 | R:179-192 (same) |
| unique index `override_offer_one_open` | e0034_01 | JO:42 (same) |
| indexes `beta_enabled_starts`, `beta_enabled_range` | e0034_01 | JO:110-111 (same) |

## Triggers (8)

| Trigger | Table | Owner file | Notes |
|---|---|---|---|
| `override_offer_transition` | beta.override_offer | e0034_01 | JO:54 |
| `override_offer_no_delete` | beta.override_offer | e0034_01 | JO:56 (uses historical `beta.lunar_immutable`, 0012:61) |
| `override_pair_fill` | beta.override_pair | e0034_01 | now only an immutability guard (D06) |
| `override_pair_no_delete` | beta.override_pair | e0034_01 | JO:91 |
| `override_retry_immutable` | beta.override_retry | e0034_01 | JO:99 |
| `zz_override_guard` | beta.occurrence | e0034_05 | THE guard; supersedes the minimal JO:153 trigger. Added next to historical `fence_generic_enable` and `snapshot_duration`, which are untouched |
| `validation_run_immutable` | e0034_restore.validation_run | e0034_00 | R:196 |
| `e0034_prefence_evidence` | beta.recovery_epoch_fence | e0034_00 (function) / e0034_05 (installs it) | dynamic DDL in `install_fence_precondition` |

## Functions (38)

| Function | Owner file | EXECUTE | Supersedes |
|---|---|---|---|
| beta.civil_enumerate | e0034_02 | nobody | P:59 (type changed, D17); JR:37 override_plan |
| beta.civil_plan_digest_of | e0034_02 | nobody | P:125-139 body |
| beta.civil_plan_digest | e0034_02 | nobody | P:125 (wrapper) |
| beta.civil_materialize | e0034_03 | nobody | P:151 (adds lock-first) |
| beta.project_candidates | e0034_03 | nobody | 0011:150-166 (historical) |
| beta.override_request_digest | e0034_03 | nobody | JR:63-73 (request part) |
| beta.override_pairs_of | e0034_03 | nobody | JR:37-59 (pair join) |
| beta.override_snapshot | e0034_03 | nobody | JR:63-73, JR:106-131 |
| beta.override_offer_transition | e0034_01 | nobody | JO:44 |
| beta.override_pair_fill | e0034_01 | nobody | JO:75 |
| beta.override_guard | e0034_05 | nobody | JO:116 minimal guard |
| beta.check_activation_plan | e0034_05 | nobody | 0024:66-92 (historical) |
| beta.override_binding_for | e0034_04 | nobody | JR:77 |
| beta.offer_override | e0034_04 | personal_gateway | JR:86 |
| beta.reoffer_override | e0034_04 | personal_gateway | JR:138 |
| beta.journal_override_binding | e0034_04 | personal_gateway | JR:176 (+ owned check) |
| beta.journal_decide_override | e0034_04 | personal_gateway | JR:195 (no post-hoc fill) |
| beta.journal_replay_override | e0034_04 | personal_gateway | JR:260 |
| beta.journal_replay_decision | e0034_04 | personal_gateway | 0025:14-32 (historical) |
| e0034_restore.accepting_outcomes | e0034_00 | nobody | R:23 |
| e0034_restore.pair_canon | e0034_00 | nobody | R:27 |
| e0034_restore.pair_set_digest_of | e0034_00 | nobody | R:55 (arch form dropped) |
| e0034_restore.offer_digest | e0034_00 | nobody | JR:63 digest formula |
| e0034_restore.override_receipt | e0034_00 | nobody | JR:81 |
| e0034_restore.has_rel / has_col | e0034_00 | nobody | R:37, R:40 |
| e0034_restore.stamp_layout / layout | e0034_00 | nobody | R:46, R:50 |
| e0034_restore.occurrence_digest | e0034_00 | nobody | R:66 |
| e0034_restore.violations | e0034_00 | nobody | R:83 (journal match rewritten) |
| e0034_restore.evidence_immutable | e0034_00 | nobody | R:193 |
| e0034_restore.record_validation | e0034_00 | nobody | R:201 |
| e0034_restore.fence_with_validation | e0034_00 | nobody | R:230 |
| e0034_restore.require_prefence_evidence | e0034_00 | nobody (SECURITY DEFINER) | R:242 (was invoker) |
| e0034_restore.install_fence_precondition | e0034_00 | nobody | R:257 |
| e0034_restore.activation_guard | e0034_00 | nobody | R:268 (the one activation guard) |
| e0034_restore.grant_backup_read / backup_gaps | e0034_00 | nobody | R:301, R:311 |

SECURITY DEFINER functions: the five gateway entry points, `journal_override_binding`, `override_guard`, `require_prefence_evidence`.
All pin `search_path=pg_catalog,pg_temp`; all are asserted by the self-check at the end of e0034_06. Privilege statements exist only in e0034_06.
