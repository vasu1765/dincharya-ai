# OC-001 independent calendar qualification — 2 December 2026

Status: **reusable partial qualification; no scheduling, deployment or Milestone 2 release authority**. The accepted `1601d0a` evidence and `f65b4f4` runtime remain preserved. This work adds independently published evidence; it does not change the astronomy model, the 300-second sunrise guard or the 90-second publisher timing diagnostic.

## Reusable evidence pipeline

- `prototypes/panchang/independent-reference-sources.json` pins each public URL, edition, retrieval date, role, geography, convention, calibration/held-out split and source SHA-256.
- `scripts/extract-independent-calendar.py` reproduces compact factual fixtures with pypdf 6.1.1 for PDFs and strict standard-library HTML extraction. It rejects changed digests, symlinks, path traversal, unknown labels, wrong locations, duplicate or missing dates and ambiguous layouts.
- `prototypes/panchang/independent-calendar-references.json` is the source-derived expected data, not output from `LunarProjector`. Original PDFs, ZIPs and HTML remain outside Git.
- `prototypes/panchang/qualification.py` batches PAC and Delhi comparisons, generic monthly and annual rules, repeated/skipped outcomes, adjacent-window identity and event-basis checks. New held-out inputs are not supplied to the projector; reference-aware withholding is tested separately. Annual no-date outcomes are labeled withheld or no-occurrence, never matched. Direct month checks also require ordinal/model agreement outside the guard. `tests/m2_independent_calendar.py` validates manifest linkage and writes the derived result atomically only after explicit checks pass.
- `prototypes/panchang/festival-reference-evidence.json` keeps observance rules and ritual facts separate from ordinary recurrence. `tests/test_independent_references.py` validates extraction failures and, when given an explicit public directory, checks festival citations against original publication text.

Both publishers reserve rights in their material: PAC displays “© Government of India | All Rights Reserved”; Drik states “All Images and data - Copyrights © www.drikpanchang.com”. Only compact factual dates, labels and rounded times are committed. No source document, page layout, image or generalized redistribution licence is inferred. A legal redistribution review remains necessary before publishing larger extracts.

## Independent editions

| Source | Evidence role and range | Method and limitation |
| --- | --- | --- |
| IMD PAC English Rashtriya Panchang 1947 SE, `EnglishRP2526.zip`, SHA-256 `b67440c7c59a68aed6b20e5cadc171da83579fa7a568e0e3dc9d2b8f3e842c02` | Held-out Central Station daily labels, 22 March 2025–21 March 2026 | Complete 365-row edition; Central Station labels are not Delhi sunrise labels. |
| IMD PAC English Rashtriya Panchang 1948 SE, `EnglishRP2627.zip`, SHA-256 `fe3cb9fc27647fafc92cedfab3e25d53d19bbfb49e4949a8436312641174a835` | Held-out Central Station daily labels, 22 March 2026–21 March 2027 | Complete 365-row edition with Adhika Jyeshtha; one preserved month-label discrepancy described below. |
| Drik Delhi monthly HTML grids, 2026 and January–March 2027 | Primary held-out Delhi sunrise/Tithi labels and selected-day direct Amanta/Purnimanta labels | Every source digest is in the manifest. Overlapping rows agree exactly with the annual PDF. |
| Drik `2027 Drik Panchang Hindu Calendar v1.0.4.pdf`, SHA-256 `9fca33ec177ca5683828e7e5134485b5521dc318fc30c4e3809566c50767cb09` | Primary complete Delhi Purnimanta grid, all 365 days of 2027 | Anonymous public landing-page flow; no account or subscription. Dynamic source changes require a new reviewed digest. |
| Existing PAC 1945/1946 and Drik 2023 fixtures | Prior calibration/held-out and regression evidence | Unchanged. The second PAC edition remains the original holdout; no accepted bytes were rewritten. |

The new editions were held out from engine design, then inspected during this qualification. They are not represented as untouched holdouts for repeated post-review runs. Expected source bytes were not changed in response to calculation results.

PAC 1949–1952 downloads for 2027–2031 returned 404 on 2 December 2026. Drik annual PDFs for 2028–2030 were not publicly confirmed. HTML calendars beyond 2027 are not silently substituted for complete annual editions. Consequently **2028–2030 remain unqualified**.

## Coverage and qualification matrix

The numerical result is recorded in `prototypes/panchang/independent-qualification-results.json`.

| Evidence | Matched | Guarded/withheld | Difference or timing outcome |
| --- | ---: | ---: | --- |
| PAC 1947 daily labels | 362 | 3 guarded | No disagreement; 371 endpoints, maximum 38.572 s, none over 90 s; no Adhika in edition. |
| PAC 1948 daily labels | 359 | 5 guarded | One preserved 8 December month-label discrepancy; 371 endpoints, maximum 35.733 s, none over 90 s; 29 distinct Adhika observations. |
| Continuous Delhi daily labels, 2026–2027 | 727 | 3 guarded | No disagreement; all 30 ordinals. Guarded dates: 13 March 2026 (ordinal 25), 30 June 2026 (16), 25 April 2027 (20). |
| Generic monthly projection, 2026 | 682 selected and matched | 18 repeated, 34 skipped, 4 boundary uncertainty, 4 sunrise-model disagreement | No selected-date mismatch; all 24 ordinary month/convention pairs represented. |
| Generic monthly projection, 2027 | 680 selected and matched | 22 repeated, 34 skipped, 4 boundary uncertainty | No selected-date mismatch or sunrise-model disagreement; all 24 ordinary month/convention pairs represented. |

All 32 direct selected-day Amanta/Purnimanta HTML comparisons match. The annual checks preserve zero, one or multiple distinct occurrences as appropriate, validate every selected date and retain unique lunation identities. The scope is:

| Area | Supported calculation evidence | Withheld or incomplete |
| --- | --- | --- |
| Delhi daily Tithi labels | All 30 ordinals over the continuous 2026–2027 primary grid; published sunrise plus both pinned Delhi hypotheses; guarded cases remain unselected | No label is inferred through a guarded sunrise. No festival observance is inferred from the daily ordinal. |
| PAC daily labels | All 30 ordinals and 12 ordinary Amanta month names in each new edition; 29 distinct Adhika observations in 1948 | PAC Central Station is a separate profile. The 8 December 2026 month label and earlier 27 December 2023 Paksha label are not silently corrected. Adhika coverage is not represented as all 30 direct observations. |
| Monthly generic recurrence | Parameterized all-ordinal sweep for every civil year 2026 and 2027, both conventions, ordinary/Adhika policy, stable identities and no duplicate identity | Selected dates only outside guards. Repeated Tithis require an explicit first/last policy; skipped, boundary and sunrise-model disagreements stay withheld. Amanta month identities after the available 2027 direct-name overlap are not qualified merely by daily ordinal agreement. |
| Annual named-month recurrence | All 12 ordinary names and Adhika Jyeshtha exercise the shared annual path; every selected Shukla Pratipada date is checked against the independent daily grid, and Adhika is required only in 2026 | Skipped annual outcomes remain withheld rather than publisher-confirmed dates. Civil-window membership is preserved: Pausha has no Shukla Pratipada in civil 2026 and two distinct occurrences in 2027 (8 January and 28 December). This is not an independently complete 12 × 30 × 2 annual cross-product. Further direct month-name evidence is needed, especially Amanta after the available 2027 HTML/PAC overlap. |
| Instant versus sunrise birth basis | Explicit public event-instant regression, sunrise alternative, original-date projection and stable identity across repeat policies | No personal event data and no automatic choice of interpretation. Kshaya and unresolved intercalary transitions remain unsupported. |
| Future continuous range | Primary daily ordinal evidence and Purnimanta month headings are continuous through 31 December 2027; generic candidates are evaluated for 2026 and 2027. Full direct Amanta naming evidence is continuous for 2026, with only the documented 2027 overlap thereafter. | **No scheduling range is activated.** Amanta identities after the 2027 overlap, all of 2028–2030 and incomplete annual/direct-name cross-products remain withheld. Existing finite accepted schedules retain only their original authority. |

This supports a **2026–2027 Delhi daily/Purnimanta calculation-qualification candidate**, with 2026 both-convention evidence and explicitly limited 2027 Amanta naming coverage—not a persistent scheduling release. The mathematical 1901–2099 envelope is unchanged and is not a qualified range.

## Publisher discrepancy dispositions

### PAC, 27 December 2023 — preserve as probable Paksha transcription error

The unchanged PAC row prints Shukla Pratipada at Central Station sunrise 06:40. The preceding PAC row ends Purnima at 30:03, i.e. 06:03 on 27 December, before that sunrise. Drik Delhi prints Krishna Pratipada at 07:12. The pinned calculation has Krishna Pratipada beginning at approximately 06:03:12 IST and present at computed Delhi sunrise 07:12:05.

**Recommendation:** retain the original row and flag it as a probable publisher Paksha transcription/printing issue. Do not use that PAC label for scheduling and do not edit the source fixture. The independent Delhi label and calculation agree; this creates no new authority beyond the existing Delhi evidence.

### PAC, 8 December 2026 — preserve secondary-source month-label discrepancy

PAC 1948 prints `Margasirsa Krishna Amavasya`, followed by `Margasirsa Sukla Pratipad` on 9 December. The calculation assigns the pre-Pratipada Amavasya to Amanta Kartika. Drik's direct Delhi labels for 8 December are **Amanta Kartika**, **Purnimanta Margashirsha**, Krishna Amavasya, agreeing with the calculation and explaining the different conventions.

**Recommendation:** preserve the PAC row as a secondary-source discrepancy and exclude that label from calibration. Do not call it a Delhi disagreement: direct primary Delhi evidence supports the calculated Amanta/Purnimanta distinction. Do not rewrite PAC or use this disposition to broaden scheduling authority.

## Festival evidence inventory and remaining gaps

Four clear cases matched under the existing conservative evaluator: Ram Navami 26 March 2026, Ganesh Chaturthi 14 September 2026, Smarta Mokshada Ekadashi 20 December 2026 and ISKCON Shat Tila Ekadashi 14 January 2026. The last uses an explicit reviewed non-Mahadvadashi evidence input, not an inferred general Vaishnava rule. The Mokshada citation is an ISKCON-list shared-date cross-check, not independent Smarta tradition authority.

| Observance | Independent evidence added | Remaining gate |
| --- | --- | --- |
| Smarta/Vaishnava Ekadashi, Mahadvadashi and Parana | ISKCON Delhi 2026 list with Tithi endpoints and Parana windows; Vyanjuli Mahadvadashi 24 August and Parana 25 August 05:55–06:20 | Mahadvadashi remains withheld by the current ordinary-Ekadashi evaluator. Implement no selection until exact Gaudiya rule/authority, contamination and Parana exceptions are reviewed. Drik says its ISKCON list is independent of GCal; do not equate them without comparison. |
| Ram Navami | PAC 26 March 2026 and prior Drik 15 April 2027 | Repeated, partial and tradition-specific tie cases. |
| Krishna Janmashtami | PAC lists Smarta and Vaishnava on 4 September 2026; prior 2025–2027 comparisons retained | Smarta Nishita/Rohini ties and complete ISKCON/Gaudiya selection policy. |
| Maha Shivaratri | PAC 6 March 2027 | Overlap/tie cases and another independent edition. |
| Holika Dahan and Holi | PAC 22/23 March 2027 | Positive Bhadra evidence and permitted exceptions; Holi depends on the selected Holika policy. |
| Diwali | PAC 8 November 2026 | Pradosha/Lakshmi Puja regional rules and actual selected windows. |
| Navaratri and Vijayadashami | PAC Chaitra Navaratri 7 April 2027 and Vijayadashami 20 October 2026 | Ghatasthapana/Aparahna tie evidence. Do not substitute Durga Puja Shashti for Sharad Navaratri Pratipada. |
| Raksha Bandhan | PAC 28 August 2026 | Aparahna and Bhadra exceptions. |
| Ganesh Chaturthi | PAC 14 September 2026 and prior Drik 4 September 2027 | Two-pattern and repeated-day independent evidence. |
| Makar Sankranti | PAC 14 January 2027 versus existing Drik observance 15 January after night ingress | Regional Punya Kaal/day-after policy remains unresolved and withheld. |

Festival scheduling remains inactive. These citations do not implement an exhaustive ritual engine or establish any owner's religious preference.

## Preference and tenancy compatibility

Source metadata keeps location, timezone, calendar convention and observance tradition explicit. Lunar rules already carry convention/intercalation policy; festival evidence carries tradition separately. No language preference, religious default, personal routine, tenant ID, database preference schema or multi-user behavior was added. Future versioned preferences can select a reviewed profile without changing the generic projector or making religious functionality mandatory.

## Actual focused results

- Public-source extraction/corruption/festival-citation tests: **8 passed**, including bounded-cell, duplicate-layout, PAC sunrise validation and source-bound original-publication checks. The default no-public-directory run has 7 passes and one declared skip. Regenerating the complete fixture from the pinned sources reproduced it byte for byte; fixture SHA-256 `193ffa9c9fc49cc822db58a9bdff91867617cdf5f61218c716848691b99f005f`.
- Publisher source-policy tests: **2 passed**; the 90-second diagnostic and historical failure classifications are unchanged.
- Accepted generic calendar regression: **passed** with 360 calibration matches/four guarded/one preserved discrepancy, 363 original holdout matches/three guarded, and 361 Drik matches/four guarded. Parameterized regression: 678 selected, 30 skipped, 24 repeated and ten boundary cases. Prior Dashami regressions passed.
- Accepted festival-window regressions: **4 passed**.
- New two-year independent batch: **full validation passed**, including execution of the validator under `python -O`; no new held-out references were supplied to the projector. Negative checks rejected reference leakage, annual mismatch and missing coverage. Result SHA-256 `e59203a49734285b08144a33d3ba81bba86cec4dfc0e3aed9bffe05e3ba36ed4`. Intermediate harness failures were investigated and corrected without changing source expectations or weakening guards.

## Offline reproduction

Use only explicit public files in an external directory and the existing reviewed dependency hashes. No network access is needed for extraction or tests after acquisition.

```bash
PYTHONPATH=/EXTERNAL/PYPDF_6_1_1 PYTHONDONTWRITEBYTECODE=1 \
  python3 -B scripts/extract-independent-calendar.py \
  prototypes/panchang/independent-reference-sources.json \
  /EXTERNAL/OC001_PUBLIC prototypes/panchang/independent-calendar-references.json

DINCHARYA_OC001_PUBLIC_DIR=/EXTERNAL/OC001_PUBLIC \
  PYTHONPATH=/EXTERNAL/PYPDF_6_1_1 PYTHONDONTWRITEBYTECODE=1 \
  python3 -B -m unittest discover -s tests -p test_independent_references.py -v

OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 \
  /EXTERNAL/OC001_VENV/bin/python -B tests/m2_independent_calendar.py \
  /EXTERNAL/OC001_PUBLIC/de440s.bsp \
  prototypes/panchang/independent-qualification-results.json
```

Accepted regressions use the same pinned environment:

```bash
OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 \
  /EXTERNAL/OC001_VENV/bin/python -B tests/m2_generic_calendar.py \
  /EXTERNAL/WHEELS/certifi-2025.10.5-py3-none-any.whl \
  /EXTERNAL/OC001_PUBLIC/de440s.bsp

OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 \
  /EXTERNAL/OC001_VENV/bin/python -B tests/m2_festival_windows.py \
  /EXTERNAL/WHEELS/certifi-2025.10.5-py3-none-any.whl \
  /EXTERNAL/OC001_PUBLIC/de440s.bsp
```

No privileged/native acceptance is required for this source-only package. No Telegram, PostgreSQL, Docker, application model, personal file or live application was used.

## Recommended next package

1. Obtain and pin complete future editions before extending beyond 2027; do not infer 2028–2030 coverage.
2. Complete independently direct annual month-name coverage, including remaining Adhika observations and Amanta beyond the 2027 overlap.
3. Review Mahadvadashi/Parana and other ritual exception policies as a separate festival work package with tradition authority.
4. Only after calendar qualification review, propose a separate isolated persistent-integration acceptance covering profile-pinned ingestion, reviewed changes, cancellation, concurrent materialization, restart, history-preserving rollback and independent restore. OC-001 authorizes none of those operations.
