# M2 requirements reconciliation

**Update, 26 December 2026.** Level 3 passed at `902282c`. Current totals across all 70 rows: **ACCEPTED 43, DEFERRED 24, ACCEPTED WITH LIMITATION 3** (OPS-03,
OPS-06 and OPS-07). The owner accepted M2 on that basis (D28). The [M2 exit page](M2-EXIT.md) holds the evidence. The counts and discrepancies below describe the state at `26781d8`.
Against that state, REM-08, OPS-01, OPS-02, OPS-04, OPS-05 and PAN-07 moved to ACCEPTED. PAN-04, PAN-09, PAN-10, PAN-15 and SCH-07 moved to DEFERRED
under D27, because further lunar publication is a separate release step.

Documentation only. This file records where each Milestone 2 requirement stands against the
[FINAL-01 acceptance ledger](FINAL-01.md) at `26781d8`. It changes no disposition and authorizes nothing.
Personal operation stays under STOP.

Sources read:

- [FINAL-01](FINAL-01.md), [grant and consumption ledger](FINAL-01-GRANTS.md), [VM procedure](FINAL-01-VM.md),
  [worker scope](FINAL-01-WORKER.md) and the [Telegram review](reviews/FINAL-01-TELEGRAM.md).
- [Machine-readable native outcomes](../evidence/l1l2/native/FINAL-01-results.json) and the
  [OD-27 worker readback](../evidence/l1l2/native/OD27-readback.json).
- [Requirements matrix](../M2_L1_L2_REQUIREMENTS_MATRIX.md) on this branch.
- [Canonical feedback register at `539712a`](https://github.com/vasu1765/dincharya-ai/blob/539712aa0fc1750beeda44e00ea0f15492d2cf2e/docs/governance/M2_FEEDBACK_REGISTER.md),
  its decision log and technical debt list. These are not on this branch. They were read from GitHub at that pinned commit.
- [L2 live qualification](PERSONAL-L2R-LIVE-QUALIFICATION.md), [QUALIFICATION](../QUALIFICATION.md),
  [remaining gates](../M2_REMAINING_GATES.md), [owner exit decisions](../M2_OWNER_EXIT_DECISIONS.md).

## Status vocabulary

| Status | Meaning |
| --- | --- |
| ACCEPTED | Closed within recorded scope. The evidence cell names the run or commit. Accepted synthetic evidence is not live operation. |
| OPEN-VM | Needs the disposable KVM future-date clock qualification and the positive in-horizon Adhika journey. Work in progress. |
| OPEN-L3 | Needs owner-attended Level 3 operation on the personal deployment, as set out in the [FINAL-01 L3 plan](FINAL-01.md#level-3-attended-plan). |
| PUBLICATION-GATED | Synthetic boundary passed. Closing it needs a reviewed real calendar publication and evidence on real rules, under separate release authority. |
| DEFERRED | Deferred by an owner decision. Does not block M2 exit. |
| ACCEPTED WITH LIMITATION | The owner accepted M2 without this observation, or waived it (D28). |

Case abbreviations: **S03** means the frozen successor at `bcad599`, run under FINAL-01 (civil 22, lunar 13).
**L2** means the D26 Telegram journeys: 18 live and 23 local at `0e120a6`, plus the focused callback replays at `c1dc089`
(4/4 local, 3/3 live). **Hist** means the evidence column of the canonical register at `539712a`.

## Count reconciliation

FINAL-01 states: "36 historically resolved items, 18 deferrals, five publication gates and eight operational rows".

| Register class | Canonical register `539712a` | Matrix on this branch | FINAL-01 statement | Status assigned here |
| --- | --- | --- | --- | --- |
| R resolved | 36 | 36 | 36 | 36 ACCEPTED |
| I publication-gated | 5 | 5 | 5 | 4 PUBLICATION-GATED + 1 OPEN-VM (PAN-07, also publication-gated) |
| M operational | 8 | 8 | 8 | 8 OPEN-L3 |
| D deferred | 18 | 18 | 18 | 18 DEFERRED |
| **Original total** | **67** | **67** | 67 | 67 |
| Follow-ups PAN-13..15 | 3 (outside the 67) | 3 | Named separately | PAN-13 DEFERRED, PAN-14 ACCEPTED, PAN-15 PUBLICATION-GATED |

All three sources agree on the original totals. Status totals across all 70 rows: **ACCEPTED 37, OPEN-VM 1,
PUBLICATION-GATED 5 (6 counting PAN-07), OPEN-L3 8, DEFERRED 19.** The differences in framing are listed under
[Discrepancies](#discrepancies).

## Acceptance boundaries

| Boundary | Status | Evidence | What closes it |
| --- | --- | --- | --- |
| Civil L1 | ACCEPTED | S03 civil 22/22: 21 pass and CIV-CLARIFY as expected. Earlier G2 at `ed534b5` also met 22. [Results](../evidence/l1l2/native/FINAL-01-results.json) | Closed for these 22 cases. |
| Lunar L1 | ACCEPTED (synthetic) | S03 lunar 13/13 at `bcad599`. Scoped cleanup. [Successor 03 acceptance](../evidence/l1l2/LUNAR-SUCCESSOR-03-ACCEPTANCE.md) | Closed at the synthetic layer. Positive Adhika and publication are tracked below. |
| Worker L1 | ACCEPTED (synthetic transport) | OD-27 G4 retry 6/6, G5 3/3, G6 3/3 at `ed534b5`. Restart 4/4 at `c1dc089`. Amended expiry 3/3 at `496fabe`, after the initial expiry attempt failed with DatabaseError. [Worker scope](FINAL-01-WORKER.md) | Closed for synthetic recovery profiles. Personal restore authority is separate. |
| PAN-07 Adhika | ACCEPTED | 4/4 in the emulated guest at `87f7a98`. KVM is retired. [FINAL-05](FINAL-05.md) | Closed under D27. |
| L2 Telegram | ACCEPTED (dedicated test identities) | 18/18 live and 23/23 local at `0e120a6`. Delayed-error correction: 4/4 local and 3/3 live at `c1dc089`. [Telegram review](reviews/FINAL-01-TELEGRAM.md) | Closed for test identities. Personal delivery is an L3 item (REM-08, OPS-01/02). |
| Real lunar operation | DEFERRED (D27) | Synthetic publication and refusal cases in S03. The CP6 publication receipt was never supplied to documentation ([operational evidence at `539712a`](https://github.com/vasu1765/dincharya-ai/blob/539712aa0fc1750beeda44e00ea0f15492d2cf2e/docs/governance/M2_OPERATIONAL_EVIDENCE.md)). | Reviewed real inventory and publication under separate authority, with a sanitized receipt (counts, horizon, outcome). |
| Level 3 | ACCEPTED steps A0 to A8 | Passed at `902282c` on 26 December. [M2 exit](M2-EXIT.md#evidence). | Accepted (D28). |

## Register rows

| ID | Requirement (priority) | Class | Status | Evidence | What closes it |
| --- | --- | --- | --- | --- | --- |
| NLP-01 | Conversational phrasing (H) | D | DEFERRED | E0. DW-NLP-01. PR #35 parked. | M4 intelligence scope |
| NLP-02 | Typed routing across parsers (H) | D | DEFERRED | E0. DW-NLP-01 | M4 |
| NLP-03 | Unrelated request supersedes clarification (C) | R | ACCEPTED | E3. Hist: `59448db`, `5d91881`, N1 runs 5 and 6. Covered by L2 journeys only; no current L1 case. | Closed |
| NLP-04 | Hindi bounded support (H) | D | DEFERRED | E2. Settings and buttons only | M4 |
| NLP-05 | Hinglish bounded support (H) | D | DEFERRED | E2. Labels stay in English (TD-06) | M4 |
| NLP-06 | Retain this-Tithi context (H) | R | ACCEPTED | E2. S03 LUN-HISTORICAL-ANNUAL, LUN-ANNUAL-BASIS pass | Closed |
| NLP-07 | Ask only missing fields (H) | D | DEFERRED | E0. DW-NLP-01 | M4 |
| NLP-08 | Regression-test bot syntax (H) | R | ACCEPTED | E2. `tests/test_m2_feedback_regressions.py`, `tests/test_help_surface.py`. No current L1 or L2 case. | Closed (historical only) |
| NLP-09 | Abort conversation, not schedule (H) | R | ACCEPTED | E3. Hist: N3 runs 5 and 6, `1956bc5`. No current L1 or L2 case. | Closed (historical only) |
| NLP-10 | Field-specific validation (H) | R | ACCEPTED | E2. S03 CIV-CLARIFY expected. `tests/test_unsupported_replies.py` | Closed |
| PAN-01 | Future date lookup failure (H) | R | ACCEPTED | E3. Fix `5488efe`. S03 LUN-HISTORICAL-ANNUAL, LUN-ANNUAL-BASIS | Closed |
| PAN-02 | Separate read and write qualification (H) | R | ACCEPTED | E2. S03 LUN-HISTORICAL-ANNUAL, LUN-NO-PUBLICATION | Closed |
| PAN-03 | Generic annual recurrence (H) | R | ACCEPTED | E2. S03 LUN-HISTORICAL-ANNUAL, LUN-ANNUAL-BASIS | Closed |
| PAN-04 | Reviewed annual profile publication (H) | I | DEFERRED | E3 synthetic. S03 LUN-NO-PUBLICATION, LUN-ANNUAL-BASIS, LUN-WITHDRAWN-PAIR. Publisher `scripts/publish-lunar-inventory.py` (`ad3077c`) | D27: separately approved lunar publication step |
| PAN-05 | Event instant vs sunrise, month, ordinal (H) | R | ACCEPTED | E2. S03 LUN-HISTORICAL-ANNUAL, LUN-ANNUAL-BASIS | Closed |
| PAN-06 | Delhi/timezone rejection (H) | R | ACCEPTED | E2. Fixes `5488efe`, `9778a03`. S03 lunar historical cases | Closed |
| PAN-07 | Qualified Adhika inventory (H) | I | ACCEPTED | E3 synthetic. S03 LUN-ADHIKA-BOUND (historical admission and refusal). Package B cases ADH-TS-BIND, ADH-TS-OUT-OF-HORIZON, ADH-TS-ORDINARY-MISMATCH, ADH-TS-POSITIVE not executed. OD-23 option B. The four ADH-TS cases passed 4/4 at `87f7a98` ([FINAL-05](FINAL-05.md)). | Closed under D27. Further publication is a separate release step |
| PAN-08 | Explain terminology (M) | D | DEFERRED | E0 | Later UX work |
| PAN-09 | Complete lunar recurrence confirmation (H) | I | DEFERRED | E3 synthetic. S03 LUN-PAN15-SINGLE, LUN-PAN15-PAIR, LUN-WITHHELD, LUN-WITHDRAWN-PAIR, LUN-LIFECYCLE. L2-LUNAR-SCHEDULE, L2-LUNAR-WITHHELD | D27: separately approved lunar publication step |
| PAN-10 | Rolling coverage beyond 15 March 2027 (H) | I | DEFERRED | E3 synthetic. S03 LUN-COVERAGE-GAP, LUN-PAN15-*, LUN-AMBIGUOUS. Hist: 2027 Delhi forecast `4e4c60b`, 544 selected, 48 withheld | D27: separately approved lunar publication step |
| PAN-11 | Ordinary/Adhika/both policies (H) | R | ACCEPTED | E2. S03 LUN-PAN15-*, LUN-ADHIKA-BOUND. Matrix also lists the unexecuted ADH-TS cases. | Closed (register rule: resolved rows are not reopened) |
| PAN-12 | Preferences reduce questions (H) | R | ACCEPTED | E3. S03 LUN-PAN15-SINGLE | Closed |
| SCH-01 | Point-event overlap warning (H) | R | ACCEPTED | E3. S03 CIV-CONFLICT, CIV-CONFLICT-APPROVAL, CIV-GREGORIAN-CONFLICT, LUN-CONFLICT-OVERRIDE. L2-CONFLICT-OVERRIDE | Closed (TD-05 advisory wording) |
| SCH-02 | Omit unspecified duration display (L) | D | DEFERRED | E0 | Later UX work |
| SCH-03 | Strict time/duration validation (H) | R | ACCEPTED | E3. S03 CIV-RANGE-OFFSETS, CIV-CLARIFY | Closed |
| SCH-04 | Natural durations and ranges (H) | R | ACCEPTED | E3. S03 CIV-RANGE-OFFSETS, CIV-RELATIVE-POINT, CIV-MODIFY-CANCEL | Closed |
| SCH-05 | Create/modify/cancel lifecycle (H) | R | ACCEPTED | E3. S03 civil lifecycle cases, LUN-LIFECYCLE, CIV-GREGORIAN-SKIP-INVALID and CIV-GREGORIAN-ORDINAL-WEEKDAY pass. L2-MODIFY-CANCEL, L2-PAUSE-RESUME | Closed (matrix text stale, see D4) |
| SCH-06 | New intent independent of stale context (C) | R | ACCEPTED | E3. As NLP-03. L2 only | Closed |
| SCH-07 | Recurrence confirmation (H) | I | DEFERRED | E3 synthetic. S03 CIV-CONFLICT-APPROVAL, CIV-GREGORIAN-INTERVAL, LUN-PAN15-PAIR, LUN-WITHHELD, LUN-CONFLICT-OVERRIDE | D27: separately approved lunar publication step |
| SCH-08 | Occupied blocks and clashes (M) | R | ACCEPTED | E3. S03 CIV-CONFLICT, CIV-GREGORIAN-CONFLICT. Hist N1 `duration_availability.sql` | Closed |
| SCH-09 | Complete confirmation summary (M) | D | DEFERRED | E0 | Later UX work |
| REM-01 | Multiple offsets across recurrence (H) | R | ACCEPTED | E3. S03 CIV-RANGE-OFFSETS, CIV-GREGORIAN-INTERVAL, CIV-GREGORIAN-SKIP-INVALID, CIV-GREGORIAN-ORDINAL-WEEKDAY, LUN-PAN15-PAIR | Closed |
| REM-02 | Correct offset errors (H) | R | ACCEPTED | E2. `796d8b3` (PR #37). No current L1 or L2 case | Closed (historical only, TD-02) |
| REM-03 | Valid suggested syntax (H) | R | ACCEPTED | E2. S03 accepted inputs. Printed hints covered historically | Closed |
| REM-04 | Silent policy in preview (M) | R | ACCEPTED | E3. S03 CIV-DAILY, CIV-RELATIVE-POINT | Closed |
| REM-05 | Advance and at-start wording (H) | R | ACCEPTED | E3. S03 CIV-RANGE-OFFSETS, CIV-GREGORIAN-INTERVAL | Closed |
| REM-06 | Conversational reminder edits (M) | D | DEFERRED | E0 | M4 |
| REM-07 | Defaults and explicit overrides (M) | R | ACCEPTED | E3. S03 LUN-PAN15-*, CIV-MODIFY-CANCEL. L2-PREFERENCE-OFFSETS | Closed |
| REM-08 | Actual delivery, receipt, duplicates (H) | M | ACCEPTED | E3. OD-27 worker cases, restart 4/4, expiry 3/3. L2-REMINDER-DELIVERY live: one tagged message, one sent slot, one matching journal outcome L3: Passed at `902282c` on 26 December. [M2 exit](M2-EXIT.md#evidence). | Closed |
| PREF-01 | Unset vs effective (M) | R | ACCEPTED | E3. S03 CIV-MODIFY-CANCEL, LUN-PAN15-SINGLE | Closed |
| PREF-02 | Natural preference changes (H) | D | DEFERRED | E0. DW-NLP-01 | M4 |
| PREF-03 | Reuse calendar preferences (H) | R | ACCEPTED | E3. S03 LUN-PAN15-* | Closed |
| PREF-04 | Guided onboarding (M) | D | DEFERRED | E0 | M5/M6 onboarding |
| PREF-05 | Explain settings (M) | D | DEFERRED | E0 | Later UX work |
| PREF-06 | Preview/approval/persistence/revision (H) | R | ACCEPTED | E3. S03 CIV-RANGE-OFFSETS, CIV-MODIFY-CANCEL, LUN-PAN15-PAIR | Closed |
| PREF-07 | Precedence and immutable snapshot (H) | R | ACCEPTED | E3. S03 CIV-MODIFY-CANCEL, LUN-PAN15-* | Closed |
| UX-01 | Help lists settings (M) | R | ACCEPTED | E2. `tests/test_help_surface.py`. No current L1 or L2 case | Closed (historical only) |
| UX-02 | Monthly lunar examples (M) | R | ACCEPTED | E2. S03 LUN-PAN15-* | Closed |
| UX-03 | Plain language (M) | D | DEFERRED | E0 | Later UX work |
| UX-04 | Inline clarification options (H) | D | DEFERRED | E0 | Later UX work |
| UX-05 | Targeted errors (H) | R | ACCEPTED | E2. S03 CIV-CLARIFY, LUN-NO-PUBLICATION | Closed |
| UX-06 | Concise agenda (L) | D | DEFERRED | E0 | Later UX work |
| UX-07 | Readable recurrence (M) | D | DEFERRED | E0 | Later UX work |
| UX-08 | Full saved policy confirmation (H) | D | DEFERRED | E0 | Later UX work |
| UX-09 | Rule filtering (L) | D | DEFERRED | E0 | Later UX work |
| UX-10 | Reset distinct from cancel (H) | R | ACCEPTED | E3. As NLP-09. No current L1 or L2 case | Closed (historical only) |
| SEC-01 | Durable approval audit | R | ACCEPTED | E3. S03 CIV-CALLBACKS, CIV-STALE-APPROVAL, CIV-GREGORIAN-EXCEPTIONS, LUN-PAN15-PAIR, LUN-CONFLICT-OVERRIDE | Closed |
| SEC-02 | Unauthorized mutation negatives | R | ACCEPTED | E3. S03 CIV-MODIFY-CANCEL, CIV-CALLBACKS, CIV-GREGORIAN-EXCEPTIONS, LUN-PAN15-PAIR. L2-FOREIGN-ACTOR (local) | Closed |
| SEC-03 | Stale/replay safeguards | R | ACCEPTED | E3. S03 CIV-CALLBACKS, CIV-STALE-APPROVAL, LUN-CONFLICT-OVERRIDE, LUN-LIFECYCLE. L2-DUPLICATE-CALLBACK, L2-STALE-CALLBACK | Closed |
| SEC-04 | Context isolation | R | ACCEPTED | E3. S03 CIV-CALLBACKS, LUN-PAN15-PAIR. Stale context covered historically | Closed |
| OPS-01 | Actual delivery | M | ACCEPTED | E3. As REM-08 L3: Passed at `902282c` on 26 December. [M2 exit](M2-EXIT.md#evidence). | Closed |
| OPS-02 | Duplicate prevention | M | ACCEPTED | E3. Restart: zero resend. Expiry: one transport call. L2-DUPLICATE-CALLBACK, L2-CRASH-BEFORE-SEND-RESTART L3: Passed at `902282c` on 26 December. [M2 exit](M2-EXIT.md#evidence). | Closed |
| OPS-03 | Actual attended 03:30 maintenance | M | ACCEPTED WITH LIMITATION | E2 test-clock rehearsal. One attended maintenance was owner-reported on 11 December. Attended runs on 11 and 26 December, not at 03:30. | D28. See [M2 exit](M2-EXIT.md#owner-decisions) |
| OPS-04 | Backup continuity | M | ACCEPTED | E3 synthetic. CP4 E4 scoped restore (owner report) L3: Passed at `902282c` on 26 December. [M2 exit](M2-EXIT.md#evidence). | Closed |
| OPS-05 | Availability/recovery | M | ACCEPTED | E3 synthetic. Restart 4/4 L3: Passed at `902282c` on 26 December. [M2 exit](M2-EXIT.md#evidence). | Closed |
| OPS-06 | Expiry | M | ACCEPTED WITH LIMITATION | E2. The synthetic worker expiry covers a database lease, not the signed activation window (D9). | D28. See [M2 exit](M2-EXIT.md#owner-decisions) |
| OPS-07 | Observed seven-day acceptance | M | ACCEPTED WITH LIMITATION | E0. OD-19 waived the elapsed observation only. | D28. See [M2 exit](M2-EXIT.md#owner-decisions) |
| PAN-13 | Sunrise and sunset in lookup replies | follow-up | DEFERRED | E0. Non-blocking by register text | Owner scope choice ([backlog](M2-FUNCTIONAL-BACKLOG.md)) |
| PAN-14 | Annual search past an elapsed occurrence | follow-up | ACCEPTED | E3. PR #51. S03 LUN-HISTORICAL-ANNUAL, LUN-ANNUAL-BASIS | Closed |
| PAN-15 | Single and paired monthly lunar coverage | follow-up | DEFERRED | E3 synthetic. S03 LUN-NO-PUBLICATION, LUN-COVERAGE-GAP, LUN-PAN15-SINGLE, LUN-PAN15-PAIR, LUN-AMBIGUOUS, LUN-WITHDRAWN-PAIR | D27: separately approved lunar publication step |

## Open items outside the register counts

| Item | Status | Source | What closes it |
| --- | --- | --- | --- |
| C-4: explicit Gregorian date with a festival-named title | Owner policy decision pending. Current civil routing is pinned by `test_festival_named_gregorian_yearly_rule_preserves_existing_behavior`. | [Matrix](../M2_L1_L2_REQUIREMENTS_MATRIX.md#owner-decision-pending), [C handoff](../evidence/l1l2/C-handoff.md) | Owner keeps current behaviour, or a scoped change ships with tests |
| Package A worker recorder exceptions | Product limitation awaiting owner disposition | [Remaining gates](../M2_REMAINING_GATES.md) | Owner accepts the limitation, or a reviewed pre-send retry design |
| Accepted technical debt TD-01 to TD-17 | Accepted, not resolved. No target milestone | [Technical debt at `539712a`](https://github.com/vasu1765/dincharya-ai/blob/539712aa0fc1750beeda44e00ea0f15492d2cf2e/docs/governance/TECHNICAL_DEBT.md) | Per item. TD-11 and TD-17 bear directly on L3. TD-11: release tooling has not yet run against real PostgreSQL. TD-17: experimental migration promotion. The debt list predates the CP3 report that e0034 and e0035 were applied. |
| OD-06 owner deferrals: observance automation, Mahadvadashi, Parana/Hari Vasara, other festivals, unsupported Kshaya | DEFERRED | [Owner exit decisions](../M2_OWNER_EXIT_DECISIONS.md) | Future scope decision |
| 188 deferred UAT observations (106 language, 26 multilingual, 34 intelligence, 22 usability) | DEFERRED; observations, not register rows | Operational evidence at `539712a` | M4 corpus and triage |

## Discrepancies

These are recorded as found. Nothing has been rewritten to make the counts agree.

- **D1. Five or six publication gates.** "Five publication gates" counts only the original 67 (PAN-04, PAN-07, PAN-09,
  PAN-10, SCH-07). The FINAL-01 "Real lunar operation" row also lists PAN-15. Six items in total wait on real publication.
- **D2. PAN-07 has two gates.** It is counted among the five publication gates. It is also the only item needing the KVM
  future-date run. Neither the count nor the matrix disposition shows the VM gate. The FINAL-01 boundary table does.
- **D3. Eight operational rows include a waived observation.** OPS-07 is counted as M. OD-19 waived only the elapsed
  seven days, so the row can close only as an owner disposition record, not a runtime result. REM-08 sits in this count
  although it belongs to the REM family.
- **D4. Stale matrix text for SCH-05.** The matrix SCH-05 evidence cell still says native evidence for
  CIV-GREGORIAN-SKIP-INVALID and CIV-GREGORIAN-ORDINAL-WEEKDAY is pending, and tags both "(candidate E2)". Both passed in
  G2 and S03 ([results](../evidence/l1l2/native/FINAL-01-results.json)). The matrix's own introduction agrees they passed.
  Not corrected here, to keep this change limited to new files.
- **D5. Legacy worker case name.** The matrix cites `CIV-WORKER (legacy scope)` for REM-08 and OPS-01/02. The executed
  worker cases are WORKER-BIND, -MISSED, -DUE, -DUPLICATE, -CANCELLED-STALE, -INTERRUPTED, -PRE-SEND, -UNKNOWN,
  -RESTART and -EXPIRY.
- **D6. Some resolved rows are not re-exercised.** Five R rows have no case in the current L1 or L2 sets: NLP-08,
  NLP-09, REM-02, UX-01 and UX-10. Their acceptance rests on historical offline or N3 native evidence. NLP-03 and
  SCH-06 are covered by L2 only. REM-03 and UX-02 are covered by L1 only. This leaves a traceability gap. The counts are unaffected.
- **D7. "M2 engineering complete" statements.** [COMMERCIAL_MVP_ROADMAP](../COMMERCIAL_MVP_ROADMAP.md) and
  [M2_REMAINING_GATES](../M2_REMAINING_GATES.md) say M2 engineering is complete under the 3 December revised scope.
  Later decisions changed that: OD-21 (Gregorian recurrence), OD-22 (all three levels mandatory) and OD-23 (positive
  Adhika). FINAL-01 records HOLD with VM and L3 open. The earlier statements predate those decisions and are superseded.
- **D8. Stale ROADMAP section.** "OD-22 testing before Milestone 2 exit" in [ROADMAP](../ROADMAP.md) still names worker
  acceptance as outstanding. The FINAL-01 banner at the top of that file supersedes it.
- **D9. OPS-06 evidence differs in kind.** The amended worker expiry profile proves fencing after a database lease
  expires. OPS-06 is the signed activation-window expiry. The synthetic result is not credited to OPS-06.
- **D10. Canonical register is not on this branch.** The matrix links to `539712a`, which is not in the local object
  store. It was read from GitHub for this reconciliation. Its totals (R 36, I 5, M 8, D 18) match exactly.
- **D11. CP6 publication receipt.** The operational record at `539712a` says the final CP6 publication receipt was not
  available. No publication-gated item can close on that report.
- **D12. Owner dispositions outside the matrix.** C-4 and the Package A worker recorder exceptions both await owner
  decisions. Neither appears in the 67 or in the FINAL-01 counts.
