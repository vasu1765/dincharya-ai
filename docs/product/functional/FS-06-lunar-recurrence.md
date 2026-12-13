# FS-06 Lunar (Tithi) recurrence

**Purpose:** ordinary monthly and annual lunar rules from reviewed Delhi forecast profiles: Purnimanta and Amanta, ordinary or Adhika months, one or both Pakshas, and the owner's approval mode.

**Sources:** `dincharya/lunar_natural.py`, `dincharya/feedback_intent.py: parse_followup`, `dincharya/lunar_persistence.py`, `dincharya/daily_live.py` (`natural_lunar_preview`, `generic_lunar_draft`, `lunar_pair_draft`, `lunar_preview`, `monthly_dashami_preview`, `generic_lunar_preview`), `database/personal/0009`, `0012`, `0014` to `0018`, `0028`, `0032`, `database/experimental/unified/e0035_05`, `e0035_08`; `docs/M2_UNIFIED_LUNAR_CAPABILITY.md`, `docs/M2_MULTI_PAKSHA_CHECKPOINT.md`, `docs/M2_NATURAL_LUNAR_INTENT.md`, `docs/M2_CALENDAR_ALGORITHM_POLICY.md`, `docs/M2_COMPLETION_READINESS.md`.

**Highest evidence level: E3 Synthetic native** with invented profiles (unified 972/972 at `ae68c7f`; lunar capability rows L01 to L12 are partly COVERED-SQL-UNEXECUTED in the capability matrix but executed in the unified native run). Algorithm rehearsals are E2. Recurrence confirmation on **real** rules awaits publication (SCH-07, PAN-09: class I). No E4/E5.

Related: [FS-07](FS-07-historical-panchang.md), [FS-08](FS-08-calendar-qualification.md), [FS-09](FS-09-forecast-publication.md), [FS-11](FS-11-conflict-override.md), [FS-12](FS-12-held-occurrences.md).

## Register mapping
| ID | Class | Note |
| --- | --- | --- |
| PAN-03, PAN-11 | R | generic annual and consistent ordinary/Adhika/both |
| PAN-04, PAN-07 | I | reviewed publication, Adhika inventory (needs real publication) |
| PAN-09, SCH-07 | I | complete confirmation on real rules |
| PAN-12, PREF-03 | R | approved preferences reduce questions |
| REM-03 | R | anniversary hint round trip |
| NLP-06 | R | this-Tithi context |
| Kshaya, Mahadvadashi, Parana/Hari Vasara, festivals | owner-deferred | withheld |

```mermaid
flowchart TD
  R[Lunar request] --> P[lunar_natural.parse]
  P -- missing field --> Q[One question FS-02]
  P -- complete --> M{Paksha both?}
  M -- yes --> PAIR[ui_draft_lunar_pair]
  M -- no --> MATCH[ui_matching_lunar_profiles: exactly one profile]
  MATCH -- none or many --> N[No schedule proposed]
  MATCH -- one --> G[ui_draft_generic_lunar]
  PAIR --> V[Preview with provenance and Confirm]
  G --> V
  V -- Confirm --> A[Journal-bound approval FS-16]
```

## FS-06.1 Requesting a lunar rule
- **Requirement identifier:** FS-06.1
- **Purpose:** recognise a bounded lunar request and ask only what is missing.
- **Supported commands and natural-language inputs:** `Schedule yoga every Krishna Dashami at 7 AM`; `Schedule yoga every Dashami in both Pakshas at 6 AM`; `Schedule puja every Shukla Purnima at 6 AM`; `Schedule a yoga session every Ekadashi at 6 AM for one hour`; annual with a month; "same tithi" after a Panchang answer; `Remind me "Anniversary" every year at 7 AM; Purnimanta; ordinary; review` after `/panchang`; historical anniversary (FS-07.3); Hindi/Hinglish bounded.
- **Preconditions:** daily profile; Delhi only.
- **Business rules:** needs a write verb and a Tithi (or "same tithi"). Purnima implies Shukla, Amavasya Krishna; monthly without a Paksha means both. One Tithi, Paksha, month; `or`, `either`, `/`, negation rejected. Location or timezone other than Delhi, festival/fast words (vrat, smarta, vaishnava, iskcon) are withheld. Convention, intercalation and repeat policy come from the request or saved settings; if neither, "Choose Amanta or Purnimanta and ordinary or Adhika."
- **Step-by-step process flow:** `parse` -> `missing` (ask title, frequency, Tithi, Paksha, clock, month for annual, approval) -> `natural_lunar_preview`.
- **Relevant state transitions:** FS-02 state model.
- **Approval requirements:** see FS-06.4.
- **Expected outcomes:** preview or one clarifying question.
- **Error handling:** "No unique qualified lunar profile is available for this rule. No schedule was proposed."; "This lunar date is awaiting validation."; "Lunar calculation is temporarily unavailable. No schedule was created."
- **Edge cases:** Ekadashi/Smarta/Vaishnava observance rules are never substituted by ordinary Tithi; observance text gives "This observance needs a reviewed tradition and date rule."
- **Database impact:** read: `beta.ui_matching_lunar_profiles`, `lunar_profile`, `lunar_forecast`.
- **Implementation paths and relevant functions:** `lunar_natural.parse/missing`, `daily_live.natural_lunar_preview`, `feedback_intent.parse_followup`.
- **Associated automated tests:** `tests/test_lunar_natural.py`, `tests/test_m2_context_safe.py`, `tests/test_m2_feedback_regressions.py`, `tests/test_lunar_application.py`.
- **Manual acceptance examples:** the first two above; answer "7 AM" then "first only".
- **Known limitations:** English main; no festival scheduling; monthly dev route only ordinary Krishna Dashami.
- **Evidence level:** E2 (parse), E3 (draft against invented profiles).

## FS-06.2 Conventions, Adhika and repeat policy
- **Requirement identifier:** FS-06.2
- **Purpose:** be explicit about month naming and unusual days.
- **Supported inputs:** `Purnimanta`/`Amanta`, `ordinary`/`adhika`/`both`, `review`/`first`/`last` (repeat policy); `; point`; durations; offsets.
- **Preconditions:** a profile exists for the exact rule (frequency, ordinal 1 to 30, month for annual, convention, intercalation, repeat policy, birth basis).
- **Business rules:** a month is Adhika only if the profile says so; a stated type that disagrees with the derived month is refused ("The event does not match the preferred month type."). Forecast dispositions: `selected`, `repeated_selected` (only with first/last), `skipped`, `repeated` (review), `guarded` (sunrise within 300 s), `unsupported`; non-selected dates are withheld and never replaced by a Gregorian date. Identity of each occurrence is stable across split windows.
- **Process, transitions, approval:** as FS-06.1 and 06.4.
- **Expected outcomes:** preview line "Common coverage ... · N withheld".
- **Error handling:** "That tithi was skipped at sunrise...", "That tithi repeats at sunrise. A reviewed first or last policy is required.", "The lunar date is ambiguous under the approved calendar and sunrise safeguards."
- **Edge cases:** Kshaya deferred by owner; withheld dates appear in the withheld count only.
- **Database impact:** `lunar_generic_rule`, `lunar_generic_occurrence`, `lunar_profile`, `lunar_forecast`.
- **Implementation paths:** `lunar_persistence.validate_bundle`, `daily_live.lunar_preview`.
- **Associated automated tests:** `tests/test_lunar_persistence.py`, `tests/test_lunar_no_safe_occurrence.py`, `tests/test_lunar_annual.py`, `tests/lunar_acceptance.sql`.
- **Manual acceptance examples:** request a rule whose profile marks one date `repeated`: the date is withheld.
- **Known limitations:** Mahadvadashi, Parana/Hari Vasara, Kshaya not implemented.
- **Evidence level:** E3 (invented profiles).

## FS-06.3 Both Pakshas (paired rules)
- **Requirement identifier:** FS-06.3
- **Purpose:** one confirmation that creates a Shukla and a Krishna member atomically.
- **Supported inputs:** `... in both Pakshas ...`, or monthly with a Tithi and no Paksha.
- **Preconditions:** compatible qualified coverage for both members.
- **Business rules:** common coverage only; all-or-nothing batch; approval mode applies to both.
- **Process:** `lunar_pair_draft` -> `ui_draft_lunar_pair` -> preview showing Shukla and Krishna first dates.
- **Transitions:** proposal active creates `lunar_rule_member` rows (0015).
- **Approval:** FS-06.4.
- **Expected outcomes:** "Common coverage D through D · N withheld". **Errors:** "No unique compatible coverage for both Pakshas. No schedule was proposed."
- **Edge cases:** conflict withholds the entire batch (L04/L07 in the capability matrix).
- **Database impact:** `lunar_rule_member`, `project_lunar_members`.
- **Implementation paths:** `daily_live.lunar_pair_draft`.
- **Associated automated tests:** `tests/test_lunar_natural.py` (pair), `tests/lunar_members_acceptance.sql`, `tests/experimental_unified`.
- **Manual acceptance examples:** `Schedule yoga every Dashami in both Pakshas at 6 AM`.
- **Known limitations:** pair modify not supported.
- **Evidence level:** E3.

## FS-06.4 Approval modes
- **Requirement identifier:** FS-06.4
- **Purpose:** the owner chooses whether future occurrences need review.
- **Supported inputs:** answer `first only`, `this year only`, `first occurrence only` or `automatic`, `auto`; with a profile hash `/lunar-rule PROFILE first|auto HH:MM TITLE[; duration N][; reminders]`.
- **Preconditions:** approval question answered (only a pure mode answer plus repeat clauses is accepted).
- **Business rules:** `first` = first occurrence only, later dates need review; `auto` = automatic within that exact profile (never beyond its end). Any other reply: "Reply first only or automatic." Provenance line states algorithm calculation, independently corroborated or synthetic evidence. Confirm is journal-bound; the lunar SQL approval functions do not re-check eligibility (application layer does: accepted debt).
- **Process:** preview -> Confirm -> `ui_decide_v2`/journal -> projection with fresh qualification check.
- **Transitions:** `draft -> active`; qualification withdrawal fences rule.
- **Expected outcomes:** "Automatic within this exact profile" / "First occurrence only. Future dates require review."
- **Errors:** "This profile has no eligible reviewed date."
- **Edge cases:** conflicts need the override approval in FS-11.
- **Database impact:** `lunar_qualification_grant`, `lunar_profile_withdrawal`; `ui_draft_generic_lunar`.
- **Implementation paths:** `generic_lunar_draft`, `generic_lunar_preview`.
- **Associated automated tests:** `tests/test_lunar_approval_contract.py`, `tests/test_lunar_postgres.py`.
- **Manual acceptance examples:** reply "automatic" to the approval question.
- **Known limitations:** `or` guard and declined-word guard (accepted debt, FS-02.2).
- **Evidence level:** E3 (NLP-03 native at `1027820`).

## Open inconsistencies
- `docs/M2_UNIFIED_LUNAR_CAPABILITY.md` labels 9 of 12 rows COVERED-SQL-UNEXECUTED; the later unified acceptance reports them executed (972/972). The matrix was not updated.
- `/lunar-rule` is described as internal in tests but typed use works.
