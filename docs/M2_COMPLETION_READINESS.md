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
| SCH-01 | R | Civil preview discloses clashes and fails closed. The overnight, truncation and preceding-day corrections were confirmed by Codex (B VERIFIED on `3ab3670`). Native attempt 3 (`8cdd161`, 10 Dec 2026): run 1 block overlap and concurrent single-occurrence acceptance passed. A replacement match is advisory debt (see T). |
| SCH-02 | D | Cosmetic. |
| SCH-03 | R | Reproduced at `c3b2dbe`. Every invalid clock and duration already failed closed, but valid 1000–1440 minute durations were rejected by a three-digit cap. Fixed (`5488efe`), with 16 regressions locking the rejections. Independent review (Codex cycle 1) confirmed the 1–1440 bounds. Native run 5 confirms persistence. |
| SCH-04 | R | Native attempt 3 (`8cdd161`, 10 Dec 2026): run 1 `duration-aware disposable PG17 acceptance` passed; runs 5 and 6 persisted a 1000-minute block. |
| SCH-05 | R | Create, cancel, silent and two-offset flows are accepted (P2/2D). Modify, pause, resume and the conflict lifecycle are covered by the unified native suite, 972/972. |
| SCH-06 | R | Same as NLP-03. |
| SCH-07 | I | Repeat and skip review is native for invented lunar profiles. Recurrence confirmation on real rules awaits publication. |
| SCH-08 | R | Targeted native attempt 1 (`1027820`, 10 Dec 2026, 19:03–19:07Z): run 1 `PASS duration_availability.sql`: `ui_availability_v2` reports a block with its end and known duration and a point with no end and unknown duration; a carried-in block is returned, an earlier point is not; half-open edges hold; overlap semantics unchanged. |
| SCH-09 | D | Optional UX. |
| REM-01 | R | Native attempt 3 (`8cdd161`, 10 Dec 2026): run 4 (7/7) confirmation slots; runs 5 and 6 every clear occurrence carries the requested set (daily 401 × [0, 15], weekly 57 × [60]); run 7 preserved 864 slots across e0034/e0035. |
| REM-02 | R | Fixed (`796d8b3`) with a regression test. Independently reviewed (Codex cycle 1) with no finding. |
| REM-03 | R | The bot's anniversary hint, including `; Purnimanta; ordinary; review`, round-trips through the dispatcher. On the development route, `ordinary`/`adhika` is checked against the derived month instead of being misread as an offset (`5488efe`). Independently reviewed. |
| REM-04 | R | Silent preview wording is tested offline. Native attempt 3 (`8cdd161`, 10 Dec 2026): a silent annual rule persisted with empty slot sets on both schemas. |
| REM-05 | R | Bounded wording: at the start, on time, when it starts, in advance, ahead, early (`5488efe`). `after` and unbounded wording stay rejected. Independently reviewed. Native run 5 confirms persisted offsets. |
| REM-06 | D | Conversational modification. |
| REM-07 | R | Native attempt 3 (`8cdd161`, 10 Dec 2026): run 2 preferences acceptance passed; runs 5 and 6 applied the saved 30-minute default and let an explicit `none` win. |
| REM-08 | M (operational) | Actual delivery, receipt and duplicate acceptance (OPS-01, OPS-02). |
| PREF-01, PREF-03, PREF-06, PREF-07 | R | Same evidence as REM-07; run 7 preserved preference rows across e0034/e0035. |
| PREF-02 | D | Natural preference language (DW-NLP-01). |
| PREF-04, PREF-05 | D | Onboarding and explanations. |
| NLP-01, NLP-02, NLP-07 | D | DW-NLP-01. |
| NLP-03 | R | Closed approval grammar (`59448db`, `5d91881`; Codex closure verification of the contract). Targeted native attempt 1 (`1027820`, 10 Dec 2026, 19:03–19:07Z): runs 5 and 6 a contradictory answer to the real approval question replied "Reply first only or automatic.", cleared the question and changed no saved row; the stale-clarification scenario passed. The repeat-policy regression fails on `628fda3` and passes on the candidate. |
| NLP-04, NLP-05 | D | Bounded Hindi and Hinglish in settings and buttons. Scheduling text is English (DW-NLP-01). |
| NLP-06 | R | This-Tithi context is retained; the historical event basis is accepted (PAN-05). Offline scope: no persistence path to verify natively. |
| NLP-08 | R | Every bot-generated syntax is regression-tested for round-trip: help examples, the contextual hint, the anniversary hint, the clock-question example and the development lunar example (`tests/test_m2_feedback_regressions.py`). Independently reviewed. |
| NLP-09 | R | Native attempt 3 (`8cdd161`, 10 Dec 2026): `/abort` replied, changed no saved row, and the shown preview stayed approvable (runs 5, 6). |
| NLP-10 | R | Curated field and reason replies (`tests/test_unsupported_replies.py`). Offline scope. Wider field-specific validation stays deferred (D). |
| PAN-01 | R | Future-tense and `which` phrasings fixed (`5488efe`); the signed-clock residual was verified RESOLVED by Codex. Native attempt 3 (`8cdd161`, 10 Dec 2026): run 3 qualification, withheld and race gates passed. |
| PAN-02, PAN-03, PAN-05, PAN-11 | R | Accepted in bounded algorithm and historical evidence under the owner algorithm policy. Generic lunar conflict handling is native (unified). |
| PAN-04, PAN-07 | I | Reviewed publication and the Adhika inventory are implemented. Real publication needs exact per-profile scientific and owner approval. |
| PAN-06 | R | Root cause: the civil recognizer rejected "in Delhi" in a two-sentence anniversary before the anniversary branch, which verifies Delhi itself. Event vocabulary also blocked a historical question. Fixed (`5488efe`). The affirmative-only bypass from cycle 1 (`9778a03`) was verified RESOLVED in cycle 2. |
| PAN-08 | D | Terminology. |
| PAN-09 | I | Same as SCH-07. |
| PAN-10 | I | Delhi forecast 16 March to 31 December 2027 (`4e4c60b`). Regenerated byte-identical on `8cdd161` in the native window (120/120 files; 544 selected, 48 withheld; minimum margin 500 s); run 3 passed. Awaits owner publication approval. |
| PAN-12 | R | Same evidence as REM-07. |
| UX-01, UX-02 | R | Help lists every routed command and its examples round-trip (`tests/test_help_surface.py`, NLP-08 regressions, independently reviewed). Offline scope. |
| UX-03, UX-04, UX-06, UX-07, UX-08, UX-09 | D | Presentation enhancements. |
| UX-05 | R | Curated targeted errors. Offline scope. |
| UX-10 | R | Same as NLP-09. |
| SEC-01, SEC-02, SEC-03 | R | Journal-bound approval, skip and dismissal audit; foreign-owner (P0002) and origin (42501) negatives; stale, replay and archive validation. All native (unified 972/972 and REM-01). |
| SEC-04 | R | Native attempt 3 (`8cdd161`, 10 Dec 2026): a stale lunar clarification never merged into a civil request (runs 5, 6); run 4 foreign-sender check passed. |
| OPS-01 to OPS-07 | M (operational) | See the operational acceptance section below. |

Accepted technical debt (T):
- The duplicate `/held` prompt after redelivery.
- One-off offset failures collapse to a generic reason.
- The lunar answer guard rejects any `or`, so a literal title such as "Truth or Dare" needs rewording (focused
  verification: technical debt).
- Lunar approval answers fail closed on declined wording (for example `stop`, `off`, `skip`) in any clause once a
  mode is chosen, so a title containing such a word needs rewording.
- A civil replacement preview may list the rule being replaced as a clash. It says so, and confirmation remains
  available. Exact exclusion needs a new overlap SQL lookup (Codex cycle 2: acceptable advisory debt for M2).
- Hinglish keeps the Settings, Confirm and Reject labels in English.
- The lunar SQL approval functions do not re-check calendar eligibility. The application layer enforces it.

Owner deferrals that remain outside M2: religious observance automation, Mahadvadashi, Parana/Hari Vasara and Kshaya.

Totals over the 67 register items:
- R (resolved and verified): 36.
- I (awaiting real forecast publication): 5. SCH-07, PAN-04, PAN-07, PAN-09, PAN-10.
- M (awaiting operational acceptance): 8. REM-08 and OPS-01 to OPS-07.
- D (deferred enhancements): 18.
- T: the `/held` prompt, the replacement clash wording and the lunar `or` guard, added on top of the register.

## Development completion status

| Step | State |
| --- | --- |
| Reproduction pack (SCH-03, REM-03, NLP-08, REM-05, PAN-01, PAN-06) | Completed. Red first, fixed confirmed defects only (`5488efe`). |
| PAN-10 forecast window | Prepared through 31 December 2027 (`4e4c60b`). Owner publication is pending. |
| Independent review | Codex gpt-6.2-sol, medium, read-only. Cycles 1–2 and the focused verification remediated (`9778a03`, `b40e63a`, `670fdb6`). Narrow native-window checks: overlap disclosure VERIFIED. M2 closure verification of `c48e5ad..628fda3`: approval contract holds on every path; SCH-08 and the native scenario statically correct; one repeat-policy defect corrected as specified, not re-verified. |
| Native verification | Seven-run inventory: attempt 3 on `8cdd161` (runs 2, 3, 4, 7 retained). Targeted packet: attempt 1 of 2 on `1027820` passed runs 1, 5, 6 with the offline gate (1,187). Protected metadata, Docker inventory and STOP unchanged; no residue. |
| Release manifest and promotion route | Regenerated on the final candidate; route recorded in [M2_RELEASE_INTEGRATION.md](M2_RELEASE_INTEGRATION.md). |


## Shortest remaining route

Each step needs its own owner authorization. Details: [attended checklist](M2_ATTENDED_RELEASE.md),
[promotion route](M2_RELEASE_INTEGRATION.md#release-migration-promotion-route) and
[native packet](M2_COMPLETION_NATIVE_PACKET.md). Automatic forecast refresh is not in M2.

1. ~~Targeted native packet~~ completed (runs 1, 5, 6 passed on `1027820`).
2. **Restored schema-0032 rehearsal** ([approval packet](M2_REHEARSAL_0032_APPROVAL.md)): a fresh restore-verified encrypted archive of the parked database; on a fenced
   restored copy apply 0033, e0034, e0035; confirm row preservation (run 7 method) and router attachment.
3. **Recovery custody and signing:** single-owner restore verification and signed rollback payload; journal
   authentication key, witnessed journal tip, receipt vault, separate backup and recovery custody.
4. **Relay and host:** scoped n8n relay promotion; Acer power, storage, backup client, roles and monitoring;
   `scripts/m2-personal-preflight.sh` on the exact revision.
5. **Attended activation:** apply the release migrations to the personal database; publish the 2027 forecast
   (journal-backed grant, then publication; closes PAN-04, PAN-07, PAN-10, then SCH-07 and PAN-09 on real rules);
   set the finite activation window; the owner removes STOP.
6. **Live Telegram verification:** REM-08 and OPS-01/02 delivery, receipt and duplicate prevention; one owner journey
   per conflict-override path.
7. **Seven-day observation:** OPS-03 to OPS-07 (03:30 maintenance, backup continuity, availability and recovery,
   expiry, observation record).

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
