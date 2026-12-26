# LUNAR-L2R-INTEGRATION-01: successor lunar clock on the L2R line

Status: integration candidate on `development/m2-tic02-lunar-l2r` (base L2R head `eb16c24`). The lunar successor package (`2a7d77d`, branch `development/m2-lunar-successor-01`, frozen) remains **UNADOPTED**: it awaits independent cross-provider review and owner adoption. This record grants nothing and ran nothing natively.

## What changed

1. Merged `2a7d77d` with `--no-ff` (no textual conflicts; the only auto-merge was `tools/uat/isolated/lunar_fixture.py`, where L2R's `expected_inputs`/`first_date_from_files` and the successor's `FIXTURE_CLOCK`/`MATERIALIZED_*`/`OVERLAP` coexist).
2. `lunar_fixture.first_date_from_files` no longer demands that the first published selected day lie after the clock. It now returns the first selected day on or after `FIXTURE_CLOCK[1]` and refuses unless that equals `MATERIALIZED_SHUKLA[0]` and no earlier selected day falls inside the clock window. The historical pinned days (`INCIDENT_SHUKLA`, including 2026-12-20) are still verified against the profile and its Amanta twin, unchanged.
3. `tools/uat/isolated/NATIVE-TELEGRAM.md` item 4 now states the successor window.
4. Tests updated and one pin test added (below).

The L2R clock-window refusal (`telegram/e2e.py::lunar_clock_ok`) and `__main__.py` (`allow_clock`) already read `FIXTURE_CLOCK` through the plan or `lunar_fixture`, so they needed no code change. `telegram-e2e-manifest.json` L2-LUNAR-SCHEDULE-APPROVE uses the symbolic `"date": "lunar-first"` and needed no change.

## Dates and derivation

| Item | Old | New | Derivation |
| --- | --- | --- | --- |
| L2R `expected_first_dates["lunar-first"]` | 2026-12-20 | 2027-01-19 | First `INCIDENT_SHUKLA` day `>= FIXTURE_CLOCK[1]` (2027-01-03) = `MATERIALIZED_SHUKLA[0]`. 2026-12-20 is elapsed from every start in `[2026-12-21, 2027-01-03)`, so the application cannot produce it as a first future occurrence. |
| NATIVE-TELEGRAM.md lunar clock | ends 20 Dec 2026 00:00 IST | IST dates 2026-12-21 .. 2027-01-02, `[2026-12-21, 2027-01-03)` | `FIXTURE_CLOCK` |
| `test_l1l2_corrections` lunar lifecycle `suite.now` | 2026-12-13T12:00+05:30 | 2026-12-21T12:00+05:30 | First date of the successor clock |
| `test_l1l2_corrections` "UAT Lunar Partner" text and asserted day | 2026-12-20 | 2027-01-03 | `min(MATERIALIZED_SHUKLA + MATERIALIZED_KRISHNA)`, the conflict partner day in `native_lunar.conflict_override` |

Unchanged on purpose: the historical artifact expectation 2026-12-20 (`INCIDENT_SHUKLA`, fixture packs, all `docs/evidence/*`, `fixtures/lunar/*`); civil-only dates in `test_l1l2_corrections.py` (2026-12-13 clock, 2026-12-14/16/20 relative or literal civil dates, 2026-12-31 and later Gregorian recurrences), which exercise no lunar timing and do not depend on the lunar window.

## Pin test

`tests/test_uat_l2r_oracle.py::LunarExpectation::test_l2r_expectation_runbook_window_and_successor_clock_share_one_source` asserts that the L2R expected first date equals `MATERIALIZED_SHUKLA[0]` and is `>= FIXTURE_CLOCK[1]`, that the historical 2026-12-20 precedes the clock, that the plan's `fixture_clock_ist_half_open` and expectation agree with `FIXTURE_CLOCK`, and that the NATIVE-TELEGRAM.md lunar-clock line names the first and last IST dates and the half-open interval.

## Adoption status and execution window

The successor is UNADOPTED pending independent review and owner adoption (see `docs/evidence/l1l2/LUNAR-SUCCESSOR-01.md`, open items 1, 2 and 4). After adoption, the approval digest must be re-rendered at the adopted candidate. Native L1 lunar and L2R lunar may run only within the IST dates **2026-12-21 .. 2027-01-02** inclusive. Native PostgreSQL behaviour remains unexecuted.
