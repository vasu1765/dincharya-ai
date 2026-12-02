# FEST-001A — Ekadashi observance evidence and qualification matrix

Status: **evidence and acceptance planning only.** No festival engine implementation, scheduling activation, migration, transport or personal-data change is authorized or performed. This builds on OC-001 commit `5ad627c445f1fe6f1077a5283c4d7d40fe505f6f` and preserves its Delhi/Purnimanta calculation candidate, source dispositions and explicit non-release boundary.

FEST-001B now adds the 2027 source qualification in [`ekadashi-2027-evidence.json`](../prototypes/panchang/ekadashi-2027-evidence.json), with the consolidated report in [`FEST001B_EKADASHI_QUALIFICATION.md`](FEST001B_EKADASHI_QUALIFICATION.md). It records Drik Smarta 2027, Drik ISKCON-specific 2027 and the official ISKCON Gurugram temple calendar. The Gurugram page uses standard ISKCON/GCal rules but is **not** the canonical GBC GCal edition. Shat Tila in 2027 is **Krishna Ekadashi, ordinal 26** on 2027-02-02; the earlier 2026 example remains a separate published fact. Synthetic cases remain distinct from these published rows.

FEST-001C independently benchmarks the existing evaluator against the 2027 fixture in [`FEST001C_EKADASHI_EVALUATOR_VERIFICATION.md`](FEST001C_EKADASHI_EVALUATOR_VERIFICATION.md). It does not change the evaluator, shared runtime or scheduling behavior.

## Source basis

| Source | Role | Established use | Status and boundary |
| --- | --- | --- | --- |
| IMD PAC 1948 SE (`EnglishRP2627.zip`) | Secondary | Complete daily Tithi labels for 22 March 2026–21 March 2027, including ordinary and Adhika months; useful for generic ordinal recurrence and timing checks | Pinned in OC-001; Central Station profile, not a Delhi sunrise label; not a Smarta/Vaishnava observance authority. |
| Drik Delhi 2027 Purnimanta PDF | Primary | Continuous Delhi sunrise/ordinal labels for all 365 days of 2027 | Pinned in OC-001; no festival-specific fasting rule is inferred from the daily grid. |
| Drik ISKCON Ekadashi list, New Delhi 2026 | ISKCON-specific supplement | Named Ekadashi dates, Tithi begin/end times, Parana windows and the Vyanjuli Mahadvadashi example | Pinned in OC-001. Drik states this list is independent of GCal but follows the same rules; it is **not** treated as authoritative GCal or as authority for all Vaishnava traditions. |
| Drik Smarta Ekadashi list, New Delhi 2027 | Primary Smarta | Complete 2027 Delhi Smarta list; 25 dates | Pinned in FEST-001B fixture; independent corroboration still required. |
| Drik ISKCON Ekadashi list, New Delhi 2027 | ISKCON-specific supplement | Complete 2027 Delhi ISKCON-specific list; 25 dates and Parana windows | Pinned in FEST-001B fixture; not a GCal substitute. |
| ISKCON Gurugram Vaishnava calendar 2027 | Official ISKCON temple publication | 25 Ekadashi dates and Parana windows using standard GCal rules | Pinned in FEST-001B fixture; not the canonical GBC GCal edition. |
| Drik Smarta Ekadashi 2027 isolated case | Partial primary evidence | Existing clear `2027-03-18` fixture in `observance-validation.json` | Not a complete Smarta horizon and not independent corroboration by itself. |
| Existing published 2023 grid | Prior calibration/regression | Retained OC-001 evidence | Not extended by this package. |
| ISKCON/Gaudiya GCal current edition | Required future primary for Gaudiya/Vaishnava selection | Needed for exact named-day, Mahadvadashi and Parana policy | Not yet acquired, digest-pinned or license-reviewed. Must not be substituted by the Drik ISKCON list. |
| Full Drik Smarta list for the intended horizon | Required future primary for Smarta profile | Needed beyond the isolated 2027 case | Not yet acquired; separate digest/license review required. |

The minimum evidence set for a future bounded implementation is: (1) complete Drik Smarta and ISKCON-specific lists for the same reviewed Delhi horizon, (2) the independently published GCal edition with verified provenance for Gaudiya/Vaishnava selection, and (3) a second independent source only for disputed, tied or near-boundary cases. Clear daily recurrence may use the existing OC-001 Delhi grid and PAC editions. A named tradition rule must not be inferred from a generic ordinal match alone.

## Evidence matrix

| Area | Established evidence | Tradition-specific or conflicting evidence | Unresolved requirements |
| --- | --- | --- | --- |
| Ordinary Ekadashi Tithi recurrence | Generic all-ordinal projection covers both Pakshas, both conventions, ordinary/Adhika policy and repeated/skipped outcomes in 2026–2027. Existing public dates and generic regressions are retained. | Ordinal 11/26 alone does not identify a fasting day for any tradition. | No persistent scheduling. Direct named-month evidence and a separately approved release scope remain required. |
| Smarta Ekadashi | Existing evaluator uses sunrise assignment and ordinals 11/26. The isolated 2027 Smarta case and the 2026 shared-date Mokshada cross-check are recorded. | Mokshada is a shared-date cross-check from an ISKCON-specific list, not independent Smarta authority. | Complete Drik Smarta horizon; second source for ties/disputes; exact repeated/skipped policy; explicit non-Drik corroboration. |
| ISKCON/Gaudiya Vaishnava Ekadashi | Drik ISKCON 2026 and 2027 plus the official ISKCON Gurugram 2027 list supply named dates, Tithi endpoints, Parana windows and Mahadvadashi examples. Shat Tila 2027-02-02 is a clear non-Mahadvadashi example and is **Krishna Ekadashi, ordinal 26**. | Drik explicitly says its list is independent of GCal. Equality with GCal is not established. Other Vaishnava traditions are not assumed identical. | Current GCal edition and publisher review; direct comparison with Drik; Gaudiya-specific Arunodaya, contamination, Mahadvadashi and Parana rules. |
| Arunodaya and Dashami contamination | Existing synthetic tests distinguish an Ekadashi interval that covers both Arunodaya and sunrise from residual Dashami at sunrise. | The repository's 96-minute pre-sunrise window is a conservative research policy, not an independently established universal rule. | Authoritative Arunodaya definition and duration; exact treatment when Tithi starts after Arunodaya, ends before sunrise, or Dashami remains at sunrise. |
| Mahadvadashi | Vyanjuli Mahadvadashi, 24 August 2026, is recorded with its Parana example. The current evaluator correctly withholds it without explicit evidence. | This is one named example, not a complete rule set. Ordinal-only inference is explicitly rejected. | Exact list and selection policy from an authoritative Vaishnava source; explicit positive test evidence; treatment of Padmini/Parama-like cases only as independently labelled. |
| Parana | Shat Tila 2027: 3 February 07:08–10:46. Vyanjuli 2026: 25 August 05:55–06:20. Both are published source-bound windows. | A published window does not establish the underlying Hari Vasara, Dwadashi-end or regional exception rule. | Authoritative Parana rule; before-sunrise and end-before-sunrise edge cases; tie/repeated-day handling; exact source binding. |

Cross-cutting conflicts and cautions:

- Drik ISKCON-list facts may corroborate a shared date but cannot establish Smarta authority.
- PAC Central Station labels are a distinct profile from Drik Delhi sunrise labels; the OC-001 distinction is retained.
- Adhika Jyeshtha in 2026 shows why an intercalation policy is explicit. The current evaluator excludes Adhika unless the rule says otherwise; a future tradition profile must state its own policy rather than silently reinterpret it.
- No user's sampradaya or religious preference is inferred.

## Minimum positive and negative cases

The machine-readable plan is [`fest001a-observance-test-plan.json`](../prototypes/panchang/fest001a-observance-test-plan.json). It contains expected statuses and required source bindings only; no executable engine test is added.

### Ordinary recurrence

1. Positive: clear Shukla Ekadashi at a Delhi sunrise.
2. Positive: clear Krishna Ekadashi at a Delhi sunrise.
3. Positive: repeated interval returns a review result by default and a deterministic date only with explicit first/last policy.
4. Positive: skipped interval is withheld, never moved to another day.
5. Positive: Adhika occurrence is admitted only when the reviewed profile explicitly allows it.
6. Negative: invalid interval, malformed ordinal, non-ordinary month when ordinary is required, duplicate identity or corrupted reference input.

### Smarta

1. Positive: Ekadashi interval is present at sunrise and the published Smarta date matches.
2. Negative: Dashami remains at sunrise; no Ekadashi date is selected.
3. Negative: Ekadashi ends before sunrise; no observance is invented on the prior or following day.
4. Negative: partial overlap or model disagreement is withheld.
5. Negative: a shared date from an ISKCON-specific list is not accepted as Smarta authority without an independent Smarta source.

### ISKCON/Gaudiya Vaishnava

1. Positive: interval spans the reviewed Arunodaya-to-sunrise window and the published ISKCON/Gaudiya date matches.
2. Positive: explicit non-Mahadvadashi evidence admits the ordinary predicate, as in the existing Shat Tila example.
3. Negative: Dashami remains at Arunodaya/sunrise; no Ekadashi is selected.
4. Negative: interval starts after Arunodaya or ends before sunrise; no implicit day shift.
5. Negative: required evidence is absent or the wrong evidence token is supplied.
6. Negative: Drik ISKCON-list equality with GCal is assumed without a direct published comparison.

### Mahadvadashi

1. Negative: Vyanjuli Mahadvadashi, 24 August 2026, is withheld when only the ordinary Ekadashi predicate and no named evidence are available.
2. Negative: a Mahadvadashi date is not inferred from ordinal 12/27, month name or an unstated exception.
3. Positive, future only: a named Mahadvadashi selection is admitted when the exact authoritative rule and source-bound fact are supplied.
4. Negative: one example is not generalized into a rule for all Vaishnava traditions.

### Parana

1. Positive: a published Parana window after sunrise is retained as source-bound evidence.
2. Negative: no Parana is invented before sunrise, after an end-before-sunrise Dwadashi, or when the window is incomplete.
3. Negative: a Parana window is not used to select the fasting day by itself.
4. Positive, future only: explicit Hari Vasara/Dwadashi-end/regional policy, once independently reviewed, may derive or validate a window.
5. Negative: missing or ambiguous source binding fails closed.

### Cross-profile and integrity

1. Same-day Smarta/ISKCON results consolidate with neutral labels; different-day results remain distinct.
2. One tradition withheld does not fabricate a result for the other.
3. Corrupted digest, symlinked/unexpected source, wrong location/timezone or incomplete day grid fails closed.
4. No evaluated engine output is used as an expected value in fixtures.

## Acceptance gates

- No engine implementation in FEST-001A.
- Future implementation requires separately reviewed source acquisition, license/provenance decisions and a synthetic-only test run.
- Persistent scheduling, notification, n8n/gateway wiring and live delivery remain separately gated.
- Current evaluator behavior and accepted OC-001/M2 gates are not changed by this planning package.
