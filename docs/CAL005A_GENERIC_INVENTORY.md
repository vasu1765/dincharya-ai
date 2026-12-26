# CAL-005A generic independent inventory

The offline batch qualified **30 ordinary monthly Delhi Purnimanta rules**,
one for each Tithi ordinal, over **[1 January, 8 March 2027) IST**. It emitted
30 offline receipts. All 15 complementary Paksha pairs independently passed
on the same window and coverage digest with disjoint selected dates. The
combined inventory contains **60 selected, three repeated and three skipped**
occurrences. Repeated and skipped rows have no selected date. There were zero
guarded or unsupported outcomes inside the accepted window.

The [matrix](evidence/cal005a/matrix.json) records each exact rule and window,
status, selected dates, outcome counts, rejection reasons and digests of the
candidate, independent inventory, profile and receipt. The [independent
inventory](evidence/cal005a/independent.json) contains all 66 expected rows.
The [coverage input](evidence/cal005a/coverage.json) binds only these 30 exact
rules and the shared window. These are offline qualification results.

## Source horizon

| Verified source | Coverage and role |
| --- | --- |
| IMD PAC English Rashtriya Panchang 1948 | Published rows from 22 March 2026 through 21 March 2027. PAC supplies rounded geocentric phase transitions, Central Station Amanta labels and ordinary or intercalary classification. |
| Drik Delhi monthly HTML | 1 December 2026 through 31 March 2027 in the pinned files. Supplies local sunrise, ordinal and selected-day month snapshots. December supplies preceding local sunrise observations. |
| Drik Delhi Purnimanta PDF | All of 2027. Cross-checks the HTML rows and supplies month headings. HTML and PDF are two formats from the same publisher. |

The batch stops before the 8 March conjunction. PAC's edition ends before the
next conjunction and cannot bracket the subsequent lunation. PAC's extra March
rows supply padding and corroborate the next month's label for Krishna
identities in the closing lunation. The year-long Delhi grid cannot supply
missing PAC transitions and conjunctions. No broader 2027 qualification is
claimed. Digests and exact source URLs are recorded in the evidence.

## Method and safety checks

1. Construct the exact inventory without importing astronomy. Verify source
   hashes and OC-001 fixture linkage. Check complete daily coverage, duplicate
   days, local grid agreement, and consecutive transitions between padding
   edges around the scope. Classify all phase intervals, including intervals
   without a matching sunrise.
2. Locate the enclosing new moons and the unique full moon transition into
   ordinal 16. Convert each published conjunction to the documented logical
   cycle convention from CAL-004B. The ordinary Shukla identity uses the
   current Amanta month and opening cycle. Ordinary Krishna uses the following
   month and cycle. The method checks the printed PAC labels, the month heading
   and the Delhi paired month snapshots on 2 January, February and March.
3. Construct conservative time bands at each displayed minute, using 30 seconds
   before and 60 seconds after. A unique clear sunrise selects a date. More than
   one with review policy withholds a repeated row. No sunrise withholds a
   skipped row. A band wholly within the 300-second guard yields a guarded row.
   Bands that straddle the guard, ambiguous withheld anchors and unsupported
   month classifications prevent exact qualification.
4. Prepare candidates in a fresh verified astronomy process. In a second
   verified process compare the independent bounds with actual geocentric
   transitions and both sunrise hypotheses. The conservative union must
   preserve the independently established disposition and anchor. The largest
   absolute publisher residual was **32.867 seconds**, within the separate
   **90-second** diagnostic.
5. Use the existing exact inventory comparator, runtime row validation and
   fresh reprojection before issuing receipts. The batch keeps one
   verified projector per pass and reuses its transition window, lunar month and
   sunrise caches across ordinals. Preparation and verification use separate
   contexts and each checks the pinned assets before importing astronomy.

The withheld outcomes were repeats of ordinals 3 on 10 January, 25 on
31 January and 26 on 3 March, and skips of ordinals 12 on 19 January, 19 on
25 January and 15 on 20 February. These are outcome anchors in IST. The
existing 17 January Navami qualification reproduces with its original receipt
digest. A wider window, annual recurrence, Amanta admission, intercalary
coverage and combinations outside the declared direct entries remain open.

## Reproduce

Set `PUBLIC` and `WHEELS` to the accepted OC-001 directories. Set `PYTHON`
to the isolated pinned astronomy environment described in CAL-004B.

```bash
export PYTHONPATH=.:tests OPENBLAS_NUM_THREADS=1
RUN=$(mktemp -d)
for phase in inventory candidate qualify; do
  "$PYTHON" -B tests/cal005a_batch.py "$phase" "$PUBLIC" "$WHEELS" "$RUN"
done
for file in coverage.json independent.json matrix.json; do
  cmp "docs/evidence/cal005a/$file" "$RUN/$file"
done
"$PYTHON" -B -m unittest test_cal005a_inventory test_cal004b_inventory \
  test_lunar_candidate test_lunar_qualification test_lunar_persistence
sha256sum --quiet -c docs/daily-release.sha256
```

The script writes candidate and offline-profile/receipt bytes into the external
run directory. Publication and scheduling remain subject to the separate
reviewer grant and owner approval flow. The qualified restore gate remains open.
