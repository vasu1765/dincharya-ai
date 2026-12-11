# Project status

Purpose: the single current-status page. Update it at every meaningful checkpoint; older status records are historical.

Sources: Git at `b7bc8394036b60a03441ea30d2e8b8239851a824`, [M2_OPERATIONAL_RELEASE](../M2_OPERATIONAL_RELEASE.md), [M2_COMPLETION_READINESS](../M2_COMPLETION_READINESS.md), [M2_FEEDBACK_REGISTER](M2_FEEDBACK_REGISTER.md), [MILESTONE_ACCEPTANCE](MILESTONE_ACCEPTANCE.md).

As of: 11 December 2026, documentation base `b7bc839`.

## Headline

**M2 engineering accepted; production migrated and live in mock model mode; partial live evidence and first attended maintenance recorded; final owner acceptance pending.** See [operational evidence](M2_OPERATIONAL_EVIDENCE.md) for the current reported results and provenance limits.

| Area | Current state |
| --- | --- |
| Release | b7bc839; 21 migrations applied, router attaches; live activation 11 Dec 10:25 IST |
| Recovery | Actual-data rehearsal and fenced restore passed; 68 post-migration tables, 2,978 rows reported |
| Offline tests | Final release reported 1,268 passes; earlier counts are revision-specific |
| UAT | 289 offline cases, 35.5/100; limited live read/preview evidence; manual functional UAT pending |
| Operations | First attended maintenance and restart passed per owner; next deadline needs receipt; automatic maintenance not accepted |
| Forecast | CP6 final publication evidence not yet reconciled |
| Approval | Signed expiry 18 Dec 10:05 IST; no extension |
| Correctness | PR #45 narrowed candidate not deployed; PR #46 rejected automation candidate |
| Acceptance | Seven-day observation and owner exit pending; no M3 implementation authorized yet |

## Active branches

| Branch | PR | Role |
| --- | --- | --- |
| `development/m2-release-01` | #41 (draft) | Release tooling. Its tip is the documentation base. |
| `development/m2-complete-01` | #40 (draft) | Feedback fixes, 2027 forecast, release preparation |
| `development/m2-integration-01` | — | Integrated M2 line (PR #38 and #39 merged here) |
| `docs/doc-consolidation-01` | draft | This documentation consolidation |
| `main` | — | Historical (`f3db2ff`, 13 Nov). Will be fast-forwarded to R after live acceptance. |

## What is next

1. Complete remaining manual UAT, reconcile publication evidence, assess PR #45/#46 and maintain daily attended operation.
2. Record live acceptance: REM-08 and OPS-01–07 evidence, plus one owner journey per conflict-override path.
3. M2 exit decision by the owner ([MILESTONE_ACCEPTANCE](MILESTONE_ACCEPTANCE.md)).
4. Repository promotion ([plan](PR_BRANCH_CONSOLIDATION_PLAN.md#recommended-promotion-sequence)).
5. Plan M3 Adhyayan, with detailed schema and acceptance plan prepared after M2 ([ROADMAP](../product/ROADMAP.md)).

Additional parked draft PRs: #42 UAT utility; #44 comprehension assessment and rejected runner; #45 parser candidate; #46 maintenance candidate. No promotion is authorized.

## Open questions for the owner

1. Approve the repository promotion and cleanup plan, including the tag name and the import or archive choice for owner approval records and the original feedback register.
2. Resolve the roadmap scope conflict: is M6 commercial closed beta in scope, or do optional personal modules follow M5? ([SOURCE_PRECEDENCE #2](SOURCE_PRECEDENCE.md#open-inconsistencies))
3. Confirm the standing AI agent allocation in [AI_AGENT_GUIDE](../engineering/AI_AGENT_GUIDE.md). The base `AGENTS.md` named Codex as primary implementer and ChatGPT as PM; this assignment used Claude Opus and Sonnet.
4. Decide on redaction of host-specific identifiers in historical documents ([SOURCE_PRECEDENCE #8](SOURCE_PRECEDENCE.md#open-inconsistencies)).
5. Further items raised by the documentation agents are in each canonical file's "Open inconsistencies" section.
