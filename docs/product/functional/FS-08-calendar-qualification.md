# FS-08 Calendar qualification and withheld dates

**Purpose:** what makes a lunar date schedulable: conventions, the Delhi profile, the sunrise guard, algorithm qualification and withholding.

**Sources:** `dincharya/lunar_algorithm.py`, `lunar_qualification.py`, `lunar_persistence.py`, `lunar_candidate.py`, `lunar_environment.py`, `prototypes/panchang/`; `database/personal/0007`, `0014`, `0016` to `0018`, `0028`, `0032`; `docs/M2_CALENDAR_ALGORITHM_POLICY.md` (owner decision, 3 Dec 2026), `docs/OC001_CALENDAR_QUALIFICATION.md`, `docs/CAL00*`, `docs/evidence/algorithm/`.

**Highest evidence level: E3 Synthetic native** (run 3 qualification, withheld and race gates, native attempt 3 `8cdd161`). Bounded algorithm and historical evidence: E2. Real profile publication: not done.

## Register mapping
PAN-02, PAN-03, PAN-05, PAN-11 R; PAN-04, PAN-07 I (real publication); PAN-10 I (FS-09); PAN-08 D. Owner deferrals: Kshaya, Mahadvadashi, Parana/Hari Vasara, festivals.

```mermaid
flowchart TD
  S[Reviewed algorithm scope: engine, kernel, wheels, ephemeris, families, range] --> F[Forecast per rule and window]
  F --> D{Disposition}
  D -- selected --> OK[Schedulable]
  D -- skipped / repeated / guarded / unsupported --> W[Withheld, never substituted]
  OK --> G[Publication grant FS-09]
```

## FS-08.1 Calendar conventions and Delhi profile
- **Requirement identifier:** FS-08.1
- **Purpose:** fix what a Tithi date means.
- **Supported inputs:** convention words Amanta/Purnimanta; `/settings set lunar_convention`.
- **Preconditions:** none for reads.
- **Business rules:** Delhi, Asia/Kolkata only; apparent geocentric Tithi; both conventions never inferred; sunrise by two models (`upper_limb_50`, `pac_47_hypothesis`); no tradition inferred.
- **Process flow:** FS-07 read or forecast generation. **Transitions:** none. **Approval:** none.
- **Outcomes/errors:** "Historical location or calculation profile requires review".
- **Edge cases:** profile `drik-delhi-pac-corroboration-v1` in preferences.
- **Database impact:** `lunar_reference`, `monthly_dashami_calendar` (0007, 0009).
- **Implementation:** `historical_panchang.PROFILE`, `preferences.DELHI_PROFILE`.
- **Tests:** `tests/test_panchang_reference_policy.py`, `tests/panchang/`. **Manual:** `/details` shows provenance. **Limitations:** one location. **Evidence:** E2.

## FS-08.2 Sunrise guard and withholding
- **Requirement identifier:** FS-08.2
- **Purpose:** never schedule a date that depends on a close call.
- **Business rules:** 300-second guard (a selected date needs margin over 300 s); 90-second publisher discrepancy diagnostic where a source exists; dispositions `selected, repeated_selected, skipped, repeated, guarded, unsupported`; a withheld forecast carries no day or margin; supported range 1900 to 2100; window at most 730 days and 64 rows per profile; no automatic fallback outside a published window.
- **Inputs/preconditions:** forecast row. **Flow:** `validate_bundle` rejects any selected row without margin over 300 s and any withheld row carrying a date. **Transitions:** none. **Approval:** none.
- **Outcomes:** "N withheld" in previews; `/status` is unaffected.
- **Errors:** profile rejected with "invalid selected civil date or sunrise margin".
- **Edge cases:** Aug 2027 Shukla Trayodashi is `repeated`, withheld.
- **Database impact:** `lunar_forecast`. **Implementation:** `lunar_persistence.validate_bundle`, `DISPOSITIONS`. **Tests:** `tests/test_lunar_persistence.py`, `tests/test_lunar_no_safe_occurrence.py`, `tests/lunar_verify.sql`.
- **Manual:** request a rule on a repeated Tithi. **Limitations:** Kshaya not handled. **Evidence:** E3.

## FS-08.3 Algorithm qualification (provenance)
- **Requirement identifier:** FS-08.3
- **Purpose:** admit future dates from a historically validated algorithm instead of per-window publisher evidence (owner policy).
- **Business rules:** `open_projector` verifies engine digest, kernel, six pinned wheels, geography, sunrise models and families (at most 12; frequency, convention, intercalation); algorithm-qualified results are labelled separately from independently corroborated dates ("Calendar basis: reviewed astronomical calculation" vs "independently corroborated dates" vs "synthetic test evidence"). Direct-evidence qualification (`lunar_qualification.qualify`) remains for existing receipts. Qualification is isolated engineering; it grants no publication.
- **Process:** `prepare` produces profile and qualification bytes for human review. **Transitions:** candidate -> qualified -> published (FS-09). **Approval:** reviewer then publisher grants, journal-bound.
- **Errors:** "algorithm family is outside reviewed scope", "outside reviewed algorithm range".
- **Edge cases:** expired window refused.
- **Database impact:** `lunar_profile_scope`, `lunar_qualification_grant`, `lunar_profile_withdrawal`; `lunar_algorithm_contract` (0028).
- **Implementation:** `lunar_algorithm._VerifiedProjection`, `lunar_qualification.qualify`. **Tests:** `tests/test_lunar_algorithm.py`, `tests/test_lunar_qualification.py`, `tests/lunar_algorithm_rehearsal.py`, `tests/lunar_qualification_acceptance.sql`. **Manual:** none by owner (offline tooling).
- **Limitations:** lunar SQL approval does not re-check eligibility (application does). **Evidence:** E2 algorithm, E3 database.

## Open inconsistencies
- Older docs (`OC001`, `CAL00*`) require independent per-window evidence; superseded by the 3 December 2026 owner policy, which says exit-matrix references should be updated; some still cite the old requirement.
