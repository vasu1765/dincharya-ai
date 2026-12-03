# M2 beta feedback — parked 2026-12-04
Owner requests pause of corrective implementation while establishing ChatGPT + Claude development collaboration. Existing approved live beta is separate; no runtime changes authorized here. Technical pin 101a861f22ff2a9623afc153b929567779efd3ee; schema 0032; activation authorization 5076ef6ef8da4a464ab9e69ffefc4329372d7204. Reported startup 4 Dec 00:35:01.6 IST; expiry 11 Dec 00:35 IST. No automatic extension.

## Observed evidence and limits
- Owner reported /today, /rules, /help, /panchang, /settings responses. Two original rules preserved; later rule page shows daily duration rule, weekly rule, one-off duration rule, both-Paksha ordinary monthly lunar duration rule. Owner explicitly confirmed lunar proposal; earlier suspected approval bypass withdrawn. Durable audit still pending.
- Historical event-time Delhi query returned different event and sunrise Tithis, both month conventions and transition. Astronomical values not independently verified in this feedback session.
- Contextual annual anniversary failed; bot suggested syntax with ordinary, then reminder validation error even with offsets. Source at deployed revision: historical_intent.anniversary_text accepts convention/repeat/mode/notification but ordinary goes to notification; recurring_intent.notification raises generic error. Two-sentence historical request then rejected supported Delhi/timezone; exact route cause unresolved. Annual profile inventory not published.
- Ekadashi automatic + Purnimanta + Adhika withheld (expected absence of coverage, not proof of algorithm failure). Ordinary both-Paksha yoga confirmed and persisted, silent, one hour. Point event within block allowed under existing policy; warning proposed.
- New civil scheduling requests intercepted by unfinished lunar clarification. Confirmed conversational defect. Future query 15 August 2027 withheld; root cause unknown; do not disable guards. Hindi/Hinglish and invalid time/duration concerns reported in prior summary but individual responses not retained here: reproduce rather than assert verified failure.
- /rules page 2, complete modify/cancel and conflict lifecycle, preference mutation, live paired receipts and delivery, actual maintenance, availability and expiry remain unverified. Do not treat prior numerical test tallies as independently supported. No private screenshots, personal dates, titles or raw records committed.

## Backlog (prior IDs preserved)
Legend H high, C critical priority for context isolation/testing, M medium, L low. Observed defects, scope gaps, proposed UX and verification are distinct; reproduce before fix.

### NLP
- NLP-01 H conversational phrasing instead of rigid syntax.
- NLP-02 H consistent typed routing/validation across parsers.
- NLP-03 C unrelated new request supersedes/suspends pending clarification safely.
- NLP-04 H Hindi bounded support; reproduce.
- NLP-05 H Hinglish bounded support; reproduce.
- NLP-06 H retain this-Tithi context, including historical event basis.
- NLP-07 H retain answered fields, ask only missing ones.
- NLP-08 H regression-test all bot-generated syntax.
- NLP-09 H explicit abort conversation (not schedule cancellation).
- NLP-10 H field-specific actionable validation.

### Panchang
- PAN-01 H reproduce future date lookup failure.
- PAN-02 H separate read computation from write qualification.
- PAN-03 H generic annual recurrence.
- PAN-04 H scalable reviewed annual profile preparation/publication.
- PAN-05 H preserve event instant vs sunrise, month and ordinal.
- PAN-06 H reproduce supported Delhi/timezone rejection.
- PAN-07 H qualified Adhika inventory.
- PAN-08 M explain terminology when necessary.
- PAN-09 H complete lunar recurrence confirmation.
- PAN-10 H controlled rolling coverage beyond 15 March 2027.
- PAN-11 H consistent ordinary/Adhika/both policies.
- PAN-12 H apply approved preferences to reduce questions.
Generic all 30 Tithis, 12 months, both conventions and Pakshas; retain skipped/repeated/uncertain safeguards, exact publication/owner approval, algorithm-level qualification policy. Full festival, Mahadvadashi, Parana/Hari Vasara and unsupported Kshaya remain deferred. No special-case anniversary hardcoding.

### Scheduling
- SCH-01 H proposed point-event overlap warning; preserve existing policy until reviewed.
- SCH-02 L omit unnecessary unspecified duration display.
- SCH-03 H strict time/duration validation.
- SCH-04 H natural duration and start/end ranges.
- SCH-05 H complete create/modify/cancel lifecycle tests.
- SCH-06 C new scheduling intent independent of stale context (NLP-03).
- SCH-07 H recurrence confirmation, not only first occurrence.
- SCH-08 M occupied blocks, points and potential clashes.
- SCH-09 M complete confirmation summary.

### Reminders
- REM-01 H consistent multiple offsets across recurrence.
- REM-02 H correct misleading offset errors.
- REM-03 H complete valid suggested syntax.
- REM-04 M explicit silent policy in preview.
- REM-05 H natural advance and at-start wording.
- REM-06 M conversational reminder modification.
- REM-07 M effective defaults and explicit overrides.
- REM-08 H actual delivery/receipt/duplicate acceptance.
Preserve max nine distinct supported offsets, explicit silent choice, no uncertain retry.

### Preferences
- PREF-01 M distinguish unset and effective.
- PREF-02 H natural preference changes.
- PREF-03 H reuse approved calendar preferences.
- PREF-04 M optional guided onboarding.
- PREF-05 M explain settings.
- PREF-06 H verify preview/approval/persistence/revision.
- PREF-07 H explicit > approved > safe default > clarify; immutable proposal snapshot.

### UX
- UX-01 M help lists settings.
- UX-02 M monthly lunar examples.
- UX-03 M plain language.
- UX-04 H inline clarification options.
- UX-05 H targeted errors.
- UX-06 L concise agenda.
- UX-07 M readable recurrence.
- UX-08 H full saved policy confirmation.
- UX-09 L optional rule filtering.
- UX-10 H reset conversation distinct from cancelling schedule.

### Security and operations (verification, not new defects)
SEC-01 durable approval audit; SEC-02 unauthorized mutation negatives; SEC-03 stale/replay safeguards; SEC-04 context isolation. OPS-01 actual delivery; OPS-02 duplicate prevention; OPS-03 actual attended 03:30 maintenance; OPS-04 backup continuity; OPS-05 availability/recovery; OPS-06 expiry; OPS-07 observed seven-day acceptance. Local-only custody accepted; test-clock maintenance rehearsal is not actual daily observation. Actual start was 1.6 seconds after authorized opening; report actual duration honestly.

## Resume workstreams (not assigned)
A unified intent/context; B generic calendar and publication; C scheduling/reminders; D preferences; E Telegram presentation; F integrated regression and security. Avoid overlapping file ownership. First reproduce observed failures using invented data at exact pin; baseline existing accepted paths. No application LLM calls. No live changes, main merge or M3 until separate approval. Definition of done: all core supported journeys and negative cases, exact examples, qualified read/write scope, preserved data/security, isolated native acceptance and separately authorized release/actual operational evidence. Proposed scope enhancements require review; do not turn every suggestion into mandatory blocker.
