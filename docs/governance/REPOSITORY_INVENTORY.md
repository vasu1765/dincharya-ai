# Repository inventory

Purpose: one map of every tracked area of the repository at the base commit, what each area is for, and which files are release runtime, test-only, experimental, historical or executable release manifests that must not be edited.

Sources: `git ls-files` at base commit `b7bc8394036b60a03441ea30d2e8b8239851a824` (tip of `development/m2-release-01`, PR #41; 932 tracked files); `scripts/regenerate-release-manifest.py`; `docs/daily-release.sha256` (320 entries); `database/experimental/stage1/archive_lifecycle/MIGRATION_PINS.txt`; `database/experimental/unified/MANIFEST.sha256`. Script details are in [SCRIPT_REFERENCE](../operations/SCRIPT_REFERENCE.md).

Evidence labels used here (E0 to E5) are defined in the brief: this file inventories files, so most statements are about what exists (implementation level), not about verification. Where a claim needs evidence it names it.

## 1. Top-level areas

| Path | Files | Purpose | Release runtime? |
| --- | --- | --- | --- |
| `dincharya/` | 75 | Application Python package: daily Telegram operator, authority journal, scheduling, lunar and civil logic, backup/custody, planned cutover. | Yes (see section 2.1) |
| `prototypes/panchang/` | 45 | Panchang astronomy and calendar research modules plus reference/evidence JSON. Six modules are imported by the release runtime. | Partly |
| `prototypes/conflict_override_stage1/` | 19 | Disposable conflict-override SQL prototype and runner (never executed per its header). | No (superseded by e0034) |
| `telegram-gateway/` | 7 | Early owner-only Telegram gateway and acceptance entry points (`gateway.py`, `acceptance.py`, `lunar_*`, `reminder_handlers.py`). | No (see 2.3) |
| `database/` | 124 | SQL migrations, experimental conflict-override chain, schema verification, migration renderer. | Yes: `database/personal/`, `database/experimental/**` pinned files |
| `tests/` | about 330 | Offline unit tests, SQL tests, native PG17 runners, integration harnesses. | No (test-only; many are manifest-pinned evidence) |
| `scripts/` | 56 | Operator, backup/restore, release, review and source-sync scripts. | Partly |
| `staging/laptop/` | 22 | Closed laptop staging Stage 1 / Stage 2 harness (synthetic). | No |
| `ops/` | 5 | Compose overlays and env/proposal files for the personal daily runtime. | Yes (pinned) |
| `workflows/` | 2 | One inactive n8n workflow JSON (`m2g-lunar-acceptance.json`) and a README. Rendered by `scripts/daily-release-config.py workflow`. | Yes (pinned) |
| `m2a/` | 3 | Historical Milestone 2A schema/seed. Must never be replayed on an existing system (`database/migrations/README.md`, `database/baseline/README.md`). | No |
| `docs/` | 191 | Specifications, cycle reports, evidence, manifests (see section 6). | Manifests only |
| `compose.yaml` | 1 | Original development Compose (PostgreSQL 17 and n8n, two named volumes). | No |
| `AGENTS.md`, `.gitignore` | 2 | Agent rules; ignore rules for secrets, `.env*`, `*.private*`, `workflows.candidate.json`. | n/a |

There is no root `README.md`, `CHANGELOG.md`, `CONTRIBUTING.md` or `CLAUDE.md` at the base commit (only `AGENTS.md`); see Open inconsistencies.

## 2. Source modules and entry points

### 2.1 `dincharya/` package (release runtime)

Release entry points: `dincharya/daily_live.py` (live approval, gate and operator loop) and `dincharya/daily_launcher.py` (the containerised launcher invoked by `scripts/daily-host.sh`). `scripts/regenerate-release-manifest.py` defines the pinned set as the Python import closure of the existing manifest entries plus these two entry points.

Static import closure of the two entry points, computed read-only over `ast` imports (including lazy imports): 61 files, 55 in `dincharya/` and 6 in `prototypes/panchang/`.

| Group | Modules in the entry-point closure |
| --- | --- |
| Operator runtime | `daily_live`, `daily_launcher`, `daily_sdk`, `daily_queries`, `daily_review`, `daily_observance`, `daily_checkpoint`, `personal_service`, `personal_recorded`, `personal_history`, `personal_lunar`, `reminders`, `reminder_adapters` |
| Intent and language | `intent_model`, `intent_cloud`, `local_intent`, `model_mode`, `feedback_intent`, `historical_intent`, `lunar_intent`, `lunar_natural`, `recurring_intent`, `preferences`, `preference_review` |
| Calendar and recurrence | `historical_panchang`, `recurring`, `lunar_persistence`, `lunar_service`, `lunar_development` |
| Conflict override | `conflict_action_routing`, `conflict_disclosure_receipt`, `conflict_gateway_routing`, `conflict_occurrence_decision`, `conflict_postgres`, `conflict_review_notice`, `conflict_rule_transition`, `conflict_sql_digest` |
| Authority journal and custody | `authority_journal`, `segmented_journal`, `journal_delivery`, `journal_delivery_pg`, `journal_operations`, `journal_replacement`, `journal_replay_index`, `journal_runtime`, `operational_custody`, `planned_cutover`, `beta_archive`, `beta_preview` |
| Attended profile (also imported) | `attended_connect`, `attended_gateway`, `attended_operator`, `attended_review`, `attended_runtime` |

Pinned in `docs/daily-release.sha256` but reached only from release scripts or tests, not from the two entry points: `checkpoint_pg`, `checkpoint_review`, `cms_restore`, `lunar_algorithm`, `lunar_candidate`, `lunar_environment`, `lunar_offline_batch`, `lunar_qualification`, `recovery_activation`, `recovery_inspection`.

Not pinned and not in the closure (not release runtime; used by the staging, laptop-beta, acceptance or review paths): `attended_astronomy`, `beta_dispatch`, `beta_observer`, `beta_preflight`, `beta_storage`, `lunar_http`, `lunar_runtime`, `personal_health`, `private_acceptance`, `reconciliation`. `lunar_http` and `lunar_runtime` are imported by `staging/laptop/service.py` and `telegram-gateway/lunar_acceptance.py`; `personal_health` by `scripts/supervise-personal-recording.sh`.

### 2.2 `prototypes/panchang/`

Release runtime (in the entry-point closure): `astronomy.py`, `guarded.py`, `investigation.py`, `postgres_contract.py`, `recurrence.py`, `reference_policy.py`. Also pinned (reached through scripts/tests): `ekadashi_policy.py`, `festivals.py`, `projection.py`, `qualification.py`, `reference_extraction.py`, and 12 reference/evidence JSON files named in `docs/daily-release.sha256`.

Research-only, not pinned: `coverage_validation.py`, `feasibility.py`, `memory_contract.py`, `month_research.py`, `month_validation.py`, `recurrence_validation.py`, `validation.py`, their `*-results.json` and `*-references.json` files, `ephemeris.json`, `requirements.txt` (pins the astronomy dependencies; also copied by `staging/laptop/Imagefile`). The name "prototypes" is misleading: part of this directory is release code.

### 2.3 `telegram-gateway/`

`gateway.py` is the original owner-only gateway: run without arguments it reads `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USER_ID`, optional `N8N_WEBHOOK_URL`, `DINCHARYA_REMINDER_DSN` (names only). Options `--acceptance`, `--lunar-acceptance`, `--lunar-development` select gated test modes (`acceptance.py`, `lunar_acceptance.py`). The release runtime does not use it; the release operator is `dincharya/daily_launcher.py`. Files: `.env.example`, `requirements.txt`, `requirements-m2g.txt`, `README.md`.

### 2.4 `m2a/` and `workflows/`

`m2a/01_schema.sql`, `m2a/02_seed.sql`: historical. `workflows/m2g-lunar-acceptance.json`: inactive relay workflow; `scripts/m2-personal-preflight.sh` requires its rendering to hash to a pinned digest.

## 3. Database

### 3.1 Layout

| Path | Role | Release? |
| --- | --- | --- |
| `database/personal/0001..0033` | Ordered personal-candidate schema (`beta` schema), the release chain part 1 | Yes (pinned, see 3.3) |
| `database/experimental/stage1/migration/e0034_00..09` | Conflict-override chain, part 2 of the release chain, despite the `experimental` path | Yes (pinned) |
| `database/experimental/unified/e0035_00..09` + `MANIFEST.sha256` | Unified conflict-override completion, part 3 of the release chain | Yes (pinned) |
| `database/experimental/stage1/archive_lifecycle/` | Lifecycle harness, `MIGRATION_PINS.txt`, `MANIFEST.sha256`, `lc_*.sql` fixtures, docs | `MIGRATION_PINS.txt` pinned; harness test-only |
| `database/experimental/stage1/{contract,locks,recovery}/` | Contract documents, lock helpers, experimental restore script | No (design/test) |
| `database/migrations/0001..0015` | Public-schema synthetic/legacy-boundary migrations rendered by `database/migrate.py` for the isolated test DB | No |
| `database/personal_beta/0001_civil.sql`, `database/daily_review/0001_preview.sql`, `database/attended/0001..0002` | Earlier candidate schemas for rehearsals and attended disposable sessions | No |
| `database/verification/expected-objects.sql` | Catalog inventory query (read-only) | Test aid |
| `database/baseline/README.md` | Placeholder: no baseline schema is stored in Git | n/a |
| `database/migrate.py` | Renders a checksummed psql migration script; supports only the isolated test DB | Test aid |

### 3.2 Migration pins and manifests

- `MIGRATION_PINS.txt` (tab-separated: index, kind `personal` or `experimental`, SHA-256, file name) pins `0001..0033` and `e0034_00..09`.
- `database/experimental/unified/MANIFEST.sha256` pins `e0035_00..09` (10 lines).
- `database/experimental/stage1/archive_lifecycle/MANIFEST.sha256` (28 lines) pins the lifecycle harness inputs.
- `scripts/regenerate-release-manifest.py` requires exactly 53 ordered release migrations (`0001..0033`, `e0034_00..09`, `e0035_00..09`) each matching its pin. `scripts/rehearse-release-migration.py` applies the final 21 (`0033`, `e0034`, `e0035`) to a schema-0032 database.
- `docs/evidence/m2-adopted-migrations.sha256` pins the adopted 0001..0029 sequence for `scripts/review-source-adoption.py`.

### 3.3 Release migrations (grouped, one line each)

Personal chain, `database/personal/`:

| Files | Purpose |
| --- | --- |
| 0001 civil | `beta` schema: authority, proposals, occurrences, internal projector (unique start times) |
| 0002 daily | Scoped daily UI tables and civil change approvals |
| 0003 recovery | Recorded ids, `beta.health()`, notice claim, `fence_restore` |
| 0004 recording_budget | Six-operation outbound budget per recording epoch |
| 0005 daily_release | `live_release` window table, `live_gate`, callback expiry |
| 0006 feedback | Lunar reference and schedule, lunar drafting |
| 0007 delhi_lunar_coverage | Delhi lunar rows mirrored from reviewed references |
| 0008 agenda_and_rules | Agenda and rule read models, revision-bound rule actions |
| 0009 monthly_dashami | Finite Delhi monthly Dashami calendar and rules |
| 0010 model_usage | Aggregate model-call budget (no message storage) |
| 0011 duration | Duration snapshots and projection conflicts |
| 0012 generic_lunar | Generic lunar profile/forecast/rule/occurrence tables |
| 0013 preferences | Preference revisions and epoch-fenced changes |
| 0014 lunar_lookup | Matching lunar profile lookup |
| 0015 lunar_members | Lunar rule members and paired drafts |
| 0016 qualified_lunar | Qualification grants, authorize and publish |
| 0017 lunar_scope_hardening | Typed lunar scope, disposable test authority |
| 0018 lunar_grant_versions | Append-only reauthorization of expired grants |
| 0019 journal_operations | Journal intents and operation outcomes |
| 0020 authority_restore_fence | Permanent recovery fence |
| 0021 synthetic_journal_delivery | Synthetic delivery reservation and outcome tables |
| 0022 recovery_withdrawal_tombstones | Authenticated withdrawal tombstones |
| 0023 reviewed_delivery_recovery | Reviewed receipt reconciliation in a disabled epoch |
| 0024 reviewed_recovery_activation | Witnessed manual recovery activation |
| 0025 journal_callback_replay | Callback replay without new decisions |
| 0026 recovery_runtime_boundary | Short-lived enable authority |
| 0027 agenda_parameter_scope | Agenda parameter qualification fix |
| 0028 lunar_algorithm_evidence | Algorithm evidence class under journal-bound grants |
| 0029 operational_backup_read_scope | Backup login read scope for transient tables |
| 0030 planned_cutover | Cutover review/release/final history tables |
| 0031 pre_activation_key_replacement | Pre-activation journal key replacement fence |
| 0032 lunar_shared_forecast_and_grant_abort | Shared forecast digests and grant abort |
| 0033 one_off_confirmation_reminders | `beta.ui_decision_reminders` (REM-01) |

Conflict-override chain: `e0034_00` restore validator package; `01` objects (offers, pairs); `02` civil enumerator and planner digest; `03` materializer and planner; `04` journal-bound offer/decision/replay; `05` authorization and activation guard; `06` lock order (advisory lock 18890421 first); `07` offer lifecycle API; `08` ordinary decision versus override; `09` privileges with self-check. `e0035_00` candidate enumeration; `01` occurrence review inbox; `02` review notice; `03` receipt-bound occurrence decision; `04` skip, recovery and archive validation; `05` lunar approval; `06` pause/resume/modify; `07` gateway actions; `08` initial lunar approval; `09` held-batch dismissal.

Each e0034 file's header says "EXPERIMENTAL / NON-AUTHORITATIVE / NOT EXECUTED"; the files are nevertheless pinned as release migrations and verified natively on synthetic data (unified 972/972, native attempt 3 at `8cdd161`, E3). Not applied to real data at the base commit (E4 is the planned release rehearsal Phase A, see `docs/M2_OPERATIONAL_RELEASE.md`).

### 3.4 Non-release migrations

`database/migrations/0001..0015`: 0001 Gregorian occurrences, 0002 occurrence reminders, 0003 managed-legacy boundary, 0004 Telegram receipts, 0005 synthetic reconciliation, 0006 synthetic lunar approval, 0007 lunar calculation binding, 0008 projection trigger path, 0009 lunar delivery status, 0010 synthetic annual rules, 0011 synthetic notification slots, 0012 synthetic recurring automation, 0013 synthetic recurrence health, 0014 synthetic restore fence, 0015 managed receipt safety. Used only by the isolated application runners; they target the `public`/`lunar_private` schemas, not the personal `beta` schema.

## 4. Automated tests and harnesses

| Area | Count | What it is | Runs where |
| --- | --- | --- | --- |
| `tests/test_*.py` | 101 | Offline unit/contract tests (`unittest`) | Anywhere, no services |
| `tests/panchang/` | 10 test files + 2 fixtures | Astronomy, coverage, recurrence tests; kernel-gated tests skip unless `DINCHARYA_PUBLIC_DE440S` is set | Offline |
| `staging/laptop/test_*.py` | 5 | Offline checks of the staging harness | Offline |
| `tests/*.sql` | 42 | SQL acceptance, race and verify scripts fed to disposable PG17 by native runners | Disposable PG17 |
| `tests/sql/` | 9 SQL + README | Early Gregorian/reminder/receipt SQL tests | Disposable PG17 |
| `tests/*.sh` | 7 top-level (plus 5 in `tests/integration/`) | Native shell runners | Disposable Docker |
| `tests/*.py` non-test | 36 | Native Python runners (`native_*`), benchmarks (`benchmark_*`, `cloud_*`), calendar inventories (`cal00*`), rehearsals | Mixed |
| `tests/integration/` | 36 py, 5 sh, 5 js, 4 sql, 3 json | Application/relay/Telegram-simulated harnesses by milestone cycle (`m2g_*`, `m2h_*`), `runner.py`, `compose.json` | Disposable Docker |
| `tests/experimental_stage1/` | 67 (41 SQL, 15 py, 2 sh, 6 txt) | Conflict-override Stage 1 native suites | Disposable PG17 |
| `tests/experimental_unified/` | 57 (32 SQL, 18 py, 4 sh) | Unified (e0035) native suites, `run_native.sh` | Disposable PG17 |
| `tests/fixtures/`, `tests/gateway/`, `tests/workflows/`, `tests/compose.test.yaml` | small | Fixtures, README stubs, unused PG-only Compose scaffold | n/a |

Authoritative offline gate: `tests/run_offline_gates.py` (fails on zero discovered tests). Documented offline tally at the tooling revision: 998 + 86 panchang + 172 unified = 1,256 tests (`docs/M2_OPERATIONAL_RELEASE.md`, a status record, not re-verified here). Native runners are E3 only when their evidence reports exist; no native result is claimed by this file.

## 5. Configuration files

| File | Purpose | Variable names only |
| --- | --- | --- |
| `compose.yaml` | Original dev stack: PostgreSQL 17, n8n (`latest` tag), volumes `postgres_data`, `n8n_data` | Interpolated variables are listed in the file; none are documented here |
| `ops/daily-compose.yaml` | Pinned personal stack (db, relay, operator) used by `scripts/daily-host.sh` | Read from the private env file passed as argument 2 |
| `ops/daily-bounded.yaml` | Overlay for the bounded (tmpfs, no persistent volume) profile | n/a |
| `ops/daily-custody.yaml` | Overlay mounting the five custody directories (`/run/daily`, `/run/daily-custody`, `/run/daily-journal`, `/run/daily-tip`, `/run/daily-receipts`) | n/a |
| `ops/daily-relay-executions.env` | n8n execution retention settings | `EXECUTIONS_DATA_PRUNE`, `EXECUTIONS_DATA_SAVE_ON_ERROR`, `EXECUTIONS_DATA_SAVE_ON_SUCCESS`, `EXECUTIONS_DATA_SAVE_ON_PROGRESS`, `EXECUTIONS_DATA_SAVE_MANUAL_EXECUTIONS`, `EXECUTIONS_DATA_HARD_DELETE_BUFFER`, `EXECUTIONS_DATA_PRUNE_HARD_DELETE_INTERVAL` |
| `ops/personal-release-proposal.json` | Disabled, unapproved proposal record (`enabled: false`, backup and login start disabled) | n/a |
| `telegram-gateway/.env.example` | Template | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USER_ID` |
| `telegram-gateway/requirements.txt`, `requirements-m2g.txt`, `prototypes/panchang/requirements.txt` | Python dependency pins | n/a |
| `tests/compose.test.yaml`, `tests/integration/compose.json` | Test scaffolds, never merged with production Compose | n/a |
| `staging/laptop/Imagefile` | Image build recipe for laptop staging | n/a |
| `docs/daily-use-profile.json`, `docs/beta-runtime-plan.json`, `docs/beta-source-pins.json` | Review-only profiles; `daily-use-profile.json` has no code consumer; `beta-runtime-plan.json` is read by `dincharya/beta_preflight.py`; `beta-source-pins.json` by `scripts/check-beta-source-pins.py` | n/a |

Environment variables used by scripts (names only): `REV`, `PG`, `APP`, `N8N` (image/revision pins for test runners), `PYTHONPATH`, `SCHEDULER_SOURCE_ROOT`, `BASELINE_BACKUP_ROOT`, `BASELINE_APP_DB`, `BASELINE_MIN_FREE_GB`, `ALLOW_EXECUTE`, `EVIDENCE_DIR`, `EXPECT_REV`, `EXPECT_RUNNER_SHA`, `EXPECT_TREE_SHA`, `RESTORE_EXPERIMENTAL_ALLOW`, `EXP_TARGET_DB`, `M2R_DRY_RUN`, `M2C_RELEASE_CHAIN`, `M2C_UPGRADE`, `REM01_SCHEMA`, `REM01_BASELINE_SOURCE`, `DINCHARYA_PUBLIC_DE440S`, `DINCHARYA_STAGE1_COMPLETE`, `DINCHARYA_STAGE1_RECHECK`, `DINCHARYA_STAGE2_RECOVERY_ONLY`, `KERNEL`, `PY`. Scripts that open libpq refuse any inherited `PG*` environment variables.

## 6. Manifests and evidence

### 6.1 Executable release manifests: do not edit

Checked by scripts at runtime or in gates. Editing any file they list, or the manifest itself, breaks `sha256sum -c` and blocks launch or preflight. They change only through `scripts/regenerate-release-manifest.py` on a clean tree at the final commit, with owner approval.

| Manifest | Entries | Consumers |
| --- | --- | --- |
| `docs/daily-release.sha256` | 320 | `scripts/daily-host.sh`, `scripts/m2-personal-preflight.sh`, `scripts/publish-lunar-inventory.py` (also compares its digest to the plan), `tests/daily_feedback_delta.sh`, `tests/daily_gate_delta.sh`, `tests/native_*`, `tests/test_daily_live_release.py`, `tests/test_release_rehearsal.py` |
| `docs/personal-candidate.sha256` (15), `docs/supervised-daily.sha256` (13) | listed inside `daily-release.sha256` too | `tests/personal_changed_paths.sh`, `tests/run_supervised_daily.sh` |
| `docs/laptop-beta.sha256` (5) | attended laptop-beta profile | `dincharya/attended_operator.py`, `dincharya/daily_live.py`, `scripts/laptop_beta.sh`, `scripts/attended_operator_host.py`, `scripts/operations/session.py` |
| `docs/attended-connect.sha256` (9) | attended connect boundary | `tests/integration/connect_boundary.sh` |
| `database/experimental/stage1/archive_lifecycle/MIGRATION_PINS.txt`, `database/experimental/unified/MANIFEST.sha256`, `.../archive_lifecycle/MANIFEST.sha256` | migration pins | release regeneration, rehearsal, native runners |
| `docs/evidence/m2-adopted-migrations.sha256` | adopted 0001..0029 | `scripts/review-source-adoption.py` |
| `docs/m2-release-readoption.json`, `docs/evidence/m2-source-disposition.json` | owner source disposition and supplemental re-adoption record (digest pinned in `scripts/review-source-adoption.py`) | `scripts/review-source-adoption.py`, `tests/test_release_readoption.py` |
| `docs/m2b-repository-review.json`, `docs/m2-exit-sources.json`, `docs/m2b-owner-decisions.json`, `docs/m2-exit-owner-decisions.json`, `docs/m2-integrated-owner-decisions.json` | Source registers and owner decisions | `scripts/verify-personal-register.py`, `scripts/review-source-adoption.py` |
| `docs/evidence/forecast-2027/inventory.json` | Committed 2027 forecast inventory | `scripts/publish-lunar-inventory.py`, `tests/test_forecast_inventory_manifest.py` |

### 6.2 Pinned but not read at launch

`docs/attended-delta.sha256`, `docs/attended-operator.sha256`, `docs/beta-schema-rehearsal.sha256`: no code or test referencing them was found. Treat as historical records; still do not edit (they document reviewed bytes).

### 6.3 Evidence directories

`docs/evidence/{algorithm,cal004a,cal004b,cal005a,cal006,cal007,forecast-2027}/*.json` (24 files, all pinned in `daily-release.sha256` where produced by pinned tests) are calendar and algorithm evidence generated by `tests/cal00*`, `tests/lunar_*rehearsal.py`, `tests/ekadashi_policy_rehearsal.py`. Treat as immutable. Narrative evidence lives in cycle reports (`docs/M2H_CYCLE*.md`, `docs/CAL*.md`, `docs/M2_*_RESULTS.md`).

## 7. Experimental, prototype and historical classification

| Area | Classification | Note |
| --- | --- | --- |
| `database/personal/`, `e0034`, `e0035`, `MIGRATION_PINS.txt` | Release runtime | Path name `experimental` is historical |
| `database/experimental/stage1/{archive_lifecycle harness,contract,locks,recovery}` | Experimental | Headers say not executed or non-authoritative |
| `prototypes/conflict_override_stage1/` | Prototype, superseded by e0034/e0035 | `run_prototype.sh` refuses without `ALLOW_EXECUTE=1` |
| `prototypes/panchang/` research modules | Prototype/research | Six modules are release runtime |
| `telegram-gateway/` | Early gateway, not release | |
| `staging/laptop/` | Closed staging (Stage 1 / Stage 2 results docs `docs/LAPTOP_STAGE*`) | |
| `tests/integration/m2g_*`, `m2h_*` | Closed milestone cycles | |
| `m2a/`, `database/migrations/`, `database/personal_beta/`, `database/daily_review/`, `database/attended/` | Historical or disposable | |

## Open inconsistencies

1. Release migrations live under `database/experimental/` and their headers claim "NOT EXECUTED", yet `scripts/regenerate-release-manifest.py` requires them as part of the 53 release migrations. Source: file headers versus the regeneration script.
2. `prototypes/panchang/` is named a prototype but six modules are release runtime. Source: import closure.
3. No `README.md`, `CHANGELOG.md`, `CONTRIBUTING.md` or `CLAUDE.md` exists at the base commit although the documentation map assumes root files.
4. File count: `git ls-files` reports 932; the per-directory counts above are from the same listing, but `tests/` totals are approximate (about 330).
5. `docs/attended-delta.sha256`, `attended-operator.sha256`, `beta-schema-rehearsal.sha256` and `docs/daily-use-profile.json` have no code consumer; their status (historical versus reserved) is not stated anywhere.
6. `scripts/regenerate-release-manifest.py` docstring says "the 53 ordered release migrations"; `docs/M2_OPERATIONAL_RELEASE.md` says the production migration applies "21 pinned files". Both are consistent (53 total, 21 added on top of 0032) but the first only counts correctly when read together.
7. The import-closure figures here come from an independent static scan, not from the script's recorded output; the script itself unions the existing manifest entries with the closure.
