# FS-09 Forecast generation, inventory, publication and renewal

**Purpose:** how finite Delhi lunar forecast windows are generated, reviewed, published and renewed.

**Sources:** `tests/calendar_publication_inventory.py`, `scripts/publish-lunar-inventory.py`, `dincharya/journal_runtime.py: JournalLunarAdministration`, `database/personal/0016` to `0018`, `0028`, `0032`; `docs/M2_PANCHANG_FORECAST_REFRESH.md`, `docs/evidence/forecast-2027/inventory.json`, `docs/M2_CALENDAR_ALGORITHM_POLICY.md`, `docs/M2_REMAINING_GATES.md`.

**Highest evidence level: E3 Synthetic native** for regeneration (byte-identical on `8cdd161`, 120 of 120 files; run 3 passed). **Real publication has not happened**: it needs owner approval and the attended route (PAN-04, PAN-07, PAN-10 class I). No E4/E5.

## Register mapping
PAN-04, PAN-07, PAN-10 I; SEC-01 R (journal-bound grants); OPS rows pending.

## FS-09.1 Generation and inventory
- **Requirement identifier:** FS-09.1
- **Purpose:** a reproducible set of per-rule forecasts for a window.
- **Business rules:** window 16 March to 31 December 2027 IST (291 days), continuous with 4 Dec 2026 to 15 March 2027; 60 rules (Tithi 1 to 30, Amanta and Purnimanta, ordinary, repeat held for review); 592 rows: 544 selected, 28 skipped, 16 repeated, 4 guarded; minimum margin 500 s vs 300 s guard; last selected date 29 Dec 2027; scope hash `c42d4cdf...`. Window at most 366 days, starts at previous end; generated twice in a clean interpreter and diffed.
- **Commands:** none from Telegram; offline `calendar_publication_inventory.py OUT KERNEL WHEELS FIRST END`.
- **Preconditions:** pinned kernel and six wheels. **Flow:** build clean venv, generate twice, record `inventory.json`, compare to any overlapping independent source.
- **Transitions:** candidate window. **Approval:** submit for review.
- **Outcomes:** inventory with per-file SHA-256. **Errors:** pin mismatch aborts.
- **Edge cases:** independent corroboration stops 20 April 2027 (optional diagnostic).
- **Database impact:** none at this step. **Implementation:** `lunar_algorithm.prepare`. **Tests:** `tests/test_forecast_inventory_manifest.py`, `tests/native_calendar_publication.py`.
- **Manual:** compare two generated directories. **Limitations:** algorithm-qualified, not independently corroborated. **Evidence:** E3.

## FS-09.2 Publication and renewal
- **Requirement identifier:** FS-09.2
- **Purpose:** make a window usable.
- **Business rules:** attended only: reviewer authorizes the exact qualification, then publisher publishes the exact profile through the journal for each of the 60 rules; already committed grants are skipped; authorization version is 1 for a new digest; STOP checked before each step. Renewal is manual: next refresh due by 1 November 2027 for 2028; automatic refresh is not in M2; a date outside a published window stays withheld.
- **Commands:** `scripts/publish-lunar-inventory.py PLAN SHA256` (operator, not Telegram).
- **Preconditions:** owner approval, release manifest match, STOP discipline. **Transitions:** forecast -> granted -> published.
- **Approval:** owner, journal-bound (FS-16, FS-18). **Outcomes:** profiles usable by FS-06.
- **Errors:** "journal authorization version mismatch"; any differing committed state stops.
- **Database impact:** `lunar_profile`, `lunar_forecast`, `lunar_qualification_grant`, `journal_*`; `publish_qualified_lunar`.
- **Implementation:** `scripts/publish-lunar-inventory.py`, `JournalLunarAdministration`. **Tests:** `tests/test_publish_lunar_inventory.py`, `tests/test_lunar_postgres.py`.
- **Manual:** none until authorized. **Limitations:** not run against real data. **Evidence:** E1/E2 tooling; E3 synthetic; real: not done.

## Open inconsistencies
- Readiness lists PAN-10 as "prepared"; operational release doc places publication in Phase B, still unauthorized.
