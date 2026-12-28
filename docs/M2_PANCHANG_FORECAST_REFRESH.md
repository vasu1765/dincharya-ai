# Panchang forecast coverage refresh (PAN-10)

Production lunar scheduling uses finite, pinned algorithm forecasts under the owner's
[algorithm qualification policy](M2_CALENDAR_ALGORITHM_POLICY.md). The parked incident inventory covers
**4 December 2026 to 15 March 2027 IST** inclusive.

## Prepared next window

**16 March 2027 to 31 December 2027 IST** inclusive (`[2027-03-16, 2028-01-01)`, 291 days). It is continuous with
the incident window: no gap and no overlap.

- **Scope:** the same 60 rules as the incident inventory. That is monthly, ordinary, repeated held for review,
  Tithi ordinals 1–30, Amanta and Purnimanta.
- **Generator:** `tests/calendar_publication_inventory.py` with an explicit window.
- **Pins:** reviewed algorithm scope `c42d4cdf…`, public DE440s kernel, six pinned wheels, Delhi
  (28.6139 N, 77.2090 E), Asia/Kolkata.
- **Outcomes over 592 rows:**
  - 544 selected.
  - 28 skipped, 16 repeated and 4 guarded. These remain withheld.
  - The smallest selected sunrise margin is 500 s, against the unchanged 300 s guard.
  - The last selected date is 29 December 2027.
- **Cross-checks:**
  - It regenerates byte for byte.
  - For 16–28 March 2027, all 30 Purnimanta rules select the same days as the independently corroborated
    [CAL-006](CAL006_ORDINARY_HORIZON.md) matrix.
  - Shukla Trayodashi in August 2027 is `repeated` and withheld. This matches the sunrise lookup for
    15 August 2027.
- **Evidence:** [inventory.json](evidence/forecast-2027/inventory.json) records the window, pins, outcome counts and
  the SHA-256 of all 120 profile and qualification files.

These are algorithm-qualified forecasts. They are not independently corroborated.
- Independent publisher corroboration stops at 20 April 2027. The IMD PAC Rashtriya Panchang Saka 1949
  (`EnglishRP2728.zip`) was not published on 10 December 2026.
- Under the owner policy, that comparison is an optional diagnostic, not a gate.
- There is no automatic fallback. A date outside a published window stays withheld.

**Not done:** real publication to the personal database. It requires the existing owner publication approval
and the attended route.

## Refresh procedure

Repeat before the active window's last 60 days. The next refresh is due by 1 November 2027 for 2028.
The one-page procedure and its script are in [Yearly calendar refresh](engineering/CALENDAR-REFRESH.md).

1. **Build a clean astronomy interpreter.** This must be a fresh Python 3.12 venv without pip. Install only the six
   wheels pinned in `docs/evidence/algorithm/scope.json`, with `pip --no-index --no-deps --no-compile --target`.
   `lunar_environment.verify_dependencies` rejects any other file.
2. **Generate the window twice** into fresh directories. The window must start at the previous end and be at most
   366 days long. Confirm `diff -r` is empty.

   ```bash
   export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=.:tests OPENBLAS_NUM_THREADS=1
   "$ASTRO_PY" -B tests/calendar_publication_inventory.py "$OUT" "$KERNEL" "$WHEELS" FIRST END
   ```

3. **Record the evidence.** Add an `inventory.json` in the same shape: window, pins, outcomes, minimum margin and
   per-file SHA-256. Compare it against any independent source that overlaps, and record the result.
4. **Submit for approval.** Send the window for review and owner publication approval. Publish only through the
   attended route.
