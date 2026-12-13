# Milestone acceptance

Purpose: what "accepted" means, the M2 exit gates and their state, and the standard every future milestone must meet.

Sources: [M2_REMAINING_GATES](../M2_REMAINING_GATES.md), [M2_OWNER_EXIT_DECISIONS](../M2_OWNER_EXIT_DECISIONS.md), [M2_COMPLETION_READINESS](../M2_COMPLETION_READINESS.md), [M2_OPERATIONAL_RELEASE](../M2_OPERATIONAL_RELEASE.md), [COMMERCIAL_MVP_ROADMAP](../COMMERCIAL_MVP_ROADMAP.md), [SOURCE_PRECEDENCE](SOURCE_PRECEDENCE.md).

## Acceptance standard (all milestones)

A capability is **accepted** only when all of the following hold:

1. **Scope.** It is inside an owner-approved scope. Deferred items are listed explicitly, not left silent.
2. **Implementation.** It exists on a reviewed revision, and the evidence names that SHA.
3. **Tests.** The authoritative offline gate passes ([TESTING](../engineering/TESTING.md)). Changed paths have regression tests, red before the fix and green after where a defect was fixed.
4. **Evidence level.** The evidence level is stated ([evidence levels](SOURCE_PRECEDENCE.md#evidence-levels)), and nothing is called operational without E5. *Proposed convention, pending owner adoption:* at least E3 for persistence and database behaviour, and E4 for anything that migrates or restores personal data. This matches how the M2 gates were actually run.
5. **Independent review.** Risk-based independent engineering review of critical changes, with findings fixed or recorded as accepted debt.
6. **Owner decision.** The owner records the acceptance. Reviews and tests are evidence only.
7. **Documentation.** Canonical docs are updated: functional spec, traceability, register, status and changelog.

Evidence is valid only within its recorded scope and revision. A later change to a covered path requires changed-path validation.

## Current evidence overlay (13 December)

[Operational evidence](M2_OPERATIONAL_EVIDENCE.md) records reported E4 rehearsal/restore and partial E5 live observations, including migration, router attachment, activation and first attended maintenance. The table below preserves the pre-release gate baseline. PR #47 civil smoke passed; PR #49 dbea057 native civil invocation 3 met all 14 expectations (12 pass, expected unsupported Gregorian monthly, expected clarification). OD-21 makes extended Gregorian recurrence mandatory; unsupported monthly is historical evidence, not final M2 acceptance. OD-20 allows three automatic engineering remediation cycles and risk-based review; existing exact native approvals remain mandatory until separately adopted replacement. OD-19 closes the seven-day attended observation by owner waiver; it does not certify unobserved uptime. Remaining items include isolated functional UAT, actual delivery/duplicates, exact CP6 publication receipt, parser correctness, reliable maintenance and runtime, and appropriate deployment evidence including expiry enforcement. Final M2 owner acceptance is not recorded. Do not count rejected Gate B or automation candidates as accepted functionality.

## Mandatory M2 testing gates (OD-22)

All three levels in the [canonical testing strategy](../engineering/THREE_LEVEL_TESTING.md) are required on the integrated release lineage, with appropriate changed-path revalidation.

| Testing level | Mandatory acceptance | Current disposition |
| --- | --- | --- |
| Level 1 | Complete isolated approved functional scope: Gregorian extension, lunar qualification, worker delivery, safety and regression cases | Partial: PR #49 existing civil scope accepted; PR #50 authorized but result pending; worker/lunar pending |
| Level 2 | Dedicated test-only Telegram identity and database; automated real transport journeys, actual reminder delivery, receipt correlation, failure handling and cleanup | Pending; Gate B rejected/parked |
| Level 3 | Actual authorized personal deployment verification, backup/restore, maintenance, persistent startup/recovery, delivery, authority/STOP and CP6 evidence | Partial; automatic reliability pending |

No mandatory case may be silently deferred. OD-19 waives elapsed seven-day observation only; it does not waive Level 3. Testing levels are not evidence levels. All real executions remain separately authorized. 

## M2 (Dincharya) exit gates

The M2 scope was revised by the owner on 3 December 2026 ([M2_OWNER_EXIT_DECISIONS](../M2_OWNER_EXIT_DECISIONS.md), [M2_CALENDAR_ALGORITHM_POLICY](../M2_CALENDAR_ALGORITHM_POLICY.md)). Under that scope:

| Gate | State at base `b7bc839` | Evidence | Remaining |
| --- | --- | --- | --- |
| P0 development baseline and reproducible integration | Accepted | Integrated release line; manifests | Promote to `main` after release |
| P1/2E acknowledgement, retries, receipts, duplicate suppression | Accepted in isolated acceptance (E3) | Native fake-transport evidence | **Live delivery and duplicate acceptance (REM-08, OPS-01, OPS-02)** |
| 2C pinned execution and migration infrastructure, signed relay | Accepted in isolated scope (E3) | Inactive render qualified | Relay promotion: Phase B stage 7 |
| P2/2D authenticated civil scheduling | Accepted in isolated acceptance (E3) | Unified 972/972; native attempt 3 | Live journeys |
| P3/2E restart, recovery, activation | Accepted in isolated acceptance (E3) | Fresh and populated PG17; encrypted restore | E4 Phase A, then Phase B |
| P4/2B source adoption and relay lineage | Owner adoption recorded | 72-entry disposition; re-adoption record (`docs/m2-release-readoption.json`) | — |
| P5/2F historical Panchang read path | Accepted within scoped evidence | Historical fixtures | — |
| P5/2F generic lunar persistence and approval | Accepted in isolated acceptance (E3) | Unified lunar capability | Real publication: Phase B stage 6 |
| P5/2F ordinary monthly and annual calculation, Adhika | Accepted in bounded algorithm tests (E2) | Algorithm policy holdouts | — |
| P5/2F Kshaya and religious observance | **Deferred by owner** outside M2 | — | Future milestone, not yet numbered |
| P6/2G–2H local operations (backup fence, checkpoint, encrypted restore) | Accepted in synthetic native scope (E3) | OPS-003 evidence | Scheduled/automatic operation is not implemented ([LIMITATIONS](../product/LIMITATIONS.md)) |
| P6 personal operational readiness and activation | **Pending attended acceptance and owner authorization** | — | Phase A, Phase B, live acceptance |
| Local intents, Telegram UX, preferences | Accepted in isolated acceptance (E3, partly E2) | Register R items | NLP enhancements deferred (DW-NLP-01) |
| 67-item feedback register | All items classified. The open mandatory items are operational. | [M2_FEEDBACK_REGISTER](M2_FEEDBACK_REGISTER.md) | REM-08, OPS-01–07 |

**M2 exit** requires: Phase A pass (E4), Phase B acceptance evidence (E5 for the release revision, with seven-day elapsed observation explicitly waived by OD-19), remaining REM-08 and OPS-01–07 correctness evidence and functional acceptance including OD-21 generic Gregorian recurrence, completion of all three OD-22 testing levels, then a recorded owner exit decision. Until then M3 implementation is not authorized ([M2_OWNER_EXIT_DECISIONS](../M2_OWNER_EXIT_DECISIONS.md), "Remaining acceptance").

## Future milestone gates

Exit criteria for M3–M10 are defined only in [COMMERCIAL_MVP_ROADMAP](../COMMERCIAL_MVP_ROADMAP.md) and summarised in [ROADMAP](../product/ROADMAP.md). The detailed M3 schema and acceptance plan is to be prepared after M2. No additional criteria are invented here.
