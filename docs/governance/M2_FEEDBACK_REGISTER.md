# M2 beta feedback register (consolidated)

Purpose: the single authoritative table of all 67 M2 beta feedback items, with the original request, the current disposition class, evidence level and remaining step.

Sources: original register `docs/M2_BETA_FEEDBACK.md` on branch `docs/m2-beta-parked-handoff` (parked 2026-12-04, pin `101a861`, schema 0032); dispositions in [M2_COMPLETION_READINESS.md](../M2_COMPLETION_READINESS.md); later status in [M2_OPERATIONAL_RELEASE.md](../M2_OPERATIONAL_RELEASE.md), [M2_CURRENT_STATUS.md](../M2_CURRENT_STATUS.md), [M2_REMAINING_GATES.md](../M2_REMAINING_GATES.md), [M2_UNIFIED_ACCEPTANCE.md](../M2_UNIFIED_ACCEPTANCE.md); base commit `b7bc8394036b60a03441ea30d2e8b8239851a824`.

Related: [TRACEABILITY.md](TRACEABILITY.md) (area-level matrix), [TECHNICAL_DEBT.md](TECHNICAL_DEBT.md), [LIMITATIONS](../product/LIMITATIONS.md), [GLOSSARY](../product/GLOSSARY.md).

## How to read this register

Disposition classes (from `M2_COMPLETION_READINESS.md`):

| Class | Meaning |
| --- | --- |
| R | Resolved and verified (native, independent or owner-scoped evidence). No resolved item is reopened. |
| I | Implemented, awaiting verification (offline tests, or real forecast publication / real rules still pending). |
| M | Outstanding mandatory M2 requirement (operational acceptance). |
| T | Accepted technical debt. Not a register item; items of this class were added on top of the 67 (see [TECHNICAL_DEBT.md](TECHNICAL_DEBT.md)). |
| D | Deferred enhancement (including DW-NLP-01 and owner deferrals). |

Evidence levels (highest reached; E5 means accepted in live operation by the owner):

| Level | Meaning |
| --- | --- |
| E0 Design | Specified only; no implementation at the base commit (or deferred and unverified). |
| E1 Mocked | Implemented; verified only with mocks/fakes. |
| E2 Deterministic | Deterministic logic verified by offline automated tests. |
| E3 Synthetic native | Verified on disposable native PostgreSQL 17 / Docker with synthetic data. |
| E4 Actual-data rehearsal | Rehearsed against a copy of real personal data. |
| E5 Live acceptance | Accepted in live operation by the owner. |

At the base commit no item has reached E4 or E5: Phase A of the release rehearsal is "prepared, awaiting owner authorization" ([M2_OPERATIONAL_RELEASE.md](../M2_OPERATIONAL_RELEASE.md)) and Acer remains under STOP.

Native evidence references used below:
- **N3** = native attempt 3, `8cdd161`, 10 Dec 2026, 7-run inventory (runs 2, 3, 4, 7 retained; runs 5 and 6 are persistence scenarios), disposable PostgreSQL 17.
- **N1** = targeted native attempt 1 of 2, `1027820`, 10 Dec 2026, 19:03-19:07Z (runs 1, 5, 6 passed, with offline gate 1,187).
- **U972** = unified native acceptance, 972/972 assertions on disposable PG17.11 at `ae68c7f` ([M2_UNIFIED_ACCEPTANCE.md](../M2_UNIFIED_ACCEPTANCE.md)).

Functional-area column: FS-NN refers to files under `docs/product/functional/`. The register has no preferences area, so PREF items are mapped by the nearest area (see Open inconsistencies).

## Current evidence overlay

See [M2 operational evidence](M2_OPERATIONAL_EVIDENCE.md) for later release and UAT reports. The 67-item disposition and level totals below are the engineering baseline, not a current live-evidence count. CP3 installed the unified router; actual-data restore and first attended maintenance are reported passed. Do not close the five publication-related I items or eight operational M items without their individual evidence. New UAT observations are retained separately, not added mechanically to the original 67.

## Post-baseline owner feedback

| ID | Request | Classification | Acceptance criteria |
| --- | --- | --- | --- |
| PAN-13 | Include sunrise and sunset times in Panchang/Tithi lookup replies. Owner example: 15 August 2027, New Delhi (IST), Shukla Trayodashi at sunrise, Shravana, Chaturdashi begins 07:54 AM. | Open usability enhancement; not yet implemented; non-blocking unless owner changes scope. | Show both local sunrise and sunset for the requested date and supported location, with timezone and consistent AM/PM formatting. Use the qualified astronomy calculation and explicitly withhold unavailable values rather than guessing. Preserve existing Tithi, month conventions and transition details; add regression coverage for current, historical and future supported dates. No change to scheduling qualification or sunrise guard. |

| PAN-14 | Annual historical Tithi reminder fails when this year's occurrence has passed. Live owner test: historical event 7 Dec 2023 04:30 IST Delhi, then annual reminder at 07:00; bot returned `That occurrence time has already passed. Ask for this tithi next year for a new preview.` Owner reports next-year workaround worked. | Open deterministic functional correctness; assess as M2 correction alongside PR #45, not broad NLP. | For annual intent, skip past eligible occurrences and seek the next qualified future occurrence within supported bounds, retaining annual recurrence, event basis, convention, month type, repeat policy and reminder settings. Preserve fail-closed qualification and conflict checks. Explicit next-year-only requests remain one-time. Test past date, same-day elapsed clock, future date, year boundary, unavailable/repeated/guarded dates and no mutation before confirmation. Owner report establishes workaround only; exact preview and persistence not verified. |

| PAN-15 | Live ordinary monthly Ekadashi request in both Pakshas reached approval-mode clarification but returned `No unique compatible coverage for both Pakshas. No schedule was proposed.` after `automatic future occurrences` (12 Dec 2026). Separate Shukla and Krishna Ekadashi tests with explicit Purnimanta, ordinary, review also failed (Shukla returned `No unique qualified lunar profile is available for this rule. No schedule was proposed.`; Krishna failure reported by owner). | Open functional acceptance failure; root cause unverified; relates to existing PAN-04/09/10 and SCH-07, not necessarily a new implementation defect. Fail-closed response observed. | Reconcile CP6 receipt and effective preferences; isolate Shukla/Krishna single-profile previews versus paired preview; establish exact profile-selection/coverage cause before correction. Verify atomic paired preview with both qualified occurrences, duration, reminders, common horizon and withheld dates; no unqualified substitution or mutation without confirmation. Preserve evidence and original 67-item totals. |

PAN-13 through PAN-15 are additional owner feedback items, separate from the original 67-item engineering baseline and the reported 188 deferred UAT findings. No implementation or release is authorized by recording it.

## Register

Original priority marks from the register: H high, C critical (context isolation/testing), M medium, L low.

### NLP (natural-language and conversation) - 10 items

| ID | Original request (prio) | Class | Level | Evidence | Remaining step | Area |
| --- | --- | --- | --- | --- | --- | --- |
| NLP-01 | Conversational phrasing instead of rigid syntax (H) | D | E0 | DW-NLP-01; PR #35 heuristic parser parked, not integrated ([M2_CURRENT_STATUS.md](../M2_CURRENT_STATUS.md)) | Future milestone (see [ROADMAP](../product/ROADMAP.md)) | FS-03 |
| NLP-02 | Consistent typed routing/validation across parsers (H) | D | E0 | DW-NLP-01 | Deferred | FS-03 |
| NLP-03 | Unrelated new request supersedes/suspends pending clarification safely (C) | R | E3 | Closed approval grammar `59448db`, `5d91881`; N1 runs 5 and 6 (contradictory answer cleared, no row changed; stale-clarification passed); `tests/test_lunar_approval_contract.py`, `tests/test_m2_context_safe.py` | None | FS-02 |
| NLP-04 | Hindi bounded support; reproduce (H) | D | E2 | Bounded Hindi in settings and buttons only; scheduling text is English (DW-NLP-01); `tests/test_preferences_settings_surface.py` | Deferred | FS-03 |
| NLP-05 | Hinglish bounded support; reproduce (H) | D | E2 | As NLP-04; Hinglish keeps Settings/Confirm/Reject labels in English (T) | Deferred | FS-03 |
| NLP-06 | Retain this-Tithi context, including historical event basis (H) | R | E2 | Context retained; event basis accepted via PAN-05; offline scope, no persistence path to verify natively ([M2_COMPLETION_READINESS.md](../M2_COMPLETION_READINESS.md)) | None | FS-02 |
| NLP-07 | Retain answered fields, ask only missing ones (H) | D | E0 | DW-NLP-01 | Deferred | FS-02 |
| NLP-08 | Regression-test all bot-generated syntax (H) | R | E2 | Help, contextual hint, anniversary hint, clock-question and lunar examples round-trip: `tests/test_m2_feedback_regressions.py`, `tests/test_help_surface.py`; independent review (Codex). Trailing-period hint fixed: `tests/test_daily_feedback.py::test_printed_hint_example_parses` | None | FS-03 |
| NLP-09 | Explicit abort conversation, not schedule cancellation (H) | R | E3 | N3: `/abort` replied, changed no saved row, preview stayed approvable (runs 5, 6); `1956bc5` | None | FS-02 |
| NLP-10 | Field-specific actionable validation (H) | R | E2 | Curated field and reason replies: `tests/test_unsupported_replies.py`; offline scope; wider field validation stays deferred | None for R scope | FS-03 |

### PAN (Panchang) - 12 items

Original note: generic all 30 Tithis, 12 months, both conventions and Pakshas; keep skipped/repeated/uncertain safeguards, exact publication/owner approval, algorithm-level qualification; full festival, Mahadvadashi, Parana/Hari Vasara and unsupported Kshaya remain deferred; no special-case anniversary hardcoding.

| ID | Original request (prio) | Class | Level | Evidence | Remaining step | Area |
| --- | --- | --- | --- | --- | --- | --- |
| PAN-01 | Reproduce future date lookup failure (H) | R | E3 | Fixed `5488efe` (future-tense and "which" phrasings); signed-clock residual VERIFIED RESOLVED by Codex; N3 run 3 qualification, withheld and race gates | None | FS-07 |
| PAN-02 | Separate read computation from write qualification (H) | R | E2 | Bounded algorithm and historical evidence under [M2_CALENDAR_ALGORITHM_POLICY.md](../M2_CALENDAR_ALGORITHM_POLICY.md); generic lunar conflict handling native (U972) | None | FS-08 |
| PAN-03 | Generic annual recurrence (H) | R | E2 | As PAN-02; annual 2044 calculations and four historical anniversary mappings ([M2_REMAINING_GATES.md](../M2_REMAINING_GATES.md)) | None | FS-06 |
| PAN-04 | Scalable reviewed annual profile preparation/publication (H) | I | E3 | Reviewed publication path implemented and tested with invented profiles (U972); `scripts/publish-lunar-inventory.py` (`ad3077c`) | Real publication needs exact per-profile scientific and owner approval (attended step 5) | FS-09 |
| PAN-05 | Preserve event instant vs sunrise, month and ordinal (H) | R | E2 | Four historical instant/sunrise anniversary mappings reproduced ([M2_REMAINING_GATES.md](../M2_REMAINING_GATES.md)); `tests/test_historical_panchang.py`, `tests/panchang/` | None | FS-07 |
| PAN-06 | Reproduce supported Delhi/timezone rejection (H) | R | E2 | Root cause: civil recognizer rejected "in Delhi" before the anniversary branch; fixed `5488efe`; affirmative-only bypass `9778a03` VERIFIED RESOLVED in cycle 2 | None | FS-07 |
| PAN-07 | Qualified Adhika inventory (H) | I | E3 | Adhika inventory implemented; four historical Adhika comparisons and ten forecast comparisons passed under the same algorithm | Real publication needs exact per-profile approval | FS-09 |
| PAN-08 | Explain terminology when necessary (M) | D | E0 | Optional UX | Deferred | FS-07 |
| PAN-09 | Complete lunar recurrence confirmation (H) | I | E3 | Same as SCH-07; native for invented lunar profiles | Real rules await publication | FS-06 |
| PAN-10 | Controlled rolling coverage beyond 15 March 2027 (H) | I | E3 | Delhi forecast 16 March to 31 December 2027 (`4e4c60b`); regenerated byte-identical on `8cdd161` (120/120 files; 544 selected, 48 withheld; min margin 500 s); N3 run 3; `docs/evidence/forecast-2027/`; [M2_PANCHANG_FORECAST_REFRESH.md](../M2_PANCHANG_FORECAST_REFRESH.md) | Owner publication approval and publish (60 rules); automatic refresh is not in M2 | FS-09 |
| PAN-11 | Consistent ordinary/Adhika/both policies (H) | R | E2 | As PAN-02; generic lunar conflict handling native (U972) | None | FS-06 |
| PAN-12 | Apply approved preferences to reduce questions (H) | R | E3 | Same as REM-07 (N3 runs 5, 6) | None | FS-06 |

### SCH (scheduling) - 9 items

| ID | Original request (prio) | Class | Level | Evidence | Remaining step | Area |
| --- | --- | --- | --- | --- | --- | --- |
| SCH-01 | Point-event overlap warning; keep existing policy until reviewed (H) | R | E3 | Civil preview discloses clashes and fails closed (`tests/test_conflict_disclosure.py`); corrections confirmed by Codex (B VERIFIED `3ab3670`); N3 run 1 block overlap and concurrent single-occurrence acceptance. Replacement-clash wording is advisory debt (T) | None | FS-10 |
| SCH-02 | Omit unnecessary unspecified duration display (L) | D | E0 | Cosmetic | Deferred | FS-04 |
| SCH-03 | Strict time/duration validation (H) | R | E3 | Reproduced at `c3b2dbe`; invalid clock/duration already failed closed but valid 1000-1440 minute durations were rejected by a three-digit cap; fixed `5488efe` with 16 regressions; Codex confirmed 1-1440 bounds; N3 run 5 persistence | None | FS-04 |
| SCH-04 | Natural duration and start/end ranges (H) | R | E3 | N3 run 1 duration-aware disposable PG17 acceptance; runs 5 and 6 persisted a 1000-minute block | None | FS-04 |
| SCH-05 | Complete create/modify/cancel lifecycle tests (H) | R | E3 | Create, cancel, silent and two-offset flows accepted (P2/2D); modify, pause, resume and conflict lifecycle in unified suite U972 | None | FS-15 |
| SCH-06 | New scheduling intent independent of stale context (C) | R | E3 | Same as NLP-03 | None | FS-02 |
| SCH-07 | Recurrence confirmation, not only first occurrence (H) | I | E3 | Repeat and skip review native for invented lunar profiles | Recurrence confirmation on real rules awaits publication | FS-06 |
| SCH-08 | Occupied blocks, points and potential clashes (M) | R | E3 | N1 run 1 `PASS duration_availability.sql`: `ui_availability_v2` block with end and duration, point with none; carried-in block returned; half-open edges; overlap semantics unchanged | None | FS-10 |
| SCH-09 | Complete confirmation summary (M) | D | E0 | Optional UX | Deferred | FS-04 |

### REM (reminders) - 8 items

Original note: preserve max nine distinct supported offsets, explicit silent choice, no uncertain retry.

| ID | Original request (prio) | Class | Level | Evidence | Remaining step | Area |
| --- | --- | --- | --- | --- | --- | --- |
| REM-01 | Consistent multiple offsets across recurrence (H) | R | E3 | N3 run 4 (7/7) confirmation slots; runs 5, 6 every clear occurrence carries requested set (daily 401 x [0, 15], weekly 57 x [60]); run 7 preserved 864 slots across e0034/e0035 | None | FS-13 |
| REM-02 | Correct misleading offset errors (H) | R | E2 | Fixed `796d8b3` (PR #37) with regression test; independently reviewed (Codex cycle 1, no finding) | None. One-off offset failures still collapse to a generic reason (T) | FS-13 |
| REM-03 | Complete valid suggested syntax (H) | R | E2 | Anniversary hint incl. `; Purnimanta; ordinary; review` round-trips through dispatcher; `ordinary`/`adhika` checked against derived month (`5488efe`); independently reviewed | None | FS-03 |
| REM-04 | Explicit silent policy in preview (M) | R | E3 | Silent preview wording tested offline; N3: silent annual rule persisted with empty slot sets on both schemas | None | FS-13 |
| REM-05 | Natural advance and at-start wording (H) | R | E3 | Bounded wording (at the start, on time, when it starts, in advance, ahead, early) `5488efe`; `after` and unbounded wording rejected; N3 run 5 persisted offsets | None | FS-13 |
| REM-06 | Conversational reminder modification (M) | D | E0 | Deferred | Deferred | FS-13 |
| REM-07 | Effective defaults and explicit overrides (M) | R | E3 | N3 run 2 preferences acceptance; runs 5, 6 saved 30-minute default applied and explicit `none` wins | None | FS-13 |
| REM-08 | Actual delivery/receipt/duplicate acceptance (H) | M | E3 | Fake-transport native evidence only (P1/2E); no runtime delivery evidence ([M2_CURRENT_STATUS.md](../M2_CURRENT_STATUS.md)) | Live Telegram verification (attended step 6) with OPS-01, OPS-02 | FS-13 |

### PREF (preferences) - 7 items

| ID | Original request (prio) | Class | Level | Evidence | Remaining step | Area |
| --- | --- | --- | --- | --- | --- | --- |
| PREF-01 | Distinguish unset and effective (M) | R | E3 | Same evidence as REM-07; run 7 preserved preference rows across e0034/e0035 | None | FS-16 |
| PREF-02 | Natural preference changes (H) | D | E0 | DW-NLP-01 | Deferred | FS-03 |
| PREF-03 | Reuse approved calendar preferences (H) | R | E3 | As PREF-01 | None | FS-16 |
| PREF-04 | Optional guided onboarding (M) | D | E0 | Optional | Deferred | FS-01 |
| PREF-05 | Explain settings (M) | D | E0 | Optional | Deferred | FS-01 |
| PREF-06 | Verify preview/approval/persistence/revision (H) | R | E3 | As PREF-01 | None | FS-16 |
| PREF-07 | Explicit > approved > safe default > clarify; immutable proposal snapshot (H) | R | E3 | As PREF-01 | None | FS-16 |

### UX (presentation) - 10 items

| ID | Original request (prio) | Class | Level | Evidence | Remaining step | Area |
| --- | --- | --- | --- | --- | --- | --- |
| UX-01 | Help lists settings (M) | R | E2 | Help lists every routed command; `tests/test_help_surface.py`; independent review; offline scope | None | FS-01 |
| UX-02 | Monthly lunar examples (M) | R | E2 | Help examples round-trip (`tests/test_help_surface.py`, NLP-08 regressions) | None | FS-01 |
| UX-03 | Plain language (M) | D | E0 | Presentation enhancement | Deferred | FS-01 |
| UX-04 | Inline clarification options (H) | D | E0 | Presentation enhancement | Deferred | FS-01 |
| UX-05 | Targeted errors (H) | R | E2 | Curated targeted errors; `tests/test_unsupported_replies.py`; offline scope | None | FS-01 |
| UX-06 | Concise agenda (L) | D | E0 | Presentation enhancement | Deferred | FS-01 |
| UX-07 | Readable recurrence (M) | D | E0 | Presentation enhancement | Deferred | FS-01 |
| UX-08 | Full saved policy confirmation (H) | D | E0 | Presentation enhancement | Deferred | FS-01 |
| UX-09 | Optional rule filtering (L) | D | E0 | Presentation enhancement | Deferred | FS-01 |
| UX-10 | Reset conversation distinct from cancelling schedule (H) | R | E3 | Same as NLP-09 | None | FS-02 |

### SEC (security; verification, not new defects) - 4 items

| ID | Original request | Class | Level | Evidence | Remaining step | Area |
| --- | --- | --- | --- | --- | --- | --- |
| SEC-01 | Durable approval audit | R | E3 | Journal-bound approval, skip and dismissal audit native (U972, REM-01 7/7) | None | FS-18 |
| SEC-02 | Unauthorized mutation negatives | R | E3 | Foreign-owner (P0002) and origin (42501) negatives (U972) | None | FS-17 |
| SEC-03 | Stale/replay safeguards | R | E3 | Stale, replay and archive validation native (U972) | None | FS-16 |
| SEC-04 | Context isolation | R | E3 | N3: stale lunar clarification never merged into a civil request (runs 5, 6); run 4 foreign-sender check | None | FS-02 |

### OPS (operations; verification) - 7 items

Original note: local-only custody accepted; test-clock maintenance rehearsal is not actual daily observation; actual start was 1.6 s after authorized opening; report actual duration honestly.

| ID | Original request | Class | Level | Evidence | Remaining step | Area |
| --- | --- | --- | --- | --- | --- | --- |
| OPS-01 | Actual delivery | M | E3 | Fake-transport native evidence only; no live delivery evidence | Live Telegram verification (attended step 6) | FS-13 |
| OPS-02 | Duplicate prevention | M | E3 | One send across restoration, receipt permit, uncertain-delivery quarantine on fake transport (P1/2E) | Live duplicate-prevention evidence | FS-14 |
| OPS-03 | Actual attended 03:30 maintenance | M | E2 | Test-clock rehearsal only; not actual daily observation; unverified beyond that | Seven-day observation (step 7) | FS-20 |
| OPS-04 | Backup continuity | M | E3 | Parked read-only PG17 export, interrupted backup fence, pinned checkpoint, fenced encrypted restore (P6/2G, 2H, synthetic) | Observed continuity over seven days | FS-19 |
| OPS-05 | Availability/recovery | M | E3 | Fresh and populated PG17 recovery acceptance (P3/2E, synthetic) | Observed availability and recovery on host | FS-19 |
| OPS-06 | Expiry | M | E2 | Finite activation window enforced by approval/launch custody (offline tests); live beta expired 11 Dec 2026 00:35 IST and is not extended | Observe expiry in activation | FS-17 |
| OPS-07 | Observed seven-day acceptance | M | E0 | Not started; no observed operation | Phase C seven-day observation | FS-20 |

## Totals and reconciliation

Counted from the tables above (rows of each class):

| Class | Count | Items |
| --- | --- | --- |
| R | 36 | NLP 03 06 08 09 10 (5); PAN 01 02 03 05 06 11 12 (7); SCH 01 03 04 05 06 08 (6); REM 01 02 03 04 05 07 (6); PREF 01 03 06 07 (4); UX 01 02 05 10 (4); SEC 01-04 (4) |
| I | 5 | SCH-07, PAN-04, PAN-07, PAN-09, PAN-10 |
| M | 8 | REM-08, OPS-01 to OPS-07 |
| D | 18 | NLP 01 02 04 05 07 (5); PAN-08 (1); SCH-02, SCH-09 (2); REM-06 (1); PREF 02 04 05 (3); UX 03 04 06 07 08 09 (6) |
| **Total** | **67** | NLP 10 + PAN 12 + SCH 9 + REM 8 + PREF 7 + UX 10 + SEC 4 + OPS 7 |

Reconciliation with "Totals over the 67 register items" in `M2_COMPLETION_READINESS.md` (R 36, I 5, M 8, D 18): **exact match, no mismatch.** Class T is not a register class in that record: it lists seven accepted debt items "added on top of the register" (see [TECHNICAL_DEBT.md](TECHNICAL_DEBT.md)); its totals line names only three of them (the `/held` prompt, the replacement clash wording and the lunar `or` guard). The register has no T-classed row of its own.

Evidence-level distribution (E3 33, E2 17, E0 17, total 67):

| Level | Count | Items |
| --- | --- | --- |
| E3 | 33 | R: NLP-03 NLP-09 PAN-01 PAN-12 SCH-01 SCH-03 SCH-04 SCH-05 SCH-06 SCH-08 REM-01 REM-04 REM-05 REM-07 PREF-01 PREF-03 PREF-06 PREF-07 UX-10 SEC-01 SEC-02 SEC-03 SEC-04 (23); I: SCH-07 PAN-04 PAN-07 PAN-09 PAN-10 (5); M: REM-08 OPS-01 OPS-02 OPS-04 OPS-05 (5). Total 33 |
| E2 | 17 | R: NLP-06 NLP-08 NLP-10 PAN-02 PAN-03 PAN-05 PAN-06 PAN-11 REM-02 REM-03 UX-01 UX-02 UX-05 (13); D: NLP-04 NLP-05 (2); M: OPS-03 OPS-06 (2). Total 17 |
| E0 | 17 | D: NLP-01 NLP-02 NLP-07 PAN-08 SCH-02 SCH-09 REM-06 PREF-02 PREF-04 PREF-05 UX-03 UX-04 UX-06 UX-07 UX-08 UX-09 (16); M: OPS-07 (1). Total 17 |
| E4 / E5 | 0 | None reached |

## Changes since the readiness record

Checked against newer commits up to the base (`b7bc839`):
- No disposition class changed after `2c88261` ("Record targeted native verification, final dispositions and the 0032 rehearsal approval packet", docs only). Later commits (`3866abb` to `b7bc839`) add release-tooling only: rehearsal runner, `capture`, `migrate`, `verify-restore`, `custody`, `scrub`, `scripts/publish-lunar-inventory.py` and manifest regenerations. They are E2/E3 tooling evidence, not new register evidence.
- `M2_OPERATIONAL_RELEASE.md` records the offline gate at the tooling revision as 998 + 86 panchang + 172 unified = 1,256 tests; `M2_COMPLETION_READINESS.md` cites 1,187 for N1 and `M2_UNIFIED_ACCEPTANCE.md` cites 1,129 for `ae68c7f`. These are different revisions, not contradictions.
- `M2_CURRENT_STATUS.md` still shows older class numbers (1-6 "backlog classification", for example REM-08 "class 2, blocked"); it predates the readiness reconciliation and is superseded by the table above (source precedence: readiness doc over status record).

## Preserved accepted requirements and original constraints

- Original definition of done (register, "Resume workstreams"): all core supported journeys and negative cases, exact examples, qualified read/write scope, preserved data/security, isolated native acceptance and separately authorized release/actual operational evidence. Proposed scope enhancements need review and are not mandatory blockers.
- Prior numerical test tallies in the original register were not independently supported; this register cites only SHAs and documents.
- Local-only custody was accepted by the owner. Test-clock maintenance rehearsal is not actual daily observation (OPS-03).
- Owner deferrals outside M2: religious observance automation, Mahadvadashi, Parana/Hari Vasara and Kshaya ([M2_OWNER_EXIT_DECISIONS.md](../M2_OWNER_EXIT_DECISIONS.md)).
- Observed evidence in the original register (reported behaviours: contextual annual anniversary failure, Ekadashi automatic + Purnimanta + Adhika withheld as expected absence of coverage, 15 August 2027 withheld) is superseded by PAN-01, PAN-06, PAN-10 dispositions; the 15 August 2027 lookup is confirmed as "repeated" (Shukla Trayodashi) and withheld by design ([M2_PANCHANG_FORECAST_REFRESH.md](../M2_PANCHANG_FORECAST_REFRESH.md)).

## Open inconsistencies

1. **No PREF area.** FS-01..FS-20 has no preferences area; PREF items are mapped to FS-16/FS-03/FS-01 by nearest fit. Needs coordinator confirmation.
2. **T class not in the 67.** The readiness record's T totals line names three debt items while its debt list names seven; both are carried in [TECHNICAL_DEBT.md](TECHNICAL_DEBT.md).
3. **Evidence-level labelling of M items.** REM-08 and OPS-01/02/04/05 reach E3 only through fake-transport or synthetic evidence; "implemented and accepted in isolated acceptance" does not mean operational. OPS-03, OPS-06 levels (E2) are my reading of "test-clock rehearsal" and offline tests; the sources do not state a level.
4. **`M2_CURRENT_STATUS.md` is stale** against the readiness record (header still says "ACCEPTANCE PENDING"; classes differ). Readiness record used per source precedence.
5. **Register source lives only on branch `docs/m2-beta-parked-handoff`**; the base commit has no copy of `M2_BETA_FEEDBACK.md`. This file is therefore the only in-tree copy of the original 67 descriptions (shortened, IDs and meaning preserved).
