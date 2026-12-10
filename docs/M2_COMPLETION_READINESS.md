# M2 completion readiness

This record reconciles the canonical beta feedback register against `development/m2-complete-01`
(base `c3b2dbe`, the integrated head of `development/m2-integration-01`). The register is `docs/M2_BETA_FEEDBACK.md` on branch
`docs/m2-beta-parked-handoff`, 67 items, pin `101a861`. It uses the backlog matrix of 8 December 2026,
the exit matrix ([M2_REMAINING_GATES.md](M2_REMAINING_GATES.md)), the engineering record
([M2_CURRENT_STATUS.md](M2_CURRENT_STATUS.md)) and the unified acceptance ([M2_UNIFIED_ACCEPTANCE.md](M2_UNIFIED_ACCEPTANCE.md)).
It grants no execution, activation or release authority. Acer remains under STOP.

Classes:
- **R** resolved and verified. Accepted with native, independent or owner-scoped evidence.
- **I** implemented but awaiting verification. Offline tests only, or the native run or independent review is pending.
- **M** outstanding mandatory M2 requirement.
- **T** accepted technical debt.
- **D** deferred enhancement, including DW-NLP-01 and owner deferrals.

No resolved item is reopened.

## Disposition

| ID | Class | Evidence and remaining step |
| --- | --- | --- |
| SCH-01 | I | Civil preview discloses clashes and fails closed. Review cycles 1–2 corrected the overnight windows and the truncation guard (`9778a03`, `b40e63a`). Focused verification found a busy preceding day blocking a free slot; corrected in `670fdb6` (not re-verified). Awaits native run 1. A replacement match is advisory debt (see T). |
| SCH-02 | D | Cosmetic. |
| SCH-03 | R | Reproduced at `c3b2dbe`. Every invalid clock and duration already failed closed, but valid 1000–1440 minute durations were rejected by a three-digit cap. Fixed (`5488efe`), with 16 regressions locking the rejections. Independent review (Codex cycle 1) confirmed the 1–1440 bounds. Native run 5 confirms persistence. |
| SCH-04 | I | Implemented in migration 0011, with 41 offline tests. The PG17 `duration` runner is pending. |
| SCH-05 | R | Create, cancel, silent and two-offset flows are accepted (P2/2D). Modify, pause, resume and the conflict lifecycle are covered by the unified native suite, 972/972. |
| SCH-06 | I | Same as NLP-03. |
| SCH-07 | I | Repeat and skip review is native for invented lunar profiles. Recurrence confirmation on real rules awaits publication. |
| SCH-08 | I | Clash handling is native (unified). Availability reads returning points separately from blocks await the PG17 `duration` runner. |
| SCH-09 | D | Optional UX. |
| REM-01 | I | Two offsets are accepted and the nine-offset cap is enforced. Not a defect at the pin. Cross-recurrence consistency is part of the PG17 run. |
| REM-02 | R | Fixed (`796d8b3`) with a regression test. Independently reviewed (Codex cycle 1) with no finding. |
| REM-03 | R | The bot's anniversary hint, including `; Purnimanta; ordinary; review`, round-trips through the dispatcher. On the development route, `ordinary`/`adhika` is checked against the derived month instead of being misread as an offset (`5488efe`). Independently reviewed. |
| REM-04 | I | Silent schedules are accepted. The preview wording has not been separately verified. |
| REM-05 | R | Bounded wording: at the start, on time, when it starts, in advance, ahead, early (`5488efe`). `after` and unbounded wording stay rejected. Independently reviewed. Native run 5 confirms persisted offsets. |
| REM-06 | D | Conversational modification. |
| REM-07 | I | Precedence is implemented. The PG17 `preferences` runner is pending. |
| REM-08 | M (operational) | Actual delivery, receipt and duplicate acceptance (OPS-01, OPS-02). |
| PREF-01, PREF-03, PREF-06, PREF-07 | I | Migration 0013 resolver with offline coverage. The PG17 `preferences` runner is pending. |
| PREF-02 | D | Natural preference language (DW-NLP-01). |
| PREF-04, PREF-05 | D | Onboarding and explanations. |
| NLP-01, NLP-02, NLP-07 | D | DW-NLP-01. |
| NLP-03 | I | Fail-closed clarification (`1956bc5`). Review cycles 1–2 required rejecting two clocks, alternatives and negation in answers (`9778a03`, `b40e63a`). Focused verification found that `no automatic` selected the declined mode; corrected in `670fdb6` (not re-verified). Awaits native run 5. |
| NLP-04, NLP-05 | D | Bounded Hindi and Hinglish in settings and buttons. Scheduling text is English (DW-NLP-01). |
| NLP-06 | I | This-Tithi context is retained. The historical event basis is accepted (PAN-05). |
| NLP-08 | R | Every bot-generated syntax is regression-tested for round-trip: help examples, the contextual hint, the anniversary hint, the clock-question example and the development lunar example (`tests/test_m2_feedback_regressions.py`). Independently reviewed. |
| NLP-09 | I | `/abort` (`1956bc5`). The PG17 receipt path is pending. |
| NLP-10 | I | Curated field and reason replies (`tests/test_unsupported_replies.py`). Wider field-specific validation is deferred. |
| PAN-01 | I | Root cause: future-tense and `which` phrasings were outside the bounded vocabulary. The isolated calculation then reported them as "withheld"; the date itself (15 August 2027) computes normally. Fixed (`5488efe`). The signed-clock residual fix (`b40e63a`) was verified RESOLVED in the focused verification. |
| PAN-02, PAN-03, PAN-05, PAN-11 | R | Accepted in bounded algorithm and historical evidence under the owner algorithm policy. Generic lunar conflict handling is native (unified). |
| PAN-04, PAN-07 | I | Reviewed publication and the Adhika inventory are implemented. Real publication needs exact per-profile scientific and owner approval. |
| PAN-06 | R | Root cause: the civil recognizer rejected "in Delhi" in a two-sentence anniversary before the anniversary branch, which verifies Delhi itself. Event vocabulary also blocked a historical question. Fixed (`5488efe`). The affirmative-only bypass from cycle 1 (`9778a03`) was verified RESOLVED in cycle 2. |
| PAN-08 | D | Terminology. |
| PAN-09 | I | Same as SCH-07. |
| PAN-10 | I | Algorithm-qualified Delhi forecast inventory prepared for 16 March to 31 December 2027 (`4e4c60b`; [refresh procedure](M2_PANCHANG_FORECAST_REFRESH.md)). Awaits owner publication approval. |
| PAN-12 | I | Defaults apply. The PG17 `preferences` runner is pending. |
| UX-01, UX-02 | I | Help lists every routed command and its examples parse (`tests/test_help_surface.py`). |
| UX-03, UX-04, UX-06, UX-07, UX-08, UX-09 | D | Presentation enhancements. |
| UX-05 | I | Curated targeted errors. |
| UX-10 | I | Same as NLP-09. |
| SEC-01, SEC-02, SEC-03 | R | Journal-bound approval, skip and dismissal audit; foreign-owner (P0002) and origin (42501) negatives; stale, replay and archive validation. All native (unified 972/972 and REM-01). |
| SEC-04 | I | Context isolation is offline (`1956bc5`). Native is pending. |
| OPS-01 to OPS-07 | M (operational) | See the operational acceptance section below. |

Accepted technical debt (T):
- The duplicate `/held` prompt after redelivery.
- One-off offset failures collapse to a generic reason.
- The lunar answer guard rejects any `or`, so a literal title such as "Truth or Dare" needs rewording (focused
  verification: technical debt).
- A civil replacement preview may list the rule being replaced as a clash. It says so, and confirmation remains
  available. Exact exclusion needs a new overlap SQL lookup (Codex cycle 2: acceptable advisory debt for M2).
- Hinglish keeps the Settings, Confirm and Reject labels in English.
- The lunar SQL approval functions do not re-check calendar eligibility. The application layer enforces it.

Owner deferrals that remain outside M2: religious observance automation, Mahadvadashi, Parana/Hari Vasara and Kshaya.

Totals over the 67 register items:
- R: 14.
- I: 27.
- M: 8, all operational: REM-08 and OPS-01 to OPS-07. No mandatory development item remains open.
- D: 18.
- T: the `/held` prompt and the replacement clash wording, added on top of the register.

## Development completion status

| Step | State |
| --- | --- |
| Reproduction pack (SCH-03, REM-03, NLP-08, REM-05, PAN-01, PAN-06) | Completed. Red first, fixed confirmed defects only (`5488efe`). |
| PAN-10 forecast window | Prepared through 31 December 2027 (`4e4c60b`). Owner publication is pending. |
| Independent review of `1956bc5`, `796d8b3`, `2ef533e`–`5bc6e9d` and the new corrections | Codex gpt-6.2-sol, medium. Cycle 1: CHANGES REQUIRED, remediated in `9778a03`. Cycle 2: 4 resolved, 4 partial, corrected in `b40e63a`. PM-authorized focused verification of `b40e63a`: residuals 2 and 4 RESOLVED; 3 (`no automatic`) and 6 (busy preceding day blocking a free slot) not resolved. The reviewer's minimum corrections are applied in `670fdb6`, test-first, and are not independently re-verified. |
| Native verification packet | Prepared and statically validated ([M2_COMPLETION_NATIVE_PACKET.md](M2_COMPLETION_NATIVE_PACKET.md)): seven runs, including the owner-approved populated 0033 upgrade. Bounded containers. Not executed; needs authorization. |
| Release manifest and promotion route | Regenerated on the final candidate; route recorded in [M2_RELEASE_INTEGRATION.md](M2_RELEASE_INTEGRATION.md). |

Most I items close through native runs 1–6. SCH-07, PAN-04, PAN-07, PAN-09 and PAN-10 close with owner real-profile
publication.

## Operational acceptance inventory

These steps need explicit owner authorization. Use the [attended checklist](M2_ATTENDED_RELEASE.md).

| Area | Requirement |
| --- | --- |
| Migration | Personal route 0033, then `e0034_00..09`, then `e0035_00..09`, promoted only with owner approval. Rehearse it on a restored parked copy of the personal schema before live application. Keep the schema-0032 rollback and restore evidence as the fallback baseline. |
| Recovery | Single-owner restore verification (fenced scratch cluster, `beta.fence_restore()`, signed rollback payload). Independent head, key and receipt custody, and the journal authentication key provisioned and witnessed. |
| Relay | Reviewed repository-only n8n relay promotion on an explicitly scoped instance. |
| Host | Acer on AC with lid and sleep verified, storage durability, exact backup client, roles and health monitoring. |
| Activation | A finite daily activation window in `approval.json`, the daily IST checkpoint and stop/drain/recovery agreed, and STOP removed only by the owner at activation. |
| Live Telegram | REM-08 and OPS-01/02: actual delivery, receipt and duplicate prevention. OPS-03: the actual 03:30 maintenance. OPS-04: backup continuity. OPS-05: availability and recovery. OPS-06: expiry. OPS-07: seven-day observed operation. |
| Conflict override (new) | After promotion, confirm that the router attaches (complete unified interface) and run one owner journey per path (notice, approve, skip, `/held` dismissal, pause and resume) with real Telegram. |

The earlier live beta activation (pin `101a861`, schema 0032) expires on 11 December 2026 at 00:35 IST.
It is not extended. Any resumption needs a new authorization.
