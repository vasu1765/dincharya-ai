# Glossary

Purpose: one place to look up every abbreviation, prefix, identifier and milestone label used across the Dincharya AI documentation, tests and code.

Sources: all of `docs/`, `dincharya/`, `tests/`, `scripts/`, `database/`, branch names in the GitHub mirror, and the decision records [COMMERCIAL_MVP_ROADMAP.md](../COMMERCIAL_MVP_ROADMAP.md), [DECISIONS.md](../DECISIONS.md), [M2_COMPLETION_READINESS.md](../M2_COMPLETION_READINESS.md). Base `b7bc8394036b60a03441ea30d2e8b8239851a824`.

Rule: where the original expansion is not recorded in any source, the entry says "Unresolved - expansion not recorded". Nothing here is guessed. Related: [LIMITATIONS.md](LIMITATIONS.md), [M2_FEEDBACK_REGISTER.md](../governance/M2_FEEDBACK_REGISTER.md), [TRACEABILITY.md](../governance/TRACEABILITY.md).

Contents: 1 Terms (A-Z), 2 Identifier prefixes, 3 Milestones and cycles, 4 Evidence levels and disposition classes.

## 1. Terms (alphabetical)

### Calendar (Panchang) terms

| Term | Meaning | Where it matters | Authority |
| --- | --- | --- | --- |
| Adhika | Intercalary (extra) lunar month inserted to keep lunar months aligned with the solar year. Adhika inventory is qualified separately (PAN-07). | Lunar recurrence; month naming | [M2_CALENDAR_ALGORITHM_POLICY.md](../M2_CALENDAR_ALGORITHM_POLICY.md), [CAL005A_GENERIC_INVENTORY.md](../CAL005A_GENERIC_INVENTORY.md) |
| Amanta | Month convention in which a lunar month ends at the new moon (Amavasya). One of the two supported conventions. | `dincharya/lunar_*.py` convention choice | [M2_CALENDAR_ALGORITHM_POLICY.md](../M2_CALENDAR_ALGORITHM_POLICY.md) |
| Drik | Observational (astronomical) method for computing Panchang values; appears as profile name `drik-delhi-pac-corroboration-v1` in `dincharya/preferences.py`. Expansion of the profile abbreviation beyond the name is not recorded. | Delhi profile | [OC001_CALENDAR_QUALIFICATION.md](../OC001_CALENDAR_QUALIFICATION.md) |
| Ekadashi | The 11th Tithi of a Paksha. Automatic Ekadashi observance scheduling is not in M2; Smarta and ISKCON predicates are review-only. | Observance deferrals | [M2_OWNER_EXIT_DECISIONS.md](../M2_OWNER_EXIT_DECISIONS.md), `tests/test_ekadashi_policy.py` |
| Hari Vasara | A sub-period of the Dvadashi Tithi relevant to Ekadashi Parana timing. Owner-deferred together with Parana. Detailed definition is not recorded in the repository documents. | Deferral | [M2_OWNER_EXIT_DECISIONS.md](../M2_OWNER_EXIT_DECISIONS.md) |
| ISKCON | Name used for one Ekadashi observance tradition whose predicate is "review-only" in M2. Expansion is the standard organisation name; no further detail recorded. | Observance policy | [FEST003_OBSERVANCE_REVIEW.md](../FEST003_OBSERVANCE_REVIEW.md) |
| Kshaya | A Tithi that is skipped (no sunrise falls within it). Unsupported Kshaya cases are deferred by the owner; skipped, repeated and guarded outcomes stay withheld. | Qualification outcomes | [M2_REMAINING_GATES.md](../M2_REMAINING_GATES.md) |
| Mahadvadashi | A special Dvadashi observance. Owner-deferred outside M2. | Observance deferrals | [M2_OWNER_EXIT_DECISIONS.md](../M2_OWNER_EXIT_DECISIONS.md) |
| Panchang | The Indian calendar almanac (Tithi, and related elements) computed here for Delhi. | FS-07, FS-08 | [M2F_PANCHANG_DESIGN.md](../M2F_PANCHANG_DESIGN.md) |
| Paksha | A fortnight of the lunar month: Shukla (waxing) or Krishna (waning). Both-Paksha rules schedule paired complementary members atomically. | FS-06 | [M2_UNIFIED_LUNAR_CAPABILITY.md](../M2_UNIFIED_LUNAR_CAPABILITY.md) |
| Parana | Breaking of a fast after an Ekadashi. Owner-deferred together with Hari Vasara. | Deferral | [M2_OWNER_EXIT_DECISIONS.md](../M2_OWNER_EXIT_DECISIONS.md) |
| Pausha | Name of a lunar month (appears in the CAL evidence). | CAL-005A/006 | [CAL006_ORDINARY_HORIZON.md](../CAL006_ORDINARY_HORIZON.md) |
| Purnimanta | Month convention in which a lunar month ends at the full moon. The other supported convention. | `dincharya/lunar_*.py` | [M2_CALENDAR_ALGORITHM_POLICY.md](../M2_CALENDAR_ALGORITHM_POLICY.md) |
| Smarta | Name of an Ekadashi observance tradition; predicate review-only. | Observance policy | [FEST003_OBSERVANCE_REVIEW.md](../FEST003_OBSERVANCE_REVIEW.md) |
| Tithi | A lunar day (1 of 30 per lunar month, ordinals 1-30); the core unit of lunar recurrence. Tithi at sunrise vs at an event instant is preserved (PAN-05). | FS-06, FS-07 | [M2H_CYCLE1_ACCURACY.md](../M2H_CYCLE1_ACCURACY.md) |

### Project, host and operations terms

| Term | Meaning | Where it matters | Authority |
| --- | --- | --- | --- |
| Acer | Label for the owner's AC-powered laptop that hosts the personal beta (Windows + WSL2 + Docker Desktop). It "remains under STOP" until the owner releases it. Real hostnames are deliberately not recorded. | Operations | [LAPTOP_BETA.md](../LAPTOP_BETA.md), [M2_ATTENDED_RELEASE.md](../M2_ATTENDED_RELEASE.md) |
| Attended | Run only while the owner is present and has authorized the exact session. | Release, activation | [M2_ATTENDED_RELEASE.md](../M2_ATTENDED_RELEASE.md) |
| CMS | Cryptographic Message Syntax: format of the encrypted (AES-256-GCM) local backup archives; `dincharya/cms_restore.py`, `scripts/m2-cms-decrypt.py`. | FS-19 | [M2_OPERATIONAL_RELEASE.md](../M2_OPERATIONAL_RELEASE.md) |
| CP | Checkpoint label in the local release sequence; formal expansion and full mapping not independently verified. | Release gates CP0–CP6 | [Operational evidence](../governance/M2_OPERATIONAL_EVIDENCE.md) |
| Custody | Owner-held keys, passfiles and digests (journal key, rollback signing key, recovery passphrase) that the tooling never reads beyond metadata. | FS-17, FS-18 | [M2_OPERATIONAL_RELEASE.md](../M2_OPERATIONAL_RELEASE.md) |
| DE440s | JPL planetary ephemeris kernel (SHA-256 pinned) used by the Skyfield-based calendar algorithm. | FS-07, FS-08 | [M2_CURRENT_STATUS.md](../M2_CURRENT_STATUS.md) |
| DPAPI | Windows Data Protection API; CurrentUser protection used by local recovery helper. No protected payload is published. | Local recovery custody | [Operational evidence](../governance/M2_OPERATIONAL_EVIDENCE.md) |
| DW-NLP-01 | Deferred-work identifier for broader natural-language support (conversational phrasing, Hindi/Hinglish scheduling, retaining answered fields, natural preference changes). | NLP-01, 02, 04, 05, 07; PREF-02 | [M2_COMPLETION_READINESS.md](../M2_COMPLETION_READINESS.md) |
| Epoch | Journal/authority generation number renewed on restore; stale-epoch intents are fenced. | FS-17, FS-18 | [M2_ATTENDED_RELEASE.md](../M2_ATTENDED_RELEASE.md) |
| e0034 / e0035 | Experimental migration sequences (`e0034_00..09`, `e0035_00..09`) implementing conflict override; applied to the live personal schema in the 21-file release migration, as reported in CP3. | FS-11, FS-12 | [M2_UNIFIED_ACCEPTANCE.md](../M2_UNIFIED_ACCEPTANCE.md) |
| IST | Indian Standard Time (Asia/Kolkata), the project's only supported timezone. | Everywhere | `dincharya/preferences.py` |
| n8n | Workflow engine used as the signed relay between Telegram and the application; pinned image 2.47.3, inactive render digest `a8eaa133...00da`. | FS-01, FS-20 | [M2_OWNER_EXIT_DECISIONS.md](../M2_OWNER_EXIT_DECISIONS.md) |
| Orkestra | Orchestration tool used by the owner/operator to run development tasks in worktrees (run IDs such as `run_...`); worker steps never launch it. Not part of the shipped application. | Development process | [M2_CONFLICT_STAGE1_EXECUTION_REQUEST.md](../M2_CONFLICT_STAGE1_EXECUTION_REQUEST.md), [REM01_CONFIRMATION.md](../REM01_CONFIRMATION.md) |
| PG17 | PostgreSQL 17 (pinned image digest); native acceptance runs on disposable PG17.11. | Database, tests | [M2_UNIFIED_ACCEPTANCE.md](../M2_UNIFIED_ACCEPTANCE.md) |
| Phase A / Phase B / Phase C | Release stages in [M2_OPERATIONAL_RELEASE.md](../M2_OPERATIONAL_RELEASE.md): A integrated rehearsal on a restored copy (A0 dry run, A1 capture, A2 plans, A3 rehearsal, A4 legacy rollback verification); B attended production release (stages 1-9); C seven-day observation. (Panchang "Phase 1" in D13 is a different, earlier design phase.) | Release | [M2_OPERATIONAL_RELEASE.md](../M2_OPERATIONAL_RELEASE.md) |
| Phase A/B (older) | In D25, "former Stage A (attended usability) and Stage B (operational reliability)" were merged into the Integrated Personal Beta with two acceptance gates. | History | [DECISIONS.md](../DECISIONS.md) |
| REM-01 (workstream) | PR #32 "REM-01 confirmation workstream": reviewed baseline `0c43841` for recovery/rollback verification; unrelated to beta item REM-01. | Release | [REM01_CONFIRMATION.md](../REM01_CONFIRMATION.md) |
| Scrub | Full integrity scan of the authority journal (`scrub` subcommand); age reported by `custody`. | FS-18 | `scripts/rehearse-release-migration.py` |
| Skyfield | Python astronomy library used in the algorithm (DE440s). | FS-07/08 | [M2F_FEASIBILITY_RESULTS.md](../M2F_FEASIBILITY_RESULTS.md) |
| STOP | Owner-held file (mode 0600 in a 0700 operator directory) whose presence prevents the application from starting. The owner removes it only at activation; recreating it halts operation. | FS-20 | [M2_ATTENDED_RELEASE.md](../M2_ATTENDED_RELEASE.md) |
| Tip | The latest authenticated journal head retained in custody; compared with the live head. | FS-18 | [M2_OPERATIONAL_RELEASE.md](../M2_OPERATIONAL_RELEASE.md) |
| WSL / WSL2 | Windows Subsystem for Linux, the Linux environment on Acer. | Operations | [WSL2_REMINDER_ACCEPTANCE.md](../WSL2_REMINDER_ACCEPTANCE.md) |

## 2. Identifier prefixes

### 2.1 Requirement and backlog prefixes (M2 beta feedback register)

| Prefix | Meaning | Context | Authority |
| --- | --- | --- | --- |
| NLP | Natural-language/conversation items (NLP-01..10) | Register | [M2_FEEDBACK_REGISTER.md](../governance/M2_FEEDBACK_REGISTER.md) |
| PAN | Panchang items (PAN-01..12) | Register | same |
| SCH | Scheduling items (SCH-01..09) | Register | same |
| REM | Reminder items (REM-01..08) | Register | same |
| PREF | Preference items (PREF-01..07) | Register | same |
| UX | Telegram presentation items (UX-01..10) | Register | same |
| SEC | Security verification items (SEC-01..04) in the register; also an older report series (SEC-001, SEC-002A/B in section 2.2) | Register | same |
| OPS | Operations verification items (OPS-01..07); also OPS-003 local checkpoints (section 2.2) | Register | same |
| FS-NN / FS-NN.M | Functional-area identifiers FS-01..FS-20 and requirement IDs inside an area | Product docs | [TRACEABILITY.md](../governance/TRACEABILITY.md) |
| TD-NN | Technical-debt IDs assigned in the debt register | Governance | [TECHNICAL_DEBT.md](../governance/TECHNICAL_DEBT.md) |
| ENG | Engineering-process item family (for example ENG-01: discovery gap, `tests/panchang/` outside default discovery). | Status record | [M2_CURRENT_STATUS.md](../M2_CURRENT_STATUS.md) |
| D01-D25 | Numbered development decisions in `docs/DECISIONS.md` (not the register class D). | Governance | [DECISIONS.md](../DECISIONS.md) |
| D-NN (contract) | Open-contract-change items D-04, D-06 etc. in Stage 1 `CONTRACT_CHANGES.md` | SQL contract | `database/experimental/stage1/contract/CONTRACT_CHANGES.md` |
| MATRIX-02 | Operator record `M2-BACKLOG-MATRIX-02.md` (local, not in repository) | History | [M2_CURRENT_STATUS.md](../M2_CURRENT_STATUS.md) |

### 2.2 Work-package and report prefixes

| Prefix | Meaning | Authority |
| --- | --- | --- |
| CAL-nnn | Calendar qualification work packages (CAL-002A checkpoint, 003A controlled lunar profile admission, 003B, 004A astronomical rehearsal, 004B independent Delhi inventory, 005/005A generic inventory, 006 ordinary Delhi horizon, 007 named-month and historical event evidence) | `docs/CAL00*.md` |
| CX-nnn | Local intent ("CX" expansion not recorded): CX-001, CX-001B | [CX001_LOCAL_INTENT.md](../CX001_LOCAL_INTENT.md) |
| DUR-nnn | Duration-aware scheduling: DUR-001, DUR-001A (design DESIGN-002) | [M2_DURATION_DESIGN.md](../M2_DURATION_DESIGN.md), [M2_DURATION_ACCEPTANCE.md](../M2_DURATION_ACCEPTANCE.md) |
| FEST-nnn | Festival/observance evidence: FEST-003 | [FEST003_OBSERVANCE_REVIEW.md](../FEST003_OBSERVANCE_REVIEW.md) |
| INT-nnn | Integration work packages: INT-005 recovery integration review, INT-006 checkpoint, INT-007 consolidated acceptance / M2-EXIT; also INTEGRATE-001/002 | [INT005_RECOVERY_READINESS.md](../INT005_RECOVERY_READINESS.md) |
| INTENT-nnn | Natural-language intent packages (INTENT-002 natural lunar requests) | [M2_NATURAL_LUNAR_INTENT.md](../M2_NATURAL_LUNAR_INTENT.md) |
| LUN-nnn | Generic lunar profiles and atomic complementary members (LUN-001, LUN-002, LUN-002B) | [M2_UNIFIED_LUNAR_CAPABILITY.md](../M2_UNIFIED_LUNAR_CAPABILITY.md) |
| OC-nnn | Independent calendar qualification (OC-001, "OC" expansion not recorded) | [OC001_CALENDAR_QUALIFICATION.md](../OC001_CALENDAR_QUALIFICATION.md) |
| OPS-003 | Local checkpoints and attended operations | [OPS003_LOCAL_CHECKPOINTS.md](../OPS003_LOCAL_CHECKPOINTS.md) |
| PERF-nnn | Performance: PERF-001 segmented authority journal | [PERF001_SEGMENTED_JOURNAL.md](../PERF001_SEGMENTED_JOURNAL.md) |
| REC-nnn | Recovery packages: REC-001A qualified-authority recovery design, REC-001B authority journal, REC-001C journal hardening/checkpoint, REC-006 fresh-cluster recovery | `docs/REC00*.md` |
| REVIEW-nnn | Review assignments (REVIEW-001: review of OC-001 before profile coverage) | [M2_API_EFFICIENT.md](../M2_API_EFFICIENT.md) context |
| SEC-nnn | Security reviews: SEC-001 independent CAL-003A review, SEC-002A lunar publication hardening, SEC-002B | [SEC001_CAL003A_SECURITY_REVIEW.md](../SEC001_CAL003A_SECURITY_REVIEW.md), [SEC002A_CAL003A_HARDENING.md](../SEC002A_CAL003A_HARDENING.md) |
| SAFE | Part of the task name M2-CONTEXT-SAFE-01 (context-safe clarification handling, PR #36); expansion of "SAFE" otherwise not recorded | [M2_CURRENT_STATUS.md](../M2_CURRENT_STATUS.md) |
| DESIGN-nnn | Design item (DESIGN-002 duration/persistence contracts) | [M2_DURATION_DESIGN.md](../M2_DURATION_DESIGN.md) |
| DG, DEF, DS etc. | See 2.3 | n/a |

### 2.3 Native test-label prefixes

These label individual assertions in native SQL suites. Counts and files: [M2_UNIFIED_NATIVE_COVERAGE.md](../M2_UNIFIED_NATIVE_COVERAGE.md). Meanings below are taken from the file that carries them; where a file name does not give an expansion the entry says so.

| Prefix | File (suite) and meaning |
| --- | --- |
| QG | `lunar_regression/sql/10_qualification_gate.sql` qualification gate |
| SG | `20_sunrise_guard.sql` sunrise guard (storage side) |
| RF | `30_generic_reenable_fence.sql` re-enable fence |
| PA | `40_paired_atomicity.sql` paired (both-Paksha) atomicity |
| LR | `50_legacy_recurrence.sql` legacy monthly/annual recurrence |
| DS | `60_duplicate_suppression.sql` duplicate suppression |
| LU | `contract/lunar/` lunar contract guard labels; LU-10 is a separately required label (SQLSTATE `P2001`) |
| JR | `contract/journal/10_intent_state_machine.sql` journal intent state machine |
| JS | `contract/journal/20_force_sync_coverage.sql` forced synchronous commit coverage |
| OD | `contract/decisions/10_ordinary_decisions.sql` ordinary decisions |
| OV | `20_override_decisions.sql` override decisions |
| WH | `30_withhold_fresh_review.sql` withhold / fresh review |
| DG | `contract/gateway/10_canonical_digest.sql` canonical digest |
| PRV | `contract/privileges/10_effective.sql` effective privileges |
| LC | `archive_lifecycle/` archive lifecycle (LC-DEF = installed-definition checks in `contract/00_installed_definitions.sql`) |
| UD / UV / UT / UG / UR / UC / UN | `tests/experimental_unified/`: UD decisions (`run_occurrence_decisions.sql`), UV recovery/validation (`run_occurrence_recovery.sql`), UT rule transitions (`run_rule_transitions.sql`), UG gateway boundaries (`run_gateway_boundaries.sql`), UR review notice, UC candidate capture, UN end-to-end journey labels. Letter expansions beyond these file names are not recorded |
| S99 / S15a ... | Planner scenario labels (`planner/`), S99 is the "all scenarios completed" sentinel |
| P0002 / 42501 / 22023 / 23514 / P2001 | PostgreSQL SQLSTATE codes asserted by the tests (foreign owner, insufficient privilege, invalid parameter, check violation, guard error) |

### 2.4 Document and checkpoint prefixes

| Prefix | Meaning |
| --- | --- |
| CP | Unresolved - expansion not recorded |
| PR #n | GitHub pull request number (for example PR #36 context-safe, PR #37 reminder fix, PR #41 release integration) |
| M2A-M2H (docs `M2B_*`, `M2F_*`, `M2G_*`, `M2H_*`) | Sub-phases of Milestone 2 development: 2A schema seed (`m2a/`), 2B source adoption and relay lineage, 2C pinned execution/migrations, 2D authenticated civil scheduling, 2E restart/recovery/receipts, 2F Hindu Panchang, 2G Telegram integration and local operations, 2H cycles of accuracy, Telegram, annual, operations, recurrence, historical, private acceptance (Cycles 1-7). 2A and 2E exact expansions beyond these headings are recorded only in the owner plan [MILESTONE2_PLAN.md](../MILESTONE2_PLAN.md) |
| P0-P6 | Priority tiers in the M2 completion plan and exit matrix (P0 baseline, P1 acknowledgement, P2 civil scheduling, P3 recovery, P4 source adoption, P5 Panchang, P6 operations) | 
| A0-A4, B1-B6 | A0-A4 Phase A steps (see Phase A); B1-B5 readiness items (source re-adoption, signed rollback sufficiency, migration route, current-epoch custody, publication command) |
| 0001-0033 | Personal/app migration sequence numbers; schema 0032 = parked database before M2 promotion; 0033 first M2 migration |
| `m2a/` | The earliest "Milestone 2A" seed schema and routine |

## 3. Milestones and cycles

| ID | Meaning | Authority |
| --- | --- | --- |
| M1 | Infrastructure: accepted personal development foundation | [COMMERCIAL_MVP_ROADMAP.md](../COMMERCIAL_MVP_ROADMAP.md) |
| M2 | Dincharya: civil scheduling, reminders, ordinary lunar recurrence, local intents, preferences. Engineering complete under revised scope; personal release pending | same; [M2_REMAINING_GATES.md](../M2_REMAINING_GATES.md) |
| M3 | Adhyayan: general-purpose personal learning (Sanskrit-origin product name; study plans, tutoring, quizzes with mocked model contracts) | same |
| M4 | Intelligence: lightweight multilingual intent evaluation and real cloud-model qualification | same |
| M5 | Trust and configurability: tenant isolation, consent, retention, quotas | same |
| M6 | Integrated commercial MVP / closed beta | same |
| M7 | Arogya: optional wellness, yoga, nutrition | same |
| M8 | Atma-Chintan: optional private reflection and accountability | same |
| M9 | Vittiya: optional invoices and financial administration | same |
| M10 | Commercial expansion: interfaces, subscriptions, scale, compliance | same |
| Stage 1 (laptop) | Combined WSL integration of the laptop beta (six checks passed) | [LAPTOP_STAGE1_COMPLETE.md](../LAPTOP_STAGE1_COMPLETE.md) |
| Stage 2 (laptop) | Attended Windows/WSL physical acceptance and recovery-only continuation | [LAPTOP_STAGE2_PHYSICAL.md](../LAPTOP_STAGE2_PHYSICAL.md), [LAPTOP_STAGE2_RESULTS.md](../LAPTOP_STAGE2_RESULTS.md) |
| Stage 1 / Stage 3 (SQL) | In the unified conflict override: Stage 1 = accepted baseline (`50107669`), contract and planner; Stage 3 = lunar batch-atomic (one offer, all or nothing); see `contract/STAGE1_VS_STAGE3.md`. A distinct meaning from the laptop stages | [M2_UNIFIED_NATIVE_COVERAGE.md](../M2_UNIFIED_NATIVE_COVERAGE.md) |
| Stage 2 / "Stage 2-or-3" | In stage matrices "DEFERRED-TO-STAGE-2-OR-3" marks deferrals to later SQL stages | [M2_STAGE1_ENGINEERING_RECORD.md](../M2_STAGE1_ENGINEERING_RECORD.md) |
| Stage 3 (laptop) | Not recorded as a laptop stage in any source ("Stage 3" occurs only as the SQL stage above). Unresolved | n/a |
| Cycle 1-7 | M2H review cycles (accuracy, Telegram, annual, operations, recurrence, historical, private acceptance/recovery/release); also Codex review cycles 1-3 of the unified override | `docs/M2H_CYCLE*.md`, [M2_UNIFIED_ACCEPTANCE.md](../M2_UNIFIED_ACCEPTANCE.md) |
| Integrated Personal Beta | Combined attended usability and operational reliability milestone (D25) | [INTEGRATED_PERSONAL_BETA.md](../INTEGRATED_PERSONAL_BETA.md) |

## 4. Evidence levels and disposition classes

| Item | Meaning |
| --- | --- |
| E0 Design | Specified only; no implementation (or deferred, unverified) |
| E1 Mocked | Implemented; verified only with mocks/fakes |
| E2 Deterministic | Offline automated tests |
| E3 Synthetic native | Disposable native PG17/Docker, synthetic data |
| E4 Actual-data rehearsal | Rehearsal on a copy of real data (Phase A) |
| E5 Live acceptance | Accepted in live operation by the owner |
| R | Resolved and verified |
| I | Implemented, awaiting verification |
| M | Outstanding mandatory M2 requirement |
| T | Accepted technical debt |
| D | Deferred enhancement |

Full definitions: [M2_FEEDBACK_REGISTER.md](../governance/M2_FEEDBACK_REGISTER.md).

## Open inconsistencies

1. CP and DPAPI: not found in any source; expansions unresolved.
2. "CX", "OC", "SAFE" and the letters of the UD/UV/UT/UG/UR/UC/UN label families have no recorded expansion.
3. "Stage 1/2/3" has three meanings (laptop stages, SQL stages, D25 Stage A/B); the brief's single "Stage 1/2/3" is therefore documented as three distinct usages.
4. Meanings for Hari Vasara, ISKCON and Smarta are stated only as far as the repository records them; no source defines them.
5. "Orkestra" authority link points at execution requests that mention it; no document defines the tool itself.
6. M2A and M2E expansions are inferred from section headings in the M2 plan, not from a definition.
