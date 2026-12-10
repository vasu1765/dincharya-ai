# M2 completion readiness

This record reconciles the canonical beta feedback register against the integrated head of
`development/m2-integration-01`. The register is `docs/M2_BETA_FEEDBACK.md` on branch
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
| SCH-01 | I | Civil preview names up to three clashing appointments and fails closed if the lookup fails (offline tests). Conflict override is natively accepted. The point-inside-block policy is unchanged. |
| SCH-02 | D | Cosmetic. |
| SCH-03 | M | Clock replies are strict (`1956bc5`). Invalid times and durations have not been reproduced. Reproduce them red-first and correct only confirmed failures. |
| SCH-04 | I | Implemented in migration 0011, with 41 offline tests. The PG17 `duration` runner is pending. |
| SCH-05 | R | Create, cancel, silent and two-offset flows are accepted (P2/2D). Modify, pause, resume and the conflict lifecycle are covered by the unified native suite, 972/972. |
| SCH-06 | I | Same as NLP-03. |
| SCH-07 | I | Repeat and skip review is native for invented lunar profiles. Recurrence confirmation on real rules awaits publication. |
| SCH-08 | I | Clash handling is native (unified). Availability reads returning points separately from blocks await the PG17 `duration` runner. |
| SCH-09 | D | Optional UX. |
| REM-01 | I | Two offsets are accepted and the nine-offset cap is enforced. Not a defect at the pin. Cross-recurrence consistency is part of the PG17 run. |
| REM-02 | I | Fixed (`796d8b3`) with a regression test. No independent review. |
| REM-03 | M | Reproduced only on the direct anniversary route. Prove the bot-suggested anniversary syntax round-trips through the supported dispatcher (with NLP-08). |
| REM-04 | I | Silent schedules are accepted. The preview wording has not been separately verified. |
| REM-05 | M | Natural advance and at-start wording have not been verified. Reproduce and correct confirmed gaps only. |
| REM-06 | D | Conversational modification. |
| REM-07 | I | Precedence is implemented. The PG17 `preferences` runner is pending. |
| REM-08 | M (operational) | Actual delivery, receipt and duplicate acceptance (OPS-01, OPS-02). |
| PREF-01, PREF-03, PREF-06, PREF-07 | I | Migration 0013 resolver with offline coverage. The PG17 `preferences` runner is pending. |
| PREF-02 | D | Natural preference language (DW-NLP-01). |
| PREF-04, PREF-05 | D | Onboarding and explanations. |
| NLP-01, NLP-02, NLP-07 | D | DW-NLP-01. |
| NLP-03 | I | Fail-closed clarification and supersession (`1956bc5`, 23 tests). No independent review. The PG17 receipt path is pending. |
| NLP-04, NLP-05 | D | Bounded Hindi and Hinglish in settings and buttons. Scheduling text is English (DW-NLP-01). |
| NLP-06 | I | This-Tithi context is retained. The historical event basis is accepted (PAN-05). |
| NLP-08 | M | The printed hint and help examples parse offline. Extend to every bot-generated syntax, including the anniversary suggestion. |
| NLP-09 | I | `/abort` (`1956bc5`). The PG17 receipt path is pending. |
| NLP-10 | I | Curated field and reason replies (`tests/test_unsupported_replies.py`). Wider field-specific validation is deferred. |
| PAN-01 | M | The 15 August 2027 lookup was withheld. The likely cause is the reviewed coverage window ending 15 March 2027. Confirm by reproduction and keep the guards. |
| PAN-02, PAN-03, PAN-05, PAN-11 | R | Accepted in bounded algorithm and historical evidence under the owner algorithm policy. Generic lunar conflict handling is native (unified). |
| PAN-04, PAN-07 | I | Reviewed publication and the Adhika inventory are implemented. Real publication needs exact per-profile scientific and owner approval. |
| PAN-06 | M | Rejection of a supported Delhi or timezone request in a two-sentence historical message. Reproduce the route cause. |
| PAN-08 | D | Terminology. |
| PAN-09 | I | Same as SCH-07. |
| PAN-10 | M | Production lunar coverage ends 15 March 2027. A bounded, reviewed forecast inventory for the next window is needed before then. |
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
- Hinglish keeps the Settings, Confirm and Reject labels in English.
- The lunar SQL approval functions do not re-check calendar eligibility. The application layer enforces it.

Owner deferrals that remain outside M2: religious observance automation, Mahadvadashi, Parana/Hari Vasara and Kshaya.

Totals over the 67 register items:
- R: 8.
- I: 26.
- M: 15. Seven are development items: SCH-03, REM-03, REM-05, NLP-08, PAN-01, PAN-06 and PAN-10. Eight are operational: REM-08 and OPS-01 to OPS-07.
- D: 18.
- T: the `/held` prompt, added on top of the register.

Most I items close through one independent review and one consolidated PG17 run. SCH-07, PAN-04, PAN-07 and PAN-09
close with approved real profile publication.

## Smallest remaining mandatory development work

1. **Reproduction pack.** Offline, invented data, red first. It covers:
   - SCH-03 (invalid time and duration);
   - REM-03 with NLP-08 (every bot-generated syntax, including the anniversary suggestion);
   - REM-05 (at-start wording);
   - PAN-01 (future date beyond coverage);
   - PAN-06 (two-sentence historical timezone).

   Correct only confirmed defects.
2. **One bounded independent review** of the never independently reviewed M2-INTEGRATE lineage: `1956bc5`, `796d8b3`, `2ef533e` to `5bc6e9d`, and the reproduction-pack fixes.
3. **One consolidated disposable PG17 acceptance**, needing separate authorization. It runs the `duration` and `preferences` runners, the context-safe `/abort` receipt path and reminder state across recurrence. It closes SCH-04, SCH-08, REM-01, REM-07, PREF-01, PREF-03, PREF-06, PREF-07, PAN-12, NLP-03, NLP-09 and SEC-04.
4. **PAN-10.** A bounded, reviewed forecast inventory beyond 15 March 2027 for the approved profiles.
5. **Release preparation.** Regenerate `docs/daily-release.sha256` from the final source (see [integration](M2_RELEASE_INTEGRATION.md)), and add the e0034/e0035 promotion route for owner review.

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
