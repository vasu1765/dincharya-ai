# M2 outstanding functional backlog

**M2 is accepted (D28), so P0 is closed.** Items below are carried forward to the milestone in their last column. The "Blocks M2 exit" column is history.

Documentation only. This file lists the open functional work and decisions left after [FINAL-01](FINAL-01.md),
in priority order. Status per requirement is in the [reconciliation](M2-REQUIREMENTS-RECONCILIATION.md).
Nothing here authorizes execution, publication or a change to personal data.

Priority key: **P0** blocks M2 exit. **P1** needs an owner decision, or is mandatory under separate authority.
**P2** is deferred functional work. **P3** is documentation or traceability hygiene.
"Proposed milestone" is a planning suggestion against the [commercial roadmap](../COMMERCIAL_MVP_ROADMAP.md), not a decision.

## P0: closed with M2 acceptance (OD-22)

| ID | Item | Source | Severity | Blocks M2 exit | Proposed milestone |
| --- | --- | --- | --- | --- | --- |
| BL-01 | **Completed.** Attempt 3 installed the prepared runtime copy, bootstrapped and sealed it. Keep the existing pins. | [FINAL-02](FINAL-02-VM.md) | High | Resolved | M2 |
| BL-02 | **Accepted.** PAN-07: all four future-date cases pass in the emulated guest at `87f7a98`. KVM is retired. | [FINAL-05](FINAL-05.md) | High | Resolved | M2 |
| BL-03 | L3 step 1: candidate and disposition delta frozen at [R](FINAL-03.md). Check runtime configuration, migration order, annual inventory custody and the rollback point. Rehearse migration and verified restore on an isolated copy. | [FINAL-01 L3 plan](FINAL-01.md#level-3-attended-plan), [operational release](../M2_OPERATIONAL_RELEASE.md) | High | Yes | M2 |
| BL-04 | L3 step 2: one intended personal delivery with receipt, slot, attempt and journal outcome. Check duplicate suppression and the inspection path for uncertain delivery (REM-08, OPS-01, OPS-02). | FINAL-01 L3 plan | High | Yes | M2 |
| BL-05 | L3 step 3: actual attended 03:30 maintenance (OPS-03), daily backup with restore verification (OPS-04), recovery and journal continuity (OPS-05), signed-window expiry that fences delivery (OPS-06). Close with STOP and an inventory readback. | FINAL-01 L3 plan | High | Yes | M2 |
| BL-06 | L3 step 4: owner Level 3 disposition, outstanding defects, rollback state, OPS-07 waiver record and owner acceptance of the integrated release. | FINAL-01 L3 plan, OD-19, OD-22 | High | Yes | M2 |
| BL-07 | Release tooling first contact with real PostgreSQL (`capture`, A4, `migrate`, `verify-restore`, `custody`, publication). A defect costs an attempt, not data. Absorbed by BL-03. | TD-11 at `539712a` | Medium | Yes, through BL-03 | M2 |
| BL-08 | **Tooling closed, execution open** ([FINAL-04](FINAL-04.md)). The installed record confirms e0035_09. Bring the personal database up to the 56-migration chain. According to the owner report, CP3 on 11 December applied 0033, e0034 and e0035. None of the documents read records a personal application of e0036 (Gregorian) or e0037 (lunar profile windows). The owner-confirmed seven rows and release manifest passed at R. | TD-15, TD-17, [FINAL-01](FINAL-01.md), operational evidence at `539712a` | Medium | Yes, through BL-03 | M2 |

## P1: owner decisions and mandatory publication

| ID | Item | Source | Severity | Blocks M2 exit | Proposed milestone |
| --- | --- | --- | --- | --- | --- |
| BL-10 | **Decided (D28): keep.** **C-4 policy.** A yearly rule with an explicit Gregorian month and day and a festival-named title currently creates a civil draft for that date. The owner should decide whether to keep this. A test pins the current behaviour. | [Matrix](../M2_L1_L2_REQUIREMENTS_MATRIX.md#owner-decision-pending), [C handoff](../evidence/l1l2/C-handoff.md), FINAL-01 "Real-case traceability" | Medium | Not listed as a gate. Recommend recording the decision at BL-06. | M2 decision. Any change in M3 shared parsing |
| BL-11 | **Decided (D28): keep on hold, no resend.** **Worker recorder exceptions.** The worker quarantines both a pre-request exception and a post-request exception with unknown delivery. Neither gets a positive receipt. Authenticated pre-send rejection with safe retry is outside the current candidate. | [Remaining gates](../M2_REMAINING_GATES.md) | Medium | Owner disposition needed. Recommend recording it at BL-06. | M2 decision. Any retry design in M5 reliability |
| BL-12 | **Decided (D27): a separately approved release step, not an exit condition.** PAN-04, PAN-07, PAN-09, PAN-10, SCH-07 and PAN-15 are mandatory (class I). FINAL-01 places them under separate release authority. The owner should confirm one of two exit conditions: real publication with a sanitized receipt, or the reviewed procedure with publication as a release-time step. | [Reconciliation D1, D11](M2-REQUIREMENTS-RECONCILIATION.md#discrepancies) | High | Depends on the owner answer | M2 |
| BL-13 | **Published and usable through 31 December 2027**, by a read-only check on 26 December. Only the owner's PAN-15 check in Telegram is left. [Record and steps](LUNAR-PUBLICATION.md). Original item: real lunar publication for the 2027 Delhi window: 60 rules, 544 selected and 48 withheld dates in the `4e4c60b` forecast. Then confirm recurrence on real rules and re-run the original PAN-15 Ekadashi requests. | [Register at `539712a`](https://github.com/vasu1765/dincharya-ai/blob/539712aa0fc1750beeda44e00ea0f15492d2cf2e/docs/governance/M2_FEEDBACK_REGISTER.md) | High | Per BL-12 | M2 release |
| BL-14 | **Done on `development/shared-ux-01`.** **PAN-13 sunrise and sunset in lookup replies.** Non-blocking unless the owner changes scope. Acceptance text exists in the register. | Register follow-ups | Low | No | M3 shared UX polish, or a separately approved M2 point release |
| BL-16 | **Repaired (owner decision: retain and repair).** `scripts/daily-restore.sh` created 8 of the 12 database roles, so a current-schema restore stopped at `role "personal_journal_attestor" does not exist`, and its bare fence would then meet G7. It now reads the role list from the reviewed `restore-rem01-rollback.py` `ROLES` (one source, no duplicate list). It fences through `e0034_restore.fence_with_validation` bound to the archive digest, with clean pre- and post-fence validation, and keeps the historical fence only for a pre-e0034 archive. Covered by `tests/test_daily_restore.py` and the disposable `L3-DAILY-RESTORE` rehearsal. Release manifest entry refreshed. Codex review: CHANGES-REQUIRED at `479f7b2` (probe failure handling, target cleanup), fixed in `9ec8ce5`, then ACCEPT. | L3 rehearsal, 25 Dec 2026 (`docs/engineering/L3-OPERATIONAL-ACCEPTANCE.md`) | Medium | No | M2 release housekeeping |
| BL-17 | **Journal recovery after a WSL restart.** WSL can give the disk another device number, which the signed journal manifest records. Revision `4193236` then refuses the unchanged journal. The successor replays and authenticates the whole history on start, only if the trusted head matches and the device number is the only difference, then records the new number. | `tests/test_journal_restart.py` kills a worker and remounts for real; [upgrade session](M2-UPGRADE-SESSION.md) | High | Owner, 26 December: fix before M2 closes. **Installed** at `902282c` on 26 December by the [code-only session](M2-UPGRADE-SESSION.md#code-only-session-bl-17) | M2 |
| BL-15 | **Rolling coverage refresh.** Automatic forecast refresh beyond the published window is not in M2 (PAN-10). Coverage will run out without a refresh procedure. Due by 2 November 2027; [outline](LUNAR-PUBLICATION.md#bl-15-outline-before-the-calendar-runs-out). | Register PAN-10 | Medium | No | M5 reliability |
| BL-18 | **Update numbers after an idle week.** Telegram may choose a random update number after a week without updates. If it is below the saved cursor, the runtime would not see new messages. Not observed: the bot was idle for 14 days and the next update arrived at the cursor. | [Bot API, Update](https://core.telegram.org/bots/api#update), 26 December check | Low | No | M5 reliability |
| BL-19 | **Weekly approval renewal.** The cutover and migration 0030 accept only seven-day approvals, so regular operation needs a renewal every week. `personal-operate.py renew` makes that one command with one approval. A longer or self-renewing approval needs a database change. | [M2 exit](M2-EXIT.md#regular-operation) | Medium | No | Owner decision, with the next migration. See the note below this table |

**BL-19, a longer approval.** Recommended: allow exactly 7 or 35 days, together with the next migration, not on its own. 35 days fits a monthly habit; 28 does not.

- **Limits today:** `dincharya/planned_cutover.py` (`plan_bytes`) and `beta.review_cutover` in migration 0030. Nothing else in the runtime limits the
  length: `Approval.read`, `journal_live_gate` and the cutover tables only compare start and end.
- **Migration:** a new file with `CREATE OR REPLACE` of `beta.review_cutover` and the one changed condition. No table or data changes; grants stay. 0030 is not edited.
- **Also change:** `WEEK` and texts in `scripts/upgrade-session.py`; the migration chain in `scripts/rehearse-release-migration.py`; texts in
  `scripts/personal-operate.py`; `docs/daily-release.sha256`; checks in `tools/l2test/l3attended.py`, `l3.py` and `stage.py`,
  `tools/uat/isolated/native_worker.py`, `tests/native_planned_cutover.py` and `tests/test_l3test.py`.
- **Not affected:** lunar publication grants (at most 24 hours), delivery leases, and the nightly journal check (24 hours).
- **Risks:** a forgotten bot runs up to five weeks; `disable` still stops it at once. The weekly renewal is also the only regular restore test, so it
  would become monthly. Installing it needs a full migration session, not the code-only one.

## P2: deferred functional work

| ID | Item | Source | Severity | Blocks M2 exit | Proposed milestone |
| --- | --- | --- | --- | --- | --- |
| BL-20 | Broader natural language: NLP-01, NLP-02, NLP-07, REM-06, PREF-02 (DW-NLP-01). | Register class D | Medium | No | M4 |
| BL-21 | Hindi and Hinglish beyond settings and buttons: NLP-04, NLP-05, TD-06. | Register class D | Medium | No | M4 |
| BL-22 | 188 deferred UAT observations: 106 language, 26 multilingual, 34 intelligence, 22 usability. Not unique defects. | [Operational evidence at `539712a`](https://github.com/vasu1765/dincharya-ai/blob/539712aa0fc1750beeda44e00ea0f15492d2cf2e/docs/governance/M2_OPERATIONAL_EVIDENCE.md) | Medium | No | M4 corpus triage |
| BL-23 | **Done on `development/shared-ux-01`.** Presentation: UX-03, UX-04 (inline clarification options), UX-06, UX-07, UX-08, UX-09, SCH-02, SCH-09, PAN-08, PREF-05. | Register class D | Low to medium | No | M3 shared Telegram UX (reusable by Adhyayan) |
| BL-24 | Guided onboarding: PREF-04. | Register class D | Low | No | M5/M6 |
| BL-25 | **TD-01, TD-02, TD-05 and TD-14 done on `development/shared-ux-01`; TD-03 and TD-04 open.** Approval-text debt: duplicate `/held` prompt (TD-01). Generic one-off offset reason (TD-02). Titles containing `or` or declined words need rewording (TD-03, TD-04). Replacement preview lists the replaced rule as a clash (TD-05). Silent stale-callback denial (TD-14). | TD list at `539712a` | Low | No | M3 shared UX |
| BL-26 | Defence in depth: lunar SQL approval functions do not re-check calendar eligibility (TD-07). Needs owner approval for the SQL change. | TD-07 | Low | No | M5 trust |
| BL-27 | Publication recovery: no automated recovery for a pending publication without a marker, or for an expired unpublished grant (TD-08). | TD-08 | Low | No | M5 |
| BL-28 | Observance and festival automation, Mahadvadashi, Parana/Hari Vasara, unsupported Kshaya. | OD-06, [owner exit decisions](../M2_OWNER_EXIT_DECISIONS.md) | n/a | No | Unscheduled; needs a new owner scope decision |

## P3: documentation and traceability

| ID | Item | Source | Blocks M2 exit | Proposed milestone |
| --- | --- | --- | --- | --- |
| BL-30 | Correct stale matrix text: SCH-05 pending note and "(candidate E2)" tags (D4), legacy `CIV-WORKER` name (D5). | Reconciliation | No | M2 |
| BL-31 | Mark the "M2 engineering complete" statements in the commercial roadmap and remaining-gates file as superseded by OD-21/22/23 (D7). Also mark the stale ROADMAP OD-22 section (D8). | Reconciliation | No | M2 |
| BL-32 | Optional: add L2 journeys for NLP-08, NLP-09/UX-10 (`/abort`), REM-02 and UX-01, which currently rest on historical evidence only (D6). | Reconciliation | No | M3 regression suite |

## Top items blocking M2 exit

1. BL-02: accepted.
2. BL-03 to BL-06: the attended Level 3 sequence and owner acceptance under OD-22.
3. BL-12: decided. Publication is a release step and BL-13 is off the critical path.
