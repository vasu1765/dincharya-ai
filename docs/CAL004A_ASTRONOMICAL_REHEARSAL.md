# CAL-004A astronomical qualification rehearsal

**Outcome.** Five real Delhi Purnimanta research candidates reproduced exactly
using the pinned astronomy environment. The evidence supports the published
civil-date comparisons below. The exact rule/window admission matrix has zero
direct entries and the rehearsal produced zero qualification receipts.

## Rehearsal scope and results

All windows are half-open in Asia/Kolkata. These are ordinary monthly rules
with an explicit Tithi and review for repeated Tithis. The cutoff is 2 December
2026. The ordinals are input data for this rehearsal. They do not change the
parameterized engine.

| Ordinal and window | Calculated outcome | Independent check |
| --- | --- | --- |
| 9, 8 Jan–7 Feb 2027 | Selected 17 Jan | One published Shukla Navami sunrise |
| 24, 8 Jan–7 Feb 2027 | Selected 30 Jan | One published Krishna Navami sunrise |
| 3, Jan–Mar 2027 | Repeated and withheld 10 Jan; selected 9 Feb and 11 Mar | Publisher shows ordinal 3 on 10 and 11 Jan, and on both selected dates |
| 12, Jan–Mar 2027 | Skipped with 19 Jan research anchor; selected 18 Feb and 19 Mar | Publisher jumps from ordinal 11 to 13 across 19–20 Jan and agrees on both selected dates |
| 20, Apr 2027 | Guarded and withheld 25 Apr | Publisher labels 25 and 26 Apr ordinal 20. OC-001 records the 25 Apr guard. One forecast withholds both choices. |

Five cases contain six selected rows and one each of repeated, skipped, and
guarded. Zero rows received the projector's unsupported disposition in these
windows. An unlisted exact rule was rejected before projection. The two Navami
candidates passed complementary **research** preparation with shared provenance
and no collision. No qualified complementary pair was established.

The comparison covers every forecast and every publisher date hit or ordinal
jump for the tested ordinal and window. Month, intercalation, cycle number,
forecast reason, anchor and raw margin are preserved in the results as projector
fields. The independently curated daily rows supply ordinal observations and
sunrise display times. The source corpus also includes Purnimanta headings,
selected-day month labels and Central Station transition data. It lacks a
separately reviewed, complete mapping of the selected rule/window to canonical
lunation identities and outcome reasons. In particular, a publisher ordinal jump
only brackets the skipped occurrence, and Delhi sunrise labels cannot establish
which outcomes satisfy the 300-second guard across both hypotheses. The January
pair agrees on its selected dates. Those agreements give no independent proof
that the full inventories, including the absence of withheld outcomes, meet the
exact qualification contract.

The existing qualification entry point rejected partial inventory evidence on
every candidate. The rehearsal ran the same projector and ordered forecast
normalizer used by that entry point for the full reprojection comparison.
Focused invented-fixture tests cover positive qualification and rejection of
missing selected and withheld rows. No real input passed the direct-evidence
gate, so the post-gate path did not execute for those inputs.

## Evidence and reproduction

- [Evidence matrix](evidence/cal004a/evidence-matrix.json) separates direct
  observations, partial calculation support and unsupported rule/window claims.
  It records all 30 ordinals, Pakshas, month names, conventions, frequencies,
  intercalation policies, repeat policies, birth bases and dispositions.
- [Exact coverage input](evidence/cal004a/coverage.json) lists only the five
  partial entries used by the candidate API.
- [Complete results](evidence/cal004a/results.json) record source and engine
  digests, the six wheel digests, each candidate digest, and all forecast rows
  with independent observations. The release manifest pins all three files.
- The source check validates all 19 public artifacts against the accepted
  manifest and the extracted fixture against the accepted OC-001 result
  linkage. This reuses the extracted rows. It does not rerun the OC-001 sweep.
- The pinned engine digest is
  `5e1942e08cd5578377ac8b081b0adaac7fe74cea7073d741221f9a4a1dd16077`.
  The 300-second sunrise guard and 90-second publisher diagnostic are preserved.

From the integrated checkout, point `PUBLIC` and `WHEELS` at the existing
OC-001 public files and pinned wheel directory. Use Python 3.12.3. The
verification checks wheel files and their installed payloads before astronomy
imports. The candidate run also checks the pinned DE440s kernel.

```bash
RUNTIME=$(mktemp -d)
python3 -m venv "$RUNTIME/venv"
"$RUNTIME/venv/bin/python" -m pip --disable-pip-version-check install \
  --no-index --no-deps --no-compile "$WHEELS"/*.whl
for run in first second; do
  OPENBLAS_NUM_THREADS=1 PYTHONPATH=.:tests "$RUNTIME/venv/bin/python" -B \
    tests/cal004a_rehearsal.py "$PUBLIC" "$WHEELS" "$RUNTIME/$run"
done
diff -rq "$RUNTIME/first" "$RUNTIME/second"
for file in coverage.json evidence-matrix.json results.json; do
  cmp "docs/evidence/cal004a/$file" "$RUNTIME/first/$file"
done
PYTHONPATH=.:tests "$RUNTIME/venv/bin/python" -B -m unittest \
  test_lunar_candidate test_lunar_qualification test_lunar_persistence
sha256sum --quiet -c docs/daily-release.sha256
```

The remaining qualification requirement is a separately reviewed inventory for
an exact rule and finite window, with independent transition and month evidence
sufficient to confirm the expected lunation mapping and every selected or
withheld outcome. Apply this requirement to each complementary member before
considering qualification. Separate publication and owner approval still apply.
