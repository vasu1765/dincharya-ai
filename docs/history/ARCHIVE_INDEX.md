# Documentation archive index

Purpose: record what happens to every existing documentation file when the consolidated hierarchy under `docs/` is accepted, so no document disappears or moves without a decision.
Sources: `git ls-files` at base `b7bc8394036b60a03441ea30d2e8b8239851a824` (tip of `development/m2-release-01`, PR #41); `docs/governance/SOURCE_PRECEDENCE.md` ranking; grep of non-Markdown tracked files for document paths.

## Policy

- The consolidation is **additive**. No existing document was moved, edited or deleted. The new canonical files (see `docs/README.md`) consolidate content; the old files stay where they are.
- Nothing is moved before release acceptance. After acceptance the owner may approve moving the rows marked "Move" into `docs/history/` (keeping file names). Rows marked "Remove" need explicit owner approval and a reason; none is urgent.
- Git preserves every file. Retrieve any historical version with `git show <sha>:<path>`. For the state at this consolidation use the stable base ref, for example `git show b7bc8394036b60a03441ea30d2e8b8239851a824:docs/HANDOFF.md`. The "Last commit" column gives the last commit touching each file, so `git show <sha>:<path>` returns the final version of that file.
- Replacement paths in the tables are relative to `docs/`. "FS-NN" files live in `docs/product/functional/`. A replacement names where the content is consolidated; it does not mean the old file is redundant for traceability.
- Dates are last-commit dates (YYYY-MM-DD) and short SHAs from `git log -1`. Entries use the evidence-level labels (E0-E5) only where a source states them; this index does not re-grade evidence.

### Pinned documents (must not move or change before release acceptance)

The 11 documents named in the assignment were confirmed by searching non-Markdown tracked files:

| Document | Pinned by |
| --- | --- |
| `docs/M2_ATTENDED_RELEASE.md` | `tests/test_sole_owner_rollout.py` (reads the runbook text) |
| `docs/M2_CALENDAR_PUBLICATION_FIX.md` | `docs/daily-release.sha256` |
| `docs/M2_JOURNAL_REPLACEMENT.md` | `docs/daily-release.sha256` |
| `docs/M2_PLANNED_CUTOVER.md` | `docs/daily-release.sha256` |
| `docs/SUPERVISED_DAILY.md` | `docs/supervised-daily.sha256` |
| `docs/M2_COMPLETION_NATIVE_PACKET.md` | `scripts/regenerate-release-manifest.py` (manifest source list) |
| `docs/M2_CONFLICT_STAGE1_PACKET.md` | `database/experimental/stage1/migration/e0034_05_guard_and_activation.sql` (cited in code) |
| `docs/M2_PANCHANG_FORECAST_REFRESH.md` | `tests/calendar_publication_inventory.py` (cited in code) |
| `docs/M2_UNIFIED_LUNAR_CAPABILITY.md` | `tests/experimental_unified/test_lunar_capability.py` (parses the file) |
| `docs/M2_UNIFIED_NATIVE_COVERAGE.md` | `tests/experimental_unified/test_native_coverage.py` (parses the file) |
| `docs/OC001_CALENDAR_QUALIFICATION.md` | `tests/lunar_algorithm_rehearsal.py` (path table) |

Additional pinned items found (extend the freeze to these):

- Markdown: `tests/experimental_stage1/lunar_regression/MANIFEST.md` (read by `tests/experimental_stage1/lunar_regression/py/test_sql_manifest.py`); `database/experimental/stage1/archive_lifecycle/{README,CONTRACT_ENV,CONTRACT_GAPS,PLAN}.md` (checksummed in `archive_lifecycle/MANIFEST.sha256`).
- Non-Markdown under `docs/`: 35 of 41 files are referenced by a script, test or another manifest (`docs/daily-release.sha256` alone lists the whole `docs/evidence/**` tree, `docs/m2-integrated-owner-decisions.json` and the forecast inventory). The remaining six have no referrer I could find and are marked as such; keep them anyway. `docs/daily-release.sha256` is verified by `scripts/daily-host.sh`, so changing any file it lists breaks the release check.
- Several SQL and shell comments cite non-pinned documents by name (for example `MIGRATION_DECISIONS.md`, `LOCK_ORDER.md`, `DIFF_FROM_ORIGINAL.md`). Those are marked Canonical-in-place and Keep.

## Summary by disposition

| Disposition | Count | Notes |
| --- | --- | --- |
| Canonical-in-place | 29 | Component READMEs, contract docs, owner decisions, authoritative requirements; AGENTS.md is included but has stale sections |
| Superseded (content consolidated) | 13 | Status and decision records now covered by `docs/governance/` and `docs/engineering/` |
| Historical evidence (keep for traceability) | 114 | Cycle reports, acceptance results, designs; includes 6 unreferenced manifests/evidence files |
| Pinned (must not move) | 51 | 16 Markdown + 35 non-Markdown; list above |
| Obsolete-misleading (recommend archival) | 14 | Claim a state that later changed (see next section) |
| Duplicate | 0 | No file is a byte duplicate. Three M2F files share one banner; `docs/ARCHITECTURE.md` shares a name with the new `docs/engineering/ARCHITECTURE.md` |
| **Total rows** | **221** | 180 tracked Markdown files + 41 non-Markdown files under `docs/` |

Post-release action tally: Keep = 76 (41 manifests/evidence files, component READMEs, canonical decisions); Move to `docs/history/` after release acceptance = 126; Keep until acceptance, then Move = 13 (the 11 pinned documents, `docs/DECISIONS.md` until the decision log is verified, and `docs/M2_OPERATIONAL_RELEASE.md` until the release procedure is accepted); Remove after owner approval = 6 (task prompts or stale requests, content preserved in Git at the base SHA).

## Documents that are misleading if read today

| Document | Why |
| --- | --- |
| `AGENTS.md` | Section "Stage 1 implementation ownership" names Codex as primary implementer and Claude as reviewer only. Stage 1 and unified work is accepted and closed (`docs/M2_UNIFIED_ACCEPTANCE.md`); remediation was done by Claude per `docs/M2_UNIFIED_REMEDIATION_CYCLE2.md`. The paragraph on weekly/daily quota and tool allocation is process, not a rule. It also names the owner personally. |
| `docs/ROADMAP.md` | Top note defers to the commercial roadmap, but most of the body is pre-M2-exit sequencing (API-efficient milestone tables). `AGENTS.md` itself calls it historical. |
| `docs/ACTIVE_TASKS.md` | "Active" register whose newest rows say M2-PERSONAL is pending and the cutover awaits approval on an isolated branch; many rows quote draft PR numbers instead of the integrated outcome. |
| `docs/AGENT_CONTEXT.md` | Says the last personal deployment was Release 2A, points to `docs/M2_COMPLETION_RESULTS.md` for "the exact release source" although that file labels itself historical, and quotes 29 migrations (33 exist). |
| `docs/M2_CURRENT_STATUS.md` | Header "M2 ENGINEERING IN PROGRESS - ACCEPTANCE PENDING" and 715-test count predate the unified acceptance. |
| `docs/HANDOFF.md` | 960 lines of dated checkpoints; "Latest" and "Historical" headings alternate; the Stage 1 "NOT accepted" state is described in older sections. |
| `docs/M2_STAGE1_EXECUTION_AND_REVIEW.md`, `docs/M2_ENGINEERING_HANDOFF.md` | State "Stage 1 is NOT accepted" and "No native PostgreSQL ... execution has occurred"; Stage 1 was later accepted at `50107669df58f705823d3c666eef80bf37734afd`. |
| `docs/M2_NATIVE_ACCEPTANCE_PLAN.md`, `docs/M2_STAGE1_NATIVE_DRAFT.md`, `docs/M2_UNIFIED_NATIVE_EXECUTION_REQUEST.md` | Plan or request text ("PLAN ONLY. NOT EXECUTED", "requires separate authorization") for runs that later happened (972/972 native in the unified acceptance). |
| `docs/M2_UNIFIED_LUNAR_CAPABILITY.md`, `docs/M2_UNIFIED_NATIVE_COVERAGE.md` | Pinned; wording says "prepared for native execution" / "next authorized disposable run". Do not edit before acceptance; explain in `docs/governance/MILESTONE_ACCEPTANCE.md`. |
| `docs/M2_CONFLICT_APPROVAL_*`, `docs/M2_CONFLICT_OVERRIDE_*`, `docs/M2_CONFLICT_STAGE1_EXECUTION_REQUEST.md` | "DESIGN ONLY. NOT AUTHORIZED FOR IMPLEMENTATION" and "prepared, not dispatched" banners on features that are implemented. |
| `docs/M2G_TELEGRAM_ACCEPTANCE.md` | "prepared, NOT authorized/executed" while `docs/M2G_TELEGRAM_RESULTS.md` records PASSED 2026-11-14. |
| `docs/LAPTOP_STAGE2_RECOVERY_ONLY.md`, `docs/LAPTOP_STAGE1_RESULTS.md`, `docs/BETA_CYCLE1.md`, `docs/ATTENDED_CANDIDATE.md` | Opening status ("runtime pending", "ready for one fresh run", "Gate 1 is blocked", next-attempt text) was superseded by later checkpoints. |
| `docs/M2_EXIT.md` | Early exit review; superseded by `docs/M2_REMAINING_GATES.md`. |
| `database/experimental/stage1/**` headings "EXPERIMENTAL, NOT EXECUTED, NOT PROVEN" | Accurate when written; Stage 1 was then accepted and unified native runs executed. Banners need a status refresh at release. |
| `database/migrations/README.md` | Describes migrations 0001-0004 only; `database/personal/` holds 0001-0033. |

## Excessively procedural or transcript-like

`docs/HANDOFF.md` (960 lines); `docs/M2F_FEASIBILITY_RESULTS.md` (689 lines); `docs/M2F_PANCHANG_DESIGN.md` (434); `docs/M2F_POSTGRESQL_DESIGN.md` (423); `docs/ARCHITECTURE.md` (278, mixed design and results); `docs/REC001A_QUALIFIED_AUTHORITY_RECOVERY.md` (277); `docs/ATTENDED_CANDIDATE.md` (261); `docs/WSL2_REMINDER_ACCEPTANCE.md` (259); `docs/LAPTOP_STAGE2_RECOVERY_ONLY.md` (206); `docs/M2_UNIFIED_NATIVE_EXECUTION_REQUEST.md`, `docs/M2_COMPLETION_NATIVE_PACKET.md`, `docs/M2_STAGE1_NATIVE_DRAFT.md`, `docs/M2_NATIVE_ACCEPTANCE_PLAN.md` (step-by-step run scripts), and the Phase A file set (`docs/baseline-capture.md`, `docs/source-synchronization.md`). Task-prompt documents (`docs/WSL2_REMINDER_ACCEPTANCE.md`, `docs/LAPTOP_STAGE1_RECHECK.md`, `docs/LAPTOP_STAGE2_PHYSICAL.md`, `docs/M2_CONFLICT_STAGE1_EXECUTION_REQUEST.md`, `docs/M2G_TELEGRAM_ACCEPTANCE.md`, `database/experimental/stage1/contract/PLAN.md`) carry no lasting facts beyond their result documents.

## Protected-information note (for the release-time review)

Not copied here, but present in tracked Markdown: absolute home-directory paths in `docs/M2F_POSTGRESQL_RESULTS.md`, `docs/M2F_SYNTHETIC_E2E_RESULTS.md`, `docs/M2G_TELEGRAM_ACCEPTANCE.md`, `docs/M2G_TELEGRAM_RESULTS.md`, `docs/M2H_CYCLE6_HISTORICAL.md`, `docs/M2_CURRENT_STATUS.md`, `docs/M2_ENGINEERING_HANDOFF.md`, `tests/experimental_stage1/lunar_regression/MANIFEST.md`; bot usernames in `docs/M2G_TELEGRAM_ACCEPTANCE.md`, `docs/M2G_TELEGRAM_RESULTS.md`, `docs/WSL2_REMINDER_ACCEPTANCE.md`; the owner's personal name in `AGENTS.md`; the real host nickname in about 46 files. Scrub or archive when moving; Git history will still hold them.

## Index tables

Columns: path, one-line summary, last commit (date, short SHA), type, disposition, replacement location, post-release action. "Move" means move to `docs/history/` after release acceptance. "Keep until release acceptance; then Move" applies to pinned files and also needs the pinning manifest regenerated.

### Requirements, owner decisions and governance

| Path | Summary | Last commit | Type | Disposition | Replacement (under `docs/`) | Post-release action |
| --- | --- | --- | --- | --- | --- | --- |
| `AGENTS.md` | Agent onboarding, security/approval rules, owner direction on agent quotas, Stage 1 ownership section | 2026-12-09 41d11c6 | procedure | Canonical-in-place; sections misleading (Stage 1 ownership names Codex as primary implementer; quota paragraph is process, not rule) | `engineering/AI_AGENT_GUIDE.md`; rules also in `engineering/SECURITY_AND_AUTHORITY.md` | Keep; revise stale sections after release |
| `docs/COMMERCIAL_MVP_ROADMAP.md` | Owner direction 30 Nov 2026: M3-M10 sequence; M2 engineering complete, attended release pending | 2026-12-03 907df3f | owner decision | Canonical-in-place (controlling roadmap) | `product/ROADMAP.md` | Keep |
| `docs/M2_OWNER_EXIT_DECISIONS.md` | Owner decision 3 Dec 2026: adopt 18 runtime dependencies/ordered migrations, defer observance/Kshaya | 2026-12-03 dcf595f | owner decision | Canonical-in-place | `governance/DECISION_LOG.md` | Keep |
| `docs/M2_CALENDAR_ALGORITHM_POLICY.md` | Owner decision 3 Dec 2026: algorithm-qualified forecasts replace per-date publisher evidence | 2026-12-03 c3ba0a4 | owner decision | Canonical-in-place | `governance/DECISION_LOG.md`; `product/functional/FS-08-calendar-qualification.md`/`product/functional/FS-09-forecast-publication.md` | Keep |
| `docs/M2_REMAINING_GATES.md` | Revised M2 exit matrix: engineering complete, attended release pending | 2026-12-03 907df3f | requirement | Canonical-in-place (authoritative requirement, rank 3) | `governance/MILESTONE_ACCEPTANCE.md` | Keep |
| `docs/M2_COMPLETION_READINESS.md` | Reconciles the 67-item beta feedback register to classes R/I/M/T/D at c3b2dbe | 2026-12-10 c59b60e | requirement | Canonical-in-place | `governance/M2_FEEDBACK_REGISTER.md`, `governance/TRACEABILITY.md` | Keep |
| `docs/M2_CURRENT_STATUS.md` | Engineering record of PR #36/#37 integration; header says "IN PROGRESS - ACCEPTANCE PENDING"; 715 tests | 2026-12-10 6d813f8 | status record | Superseded; misleading (status line and counts predate unified acceptance) | `governance/PROJECT_STATUS.md` | Move after release |
| `docs/M2_OPERATIONAL_RELEASE.md` | Consolidated release route Phase A to production: plans, approvals, rehearsal, migration steps | 2026-12-10 d7df525 | procedure | Canonical-in-place until RELEASE_PROCEDURE is accepted; status "Phase A prepared" may be stale | `operations/RELEASE_PROCEDURE.md` | Keep; Move after release acceptance |
| `docs/M2_RELEASE_INTEGRATION.md` | Records fast-forward of unified override into development/m2-integration-01 | 2026-12-10 8e81b91 | status record | Historical evidence | `governance/PROJECT_STATUS.md` | Move after release |
| `docs/ACTIVE_TASKS.md` | Task register by ID (OC-001 .. M2-UNIFIED) with status text | 2026-12-10 e8364fe | status record | Superseded; misleading (M2-PERSONAL "pending", cutover "isolated development branch") | `governance/PROJECT_STATUS.md` | Move after release |
| `docs/AGENT_CONTEXT.md` | Compact agent context: architecture, current state, roadmap pointer | 2026-12-03 4dd2cc5 | handoff | Superseded; misleading (see Open inconsistencies) | `engineering/AI_AGENT_GUIDE.md`, `governance/PROJECT_STATUS.md` | Move after release |
| `docs/HANDOFF.md` | 960-line running handoff: dozens of dated checkpoints, mostly historical | 2026-12-09 41d11c6 | handoff | Obsolete-misleading; transcript-like (Latest and Historical headings interleave) | `governance/PROJECT_STATUS.md`; history kept via Git | Move after release; sections remain at base SHA |
| `docs/DECISIONS.md` | Development decisions D1-D25 (to 22 Nov 2026) | 2026-11-22 894f323 | owner decision | Superseded (decision content consolidated) | `governance/DECISION_LOG.md` | Keep until DECISION_LOG verified; then Move |
| `docs/DEVELOPMENT_POLICY.md` | Development authority, boundaries, test policy (13 Nov) | 2026-11-13 120b28a | procedure | Superseded | `engineering/DEVELOPMENT.md` | Move after release |
| `docs/ROADMAP.md` | Roadmap with pre-M2-exit sequencing and API-efficient milestone tables | 2026-12-02 5ad627c | design | Obsolete-misleading (top note defers to COMMERCIAL_MVP_ROADMAP; body is old sequencing) | `product/ROADMAP.md` | Move after release |
| `docs/MILESTONE2_PLAN.md` | Original M2 completion plan and criteria with integrated-exit note | 2026-12-03 907df3f | requirement | Historical evidence | `governance/MILESTONE_ACCEPTANCE.md` | Move after release |
| `docs/M2_EXIT.md` | Early M2 exit review (26 Nov): daily candidate, supervised gates | 2026-11-26 c1e3d45 | status record | Obsolete-misleading (superseded by M2_REMAINING_GATES) | `governance/MILESTONE_ACCEPTANCE.md` | Move after release |
| `docs/M2_API_EFFICIENT.md` | Quota-aware development policy; mock-only model use | 2026-11-28 bbdca4f | procedure | Historical evidence; procedural | `engineering/DEVELOPMENT.md` | Move after release |
| `docs/M2_SOURCE_DISPOSITION_PROPOSAL.md` | Proposal comparing 72-entry register to integrated source | 2026-12-03 907df3f | design | Superseded by owner decisions JSON | `governance/DECISION_LOG.md` | Move after release |
| `docs/M2B_CYCLE7_DECISIONS.md` | Cycle 7 artifact disposition proposals bound to inventory SHA | 2026-11-18 7228647 | design | Historical evidence | `governance/DECISION_LOG.md` | Move after release |
| `docs/M2B_SOURCE_ADOPTION.md` | M2B source adoption review; points to m2-integrated-owner-decisions.json | 2026-12-03 907df3f | evidence report | Historical evidence | `governance/DECISION_LOG.md` | Move after release |
| `docs/M2_CLOSEOUT_RESULTS.md` | M2 engineering closeout under revised scope (PR #23) | 2026-12-03 907df3f | evidence report | Historical evidence | `governance/MILESTONE_ACCEPTANCE.md` | Move after release |
| `docs/M2_FINAL_ENGINEERING.md` | Final engineering checkpoint: changed-path results, algorithm policy | 2026-12-03 43ede2a | evidence report | Historical evidence | `governance/MILESTONE_ACCEPTANCE.md` | Move after release |
| `docs/M2_COMPLETION_RESULTS.md` | Integrated engineering checkpoint through migration 0027 | 2026-12-03 43ede2a | evidence report | Historical evidence (self-labelled historical) | `governance/MILESTONE_ACCEPTANCE.md` | Move after release |
| `docs/M2_COMPLETION_CHECKPOINT.md` | Historical INT-006 checkpoint | 2026-12-03 62018ec | status record | Historical evidence | `governance/MILESTONE_ACCEPTANCE.md` | Move after release |
| `docs/M2_INTEGRATION_PLAN.md` | Plan to consolidate PRs #19-#23 on 2 Dec | 2026-12-02 ddf8bf0 | design | Historical evidence | `governance/PR_BRANCH_CONSOLIDATION_PLAN.md` | Move after release |
| `docs/M2_INTEGRATION_RESULTS.md` | INTEGRATE-001: exact source revisions combined | 2026-12-02 486a3ba | evidence report | Historical evidence | `governance/PR_BRANCH_CONSOLIDATION_PLAN.md` | Move after release |
| `docs/PR_STACK_INTEGRATION_REVIEW.md` | PR stack integration and closeout 22 Nov | 2026-11-22 2cbf843 | evidence report | Historical evidence | `governance/PR_BRANCH_CONSOLIDATION_PLAN.md` | Move after release |

### Milestone cycles M2A-M2H

| Path | Summary | Last commit | Type | Disposition | Replacement (under `docs/`) | Post-release action |
| --- | --- | --- | --- | --- | --- | --- |
| `m2a/README.md` | Milestone 2A (Phase A) scope note | 2026-11-12 eea10eb | component README | Canonical-in-place | none | Keep |
| `docs/phase-a-status.md` | Phase A status | 2026-11-12 62e96e6 | status record | Historical evidence | none | Move after release |
| `docs/administrator-extraction.md` | Administrator-only selective archive extraction | 2026-11-12 ceeba98 | procedure | Historical evidence | none | Move after release |
| `docs/baseline-capture.md` | Baseline capture procedure and results | 2026-11-12 eea10eb | procedure | Historical evidence | `engineering/DATABASE.md` | Move after release |
| `docs/extracted-workflow-analysis.md` | Extracted n8n workflow provenance | 2026-11-12 ceeba98 | evidence report | Historical evidence | `engineering/ARCHITECTURE.md` | Move after release |
| `docs/native-scheduler-state.md` | Installed Schedule Trigger state verified | 2026-11-13 b80a91d | evidence report | Historical evidence | none | Move after release |
| `docs/offline-version-evidence.md` | Offline version evidence contract | 2026-11-12 ceeba98 | design | Historical evidence | none | Move after release |
| `docs/source-synchronization.md` | Phase A source synchronization | 2026-11-12 ceeba98 | procedure | Historical evidence | none | Move after release |
| `docs/workflow-adapters.md` | Observed workflow adapters | 2026-11-12 ceeba98 | design | Historical evidence | `engineering/INTERFACES.md` | Move after release |
| `docs/workflow-security-review.md` | Private Code, runtime-state and version review | 2026-11-12 ceeba98 | evidence report | Historical evidence | `engineering/SECURITY_AND_AUTHORITY.md` | Move after release |
| `docs/PR1_PREMERGE_REVIEW.md` | PR #1 pre-merge review | 2026-11-13 1c60fe1 | evidence report | Historical evidence | none | Move after release |
| `docs/PR1_FOCUSED_ACCEPTANCE_RESULTS.md` | PR #1 focused acceptance results | 2026-11-13 43ad653 | evidence report | Historical evidence | none | Move after release |
| `docs/WSL2_REMINDER_ACCEPTANCE.md` | 259-line task prompt for PR #1 acceptance | 2026-11-13 d987b69 | procedure | Superseded by its results; task prompt | none | Remove after owner approval: executable task prompt, no lasting content; Git keeps it |
| `docs/WSL2_REMINDER_ACCEPTANCE_RESULTS.md` | WSL2 reminder acceptance results | 2026-11-13 43ad653 | evidence report | Historical evidence | `engineering/TESTING.md` | Move after release |
| `docs/M2_COMPATIBILITY_RECOVERY_RESULTS.md` | 2D/2E compatibility and recovery evidence | 2026-11-13 db87193 | evidence report | Historical evidence | none | Move after release |
| `docs/M2_RECEIPTS_ADVERSARIAL_RESULTS.md` | Receipt and adversarial API checkpoint | 2026-11-13 d987b69 | evidence report | Historical evidence | `product/functional/FS-13-reminders.md` | Move after release |
| `docs/M2_RECONCILIATION_RESULTS.md` | 2E synthetic reconciliation evidence | 2026-11-13 3d46d8e | evidence report | Historical evidence | `product/functional/FS-13-reminders.md` | Move after release |
| `docs/M2_RESTART_RECOVERY_RESULTS.md` | 2E restart/outage acceptance | 2026-11-13 ff6198d | evidence report | Historical evidence | `product/functional/FS-19-backup-recovery.md` | Move after release |
| `docs/RECONCILIATION_DESIGN.md` | Uncertain-delivery reconciliation design (migration 0005) | 2026-11-13 3d46d8e | design | Historical evidence | `product/functional/FS-13-reminders.md` | Move after release |
| `docs/M2D_RECURRENCE_ACCEPTANCE.md` | 2D recurrence API acceptance | 2026-11-13 cb6fdd7 | evidence report | Historical evidence | `product/functional/FS-05-civil-recurrence.md` | Move after release |
| `docs/M2F_FEASIBILITY_RESULTS.md` | 689-line Panchang feasibility results; banner repeats M2F sibling docs | 2026-11-13 0304de6 | evidence report | Historical evidence; transcript-like; banner duplicated in two siblings | `product/functional/FS-07-historical-panchang.md` | Move after release |
| `docs/M2F_PREINTEGRATION_ASSESSMENT.md` | Pre-integration assessment; same "Current checkpoint" banner | 2026-11-13 0304de6 | evidence report | Historical evidence; banner duplicates M2F_FEASIBILITY_RESULTS.md | `product/functional/FS-07-historical-panchang.md` | Move after release |
| `docs/M2F_RECURRENCE_PREVIEW.md` | Recurrence preview; same banner | 2026-11-13 0304de6 | evidence report | Historical evidence; banner duplicates M2F_FEASIBILITY_RESULTS.md | `product/functional/FS-05-civil-recurrence.md` | Move after release |
| `docs/M2F_MEMORY_CONTRACT.md` | Implemented offline in-memory recurrence contract | 2026-11-13 81acd6a | design | Historical evidence | `product/functional/FS-05-civil-recurrence.md` | Move after release |
| `docs/M2F_MONTH_COVERAGE.md` | All-name month coverage, identity, date gate proposal | 2026-11-13 34b6270 | design | Historical evidence | `product/functional/FS-06-lunar-recurrence.md` | Move after release |
| `docs/M2F_PANCHANG_DESIGN.md` | Panchang design; heading "Current assessment gate" is stale | 2026-11-13 9eaf859 | design | Historical evidence; misleading heading | `product/functional/FS-07-historical-panchang.md` | Move after release |
| `docs/M2F_POSTGRESQL_DESIGN.md` | PostgreSQL mapping proposal (self-labelled historical) | 2026-11-13 5cf007f | design | Historical evidence | `engineering/DATABASE.md` | Move after release |
| `docs/M2F_POSTGRESQL_RESULTS.md` | PostgreSQL integration synthetic acceptance (E3-style); contains absolute home paths | 2026-11-13 5cf007f | evidence report | Historical evidence | `engineering/DATABASE.md` | Move after release |
| `docs/M2F_SYNTHETIC_E2E_RESULTS.md` | Synthetic end-to-end journey passed; contains absolute home paths | 2026-11-13 e2ca863 | evidence report | Historical evidence | `engineering/TESTING.md` | Move after release |
| `docs/M2G_TELEGRAM_ACCEPTANCE.md` | Runbook "prepared, NOT authorized/executed"; names a bot username and home paths | 2026-11-13 6848d4f | procedure | Obsolete-misleading (executed per M2G_TELEGRAM_RESULTS.md) | none | Remove after owner approval: superseded runbook with protected-info exposure; Git keeps it |
| `docs/M2G_TELEGRAM_RESULTS.md` | Private Telegram acceptance PASSED 2026-11-14; names a bot username and home paths | 2026-11-14 7fc20d6 | evidence report | Historical evidence; needs protected-info scrub if retained | `product/functional/FS-01-telegram-interface.md` | Move after release |
| `docs/M2H_CYCLE1_ACCURACY.md` | Panchang accuracy review, owner-approved reference policy | 2026-11-14 ac0dbb0 | evidence report | Historical evidence | `product/functional/FS-07-historical-panchang.md` | Move after release |
| `docs/M2H_TIMING_SENSITIVITY.md` | Recorded astronomical timing sensitivity | 2026-11-14 67dc6a1 | evidence report | Historical evidence | `product/functional/FS-07-historical-panchang.md` | Move after release |
| `docs/M2H_CYCLE2_TELEGRAM.md` | Cycle 2 lunar approvals via Telegram | 2026-11-14 f2753f9 | evidence report | Historical evidence | `product/functional/FS-06-lunar-recurrence.md` | Move after release |
| `docs/M2H_CYCLE3_ANNUAL.md` | Cycle 3 annual lunar scheduling and recovery | 2026-11-14 c378ab8 | evidence report | Historical evidence | `product/functional/FS-06-lunar-recurrence.md` | Move after release |
| `docs/M2H_CYCLE4_OPERATIONS.md` | Cycle 4 application integration and operational acceptance | 2026-11-14 ac3f29f | evidence report | Historical evidence | `engineering/TESTING.md` | Move after release |
| `docs/M2H_CYCLE5_RECURRENCE.md` | Cycle 5 recurrence and notification policies | 2026-11-17 f37e2f5 | evidence report | Historical evidence | `product/functional/FS-06-lunar-recurrence.md`, `product/functional/FS-13-reminders.md` | Move after release |
| `docs/M2H_CYCLE6_HISTORICAL.md` | Cycle 6 historical Panchang and recovery; has absolute home paths | 2026-11-17 29a4484 | evidence report | Historical evidence | `product/functional/FS-07-historical-panchang.md` | Move after release |
| `docs/M2H_CYCLE7_PRIVATE_ACCEPTANCE.md` | Cycle 7 bounded private Telegram acceptance | 2026-11-18 e6a6743 | evidence report | Historical evidence | `product/functional/FS-01-telegram-interface.md` | Move after release |
| `docs/M2H_CYCLE7_RECOVERY.md` | Cross-cluster recovery for partial approvals (migration 0014) | 2026-11-17 2efa268 | design | Historical evidence | `product/functional/FS-19-backup-recovery.md` | Move after release |
| `docs/M2H_CYCLE7_RELEASE.md` | Cycle 7 release readiness | 2026-11-18 7228647 | status record | Historical evidence | `governance/MILESTONE_ACCEPTANCE.md` | Move after release |

### Calendar, CAL, OC, FEST, lunar, scheduling features

| Path | Summary | Last commit | Type | Disposition | Replacement (under `docs/`) | Post-release action |
| --- | --- | --- | --- | --- | --- | --- |
| `docs/ARCHITECTURE.md` | Architecture overview (lunar projector, observance, gateway) | 2026-11-28 1601d0a | design | Superseded | `engineering/ARCHITECTURE.md` | Move after release (same filename as new engineering file; keep until then) |
| `docs/CAL002A_CHECKPOINT.md` | CAL-002A: OC-001 partial evidence, ordinal grid | 2026-12-02 70aee96 | evidence report | Historical evidence | `product/functional/FS-08-calendar-qualification.md` | Move after release |
| `docs/CAL003A_CONTROLLED_ADMISSION.md` | CAL-003A controlled lunar profile admission design | 2026-12-02 8a16f1c | design | Historical evidence | `product/functional/FS-08-calendar-qualification.md`, `product/functional/FS-09-forecast-publication.md` | Move after release |
| `docs/CAL004A_ASTRONOMICAL_REHEARSAL.md` | CAL-004A: five Delhi candidates reproduced; zero receipts | 2026-12-02 9bdaa54 | evidence report | Historical evidence (evidence JSON under docs/evidence/cal004a) | `product/functional/FS-08-calendar-qualification.md` | Move after release |
| `docs/CAL004B_INDEPENDENT_INVENTORY.md` | CAL-004B: ordinary Shukla Navami Delhi 17 Jan 2027 qualified offline | 2026-12-02 4e32b20 | evidence report | Historical evidence | `product/functional/FS-08-calendar-qualification.md` | Move after release |
| `docs/CAL005A_GENERIC_INVENTORY.md` | CAL-005A: 30 ordinary Purnimanta rules qualified over [1 Jan, 8 Mar 2027) | 2026-12-02 c0c1f5d | evidence report | Historical evidence | `product/functional/FS-08-calendar-qualification.md` | Move after release |
| `docs/CAL006_ORDINARY_HORIZON.md` | CAL-006: 30 rules qualified to 29 Mar 2027 | 2026-12-03 4cc24fa | evidence report | Historical evidence | `product/functional/FS-08-calendar-qualification.md` | Move after release |
| `docs/CAL007_ANNUAL_EVIDENCE.md` | CAL-007: eight named annual profiles, invented event instants | 2026-12-03 87e2222 | evidence report | Historical evidence | `product/functional/FS-08-calendar-qualification.md` | Move after release |
| `docs/FEST003_OBSERVANCE_REVIEW.md` | FEST-003 observance review; no new profile | 2026-12-03 2da3856 | evidence report | Historical evidence | `product/functional/FS-08-calendar-qualification.md` | Move after release |
| `docs/M2_CALENDAR_COMPLETION.md` | M2 calendar completion review and exit matrix | 2026-12-02 5ad627c | status record | Historical evidence | `product/functional/FS-08-calendar-qualification.md` | Move after release |
| `docs/OC001_CALENDAR_QUALIFICATION.md` | OC-001 independent qualification, partial; evidence pipeline | 2026-12-02 5ad627c | evidence report | Pinned (`tests/lunar_algorithm_rehearsal.py`) | `product/functional/FS-08-calendar-qualification.md` | Keep until release acceptance; then Move |
| `docs/M2_CALENDAR_PUBLICATION_FIX.md` | Complete the parked lunar publication inventory; pair profile digests | 2026-12-03 101a861 | procedure | Pinned (`docs/daily-release.sha256`) | `product/functional/FS-09-forecast-publication.md` | Keep until release acceptance; then Move with manifest re-pin |
| `docs/M2_PANCHANG_FORECAST_REFRESH.md` | PAN-10 forecast window 4 Dec 2026 - 15 Mar 2027 IST | 2026-12-10 4e4c60b | procedure | Pinned (`tests/calendar_publication_inventory.py`) | `product/functional/FS-09-forecast-publication.md` | Keep until release acceptance; then Move |
| `docs/SEC001_CAL003A_SECURITY_REVIEW.md` | Independent static security review of CAL-003A | 2026-12-02 8659fde | evidence report | Historical evidence | `engineering/SECURITY_AND_AUTHORITY.md` | Move after release |
| `docs/SEC002A_CAL003A_HARDENING.md` | SEC-001 findings corrected | 2026-12-02 8a16f1c | evidence report | Historical evidence | `engineering/SECURITY_AND_AUTHORITY.md` | Move after release |
| `docs/M2_LUNAR_PERSISTENCE_ACCEPTANCE.md` | LUN-001 synthetic persistence (migration 0012) | 2026-12-02 721967d | evidence report | Historical evidence | `product/functional/FS-06-lunar-recurrence.md` | Move after release |
| `docs/M2_MULTI_PAKSHA_CHECKPOINT.md` | LUN-002B atomic multi-member recurrence (migration 0015) | 2026-12-02 69ec111 | evidence report | Historical evidence | `product/functional/FS-06-lunar-recurrence.md` | Move after release |
| `docs/M2_GENERIC_LUNAR_PERSISTENCE_DESIGN.md` | Generic lunar persistence design checkpoint | 2026-12-02 64a670b | design | Historical evidence | `product/functional/FS-06-lunar-recurrence.md` | Move after release |
| `docs/M2_NATURAL_LUNAR_INTENT.md` | INTENT-002 natural-language lunar requests | 2026-12-02 69ec111 | evidence report | Historical evidence | `product/functional/FS-03-intent-recognition.md` | Move after release |
| `docs/CX001_LOCAL_INTENT.md` | CX-001 deterministic local intent dispatcher | 2026-12-02 165de9d | design | Historical evidence | `product/functional/FS-03-intent-recognition.md` | Move after release |
| `docs/M2_DURATION_DESIGN.md` | Duration-aware scheduling design | 2026-12-02 8cd0a16 | design | Historical evidence | `product/functional/FS-04-schedule-management.md` | Move after release |
| `docs/M2_DURATION_ACCEPTANCE.md` | DUR-001 duration checkpoint (migration 0011) | 2026-12-02 6f5db24 | evidence report | Historical evidence | `product/functional/FS-04-schedule-management.md` | Move after release |
| `docs/M2_PREFERENCES_DESIGN.md` | PREF-001 shared versioned preference contract design | 2026-12-02 d47f7c4 | design | Historical evidence | `product/functional/FS-02-conversation-context.md` | Move after release |
| `docs/M2_PREFERENCES_CONTRACT.md` | PREF-001A pure preference snapshot/resolver | 2026-12-02 a460c38 | design | Historical evidence | `product/functional/FS-02-conversation-context.md` | Move after release |
| `docs/M2_PREFERENCES_ACCEPTANCE.md` | PREF-001B persistence (migration 0013) | 2026-12-02 583be96 | evidence report | Historical evidence | `product/functional/FS-02-conversation-context.md` | Move after release |
| `docs/REM01_CONFIRMATION.md` | REM-01 one-off civil reminder confirmation (migration 0033) | 2026-12-09 998c614 | design | Historical evidence | `product/functional/FS-13-reminders.md` | Move after release |
| `prototypes/panchang/README.md` | Isolated Panchang feasibility prototype | 2026-11-13 0304de6 | component README | Canonical-in-place | `product/functional/FS-07-historical-panchang.md` | Keep |

### Recovery, journal, integrity

| Path | Summary | Last commit | Type | Disposition | Replacement (under `docs/`) | Post-release action |
| --- | --- | --- | --- | --- | --- | --- |
| `docs/REC001A_QUALIFIED_AUTHORITY_RECOVERY.md` | REC-001A authority and durable recovery design (design only) | 2026-12-02 0cbaf3b | design | Historical evidence | `operations/MAINTENANCE_AND_RECOVERY.md`, `product/functional/FS-17-authority-lifecycle.md`, `product/functional/FS-19-backup-recovery.md` | Move after release |
| `docs/REC001B_AUTHORITY_JOURNAL.md` | REC-001B authenticated local authority journal format | 2026-12-02 f61b52f | design | Historical evidence | `product/functional/FS-18-journal-integrity.md` | Move after release |
| `docs/REC001B_OWNER_DECISIONS.md` | Owner approval 2 Dec: manual fail-closed recovery | 2026-12-02 89ad8a5 | owner decision | Historical evidence | `governance/DECISION_LOG.md` | Move after release |
| `docs/REC001C_JOURNAL_HARDENING.md` | REC-001C journal hardening after defects at f61b52f | 2026-12-02 25bb803 | evidence report | Historical evidence | `product/functional/FS-18-journal-integrity.md` | Move after release |
| `docs/REC006_FRESH_CLUSTER.md` | REC-006 fresh-cluster recovery passed at e798d90 | 2026-12-03 64936e8 | evidence report | Historical evidence | `operations/MAINTENANCE_AND_RECOVERY.md` | Move after release |
| `docs/REC_OVERNIGHT_CHECKPOINT.md` | REC-OVERNIGHT-001 recovery checkpoint | 2026-12-02 5c53faa | status record | Historical evidence | `operations/MAINTENANCE_AND_RECOVERY.md` | Move after release |
| `docs/REC_OVERNIGHT_COMPLETION.md` | REC-OVERNIGHT-002 recovery acceptance | 2026-12-02 5c0a6d7 | evidence report | Historical evidence | `operations/MAINTENANCE_AND_RECOVERY.md` | Move after release |
| `docs/INT005_RECOVERY_READINESS.md` | INT-005 recovery integration review | 2026-12-03 27920b0 | evidence report | Historical evidence | `operations/MAINTENANCE_AND_RECOVERY.md` | Move after release |
| `docs/PERF001_SEGMENTED_JOURNAL.md` | PERF-001 segmented journal and offline migration | 2026-12-03 ce8831f | design | Historical evidence | `product/functional/FS-18-journal-integrity.md` | Move after release |
| `docs/OPS003_LOCAL_CHECKPOINTS.md` | OPS-003 local checkpoint service | 2026-12-03 907df3f | design | Historical evidence | `operations/MAINTENANCE_AND_RECOVERY.md` | Move after release |
| `docs/M2_JOURNAL_REPLACEMENT.md` | Pre-activation journal key replacement procedure (migration 0031) | 2026-12-03 6838b3b | procedure | Pinned (`docs/daily-release.sha256`) | `product/functional/FS-18-journal-integrity.md`, `operations/MAINTENANCE_AND_RECOVERY.md` | Keep until release acceptance; then Move with manifest re-pin |

### Laptop, beta, staging, daily candidates

| Path | Summary | Last commit | Type | Disposition | Replacement (under `docs/`) | Post-release action |
| --- | --- | --- | --- | --- | --- | --- |
| `docs/LAPTOP_STAGING.md` | Laptop staging implementation and one WSL task | 2026-11-18 7ec5d0b | procedure | Historical evidence | `operations/DEPLOYMENT_AND_RUNTIME.md` | Move after release |
| `docs/LAPTOP_STAGE1_RECHECK.md` | First-silent-approval investigation task | 2026-11-18 12095e5 | procedure | Superseded by LAPTOP_STAGE1_RESULTS; task prompt | none | Remove after owner approval: one-shot task prompt; Git keeps it |
| `docs/LAPTOP_STAGE1_COMPLETE.md` | Combined Stage 1 WSL integration table | 2026-11-19 f4545a5 | evidence report | Historical evidence | none | Move after release |
| `docs/LAPTOP_STAGE1_RESULTS.md` | Stage 1 acceptance results; opening line "ready for one fresh WSL run" | 2026-11-19 da6d08e | evidence report | Historical evidence; misleading opener | none | Move after release |
| `docs/LAPTOP_STAGE2_PHYSICAL.md` | One attended physical laptop task (about 65 min) | 2026-11-19 fb023f1 | procedure | Superseded; task prompt | none | Remove after owner approval: one-shot task prompt; Git keeps it |
| `docs/LAPTOP_STAGE2_RESULTS.md` | 22 Nov attended run: INCOMPLETE, recovery window missed | 2026-11-22 d4c1706 | evidence report | Historical evidence | none | Move after release |
| `docs/LAPTOP_STAGE2_RECOVERY_ONLY.md` | 206-line amendment titled "owner approved; runtime pending" | 2026-11-22 b89a2bc | procedure | Obsolete-misleading (HANDOFF.md records recovery-only acceptance passed) | none | Move after release |
| `docs/LAPTOP_BETA.md` | Laptop-first beta pointing to Integrated Personal Beta | 2026-11-22 65e3b03 | design | Superseded | `operations/DEPLOYMENT_AND_RUNTIME.md` | Move after release |
| `docs/INTEGRATED_PERSONAL_BETA.md` | Decision 22 Nov to combine Stage A and B | 2026-11-22 b32add5 | owner decision | Historical evidence | `governance/DECISION_LOG.md` | Move after release |
| `docs/BETA_CYCLE1.md` | Integrated beta cycle 1, "Gate 1 is blocked" | 2026-11-22 db7d601 | status record | Historical evidence; misleading status | none | Move after release |
| `docs/BETA_IMPLEMENTATION_CHECKPOINT.md` | Source-only beta checkpoint and host verification | 2026-11-22 3a79f57 | status record | Historical evidence | none | Move after release |
| `docs/BETA_RUNTIME_SOURCE_INVENTORY.md` | Revision-pinned source inventory (see beta-source-pins.json) | 2026-11-22 57f11bd | manifest | Historical evidence | none | Move after release |
| `docs/BETA_SCHEMA_REHEARSAL.md` | Personal schema rehearsal, accepted synthetic | 2026-11-23 bc5f1d7 | evidence report | Historical evidence | `engineering/DATABASE.md` | Move after release |
| `docs/ATTENDED_CANDIDATE.md` | 261-line attended candidate, getMe diagnostic loop | 2026-11-25 77fe4c7 | procedure | Obsolete-misleading; transcript-like (superseded by M2_ATTENDED_RELEASE) | `operations/RELEASE_PROCEDURE.md` | Move after release |
| `docs/PERSONAL_CANDIDATE.md` | Personal daily-use candidate and owner decision link | 2026-11-26 2f9502f | status record | Historical evidence | none | Move after release |
| `docs/DAILY_ACTIVATION_REVIEW.md` | Personal daily activation review, accepted bounded live session | 2026-11-27 15894f5 | evidence report | Historical evidence | none | Move after release |
| `docs/DAILY_RELEASE.md` | Daily Telegram release candidate, accepted baseline 624327f | 2026-11-26 9e4cbe6 | status record | Historical evidence | none | Move after release |
| `docs/DAILY_FEEDBACK_RELEASE_2.md` | Feedback Release 2 isolated candidate | 2026-11-28 5602960 | status record | Historical evidence | none | Move after release |
| `docs/DAILY_FEEDBACK_2_COMPLETION.md` | Release 2 completion gates | 2026-11-28 b28771d | status record | Historical evidence | none | Move after release |
| `docs/DAILY_FEEDBACK_2B.md` | Release 2B; superseded provider/coverage by 2B_CLOUD | 2026-11-28 c3fe6ca | status record | Superseded | none | Move after release |
| `docs/DAILY_FEEDBACK_2B_CLOUD.md` | Release 2B cloud qualification, monthly projection | 2026-11-28 bbdca4f | status record | Historical evidence | none | Move after release |
| `docs/SUPERVISED_DAILY.md` | Supervised daily transport and supervisor review, single task table | 2026-11-26 9be9ba0 | procedure | Pinned (`docs/supervised-daily.sha256`) | `operations/RELEASE_PROCEDURE.md` | Keep until release acceptance; then Move |

### M2 completion, conflict override, unified, release

| Path | Summary | Last commit | Type | Disposition | Replacement (under `docs/`) | Post-release action |
| --- | --- | --- | --- | --- | --- | --- |
| `docs/M2_PLANNED_CUTOVER.md` | Planned personal cutover and release renewal (migration 0030) | 2026-12-03 244bb7f | procedure | Pinned (`docs/daily-release.sha256`) | `operations/RELEASE_PROCEDURE.md` | Keep until release acceptance; then Move |
| `docs/M2_ATTENDED_RELEASE.md` | Attended M2 release checklist; sole-owner rollout decision | 2026-12-07 eb0f3b9 | procedure | Pinned (`tests/test_sole_owner_rollout.py`); also an owner decision record | `operations/RELEASE_PROCEDURE.md`, `governance/DECISION_LOG.md` | Keep until release acceptance; then Move |
| `docs/M2_COMPLETION_NATIVE_PACKET.md` | Native verification packet, executed 10 Dec 2026 | 2026-12-10 2c88261 | evidence report | Pinned (`scripts/regenerate-release-manifest.py`) | `engineering/TESTING.md`, `governance/MILESTONE_ACCEPTANCE.md` | Keep until release acceptance; then Move |
| `docs/M2_CONFLICT_STAGE1_PACKET.md` | Stage 1 civil-only prototype design and authorization request | 2026-12-09 41d11c6 | design | Pinned (`database/experimental/stage1/migration/e0034_05_guard_and_activation.sql`) | `product/functional/FS-10-schedule-conflicts.md`, `product/functional/FS-11-conflict-override.md` | Keep until release acceptance; then Move |
| `docs/M2_UNIFIED_LUNAR_CAPABILITY.md` | Unified lunar capability matrix; "prepared for native execution" | 2026-12-10 ed10921 | evidence report | Pinned (`tests/experimental_unified/test_lunar_capability.py`); misleading wording | `product/functional/FS-10-schedule-conflicts.md`, `product/functional/FS-11-conflict-override.md` | Keep until release acceptance; then Move |
| `docs/M2_UNIFIED_NATIVE_COVERAGE.md` | Unified native coverage matrix; "prepared for next authorized run" | 2026-12-10 cd4eaa3 | evidence report | Pinned (`tests/experimental_unified/test_native_coverage.py`); misleading wording | `engineering/TESTING.md` | Keep until release acceptance; then Move |
| `docs/M2_UNIFIED_ACCEPTANCE.md` | PM acceptance 10 Dec: 972/972 native, development closed | 2026-12-10 e8364fe | evidence report | Canonical-in-place | `governance/MILESTONE_ACCEPTANCE.md` | Keep |
| `docs/M2_UNIFIED_CONFLICT_OVERRIDE.md` | Unified workstream (PR #39) overview | 2026-12-10 6b56dcf | status record | Historical evidence | `product/functional/FS-11-conflict-override.md` | Move after release |
| `docs/M2_UNIFIED_RELEASE_SCOPE.md` | Unified release scope layered on Stage 1 | 2026-12-10 500437d | requirement | Historical evidence | `product/functional/FS-11-conflict-override.md` | Move after release |
| `docs/M2_UNIFIED_NATIVE_EXECUTION_REQUEST.md` | 154-line native execution request; "requires separate authorization" though run | 2026-12-10 e8364fe | procedure | Obsolete-misleading; procedural | `engineering/TESTING.md` | Move after release |
| `docs/M2_UNIFIED_REMEDIATION_CYCLE2.md` | Review cycle-1 blockers B1-B4 and fixes; says SQL not executed | 2026-12-10 cd4eaa3 | evidence report | Historical evidence; misleading status | `governance/TECHNICAL_DEBT.md` | Move after release |
| `docs/M2_STAGE1_ENGINEERING_RECORD.md` | Stage 1 engineering record, Codex ownership of PR #38 | 2026-12-09 d92cdf3 | status record | Historical evidence | `governance/PROJECT_STATUS.md` | Move after release |
| `docs/M2_STAGE1_EXECUTION_AND_REVIEW.md` | Prototype execution record: "Stage 1 is NOT accepted" | 2026-12-08 2a64ab1 | evidence report | Obsolete-misleading (later accepted at 5010766) | `governance/MILESTONE_ACCEPTANCE.md` | Move after release |
| `docs/M2_STAGE1_NATIVE_DRAFT.md` | Real-schema native execution draft | 2026-12-09 d92cdf3 | procedure | Obsolete-misleading (draft; run later) | `engineering/TESTING.md` | Move after release |
| `docs/M2_STAGE1_REAL_SCHEMA_EQUIVALENCE.md` | Prototype vs authoritative schema equivalence, not run | 2026-12-08 46a6601 | evidence report | Historical evidence | `engineering/DATABASE.md` | Move after release |
| `docs/M2_STAGE1_WRITER_LOCK_AUDIT.md` | Writer and advisory-lock audit (static) | 2026-12-08 c5125cf | evidence report | Historical evidence | `engineering/DATABASE.md` | Move after release |
| `docs/M2_STAGE1_WRITER_LOCK_AUDIT_PART2.md` | Lock audit part 2: five UNKNOWN writers resolved | 2026-12-08 46a6601 | evidence report | Historical evidence | `engineering/DATABASE.md` | Move after release |
| `docs/M2_ENGINEERING_HANDOFF.md` | Claude-to-Codex handoff; "Stage 1 NOT accepted"; absolute home paths | 2026-12-08 3ebd6aa | handoff | Obsolete-misleading | `governance/PROJECT_STATUS.md` | Move after release |
| `docs/M2_NATIVE_ACCEPTANCE_PLAN.md` | "PLAN ONLY. NOT EXECUTED" native PG17 plan | 2026-12-08 5bc6e9d | procedure | Obsolete-misleading | `engineering/TESTING.md` | Move after release |
| `docs/M2_CONFLICT_APPROVAL_DESIGN.md` | Design only (base 48b9061) | 2026-12-08 530d0ce | design | Superseded by DECISION_PACKET | `product/functional/FS-11-conflict-override.md` | Move after release |
| `docs/M2_CONFLICT_APPROVAL_DECISION_PACKET.md` | Design only; "NOT AUTHORIZED FOR IMPLEMENTATION" | 2026-12-08 5bc6e9d | design | Obsolete-misleading | `product/functional/FS-11-conflict-override.md` | Move after release |
| `docs/M2_CONFLICT_OVERRIDE_ARCHITECTURE.md` | Override architecture revision 3, design only | 2026-12-08 82fbbbf | design | Historical evidence; misleading banner | `engineering/ARCHITECTURE.md` | Move after release |
| `docs/M2_CONFLICT_OVERRIDE_AUTHORIZATION_PACKET.md` | Revision 3 authorization, migration contract 0034 | 2026-12-08 b077201 | design | Historical evidence; misleading | `product/functional/FS-11-conflict-override.md` | Move after release |
| `docs/M2_CONFLICT_STAGE1_EXECUTION_REQUEST.md` | "Prepared, not dispatched" request; values must be regenerated | 2026-12-08 cbdfd49 | procedure | Obsolete-misleading | none | Remove after owner approval: stale one-shot request; Git keeps it |

### Component READMEs, contracts, experimental Stage 1

| Path | Summary | Last commit | Type | Disposition | Replacement (under `docs/`) | Post-release action |
| --- | --- | --- | --- | --- | --- | --- |
| `database/baseline/README.md` | Reviewed schema baseline | 2026-11-12 62e96e6 | component README | Canonical-in-place | `engineering/DATABASE.md` | Keep |
| `database/migrations/README.md` | Application migrations 0001-0015 era notes; counts stale | 2026-11-14 c378ab8 | component README | Canonical-in-place; stale counts | `engineering/DATABASE.md` | Keep; refresh |
| `telegram-gateway/README.md` | Gateway package description | 2026-11-14 f2753f9 | component README | Canonical-in-place | `product/functional/FS-01-telegram-interface.md`, `engineering/INTERFACES.md` | Keep |
| `tests/README.md` | Offline tests overview | 2026-11-12 ceeba98 | component README | Canonical-in-place | `engineering/TESTING.md` | Keep |
| `tests/gateway/README.md` | Gateway test scope | 2026-11-12 62e96e6 | component README | Canonical-in-place | `engineering/TESTING.md` | Keep |
| `tests/integration/README.md` | Synthetic integration runbook and results | 2026-11-13 6848d4f | component README | Canonical-in-place | `engineering/TESTING.md` | Keep |
| `tests/sql/README.md` | SQL test scope | 2026-11-13 cb6fdd7 | component README | Canonical-in-place | `engineering/TESTING.md` | Keep |
| `tests/workflows/README.md` | Workflow test scope | 2026-11-12 62e96e6 | component README | Canonical-in-place | `engineering/TESTING.md` | Keep |
| `workflows/README.md` | Workflow source | 2026-11-13 6848d4f | component README | Canonical-in-place | `engineering/ARCHITECTURE.md` | Keep |
| `prototypes/conflict_override_stage1/README.md` | Stage 1 prototype README | 2026-12-08 cbdfd49 | component README | Canonical-in-place; heading predates acceptance | `product/functional/FS-11-conflict-override.md` | Keep |
| `tests/experimental_stage1/lunar/REGRESSION_CATALOGUE.md` | Lunar regression survey | 2026-12-08 441a919 | component README | Historical evidence | `engineering/TESTING.md` | Keep |
| `tests/experimental_stage1/lunar_regression/MANIFEST.md` | Stage 1 lunar regression manifest; read by test_sql_manifest.py; has absolute home paths | 2026-12-08 441a919 | manifest | Pinned (`tests/experimental_stage1/lunar_regression/py/test_sql_manifest.py`) | `engineering/TESTING.md` | Keep |
| `database/experimental/stage1/archive_lifecycle/README.md` | Archive lifecycle harness README, EXPERIMENTAL NOT EXECUTED | 2026-12-09 7086823 | component README | Pinned (`archive_lifecycle/MANIFEST.sha256`); misleading banner | `operations/MAINTENANCE_AND_RECOVERY.md` | Keep |
| `database/experimental/stage1/archive_lifecycle/CONTRACT_ENV.md` | Validated inputs of the harness | 2026-12-08 a9679d2 | component README | Pinned (`archive_lifecycle/MANIFEST.sha256`) | `operations/MAINTENANCE_AND_RECOVERY.md` | Keep |
| `database/experimental/stage1/archive_lifecycle/CONTRACT_GAPS.md` | Contract gaps found while building harness | 2026-12-09 7086823 | evidence report | Pinned (`archive_lifecycle/MANIFEST.sha256`) | `governance/TECHNICAL_DEBT.md` | Keep |
| `database/experimental/stage1/archive_lifecycle/PLAN.md` | Harness plan | 2026-12-08 a9679d2 | design | Pinned (`archive_lifecycle/MANIFEST.sha256`) | none | Keep |
| `database/experimental/stage1/contract/CONTRACT.md` | Database contract (signatures); banner "NOT EXECUTED, NOT PROVEN" | 2026-12-09 41d11c6 | design | Canonical-in-place; misleading banner after acceptance | `engineering/DATABASE.md` | Keep; refresh banner |
| `database/experimental/stage1/contract/CONTRACT_CHANGES.md` | Contract change log | 2026-12-08 82fbbbf | status record | Historical evidence | `engineering/DATABASE.md` | Keep |
| `database/experimental/stage1/contract/JOURNAL_RECOVERY.md` | Journal crash boundaries and override-intent recovery | 2026-12-09 41d11c6 | design | Canonical-in-place | `product/functional/FS-18-journal-integrity.md` | Keep |
| `database/experimental/stage1/contract/LOCK_ORDER.md` | Lock order table | 2026-12-09 41d11c6 | design | Canonical-in-place | `engineering/DATABASE.md` | Keep |
| `database/experimental/stage1/contract/PLAN.md` | Contract plan (primary integration engineer) | 2026-12-08 82fbbbf | design | Obsolete-misleading | none | Remove after owner approval: planning note with no lasting content; Git keeps it |
| `database/experimental/stage1/contract/STAGE1_VS_STAGE3.md` | Generic lunar re-enable Stage 1 vs 3 | 2026-12-08 82fbbbf | design | Canonical-in-place | `product/functional/FS-10-schedule-conflicts.md` | Keep |
| `database/experimental/stage1/migration/README.md` | e0034 consolidated sequence | 2026-12-08 82fbbbf | component README | Canonical-in-place | `engineering/DATABASE.md` | Keep |
| `database/experimental/stage1/migration/MIGRATION_DECISIONS.md` | e0034 consolidation decisions (cited by SQL comments) | 2026-12-08 82fbbbf | design | Canonical-in-place | `engineering/DATABASE.md` | Keep |
| `database/experimental/stage1/migration/OBJECT_INVENTORY.md` | e0034 object inventory | 2026-12-08 82fbbbf | design | Canonical-in-place | `engineering/DATABASE.md` | Keep |
| `database/experimental/stage1/recovery/README.md` | Experimental recovery script README | 2026-12-08 f0bc8b0 | component README | Canonical-in-place | `operations/MAINTENANCE_AND_RECOVERY.md` | Keep |
| `database/experimental/stage1/recovery/DIFF_FROM_ORIGINAL.md` | Diff against scripts/daily-restore.sh (cited by script) | 2026-12-08 f0bc8b0 | design | Canonical-in-place | `operations/MAINTENANCE_AND_RECOVERY.md` | Keep |

### Manifests and evidence (non-Markdown under docs/)

| Path | Summary | Last commit | Type | Disposition | Replacement (under `docs/`) | Post-release action |
| --- | --- | --- | --- | --- | --- | --- |
| `docs/daily-release.sha256` | Release checksum manifest, read by scripts/daily-host.sh and run_lifecycle.sh; pins 3 docs | 2026-12-11 b7bc839 | manifest | Pinned (referenced by `database/experimental/stage1/archive_lifecycle/MIGRATION_PINS.txt`, `database/experimental/stage1/archive_lifecycle/run_lifecycle.sh`, `docs/evidence/m2-source-disposition.json` +10 more) | `operations/RELEASE_PROCEDURE.md` | Keep |
| `docs/supervised-daily.sha256` | Checksums incl. SUPERVISED_DAILY.md | 2026-11-26 624327f | manifest | Pinned (referenced by `docs/daily-release.sha256`, `tests/run_supervised_daily.sh`) | `operations/RELEASE_PROCEDURE.md` | Keep |
| `docs/personal-candidate.sha256` | Personal candidate checksums | 2026-11-26 624327f | manifest | Pinned (referenced by `docs/daily-release.sha256`, `docs/supervised-daily.sha256`, `tests/personal_changed_paths.sh` +1 more) | `operations/RELEASE_PROCEDURE.md` | Keep |
| `docs/attended-connect.sha256` | Attended CONNECT checksums | 2026-11-25 77fe4c7 | manifest | Pinned (referenced by `tests/integration/connect_boundary.sh`) | `operations/RELEASE_PROCEDURE.md` | Keep |
| `docs/attended-delta.sha256` | Attended delta checksums | 2026-11-25 86d4a69 | manifest | Historical evidence (no code or test referrer found; may be listed in another manifest) | `operations/RELEASE_PROCEDURE.md` | Keep |
| `docs/attended-operator.sha256` | Attended operator checksums | 2026-11-25 77fe4c7 | manifest | Historical evidence (no code or test referrer found; may be listed in another manifest) | `operations/RELEASE_PROCEDURE.md` | Keep |
| `docs/beta-schema-rehearsal.sha256` | Schema rehearsal checksums | 2026-11-23 5bcda10 | manifest | Historical evidence (no code or test referrer found; may be listed in another manifest) | `operations/RELEASE_PROCEDURE.md` | Keep |
| `docs/laptop-beta.sha256` | Laptop beta checksums | 2026-11-25 77fe4c7 | manifest | Historical evidence (no code or test referrer found; may be listed in another manifest) | `operations/RELEASE_PROCEDURE.md` | Keep |
| `docs/beta-source-pins.json` | 16 reviewed source blobs (scripts/check-beta-source-pins.py) | 2026-11-22 15d59a7 | manifest | Pinned (referenced by `scripts/check-beta-source-pins.py`) | none | Keep |
| `docs/beta-runtime-plan.json` | Inert beta runtime plan (dincharya/beta_preflight.py) | 2026-11-22 317db72 | manifest | Pinned (referenced by `dincharya/beta_preflight.py`, `tests/test_beta_cycle1.py`, `tests/test_beta_preflight.py`) | none | Keep |
| `docs/daily-use-profile.json` | Daily-use profile | 2026-11-25 357eac4 | manifest | Historical evidence (no code or test referrer found; may be listed in another manifest) | none | Keep |
| `docs/m2-exit-sources.json` | M2 exit source register | 2026-11-25 357eac4 | manifest | Historical evidence (no code or test referrer found; may be listed in another manifest) | `governance/DECISION_LOG.md` | Keep |
| `docs/m2-exit-owner-decisions.json` | Owner exit decisions (machine-readable) | 2026-11-26 2f9502f | owner decision | Pinned (referenced by `docs/personal-candidate.sha256`) | `governance/DECISION_LOG.md` | Keep |
| `docs/m2b-owner-decisions.json` | M2B owner decisions | 2026-11-26 2f9502f | owner decision | Pinned (referenced by `docs/evidence/m2-source-disposition.json`, `docs/personal-candidate.sha256`, `scripts/review-source-adoption.py`) | `governance/DECISION_LOG.md` | Keep |
| `docs/m2b-repository-review.json` | M2B repository review (6 references) | 2026-11-17 29a4484 | evidence report | Pinned (referenced by `docs/beta-source-pins.json`, `docs/evidence/m2-source-disposition.json`, `docs/m2-exit-owner-decisions.json` +3 more) | none | Keep |
| `docs/m2-integrated-owner-decisions.json` | Integrated 72-entry owner adoption | 2026-12-03 39bcbd5 | owner decision | Pinned (referenced by `docs/daily-release.sha256`, `scripts/review-source-adoption.py`) | `governance/DECISION_LOG.md` | Keep |
| `docs/m2-release-readoption.json` | Re-adoption of changed sources at accepted revision 1027820 | 2026-12-11 05fbb93 | owner decision | Pinned (referenced by `scripts/review-source-adoption.py`, `tests/test_release_readoption.py`) | `governance/DECISION_LOG.md` | Keep |
| `docs/evidence/m2-source-disposition.json` | Source disposition evidence; includes daily-release.sha256 digest | 2026-12-03 43ede2a | evidence report | Pinned (referenced by `scripts/review-source-adoption.py`, `tests/test_release_readoption.py`) | `governance/DECISION_LOG.md` | Keep |
| `docs/evidence/m2-adopted-migrations.sha256` | Adopted migration checksums | 2026-12-03 39bcbd5 | manifest | Pinned (referenced by `docs/daily-release.sha256`, `scripts/review-source-adoption.py`) | `engineering/DATABASE.md` | Keep |
| `docs/evidence/forecast-2027/inventory.json` | 2027 forecast publication inventory | 2026-12-10 4e4c60b | evidence report | Pinned (referenced by `docs/daily-release.sha256`, `scripts/publish-lunar-inventory.py`, `scripts/regenerate-release-manifest.py` +1 more) | `product/functional/FS-09-forecast-publication.md` | Keep |
| `docs/evidence/algorithm/adhika.json` | Algorithm evidence: Adhika cases | 2026-12-03 a95232f | evidence report | Pinned (referenced by `docs/daily-release.sha256`) | `product/functional/FS-08-calendar-qualification.md` | Keep |
| `docs/evidence/algorithm/ekadashi.json` | Algorithm evidence: Ekadashi | 2026-12-03 a95232f | evidence report | Pinned (referenced by `docs/daily-release.sha256`) | `product/functional/FS-08-calendar-qualification.md` | Keep |
| `docs/evidence/algorithm/rehearsal.json` | Algorithm rehearsal results | 2026-12-03 a22468b | evidence report | Pinned (referenced by `docs/daily-release.sha256`) | `product/functional/FS-08-calendar-qualification.md` | Keep |
| `docs/evidence/algorithm/scope.json` | Algorithm scope | 2026-12-03 a22468b | evidence report | Pinned (referenced by `docs/daily-release.sha256`, `tests/lunar_algorithm_rehearsal.py`) | `product/functional/FS-08-calendar-qualification.md` | Keep |
| `docs/evidence/cal004a/coverage.json` | CAL-004A coverage | 2026-12-02 9bdaa54 | evidence report | Pinned (referenced by `docs/daily-release.sha256`) | `product/functional/FS-08-calendar-qualification.md` | Keep |
| `docs/evidence/cal004a/evidence-matrix.json` | CAL-004A matrix | 2026-12-02 9bdaa54 | evidence report | Pinned (referenced by `docs/daily-release.sha256`) | `product/functional/FS-08-calendar-qualification.md` | Keep |
| `docs/evidence/cal004a/results.json` | CAL-004A results | 2026-12-02 9bdaa54 | evidence report | Pinned (referenced by `docs/daily-release.sha256`) | `product/functional/FS-08-calendar-qualification.md` | Keep |
| `docs/evidence/cal004b/coverage.json` | CAL-004B coverage | 2026-12-02 4e32b20 | evidence report | Pinned (referenced by `docs/daily-release.sha256`) | `product/functional/FS-08-calendar-qualification.md` | Keep |
| `docs/evidence/cal004b/evidence-matrix.json` | CAL-004B matrix | 2026-12-02 4e32b20 | evidence report | Pinned (referenced by `docs/daily-release.sha256`) | `product/functional/FS-08-calendar-qualification.md` | Keep |
| `docs/evidence/cal004b/inventory.json` | CAL-004B inventory | 2026-12-02 4e32b20 | evidence report | Pinned (referenced by `docs/daily-release.sha256`) | `product/functional/FS-08-calendar-qualification.md` | Keep |
| `docs/evidence/cal004b/observations.json` | CAL-004B observations | 2026-12-02 4e32b20 | evidence report | Pinned (referenced by `docs/daily-release.sha256`) | `product/functional/FS-08-calendar-qualification.md` | Keep |
| `docs/evidence/cal004b/timing.json` | CAL-004B timing | 2026-12-02 4e32b20 | evidence report | Pinned (referenced by `docs/daily-release.sha256`) | `product/functional/FS-08-calendar-qualification.md` | Keep |
| `docs/evidence/cal005a/coverage.json` | CAL-005A coverage | 2026-12-02 c0c1f5d | evidence report | Pinned (referenced by `docs/daily-release.sha256`) | `product/functional/FS-08-calendar-qualification.md` | Keep |
| `docs/evidence/cal005a/independent.json` | CAL-005A independent inventory | 2026-12-02 c0c1f5d | evidence report | Pinned (referenced by `docs/daily-release.sha256`) | `product/functional/FS-08-calendar-qualification.md` | Keep |
| `docs/evidence/cal005a/matrix.json` | CAL-005A matrix | 2026-12-02 c0c1f5d | evidence report | Pinned (referenced by `docs/daily-release.sha256`, `tests/lunar_algorithm_rehearsal.py`) | `product/functional/FS-08-calendar-qualification.md` | Keep |
| `docs/evidence/cal006/coverage.json` | CAL-006 coverage | 2026-12-03 4cc24fa | evidence report | Pinned (referenced by `docs/daily-release.sha256`) | `product/functional/FS-08-calendar-qualification.md` | Keep |
| `docs/evidence/cal006/independent.json` | CAL-006 independent inventory | 2026-12-03 4cc24fa | evidence report | Pinned (referenced by `docs/daily-release.sha256`) | `product/functional/FS-08-calendar-qualification.md` | Keep |
| `docs/evidence/cal006/matrix.json` | CAL-006 matrix | 2026-12-03 4cc24fa | evidence report | Pinned (referenced by `docs/daily-release.sha256`, `tests/lunar_algorithm_rehearsal.py`) | `product/functional/FS-08-calendar-qualification.md` | Keep |
| `docs/evidence/cal007/coverage.json` | CAL-007 coverage | 2026-12-03 87e2222 | evidence report | Pinned (referenced by `docs/daily-release.sha256`) | `product/functional/FS-08-calendar-qualification.md` | Keep |
| `docs/evidence/cal007/independent.json` | CAL-007 independent inventory | 2026-12-03 87e2222 | evidence report | Pinned (referenced by `docs/daily-release.sha256`) | `product/functional/FS-08-calendar-qualification.md` | Keep |
| `docs/evidence/cal007/matrix.json` | CAL-007 matrix | 2026-12-03 87e2222 | evidence report | Pinned (referenced by `docs/daily-release.sha256`, `tests/lunar_algorithm_rehearsal.py`) | `product/functional/FS-08-calendar-qualification.md` | Keep |

## Open inconsistencies

| # | Statement A | Statement B | Notes |
| --- | --- | --- | --- |
| 1 | `AGENTS.md`: "Codex is the primary implementation engineer for the experimental M2 Stage 1 candidate in draft PR #38 ... Reserve Claude for consolidated independent review" | `docs/M2_UNIFIED_REMEDIATION_CYCLE2.md`: "Claude (Sonnet) implemented them" (the cycle-1 corrections); `docs/M2_UNIFIED_ACCEPTANCE.md`: "Conflict-override development is closed" | Ownership section is stale; roles varied per cycle. |
| 2 | `docs/M2_STAGE1_EXECUTION_AND_REVIEW.md`: "Stage 1 is NOT accepted. Implementation is NOT authorized." | `docs/ACTIVE_TASKS.md`: Stage 1 "Formally accepted at `50107669...` in draft PR #38" | Later state wins; older record unmarked. |
| 3 | `docs/M2_CURRENT_STATUS.md`: "M2 ENGINEERING IN PROGRESS - ACCEPTANCE PENDING" | `docs/COMMERCIAL_MVP_ROADMAP.md`: "Milestone 2 engineering is complete"; `docs/M2_UNIFIED_ACCEPTANCE.md`: PM accepted 10 December 2026 | Both may be true for different scopes (engineering vs release), but the status file does not say so. |
| 4 | `docs/AGENT_CONTEXT.md`: "29 ordered migrations are adopted" | `database/personal/` holds 0001-0033 (33 files); `docs/M2_UNIFIED_NATIVE_EXECUTION_REQUEST.md`: "43-entry migration pin list"; `docs/M2_OPERATIONAL_RELEASE.md`: "applies the 21 pinned files" | Counts refer to different scopes (adopted at closeout, pin list incl. experimental, release delta); never reconciled in one place. Record in `docs/engineering/DATABASE.md`. |
| 5 | `docs/AGENT_CONTEXT.md`: "Last recorded personal deployment was Release 2A" | `docs/M2_PLANNED_CUTOVER.md` and `docs/ACTIVE_TASKS.md`: cutover (migration 0030) awaits approval on a development branch; `docs/M2_OPERATIONAL_RELEASE.md`: migration route to 0033 prepared | The live state is unverified here; no E5 evidence for M2 was found. |
| 6 | `docs/AGENT_CONTEXT.md`: use `docs/M2_COMPLETION_RESULTS.md` "for the exact release source" | `docs/M2_COMPLETION_RESULTS.md`: "historical integrated checkpoint through migration 0027" | Pointer is stale. |
| 7 | `docs/M2_UNIFIED_NATIVE_COVERAGE.md`: "prepared for the next authorized disposable run" | `docs/M2_UNIFIED_ACCEPTANCE.md`: "972 of 972 inventoried assertions passed" | Pinned file cannot be corrected before release. |
| 8 | `docs/M2G_TELEGRAM_ACCEPTANCE.md`: "NOT authorized/executed" | `docs/M2G_TELEGRAM_RESULTS.md`: "PASSED, 2026-11-14" | Runbook never updated. |
| 9 | `docs/LAPTOP_STAGE2_RECOVERY_ONLY.md`: "owner approved; runtime pending" | `docs/HANDOFF.md`: "Recovery-only acceptance passed - documented limitations retained"; `docs/LAPTOP_STAGE2_RESULTS.md`: "INCOMPLETE / recovery acceptance failed" | Three states for the same stage across documents; the results file is the pre-amendment run. |
| 10 | `docs/M2_COMPLETION_READINESS.md`: register is `docs/M2_BETA_FEEDBACK.md` on branch `docs/m2-beta-parked-handoff` (67 items) | Base tree contains no `docs/M2_BETA_FEEDBACK.md` | Canonical register is outside the tree; `docs/governance/M2_FEEDBACK_REGISTER.md` must carry it. |
| 11 | `docs/M2_REMAINING_GATES.md`: "The attended personal release remains pending" | `docs/M2_COMPLETION_NATIVE_PACKET.md`: "executed in the authorized window, 10 December 2026" | Different gates; no document states the overall release status, and `docs/M2_OPERATIONAL_RELEASE.md` says "Phase A prepared, awaiting owner authorization". |
| 12 | `docs/M2_CLOSEOUT_RESULTS.md` and `docs/M2_REMAINING_GATES.md`: sole outstanding gate is attended release | `AGENTS.md`: only the owner signs off live rollout, with independent review, recovery verification and custody as prerequisites | Consistent in intent; the checklist (`docs/M2_ATTENDED_RELEASE.md`) is pinned and cannot be reconciled until acceptance. |

Not determined: the live production state (E5) for any M2 feature, and whether the six unreferenced non-Markdown files under `docs/` are listed by a manifest outside the tree.
