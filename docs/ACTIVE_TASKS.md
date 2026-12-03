# Active task register

Updated 2 December 2026. Task status is reported unless backed by committed evidence; this file grants no execution or release authority.

| ID | Owner/tool | Scope | Status/dependency |
| --- | --- | --- | --- |
| OC-001 | OpenCode Go | Independent Delhi calendar qualification, fixtures, extractor and focused offline checks | PR #22 integrated at 5ad627c as partial calculation evidence. Future profile qualification remains open. |
| REVIEW-001 | ChatGPT / Work | Review final OC-001 diff and independent evidence | OC-001 accepted by owner as partial calculation evidence. Wider profile authorization remains open. |
| CX-001 / CX-001B | Codex Terra | Local intent parser, typed handlers and adversarial corpus | Draft PR #19 at a51e02309de8dd70eeb8c44c68c1c8b3011177cb; source reviewed, reported 24 focused tests, integrated acceptance pending. |
| DESIGN-002 | ChatGPT | Duration-aware scheduling and profile-bound generic lunar persistence | Design documents committed; implementation and policy approval pending. See M2_DURATION_DESIGN.md and M2_GENERIC_LUNAR_PERSISTENCE_DESIGN.md. |
| DUR-001 / DUR-001A | Codex Sol/Terra | Duration-aware approval, occurrence materialization and conflicts | Draft PR #20 at d3e1e8fc547f78a353fdc6c788c259083edb0b4b; 41 reported offline tests, scoped disposable PG17 exit 0 (comment 7342471536), cleanup unchanged. Includes #19 parser candidate. Gateway–worker race, fresh install, encrypted restore, rollback remain gated. |
| PREF-001 | ChatGPT / local agent | Versioned settings, typed resolver and reviewed persistence | Design committed; pure resolver draft PR #21 a460c38aea8a6f81896db465eef5614cf4a60fcf, nine reported tests, scoped source review accepted. PREF-001B implementation and offline checks complete. Scoped native acceptance pending. See M2_PREFERENCES_ACCEPTANCE.md. |
| INTEGRATE-001 | Coordinator / local agent | Consolidated candidate | Three exact candidates integrated for draft review. See M2_INTEGRATION_RESULTS.md for evidence and outstanding gates. |
| LUN-001 / INTEGRATE-002 | Codex or suitable local agent | Generic profile-bound persistence on existing occurrence/slot ledger | Synthetic implementation and 43 focused offline tests complete. Scoped native PG17 acceptance pending. See M2_LUNAR_PERSISTENCE_ACCEPTANCE.md. |
| INTENT-002 | Codex | Natural-language lunar scheduling | Offline implementation and 46 focused tests passed. Native lookup is covered by the prepared LUN-002B runner. See M2_NATURAL_LUNAR_INTENT.md. |
| LUN-002B | Codex | One reviewed recurrence across both Pakshas | Migration 0015 and 50 focused offline tests complete. Disposable PG17 acceptance pending. See M2_MULTI_PAKSHA_CHECKPOINT.md. |
| CAL-002B | Codex | Offline evidence-bound lunar candidate preparation | Projector adapter and exact coverage contract complete. Real qualification and admission remain open. See CAL002A_CHECKPOINT.md. |
| CAL-003A / B | Codex | Controlled qualification and exact profile publication | Disposable PG17 passed at 8f120ad. Real evidence and publication review pending. See CAL003A_CONTROLLED_ADMISSION.md. |
| SEC-002A / B | OpenCode, Codex | Lunar authority hardening | PR #25 integrated in draft PR #23. Three disposable PG17 modes passed at bfac54a through migration 0018, including both races and grant immutability. Qualified restore remains blocked. See HANDOFF.md. |
| CAL-004A | Codex | Real pinned astronomy rehearsal | Five research candidates reproduced. Exact direct qualification remains open. See CAL004A_ASTRONOMICAL_REHEARSAL.md. |
| CAL-004B | Codex | Independent Delhi forecast inventory | One offline direct qualification for 17 January 2027 Shukla Navami. Publication review and broader evidence remain open. See CAL004B_INDEPENDENT_INVENTORY.md. |
| CAL-005A | Codex | Generic independent inventory | 30 ordinary Delhi monthly rules qualified offline for 1 Jan through 7 Mar 2027; 15 compatible pairs. Wider coverage and publication remain open. See CAL005A_GENERIC_INVENTORY.md. |
| REC-OVERNIGHT-001 | Codex | Durable journal, transactional binding and restore fence | Migrations 0019–0022 passed scoped native checks. End-to-end receipt reconciliation and reviewed activation remain gated. See REC_OVERNIGHT_CHECKPOINT.md. |
| REC-OVERNIGHT-002 | Codex | Native receipt recovery, reviewed activation and upgrade | Journey and populated upgrade passed at 8157c2e. Draft PR #27 review and production custody remain gated. See REC_OVERNIGHT_COMPLETION.md. |
| INT-005 | Codex | Recovery review, runtime custody and integration candidate | Migration 0026 journey passed at 40cc2e6 and populated upgrade at 1bbf262. Candidate is in draft PR #27. Production custody, fresh-cluster restore, and separate integration review remain gated. See INT005_RECOVERY_READINESS.md. |
| M2-EXIT | Coordinator | Source disposition, festival gaps, local intent/preferences, operational and owner gates | Open; consolidated release gate register in M2_REMAINING_GATES.md. |

Current OC-001 closeout: finish independent no-reference checks, explicit coverage/dispositions, manifest linkage, bounded parsing, atomic result writing; rerun only invalidated focused tests; finalize supported/withheld scope; commit and push draft PR. No live DB, messaging, Docker, application model calls or deployment. No concurrent editing of its checkout.

Before/after significant tasks record actual available five-hour/weekly/monthly meters where available, model, task duration, accepted output and blockers. Do not infer exact cross-provider token equivalence from percentages. Checkpoint before quota exhaustion. Use GitHub handoffs rather than large pasted logs where possible.
