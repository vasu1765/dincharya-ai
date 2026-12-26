# Source precedence and evidence levels

Purpose: decide which source wins when documents disagree, and how strongly any claim is verified. It also lists the contradictions found during DOC-CONSOLIDATION-01 that are still open.

Sources: the repository at `b7bc8394036b60a03441ea30d2e8b8239851a824`, the owner decision records, the GitHub PR and branch refs, and the canonical documents under `docs/`.

## Precedence (highest first)

| Rank | Source class | Examples | How to use it |
| --- | --- | --- | --- |
| 1 | **Accepted implementation** at the reviewed revision | Code in `dincharya/`, `telegram-gateway/`, `scripts/`; ordered migrations and their pins; `docs/daily-release.sha256` | It defines what exists. If a document describes behaviour the code does not have, the document is wrong. |
| 2 | **Approved owner decisions** | `docs/m2-exit-owner-decisions.json`, `docs/m2-integrated-owner-decisions.json`, `docs/m2b-owner-decisions.json`, `docs/m2-release-readoption.json`, [M2_OWNER_EXIT_DECISIONS](../M2_OWNER_EXIT_DECISIONS.md), [sole-owner rollout decision](../M2_ATTENDED_RELEASE.md#sole-owner-live-rollout-decision), [M2_CALENDAR_ALGORITHM_POLICY](../M2_CALENDAR_ALGORITHM_POLICY.md), [COMMERCIAL_MVP_ROADMAP](../COMMERCIAL_MVP_ROADMAP.md) | They define scope, deferrals and authority. Only the owner can change them. Engineering reviews never authorize anything. |
| 3 | **Authoritative requirements** | The 67-item register, consolidated in [M2_FEEDBACK_REGISTER](M2_FEEDBACK_REGISTER.md); [M2_COMPLETION_READINESS](../M2_COMPLETION_READINESS.md); [M2_REMAINING_GATES](../M2_REMAINING_GATES.md) | They define what M2 must do and how each item is classified. |
| 4 | **Verified evidence** | Native and rehearsal reports that name the exact SHA, command and result; `docs/evidence/**` | Valid only for the scope, revision and data the report names. |
| 5 | **Engineering status records** | [M2_CURRENT_STATUS](../M2_CURRENT_STATUS.md), [M2_OPERATIONAL_RELEASE](../M2_OPERATIONAL_RELEASE.md), [M2_RELEASE_INTEGRATION](../M2_RELEASE_INTEGRATION.md) | Descriptive snapshots. They go stale, so check them against rank 1. |
| 6 | **Historical designs and proposals** | Cycle reports, design docs, parked or closed PRs, [ROADMAP (old)](../ROADMAP.md), handoffs | Context and rationale only. Never treat them as current requirements. |

Rules:

- Within one rank, the newer source wins only if it is on the accepted lineage, meaning it is reachable from the release base. A newer document on an unmerged branch does not override an older accepted one; record the conflict instead.
- An owner decision cited by a document is authoritative. The document's paraphrase of it is not.
- "Tests pass" never means "operational". Use the evidence levels below.
- When sources conflict and the conflict matters, list it under [Open inconsistencies](#open-inconsistencies) and ask the owner rather than choosing silently.

## Evidence levels

Every functional, traceability and status document uses these labels.

| Level | Name | Meaning | Typical evidence |
| --- | --- | --- | --- |
| E0 | Design | Specified or designed only; not implemented at the base | Design docs |
| E1 | Mocked | Implemented, but verified only with fakes: fake stores, mock model provider, recording transport | Unit tests with fakes |
| E2 | Deterministic | Deterministic logic verified by offline automated tests | Offline suite (998 + 86 + 172 at the tooling revision) |
| E3 | Synthetic native | Verified on disposable native PostgreSQL 17 / Docker with synthetic data | Unified 972/972 (`ae68c7f`); native attempt 3 (`8cdd161`); targeted native attempt 1 (`1027820`) |
| E4 | Actual-data rehearsal | Rehearsed against an encrypted copy of real personal data | Release Phase A (A1–A4). **Reported passed for the current release in [operational evidence](M2_OPERATIONAL_EVIDENCE.md); private receipts not independently inspected.** |
| E5 | Live acceptance | Accepted in live operation, observed by the owner | Earlier attended runs on older runtimes (e.g. `77fe4c7` attended Telegram audit; the December 4 live beta on `101a861`). **Partial live evidence now reported for the current release; final acceptance remains pending.** |

Evidence for an older runtime revision does not carry forward to a changed code path. Each record states its revision; changed paths need fresh changed-path validation.

## Current reconciliation

The original 18 entries below are a historical consolidation inventory. Later factual updates are in [M2_OPERATIONAL_EVIDENCE](M2_OPERATIONAL_EVIDENCE.md). In particular, the release is live, the router is installed, actual-data recovery has passed, and the first attended scrub passed. Six policy decisions are now owner-confirmed in [DECISION_LOG](DECISION_LOG.md#owner-confirmed-decisions-11-december-2026); execution authorization remains separate. Source precedence is domain-specific: accepted code establishes behavior, owner decisions establish authority and scope, and actual execution receipts establish operational outcomes. None substitutes for another.

## Authority is separate from evidence

Engineering status, reviews and test results are evidence. Only the owner authorizes. That covers native runs on protected resources, real model network access, publication, migration, activation, live rollout, merges into `main` and repository cleanup. See [SECURITY_AND_AUTHORITY](../engineering/SECURITY_AND_AUTHORITY.md).

## Open inconsistencies

These were found during consolidation and are **not** resolved by assumption. Items marked *Owner* need an owner or PM decision. Others are corrections to stale records, applied in the new canonical documents and pointed out here.

| # | Inconsistency | Sources | Treatment in the canonical docs |
| --- | --- | --- | --- |
| 1 | PR #34 is described as "not integrated", but its head `eb0f3b9` is an ancestor of the release base. | [M2_CURRENT_STATUS](../M2_CURRENT_STATUS.md) reference-pins table vs Git ancestry | Treated as incorporated, from Git, rank 1. The status record is stale. |
| 2 | Roadmap scope: the director baseline (4 Dec, PR #31, unmerged) says M6 commercial pilot and M10 are "outside this personal project" and that M7–M9 follow M4–M5. The commercial roadmap (30 Nov) and `AGENTS.md` at the base keep M4 → M5 → M6 before optional M7–M9. | `docs/M2_DIRECTOR_BASELINE.md` on `docs/m2-beta-parked-handoff` vs [COMMERCIAL_MVP_ROADMAP](../COMMERCIAL_MVP_ROADMAP.md) | Resolved: M6 remains mandatory; feature-first priority governs the new planning order. See [ROADMAP](../product/ROADMAP.md). |
| 3 | The canonical 67-item feedback register exists only on the unmerged branch `docs/m2-beta-parked-handoff` (PR #31), yet accepted documents on the release line treat it as authoritative. | [M2_COMPLETION_READINESS](../M2_COMPLETION_READINESS.md) | Consolidated into [M2_FEEDBACK_REGISTER](M2_FEEDBACK_REGISTER.md). Owner confirmed selective sanitized imports with archival preservation; exact import inventory and authorization remain pending. |
| 4 | Owner approval records for provisioning, cutover, journal replacement, calendar publication, grant reconciliation and the seven-day live activation exist only on unmerged PRs #23 and #28–#31. | Git ancestry | Owner confirmed archive and selective sanitized import policy; exact import inventory and execution remain pending. |
| 5 | `AGENTS.md` at the base named Codex as primary implementer for the Stage 1 candidate (PR #38, since merged), named ChatGPT as PM, and pointed agents to `AGENT_CONTEXT`/`ACTIVE_TASKS`, which describe older checkpoints. DOC-CONSOLIDATION-01 assigns Claude Opus/Sonnet roles. | `AGENTS.md` (base) vs this assignment | `AGENTS.md` is rewritten as a compact entry point. The previous text is retained in Git at the base SHA. The current agent policy is in [AI_AGENT_GUIDE](../engineering/AI_AGENT_GUIDE.md). Resolved: flexible, ChatGPT-directed allocation; no fixed provider split. |
| 6 | The status headline "M2 ENGINEERING IN PROGRESS — ACCEPTANCE PENDING" (M2_CURRENT_STATUS) predates the completion, remediation and release-tooling commits of 10–11 Dec. | [M2_CURRENT_STATUS](../M2_CURRENT_STATUS.md), [M2_OPERATIONAL_RELEASE](../M2_OPERATIONAL_RELEASE.md) | [PROJECT_STATUS](PROJECT_STATUS.md) is now the single status page. |
| 7 | The local repository's `origin` remote is a local audit folder that does not contain the release base. GitHub is the declared shared source of truth. | Local Git configuration; [COMMERCIAL_MVP_ROADMAP](../COMMERCIAL_MVP_ROADMAP.md) shared constraints | *Owner* (after the release session): repoint `origin` to GitHub. |
| 8 | Existing historical documents on the release line contain host-specific identifiers: container IDs, Docker daemon ID, image digests, and absolute operator paths in some records. | e.g. [M2_OPERATIONAL_RELEASE](../M2_OPERATIONAL_RELEASE.md) Phase A preconditions | New canonical documents use placeholders. Existing files are pinned or historical and were not edited. Resolved policy: preserve pinned originals; sanitize canonical docs. Do not refresh manifests merely for redaction. |
| 9 | Missed-reminder window: an early draft said no 5-minute lookback exists in code; it does exist in SQL. Pending slots older than `activation.lookback` are cancelled (`database/personal/0001_civil.sql`), and migrations 0030/0031 require `lookback = 5 minutes`. | `database/personal/0001_civil.sql`, `0030_planned_cutover.sql`, `0031_pre_activation_key_replacement.sql` | Code wins (rank 1). Corrected in LIMITATIONS and passed to the FS-13 author. |
| 10 | M2_OPERATIONAL_RELEASE describes the B1 re-adoption record as not yet adopted. Commit `05fbb93` on the release line adopted it (`docs/m2-release-readoption.json`). | [M2_OPERATIONAL_RELEASE](../M2_OPERATIONAL_RELEASE.md) vs Git | Treated as adopted (rank 1). |
| 11 | Migration counts differ by scope and are never reconciled in one place: 21 files applied by the release `migrate`, 53 ordered release migrations hashed by the manifest generator, a 43-entry pin list, 33 files in `database/personal/`, and 29 adopted migrations at owner exit. The attended checklist also cites "0001–0029". | Release docs, `scripts/regenerate-release-manifest.py`, pins | Each count is explained by scope in [DATABASE](../engineering/DATABASE.md). |
| 12 | Release status is stated differently across records: REMAINING_GATES says the attended release is pending, COMPLETION_NATIVE_PACKET reports the native completion packet executed on 10 Dec (a native test run, not the release), and OPERATIONAL_RELEASE says Phase A awaits authorization. | Those three records | [PROJECT_STATUS](PROJECT_STATUS.md) is the single status page. The later sanitized session summary is in [operational evidence](M2_OPERATIONAL_EVIDENCE.md); raw receipts remain local. |
| 13 | Stage 1 acceptance: M2_STAGE1_EXECUTION_AND_REVIEW says "not accepted"; ACTIVE_TASKS says accepted at `5010766`. PR #38 was merged, and the unified acceptance at `ae68c7f` supersedes both. | Those records | Treated as superseded by the unified acceptance. |
| 14 | Documents mention 03:30 IST daily maintenance, but no code or scheduler encodes it. `checkpoint_pg.daily` is called only from tests. | Ops docs vs code | Treated as not implemented ([LIMITATIONS](../product/LIMITATIONS.md)). |
| 15 | `scripts/daily-retention.py` ranks backups by file modification time, while `daily_checkpoint.retention` uses journal dates. | Code | Recorded as technical debt for review. Not resolved. |
| 16 | The assignment names CP and DPAPI-based recovery, but neither term appears in the repository or any GitHub branch. DPAPI recovery exists only in the local operator session. | Repository-wide search | Defined in the [GLOSSARY](../product/GLOSSARY.md) with CP formal expansion still unverified. DPAPI is proposed as a host-specific helper in [RELEASE_HELPER_PROPOSALS](../operations/RELEASE_HELPER_PROPOSALS.md). *Owner:* supply the CP expansion. |
| 17 | Offline test totals differ by revision: 871 + 86 + 172, 1,129 at `ae68c7f`, and 998 + 86 + 172 = 1,256 at the release tooling revision. | Status records | Not a conflict once read per revision. [TESTING](../engineering/TESTING.md) explains each count. |
| 18 | The current code requires a full journal scrub at least every 24 hours before the runtime gates pass, and scrub is manual. A seven-day activation window therefore requires attended scrubs until safe automation is accepted. The first attended maintenance is reported passed. | `dincharya/segmented_journal.py` (`SCRUB_MAX_AGE_NS` = 24 h; raises "Full authority history scrub is due"), `dincharya/checkpoint_pg.py`; scrub subcommand `a950e38` | *Owner:* operational decision before persistent use ([LIMITATIONS](../product/LIMITATIONS.md)). |

Inconsistencies reported by the documentation agents are listed in each canonical file's own "Open inconsistencies" section and summarised in [PROJECT_STATUS](PROJECT_STATUS.md#open-questions-for-the-owner).
