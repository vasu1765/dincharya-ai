# Project status

Purpose: the single current-status page. Update it at every meaningful checkpoint; older status records are historical.

Sources: Git at `b7bc8394036b60a03441ea30d2e8b8239851a824`, [M2_OPERATIONAL_RELEASE](../M2_OPERATIONAL_RELEASE.md), [M2_COMPLETION_READINESS](../M2_COMPLETION_READINESS.md), [M2_FEEDBACK_REGISTER](M2_FEEDBACK_REGISTER.md), [MILESTONE_ACCEPTANCE](MILESTONE_ACCEPTANCE.md).

As of: 13 December 2026, documentation base `b7bc839`.

## Headline

**M2 engineering baseline accepted; native civil smoke passed; seven-day observation owner-accepted with remainder waived. Personal operator last reported stopped; final M2 acceptance pending.** See [operational evidence](M2_OPERATIONAL_EVIDENCE.md) for the current reported results and provenance limits.

| Area | Current state |
| --- | --- |
| Release | b7bc839; 21 migrations applied, router attaches; live activation 11 Dec 10:25 IST |
| Recovery | Actual-data rehearsal and fenced restore passed; 68 post-migration tables, 2,978 rows reported |
| Offline tests | Final release reported 1,268 passes; earlier counts are revision-specific |
| UAT | 289 offline cases, 35.5/100; PR #47 civil native smoke passed 66 host checks and seven lifecycle assertions; expand isolated functional UAT |
| Operations | First attended maintenance and restart passed; operator exited rc=1 and STOP reinstated on 12 Dec 22:47:54 IST; owner reports battery lid closure; current maintenance and serving state not verified; automatic maintenance not accepted |
| Forecast | CP6 final publication evidence not yet reconciled |
| Approval | Signed expiry 18 Dec 10:05 IST; no extension |
| Correctness | PR #45 narrowed candidate not deployed; PR #46 rejected automation candidate |
| Acceptance | Seven-day observation closed by owner waiver (OD-19); remaining correctness and owner exit pending; no M3 implementation authorized yet |

## Active branches

| Branch | PR | Role |
| --- | --- | --- |
| `development/m2-release-01` | #41 (draft) | Release tooling. Its tip is the documentation base. |
| `development/m2-complete-01` | #40 (draft) | Feedback fixes, 2027 forecast, release preparation |
| `development/m2-integration-01` | — | Integrated M2 line (PR #38 and #39 merged here) |
| `docs/doc-consolidation-01` | draft | This documentation consolidation |
| `main` | — | Historical (`f3db2ff`, 13 Nov). Will be fast-forwarded to R after live acceptance. |

## What is next

1. Expand automated isolated functional UAT on accepted PR #47 infrastructure, reconcile CP6 publication evidence, assess PR #45/#46; keep personal runtime parked unless separately authorized and maintenance/serving gates pass.
2. Demonstrate remaining delivery and operational correctness (REM-08, OPS-01–07) and conflict paths using appropriate isolated/native and narrowly scoped deployment evidence. No further seven-day attended exercise required.
3. M2 exit decision by the owner ([MILESTONE_ACCEPTANCE](MILESTONE_ACCEPTANCE.md)).
4. Repository promotion ([plan](PR_BRANCH_CONSOLIDATION_PLAN.md#recommended-promotion-sequence)).
5. Plan M3 Adhyayan, with detailed schema and acceptance plan prepared after M2 ([ROADMAP](../product/ROADMAP.md)).

Active UAT development: #47 at ec61172b534e (accepted civil smoke only). Additional parked draft PRs: #42 UAT utility; #44 comprehension assessment and rejected runner; #45 parser candidate; #46 maintenance candidate. No promotion is authorized.

## Owner decisions and remaining gates

The owner confirmed the six documentation and roadmap decisions on 11 December: `v0.2.0`, selective sanitized imports with archives, mandatory M6 commercial beta, flexible ChatGPT-directed agents, preserved pinned originals, and feature-first development with broad intelligence deferred. See [decision log](DECISION_LOG.md#owner-confirmed-decisions-11-december-2026).

Still open: exact M2 acceptance revision and evidence, signing choice, privacy-reviewed import inventory, local remote disposition, detailed future milestone scope, and explicit authorization for promotion and cleanup. No promotion is authorized now.
