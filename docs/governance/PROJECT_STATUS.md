# Project status

Purpose: the single current-status page. Update it at every meaningful checkpoint; older status records are historical.

Sources: Git at `b7bc8394036b60a03441ea30d2e8b8239851a824`, [M2_OPERATIONAL_RELEASE](../M2_OPERATIONAL_RELEASE.md), [M2_COMPLETION_READINESS](../M2_COMPLETION_READINESS.md), [M2_FEEDBACK_REGISTER](M2_FEEDBACK_REGISTER.md), [MILESTONE_ACCEPTANCE](MILESTONE_ACCEPTANCE.md).

As of: 13 December 2026, documentation base `b7bc839`.

## Headline

**Existing civil and Gregorian extension scope passed native acceptance at PR #50 846004b; PR #51 Panchang source reviewed for draft publication, lunar fixtures pending. Seven-day observation waived; personal operator last reported stopped; final M2 acceptance pending.** See [operational evidence](M2_OPERATIONAL_EVIDENCE.md) for the current reported results and provenance limits.

| Area | Current state |
| --- | --- |
| Release | b7bc839; 21 migrations applied, router attaches; live activation 11 Dec 10:25 IST |
| Recovery | Actual-data rehearsal and fenced restore passed; 68 post-migration tables, 2,978 rows reported |
| Offline tests | Final release reported 1,268 passes; earlier counts are revision-specific |
| UAT | PR #50: 20/20 executed, 19 passes and one expected clarification; Gregorian monthly and extension accepted within tested scope. PR #51 lunar 13-case plan blocked on qualified fixtures; worker pending |
| Operations | First attended maintenance and restart passed; operator exited rc=1 and STOP reinstated on 12 Dec 22:47:54 IST; owner reports battery lid closure; current maintenance and serving state not verified; automatic maintenance not accepted |
| Forecast | CP6 final publication evidence not yet reconciled |
| Approval | Signed expiry 18 Dec 10:05 IST; no extension |
| Correctness | PR #45 narrowed candidate not deployed; PR #46 rejected automation candidate |
| Acceptance | OD-22 requires Levels 1–3 before M2 closure; Level 1 partial, Level 2 pending, Level 3 partial. OD-19 seven-day duration waived; no M3 implementation authorized yet |

## Active branches

| Branch | PR | Role |
| --- | --- | --- |
| `development/m2-release-01` | #41 (draft) | Release tooling. Its tip is the documentation base. |
| `development/m2-complete-01` | #40 (draft) | Feedback fixes, 2027 forecast, release preparation |
| `development/m2-integration-01` | — | Integrated M2 line (PR #38 and #39 merged here) |
| `docs/doc-consolidation-01` | draft | This documentation consolidation |
| `main` | — | Historical (`f3db2ff`, 13 Nov). Will be fast-forwarded to R after live acceptance. |

## What is next

1. Complete Level 1: PR #50 Gregorian native accepted (19 passes + one expected clarification; 55 migrations, 70 host checks, 17.017 s). PR #51 at 22d4905c96e93ccc7f99671333e66bbc48fc78e4: source PASS for draft publication after two remediation cycles, reported 1,232 offline passes/10 skips, 327 checksum matches; PAN-14 correction and PAN-15 adjacent-window correction offline only; actual deployed PAN-15 cause and CP6 unknown. Qualify public astronomy assets and fixture authority, close in-horizon Adhika gap, run separately approved integrated civil and lunar acceptance, complete worker scope. Batch authorization design blocked; existing exact approvals remain mandatory.
2. Complete Level 2 dedicated automated Telegram acceptance and Level 3 targeted personal operational verification, including REM-08, OPS-01–07, CP6, maintenance/recovery and integrated corrections. See [three-level testing](../engineering/THREE_LEVEL_TESTING.md). Personal runtime stays parked unless separately authorized. No further seven-day attended exercise required.
3. M2 exit decision by the owner ([MILESTONE_ACCEPTANCE](MILESTONE_ACCEPTANCE.md)).
4. Repository promotion ([plan](PR_BRANCH_CONSOLIDATION_PLAN.md#recommended-promotion-sequence)).
5. Plan M3 Adhyayan, with detailed schema and acceptance plan prepared after M2 ([ROADMAP](../product/ROADMAP.md)).

Accepted scoped UAT lineage: #47 civil smoke, #48 diagnostic, #49 conflict acknowledgement regression. Next branch: development/m2-recurrence-extension-01. Additional parked draft PRs: #42 UAT utility; #44 comprehension assessment and rejected runner; #45 parser candidate; #46 maintenance candidate. No promotion is authorized.

## Owner decisions and remaining gates

The owner confirmed the six documentation and roadmap decisions on 11 December: `v0.2.0`, selective sanitized imports with archives, mandatory M6 commercial beta, flexible ChatGPT-directed agents, preserved pinned originals, and feature-first development with broad intelligence deferred. See [decision log](DECISION_LOG.md#owner-confirmed-decisions-11-december-2026).

OD-20/21/22: autonomous engineering, Gregorian extension and mandatory three-level testing closure approved 13 December; see decision log. Still open: exact M2 acceptance revision and evidence, signing choice, privacy-reviewed import inventory, local remote disposition, detailed future milestone scope, and explicit authorization for promotion and cleanup. No promotion is authorized now.
