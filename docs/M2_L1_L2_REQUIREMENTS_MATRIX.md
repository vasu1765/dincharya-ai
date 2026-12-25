# Milestone 2 Level 1 and Level 2 requirements matrix

[FINAL-01 acceptance ledger](engineering/FINAL-01.md) supersedes the historical pending lists below.
Use the [consumption record](engineering/FINAL-01-GRANTS.md) before selecting any native task.
Civil 22/22, lunar 13/13, restart 4/4, amended expiry 3/3 and focused Telegram 4/4 local and 3/3 live passed. OD-27 reconciled. KVM guest acceptance and Level 3 remain open. Keep personal operation under STOP.

The [canonical feedback register at 539712a](https://github.com/vasu1765/dincharya-ai/blob/539712aa0fc1750beeda44e00ea0f15492d2cf2e/docs/governance/M2_FEEDBACK_REGISTER.md) contains 67 original items. This matrix carries forward 36 historical resolved items (R), 18 deferred items (D), five publication-gated mandatory items (I), and eight mandatory operational items (M). PAN-13 through PAN-15 are tracked separately from the original count.

The evidence column preserves the register grade within its recorded scope. E0 is design or unverified, E1 is mock-only, E2 is deterministic offline evidence, E3 is scoped synthetic native evidence, E4 is actual-data rehearsal, and E5 is owner-accepted live evidence. Mapping a case is traceability only. In particular, E3 on an I row is synthetic evidence and E3 on an operational M row does not satisfy the actual-delivery or operational requirement.

- Level 1 reads the [accepted 20-case civil manifest](../tools/uat/isolated/civil-functional-manifest.json) and its [22-case candidate successor](../tools/uat/isolated/civil-functional-manifest-v2.json), the [13-case lunar manifest](../tools/uat/isolated/lunar-functional-manifest.json), and the [Package B timeshift Adhika manifest](../tools/uat/isolated/timeshift-adhika-manifest.json). Historical civil acceptance was at `2d971b6` and historical lunar acceptance at `545f8e5`. Both appended civil cases passed in G2 and the adopted successor. Package B requires native execution.
- Worker acceptance uses [OD-27](evidence/l1l2/native/README.md) plus the same-cluster and expiry cases in [FINAL-01](engineering/FINAL-01.md). Telegram uses the D26 journeys. The Level 2 links below give the scope reference. Credit only executed journeys and their recorded assertions. The 18 live and 23 local journeys overlap. [Focused follow-up](engineering/reviews/FINAL-01-TELEGRAM.md)
- OD-19 waived the remaining elapsed seven-day observation only. OPS-03 through OPS-06 retain their specific Level 3 gates. OPS-07 retains the owner observation and waiver record without a seven-day runtime claim. [Canonical operational evidence](https://github.com/vasu1765/dincharya-ai/blob/539712aa0fc1750beeda44e00ea0f15492d2cf2e/docs/governance/M2_OPERATIONAL_EVIDENCE.md)
- OD-22 requires Levels 1, 2 and 3 for M2 exit. OD-09 exact execution authorization and publication/custody authority remain separate. [Integrated programme](M2_L1_L2_COMPLETION_01.md)

| Item | Requirement | Disposition | Level 1 case IDs and scope | Level 2 case IDs and scope | Evidence |
| --- | --- | --- | --- | --- | --- |
| NLP-01 | Conversational phrasing instead of rigid syntax (H) | Deferred (D) | Out of scope | Out of scope | E0 |
| NLP-02 | Consistent typed routing/validation across parsers (H) | Deferred (D) | Out of scope | Out of scope | E0 |
| NLP-03 | Unrelated new request supersedes/suspends pending clarification safely (C) | Historical (R) | No equivalent case for unrelated requests clearing pending context | [D26 journey scope](QUALIFICATION.md) | E3 |
| NLP-04 | Hindi bounded support. reproduce (H) | Deferred (D) | Out of scope | Out of scope | E2 |
| NLP-05 | Hinglish bounded support. reproduce (H) | Deferred (D) | Out of scope | Out of scope | E2 |
| NLP-06 | Retain this-Tithi context, including historical event basis (H) | Historical (R) | LUN-HISTORICAL-ANNUAL, LUN-ANNUAL-BASIS (historical follow-up and retained basis) | [D26 journey scope](QUALIFICATION.md) | E2 |
| NLP-07 | Retain answered fields, ask only missing ones (H) | Deferred (D) | Out of scope | Out of scope | E0 |
| NLP-08 | Regression-test all bot-generated syntax (H) | Historical (R) | No printed-syntax round-trip case | No assigned case | E2 |
| NLP-09 | Explicit abort conversation, not schedule cancellation (H) | Historical (R) | No /abort case | No assigned case | E3 |
| NLP-10 | Field-specific actionable validation (H) | Historical (R) | CIV-CLARIFY (curated reply subset) | [D26 journey scope](QUALIFICATION.md) | E2 |
| PAN-01 | Reproduce future date lookup failure (H) | Historical (R) | LUN-HISTORICAL-ANNUAL, LUN-ANNUAL-BASIS (lookup path, historical dates only) | [D26 journey scope](QUALIFICATION.md) | E3 |
| PAN-02 | Separate read computation from write qualification (H) | Historical (R) | LUN-HISTORICAL-ANNUAL, LUN-NO-PUBLICATION | [D26 journey scope](QUALIFICATION.md) | E2 |
| PAN-03 | Generic annual recurrence (H) | Historical (R) | LUN-HISTORICAL-ANNUAL, LUN-ANNUAL-BASIS | [D26 journey scope](QUALIFICATION.md) | E2 |
| PAN-04 | Scalable reviewed annual profile preparation/publication (H) | Mandatory, publication-gated (I) | LUN-NO-PUBLICATION, LUN-ANNUAL-BASIS, LUN-WITHDRAWN-PAIR (synthetic publication boundary) | No assigned case | E3 synthetic. actual publication or real rule evidence pending |
| PAN-05 | Preserve event instant vs sunrise, month and ordinal (H) | Historical (R) | LUN-HISTORICAL-ANNUAL, LUN-ANNUAL-BASIS | [D26 journey scope](QUALIFICATION.md) | E2 |
| PAN-06 | Reproduce supported Delhi/timezone rejection (H) | Historical (R) | LUN-HISTORICAL-ANNUAL, LUN-ANNUAL-BASIS (qualified Delhi path) | [D26 journey scope](QUALIFICATION.md) | E2 |
| PAN-07 | Qualified Adhika inventory (H) | Mandatory, publication-gated (I) | LUN-ADHIKA-BOUND (historical admission/refusal). ADH-TS-BIND, ADH-TS-OUT-OF-HORIZON, ADH-TS-ORDINARY-MISMATCH, ADH-TS-POSITIVE (Package B pending native) | No assigned case | E3 synthetic. actual publication or real rule evidence pending |
| PAN-08 | Explain terminology when necessary (M) | Deferred (D) | Out of scope | Out of scope | E0 |
| PAN-09 | Complete lunar recurrence confirmation (H) | Mandatory, publication-gated (I) | LUN-PAN15-SINGLE, LUN-PAN15-PAIR, LUN-WITHHELD, LUN-WITHDRAWN-PAIR, LUN-LIFECYCLE | [D26 journey scope](QUALIFICATION.md) | E3 synthetic. actual publication or real rule evidence pending |
| PAN-10 | Controlled rolling coverage beyond 15 March 2027 (H) | Mandatory, publication-gated (I) | LUN-COVERAGE-GAP, LUN-PAN15-SINGLE, LUN-PAN15-PAIR, LUN-AMBIGUOUS (reviewed window selection) | No assigned case | E3 synthetic. actual publication or real rule evidence pending |
| PAN-11 | Consistent ordinary/Adhika/both policies (H) | Historical (R) | LUN-PAN15-SINGLE, LUN-PAN15-PAIR, LUN-ADHIKA-BOUND. ADH-TS-ORDINARY-MISMATCH, ADH-TS-POSITIVE (B pending native) | [D26 journey scope](QUALIFICATION.md) | E2 |
| PAN-12 | Apply approved preferences to reduce questions (H) | Historical (R) | LUN-PAN15-SINGLE (explicit choice versus approved defaults) | [D26 journey scope](QUALIFICATION.md) | E3 |
| SCH-01 | Point-event overlap warning. keep existing policy until reviewed (H) | Historical (R) | CIV-CONFLICT, CIV-CONFLICT-APPROVAL, CIV-GREGORIAN-CONFLICT, LUN-CONFLICT-OVERRIDE (disclosure and override) | [D26 journey scope](QUALIFICATION.md) | E3 |
| SCH-02 | Omit unnecessary unspecified duration display (L) | Deferred (D) | Out of scope | Out of scope | E0 |
| SCH-03 | Strict time/duration validation (H) | Historical (R) | CIV-RANGE-OFFSETS, CIV-CLARIFY (bounded examples) | [D26 journey scope](QUALIFICATION.md) | E3 |
| SCH-04 | Natural duration and start/end ranges (H) | Historical (R) | CIV-RANGE-OFFSETS, CIV-RELATIVE-POINT, CIV-MODIFY-CANCEL | [D26 journey scope](QUALIFICATION.md) | E3 |
| SCH-05 | Complete create/modify/cancel lifecycle tests (H) | Historical (R) | CIV-DAILY, CIV-WEEKLY, CIV-YEARLY, CIV-MONTHLY, CIV-MODIFY-CANCEL, CIV-PAUSE-RESUME, LUN-LIFECYCLE, CIV-GREGORIAN-SKIP-INVALID (candidate E2), CIV-GREGORIAN-ORDINAL-WEEKDAY (candidate E2) | [D26 journey scope](QUALIFICATION.md) | E3 historical. Native evidence for the two candidate cases is pending. |
| SCH-06 | New scheduling intent independent of stale context (C) | Historical (R) | No stale-conversation-state scheduling case | [D26 journey scope](QUALIFICATION.md) | E3 |
| SCH-07 | Recurrence confirmation, not only first occurrence (H) | Mandatory, publication-gated (I) | CIV-CONFLICT-APPROVAL, CIV-GREGORIAN-INTERVAL, LUN-PAN15-PAIR, LUN-WITHHELD, LUN-CONFLICT-OVERRIDE | [D26 journey scope](QUALIFICATION.md) | E3 synthetic. actual publication or real rule evidence pending |
| SCH-08 | Occupied blocks, points and potential clashes (M) | Historical (R) | CIV-CONFLICT, CIV-GREGORIAN-CONFLICT (overlap evidence. historical availability oracle retained) | [D26 journey scope](QUALIFICATION.md) | E3 |
| SCH-09 | Complete confirmation summary (M) | Deferred (D) | Out of scope | Out of scope | E0 |
| REM-01 | Consistent multiple offsets across recurrence (H) | Historical (R) | CIV-RANGE-OFFSETS, CIV-GREGORIAN-INTERVAL, CIV-GREGORIAN-SKIP-INVALID, CIV-GREGORIAN-ORDINAL-WEEKDAY, LUN-PAN15-PAIR | [D26 journey scope](QUALIFICATION.md) | E3 |
| REM-02 | Correct misleading offset errors (H) | Historical (R) | No offset-error wording case | No assigned case | E2 |
| REM-03 | Complete valid suggested syntax (H) | Historical (R) | CIV-RANGE-OFFSETS, LUN-HISTORICAL-ANNUAL (accepted inputs. printed hints covered historically) | No assigned case | E2 |
| REM-04 | Explicit silent policy in preview (M) | Historical (R) | CIV-DAILY, CIV-RELATIVE-POINT (silent persistence) | [D26 journey scope](QUALIFICATION.md) | E3 |
| REM-05 | Natural advance and at-start wording (H) | Historical (R) | CIV-RANGE-OFFSETS, CIV-GREGORIAN-INTERVAL (bounded syntax and materialized slots) | [D26 journey scope](QUALIFICATION.md) | E3 |
| REM-06 | Conversational reminder modification (M) | Deferred (D) | Out of scope | Out of scope | E0 |
| REM-07 | Effective defaults and explicit overrides (M) | Historical (R) | LUN-PAN15-SINGLE, LUN-PAN15-PAIR, CIV-MODIFY-CANCEL (preference binding) | [D26 journey scope](QUALIFICATION.md) | E3 |
| REM-08 | Actual delivery/receipt/duplicate acceptance (H) | Mandatory (M) | CIV-WORKER (legacy scope). [OD-27](evidence/l1l2/native/README.md) | [D26 journey scope](QUALIFICATION.md) | E3 worker and dedicated test delivery. Personal L3 pending. |
| PREF-01 | Distinguish unset and effective (M) | Historical (R) | CIV-MODIFY-CANCEL, LUN-PAN15-SINGLE (snapshot and effective setting witnesses) | [D26 journey scope](QUALIFICATION.md) | E3 |
| PREF-02 | Natural preference changes (H) | Deferred (D) | Out of scope | Out of scope | E0 |
| PREF-03 | Reuse approved calendar preferences (H) | Historical (R) | LUN-PAN15-SINGLE, LUN-PAN15-PAIR | [D26 journey scope](QUALIFICATION.md) | E3 |
| PREF-04 | Optional guided onboarding (M) | Deferred (D) | Out of scope | Out of scope | E0 |
| PREF-05 | Explain settings (M) | Deferred (D) | Out of scope | Out of scope | E0 |
| PREF-06 | Verify preview/approval/persistence/revision (H) | Historical (R) | CIV-RANGE-OFFSETS, CIV-MODIFY-CANCEL, LUN-PAN15-PAIR (preview and snapshot effects) | [D26 journey scope](QUALIFICATION.md) | E3 |
| PREF-07 | Explicit > approved > safe default > clarify. immutable proposal snapshot (H) | Historical (R) | CIV-MODIFY-CANCEL, LUN-PAN15-SINGLE, LUN-PAN15-PAIR (snapshot and explicit override subset) | [D26 journey scope](QUALIFICATION.md) | E3 |
| UX-01 | Help lists settings (M) | Historical (R) | No /help settings-list case | No assigned case | E2 |
| UX-02 | Monthly lunar examples (M) | Historical (R) | LUN-PAN15-SINGLE, LUN-PAN15-PAIR (monthly journeys. help text covered historically) | No assigned case | E2 |
| UX-03 | Plain language (M) | Deferred (D) | Out of scope | Out of scope | E0 |
| UX-04 | Inline clarification options (H) | Deferred (D) | Out of scope | Out of scope | E0 |
| UX-05 | Targeted errors (H) | Historical (R) | CIV-CLARIFY, LUN-NO-PUBLICATION (bounded replies) | [D26 journey scope](QUALIFICATION.md) | E2 |
| UX-06 | Concise agenda (L) | Deferred (D) | Out of scope | Out of scope | E0 |
| UX-07 | Readable recurrence (M) | Deferred (D) | Out of scope | Out of scope | E0 |
| UX-08 | Full saved policy confirmation (H) | Deferred (D) | Out of scope | Out of scope | E0 |
| UX-09 | Optional rule filtering (L) | Deferred (D) | Out of scope | Out of scope | E0 |
| UX-10 | Reset conversation distinct from cancelling schedule (H) | Historical (R) | No /abort case | No assigned case | E3 |
| SEC-01 | Durable approval audit | Historical (R) | CIV-CALLBACKS, CIV-STALE-APPROVAL, CIV-GREGORIAN-EXCEPTIONS, LUN-PAN15-PAIR, LUN-CONFLICT-OVERRIDE | [D26 journey scope](QUALIFICATION.md) | E3 |
| SEC-02 | Unauthorized mutation negatives | Historical (R) | CIV-MODIFY-CANCEL, CIV-CALLBACKS, CIV-GREGORIAN-EXCEPTIONS, LUN-PAN15-PAIR | [D26 journey scope](QUALIFICATION.md) | E3 |
| SEC-03 | Stale/replay safeguards | Historical (R) | CIV-CALLBACKS, CIV-STALE-APPROVAL, CIV-GREGORIAN-EXCEPTIONS, LUN-CONFLICT-OVERRIDE, LUN-LIFECYCLE | [D26 journey scope](QUALIFICATION.md) | E3 |
| SEC-04 | Context isolation | Historical (R) | CIV-CALLBACKS, LUN-PAN15-PAIR (foreign actor only. stale context covered historically) | [D26 journey scope](QUALIFICATION.md) | E3 |
| OPS-01 | Actual delivery | Mandatory (M) | CIV-WORKER (legacy scope). CIV-PAUSE-RESUME (schedule state only). [OD-27](evidence/l1l2/native/README.md) | [D26 journey scope](QUALIFICATION.md) | E3 worker and dedicated test delivery. Personal L3 pending. |
| OPS-02 | Duplicate prevention | Mandatory (M) | CIV-WORKER (legacy scope). [OD-27](evidence/l1l2/native/README.md) | [D26 journey scope](QUALIFICATION.md) | E3 worker and dedicated test delivery. Personal L3 pending. |
| OPS-03 | Actual attended 03:30 maintenance | Mandatory (M) | Level 3 | Level 3 | E2 |
| OPS-04 | Backup continuity | Mandatory (M) | Level 3 | Level 3 | E3 |
| OPS-05 | Availability/recovery | Mandatory (M) | Level 3 | Level 3 | E3 |
| OPS-06 | Expiry | Mandatory (M) | Level 3 | Level 3 | E2 |
| OPS-07 | Observed seven-day acceptance | Historical owner disposition (M) | OD-19 waiver for remaining observation | Level 3 | E0 |

## Follow-ups outside the original count

| Item | Requirement | Disposition | Level 1 case IDs and scope | Level 2 case IDs and scope | Evidence |
| --- | --- | --- | --- | --- | --- |
| PAN-13 | Sunrise and sunset display in lookup replies | Deferred, non-blocking | Out of scope | Out of scope | E0 |
| PAN-14 | Annual historical Tithi search past an elapsed current-year occurrence | Mandatory correction implemented in PR #51 | LUN-HISTORICAL-ANNUAL, LUN-ANNUAL-BASIS | [D26 journey scope](QUALIFICATION.md) | E3 at accepted PR #51 scope. successor lunar native regression passed |
| PAN-15 | Single and paired ordinary monthly lunar coverage | Mandatory correction implemented in PR #51 | LUN-NO-PUBLICATION, LUN-COVERAGE-GAP, LUN-PAN15-SINGLE, LUN-PAN15-PAIR, LUN-AMBIGUOUS, LUN-WITHDRAWN-PAIR | [D26 journey scope](QUALIFICATION.md) | E3 at accepted PR #51 scope. successor lunar native regression passed, real CP6 publication pending |

## Owner decision pending

Package C review item C-4 asks whether festival-named titles should be allowed
for yearly civil rules explicitly scheduled on a Gregorian month and day.
These requests currently create civil drafts for the specified Gregorian date.
The owner will decide whether to keep that behaviour. The observance and lunar
qualification requirements continue to apply.

## Integrated candidate regression

The current civil plan binds CIV-BIND and CIV-GREGORIAN-UPGRADE for fresh schema, gateway attachment and the representative upgrade witness. It retains CIV-GREGORIAN-POLICY, CIV-GREGORIAN-EXCEPTIONS and CIV-GREGORIAN-REPROJECTION for clamp, count/end, occurrence edits and rolling projection. The two appended cases add skip-invalid dates and ordinal weekdays. The candidate lunar plan retains LUN-BIND and LUN-LIFECYCLE for scope, confirmed cancellation, fresh replacement, pause and the resume fence. The signed calendar-title, weekday and relative-date correction tests in [Package C](evidence/l1l2/C-handoff.md) carry E2 evidence.
