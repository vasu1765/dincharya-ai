# Database reference

Purpose: schemas, tables, functions, roles, grants, triggers and migration order of the release database.
Sources: `database/personal/0001..0033`, `database/experimental/stage1/migration/e0034_00..09`, `database/experimental/unified/e0035_00..09`, `database/experimental/stage1/archive_lifecycle/MIGRATION_PINS.txt`, `database/experimental/unified/MANIFEST.sha256`, `database/migrations/README.md`, `docs/M2_RELEASE_INTEGRATION.md`, `docs/M2_OPERATIONAL_RELEASE.md`.

Evidence: every file below is E2 (static pins, offline contract tests) and E3 (disposable native PostgreSQL 17.11, synthetic data: 972/972 at `ae68c7f`, completion runs 1 to 7 at `8cdd161`). E4 (restored copy of real data) is not recorded as run at the base commit. The live personal database sits at schema 0032 and is parked (per [docs/M2_RELEASE_INTEGRATION.md](../M2_RELEASE_INTEGRATION.md)); the e0034/e0035 files are not applied to it.

## 1. Database and schemas

| Item | Value |
| --- | --- |
| Database | `dincharya_personal_candidate`, PostgreSQL 17 (every migration refuses any other database name or major version) |
| Application schema | `beta`, owned by `personal_executor` (NOLOGIN) |
| Other schemas | `e0034_restore` (restore validator, created by e0034_00), `e0035_restore` (created by e0035_04), `public` (CREATE revoked from PUBLIC) |
| Views | Only one: `beta.override_intent_state` (e0034_07). Everything else is tables and functions. |
| Interface rule | Application roles have no table access; they call `SECURITY DEFINER` functions with `search_path=pg_catalog,pg_temp`. Default function privileges revoke EXECUTE from PUBLIC. |
| Time | Civil schedule semantics are `Asia/Kolkata`; the personal_gateway session sets `statement_timeout=5000`, `lock_timeout=2000`. |
| Advisory locks | Ownership locks class 943821 (object 1 gateway, 2 worker, via `beta.acquire()`); mutation lock `pg_advisory_xact_lock(18890421)` taken first by every mutating function (e0034_06 makes this uniform). |

## 2. Migration counts, reconciled

The same chain is counted differently in different documents. Each number has a scope:

| Number | Scope | Source |
| --- | --- | --- |
| 33 | Files in `database/personal/` (`0001..0033`): the production-history sequence | `ls database/personal` |
| 43 | Entries in `MIGRATION_PINS.txt`: `0001..0033` plus `e0034_00..09`, in order, each with SHA-256 of the original bytes. Does not include e0035 | `database/experimental/stage1/archive_lifecycle/MIGRATION_PINS.txt` |
| 10 | `e0035_00..09`, pinned separately in `database/experimental/unified/MANIFEST.sha256` | same directory tree |
| 53 | Full ordered release chain: 33 + 10 + 10. `pinned_migrations()` in `scripts/regenerate-release-manifest.py` enforces exactly this order and count; all 53 plus both pin files are in `docs/daily-release.sha256` | `scripts/regenerate-release-manifest.py` |
| 21 | Files the attended `migrate` step applies to the parked database, which is at schema 0032: `0033`, then 10 e0034, then 10 e0035 | `docs/M2_OPERATIONAL_RELEASE.md` ("applies the 21 pinned files in order") |
| 29 | Migrations adopted at the earlier owner exit decision: `0001..0029`, listed in `docs/evidence/m2-adopted-migrations.sha256`. Historical; superseded by the 53-file chain | `docs/m2-integrated-owner-decisions.json`, `docs/M2_REMAINING_GATES.md` |
| 15 | `database/migrations/0001..0015`: the synthetic `dincharya_app_test` Gregorian chain run by `database/migrate.py`; not part of the release | `database/migrations/README.md` |

## 3. Migration order and pins

Apply strictly in this order; each file is its own transaction and refuses to run if predecessors are absent. Hashes are in `MIGRATION_PINS.txt` (0001..0033, e0034) and `MANIFEST.sha256` (e0035); the personal hashes equal the entries in `docs/daily-release.sha256`.

| Migration | Adds (summary) |
| --- | --- |
| 0001_civil | Roles `personal_gateway`, `personal_worker`, `personal_executor`, `personal_operator`; schema `beta`; `authority`, `proposal`, `occurrence`, `slot`, `change_review`, `attempt`, `receipt_evidence`, `reconcile_permit`, `resolution`; functions `acquire`, `draft`, `project`, `decide`, `review_change`, `apply_change`, `roll_forward`, `claim`, `finish`, `fence_restore`, `inspect_uncertain`, `reconcile` |
| 0002_daily | `ui_change`, `ui_call`; `ui_owner`, `ui_reply`, `ui_draft`, `ui_change_draft`, `ui_rules`, `ui_decide`, `ui_finish` |
| 0003_recovery | `recorded_message` sequence; `recorded_id`, `health`, `claim_notice` |
| 0004_recording_budget | `recording_budget`; `reserve_recording`, `recording_ready`, `recording_claim` |
| 0005_daily_release | Roles `personal_observer`, `personal_backup`; `live_release`; `live_gate`, `expire_callback` |
| 0006_feedback | `lunar_reference`, `lunar_schedule`, `llm_spend`; `ui_draft_lunar`, `ui_upcoming`, `ui_status`, `reserve_model` |
| 0007_delhi_lunar_coverage | data coverage only |
| 0008_agenda_and_rules | `ui_agenda`, `ui_rule_page`, `ui_change_revision` |
| 0009_monthly_dashami | `monthly_dashami_calendar`, `monthly_dashami_rule`, `ui_draft_monthly_dashami` |
| 0010_model_usage | `llm_usage`; `reserve_model_call`, `record_model_usage` |
| 0011_duration | `projection_conflict`; `duration_minutes` columns; exclusion/unique guards `beta_active_start`, `beta_active_duration`; `ui_*_v2` family, `ui_availability_v2`, `ui_projection_conflicts` |
| 0012_generic_lunar | Role `personal_lunar_publisher`; `lunar_profile`, `lunar_forecast`, `lunar_generic_rule`, `lunar_generic_occurrence`, `lunar_profile_withdrawal`; admit/withdraw/project functions |
| 0013_preferences | `preference_revision`, `preference_head`, `preference_change`, `proposal_preference`; `ui_preferences`, `ui_draft_preference`, `ui_decide_preference`, `ui_bind_preferences` |
| 0014_lunar_lookup | `ui_matching_lunar_profiles` |
| 0015_lunar_members | `lunar_rule_member`; `ui_draft_lunar_pair` |
| 0016_qualified_lunar | Role `personal_lunar_reviewer`; `lunar_qualification_grant`; `authorize_qualified_lunar`, `publish_qualified_lunar` |
| 0017_lunar_scope_hardening | Role `personal_lunar_test_authority`; `lunar_profile_scope` |
| 0018_lunar_grant_versions | append-only reauthorization of expired unpublished grants |
| 0019_journal_operations | Role `personal_journal_attestor`; `journal_intent`, `journal_operation`; `attest_journal_intent`, `require_journal_intent`, `journal_*` bindings, `journal_decide` |
| 0020_authority_restore_fence | `recovery_epoch_fence`; triggers fencing enable and grant epoch; `fence_restore` replaced |
| 0021_synthetic_journal_delivery | Role `personal_journal_delivery_test`; `journal_delivery_reservation`, `journal_delivery_outcome`; synthetic-only `journal_test_*` |
| 0022_recovery_withdrawal_tombstones | `recovery_withdrawal`; tombstone triggers |
| 0023_reviewed_delivery_recovery | `recovered_delivery_evidence`, `_permit`, `_resolution`; receipt recovery functions |
| 0024_reviewed_recovery_activation | Role `personal_recovery_activation_test`; `recovery_burned_request`, `recovery_activation_review`, `recovery_activation_commit`; `activate_recovered_epoch` |
| 0025_journal_callback_replay | `journal_replay_decision`, `journal_replay_preference` |
| 0026_recovery_runtime_boundary | Role `personal_journal_runtime`; `recovery_enable_in_progress`; `journal_runtime_epoch`, `journal_live_gate`, `journal_reminder_body`; `journal_sync` triggers |
| 0027_agenda_parameter_scope | `ui_agenda_v2` qualification fix |
| 0028_lunar_algorithm_evidence | `lunar_algorithm_contract`, unbound authorize/publish, `ui_lunar_preview_source` |
| 0029_operational_backup_read_scope | backup SELECT on transient tables |
| 0030_planned_cutover | Roles `personal_cutover_reviewer`, `personal_cutover_executor`; `cutover_review`, `cutover_release`, `cutover_cancel`, `cutover_final`, `cutover_progress`; cutover functions; `journal_live_gate` replaced |
| 0031_pre_activation_key_replacement | `pre_activation_key_fence`, `pre_activation_key_review`; replacement-stream binding |
| 0032_lunar_shared_forecast_and_grant_abort | `journal_grant_abort`; `abandon_lunar_grant` |
| 0033_one_off_confirmation_reminders | `ui_decision_reminders` (REM-01) |
| e0034_00..09 | 00 restore validator (`e0034_restore`); 01 `override_offer`, `override_pair`, `override_retry`, `override_inspection`, `override_disclosure_delivery`, `occurrence.generation`; 02 civil enumerator and planner digest; 03 materializer; 04 journal-bound override offer/decision/replay; 05 override guard trigger and narrowed constraints; 06 lock order; 07 offer lifecycle, `override_intent_state` view; 08 ordinary decision routing; 09 privileges and self-check |
| e0035_00..09 | 00 candidate enumeration; 01 `occurrence_review`; 02 `occurrence_review_notice`; 03 `occurrence_offer`, `_pair`, `occurrence_decision`, `_row`, `occurrence_refusal`; 04 `occurrence_supersession`, skip enforcement, `e0035_restore`; 05 lunar approval; 06 pause/resume/modify transitions; 07 gateway disclosure functions; 08 initial lunar approval; 09 `occurrence_dismissal`, `occurrence_dismissal_prompt` |

Not in the chain: `database/personal_beta`, `database/daily_review`, `database/attended` (earlier rehearsals), `database/baseline` (guidance only), `database/verification/expected-objects.sql` (catalog inventory of the legacy private schema; check source for the four legacy tables, not the release schema), `database/experimental/stage1/archive_lifecycle/lc_*.sql` (native lifecycle harness) and `.../recovery/` (experimental restore script).

### Unpromoted migrations: e0034 and e0035

- Path says "experimental"; the bytes are accepted and pinned release migrations (`docs/M2_RELEASE_INTEGRATION.md`: "Release migrations, not promoted").
- "Unpromoted" means not applied to the personal database. Promotion needs owner authorization of the exact commit, the completion native packet, a restore-verified archive, a restored-copy rehearsal and the attended window (`docs/M2_RELEASE_INTEGRATION.md`, "Release migration promotion route").
- The application attaches conflict review only when `beta.occurrence_offer_lookup`, `occurrence_notice_origin`, `ui_paused_conflict_rules`, `series_override_revision` and `initial_lunar_plan` all exist (`daily_live.py: configure_conflict_router`); without them behaviour is the 0033 behaviour.
- Check sources: pins in `MIGRATION_PINS.txt` and `MANIFEST.sha256`; `database/experimental/stage1/migration/MANIFEST.txt`; `scripts/regenerate-release-manifest.py --check`; objects in `OBJECT_INVENTORY.md`; native tests under `tests/experimental_stage1/` and `tests/experimental_unified/` ([TESTING.md](TESTING.md)).

## 4. Entity relationships (release schema, main tables)

```mermaid
erDiagram
  authority ||--o{ slot : "chat = recipient"
  proposal ||--o{ occurrence : rule
  occurrence ||--o{ slot : occurrence
  slot ||--o{ attempt : slot_id
  proposal ||--o{ change_review : rule
  proposal ||--o{ ui_call : proposal
  proposal ||--o| lunar_schedule : rule
  proposal ||--o| lunar_generic_rule : rule
  lunar_profile ||--o{ lunar_forecast : profile
  lunar_profile ||--o{ lunar_generic_rule : profile
  lunar_generic_rule ||--o{ lunar_generic_occurrence : rule
  occurrence ||--o| lunar_generic_occurrence : occurrence
  lunar_generic_rule ||--o{ lunar_rule_member : rule
  proposal ||--o| proposal_preference : proposal
  preference_revision ||--o| preference_head : epoch
  ui_call ||--o| preference_change : preview
  slot ||--o| receipt_evidence : slot_id
  receipt_evidence ||--o| reconcile_permit : evidence
  reconcile_permit ||--o| resolution : permit_id
```

```mermaid
erDiagram
  journal_intent ||--o| journal_operation : operation
  journal_delivery_reservation ||--o| journal_delivery_outcome : operation
  recovery_epoch_fence ||--o{ recovery_withdrawal : epoch
  recovery_epoch_fence ||--o{ recovered_delivery_evidence : epoch
  recovered_delivery_evidence ||--o| recovered_delivery_permit : operation
  recovery_epoch_fence ||--o{ recovery_activation_review : epoch
  recovery_activation_review ||--o| recovery_activation_commit : epoch
  cutover_review ||--o| cutover_release : operation
  cutover_release ||--o| cutover_final : operation
  cutover_final ||--o| cutover_progress : operation
  proposal ||--o{ override_offer : proposal
  override_offer ||--o{ override_pair : offer
  occurrence ||--o{ override_pair : partner_occurrence
  proposal ||--o{ occurrence_review : rule
  occurrence_review ||--o{ occurrence_offer : review
  occurrence_offer ||--o{ occurrence_offer_pair : offer
  occurrence_review ||--o| occurrence_decision : review
  occurrence_review ||--o| occurrence_dismissal : review
  occurrence_review ||--o{ occurrence_review_notice : review
```

Column-level detail: read the `CREATE TABLE` statements in the named migration. Notable constraints: `slot` state machine (`pending, sending, sent, uncertain, cancelled, dead`) with paired chat/message and lease/deadline checks; `occurrence` partial unique index `beta_active_start` (narrowed by e0034_05 so an enabled overlap exists only through a consumed override offer); `proposal.state` in `pending, active, paused, cancelled, expired`.

## 5. Triggers (immutability and fences)

| Trigger | Table | Purpose |
| --- | --- | --- |
| `log_closed_attempt` | `slot` | Writes `attempt` when a `sending` slot closes |
| `immutable_evidence/permit/resolution` | reconcile tables | `reject_history_change` on UPDATE/DELETE/TRUNCATE |
| `*_immutable` | preference_revision, proposal_preference, lunar_*, journal_*, cutover_*, recovery_*, recovered_*, pre_activation_*, journal_grant_abort | append-only history |
| `snapshot_duration` | `occurrence` | Freeze duration at insert/update (0011) |
| `fence_generic_enable`, `authority_restore_enable_fence`, `lunar_qualification_grant_epoch` | occurrence, authority, grant | Block enabling or granting across a recovery fence |
| `lunar_profile_recovery_tombstone`, `lunar_grant_0_recovery_tombstone` | lunar_profile, grant | Refuse re-admitting tombstoned profiles |
| `proposal_recovered_request`, `preference_recovered_request` | proposal, preference_change | Reject request IDs burned by a restore |
| `bind_primary_lunar_member`, `bind_lunar_profile_scope` | lunar_generic_rule, lunar_profile | Auto-bind members and scope |
| `journal_sync` | tables per 0026 | Keep journal-bound writes consistent (journal_force_sync) |
| `zz_override_guard` | `occurrence` | e0034_05 authorization guard for overlaps |

## 6. Roles and what each may do

All roles are `NOLOGIN` in migrations; login identities and passwords are provisioned outside Git (`scripts/daily-role-setup.py`). Derived from `GRANT` statements (0001..0033, e0034, e0035); EXECUTE grants on e0034/e0035 functions go to `personal_gateway`.

| Role | May | May not |
| --- | --- | --- |
| `personal_executor` | Owns schema and objects; runs SECURITY DEFINER bodies | Not a login |
| `personal_gateway` | CONNECT; EXECUTE the owner-scoped `ui_*` read/draft/decide functions, `live_gate`, `journal_live_gate`, `journal_approval_binding`, `journal_decide`, `journal_replay_*`, `reserve_recording`, `recorded_id`, model reserve/record, cutover runtime binding, conflict and override entry points (e0034/e0035) | Direct table access; claim or finish reminder slots; lunar publication |
| `personal_worker` | `acquire`, `roll_forward`, `claim`, `finish`, `recorded_id`, `claim_notice`, `recording_ready`, `recording_claim`, `journal_runtime_epoch`, `journal_reminder_body`, synthetic `journal_test_*` | Drafting or deciding schedules |
| `personal_operator` | `inspect_uncertain`, `reconcile`, `health`, recovery receipt review/apply, `activate_recovered_epoch`, `abandon_lunar_grant`, `journal_runtime_epoch` | Gateway functions |
| `personal_observer` | CONNECT, `beta.health()` | Everything else |
| `personal_backup` | CONNECT, SELECT on all beta tables and sequences (plus each later table), `e0034_restore` read | Any write, any function except what is granted |
| `personal_journal_attestor` | `attest_journal_intent`, `journal_operation_outcome`, recovery attestations, `journal_test_reserve/attest_outcome`, `journal_runtime_epoch` | Decisions |
| `personal_lunar_reviewer` | `authorize_qualified_lunar`, `journal_authorize_lunar` | Publish |
| `personal_lunar_publisher` | `admit_synthetic_lunar`, `withdraw_synthetic_lunar`, `publish_qualified_lunar`, `journal_publish_lunar`, `journal_withdraw_lunar` | Authorize grants |
| `personal_cutover_reviewer` / `personal_cutover_executor` | review/finalize/cancel vs commit/binding functions for planned cutover | Each other's steps |
| `personal_journal_runtime`, `personal_journal_delivery_test`, `personal_recovery_activation_test`, `personal_lunar_test_authority` | Narrow runtime/test capabilities (synthetic or recovery) | Not used for live traffic |

Negative behaviour verified by tests: SQLSTATE `42501` (insufficient privilege) for a wrong role or missing journal intent (for example `journal attestor required`, `gateway fenced`), and `P0002` (no_data_found from `SELECT ... INTO STRICT`) when a binding or release row does not exist; the application treats `P0002` as "no binding, try replay" (`journal_runtime.py: _binding`). Custom SQLSTATE classes `P2001`, `P2101..P2117` mark refusals (disclosure too large, stale offer, intent pending, review already decided); `P9999` marks a failed assertion in test SQL. See [SECURITY_AND_AUTHORITY.md](SECURITY_AND_AUTHORITY.md).

## Open inconsistencies

1. `docs/M2_UNIFIED_NATIVE_EXECUTION_REQUEST.md` lists e0035_00..08 for the 278bd57 candidate; e0035_09 was added by remediation. `docs/M2_UNIFIED_ACCEPTANCE.md` records 972/972 at `ae68c7f` but does not itself say 00..09; the 53-file chain is what the later packet and manifest pin. Treated here as covered; unverified from the acceptance text alone.
2. `docs/M2_CURRENT_STATUS.md` still says the unified migrations are "unpromoted"/manifest not regenerated; the manifest was regenerated afterwards.
3. The grant matrix above is a union of GRANT statements; later REVOKEs were not replayed. For the effective ACLs use the native privilege tests (`tests/experimental_stage1/contract/privileges/`, e0034_09 self-check).
4. Column-level definitions were not copied here; some `ALTER TABLE` changes (for example the `ends` column in 0011) were not independently enumerated.
5. The old `docs/ARCHITECTURE.md` and `database/migrations/README.md` describe a different (n8n/`dincharya_app`) database.
