# CAL-004B independent Delhi inventory

Offline qualification passed for **ordinary monthly Shukla Navami, Purnimanta,
Delhi, 17 January 2027 only**. The half-open interval is 17 January 00:00
through 18 January 00:00 IST. The rule uses an explicit Tithi and review for
repeats. The complete independent inventory contains one selected date in
ordinary Pausha, cycle 334, and zero withheld rows. This scope establishes one
occurrence of a monthly rule. Future months require additional coverage.

## Independent derivation

The script writes the expected inventory from accepted OC-001 publisher facts
before preparing a candidate. It checks the three original file hashes against
their accepted entries and checks the manifest and extracted fixture linkage.
The exact editions, URLs and digests are recorded in
[observations.json](evidence/cal004b/observations.json).

| Quantity | Evidence and use |
| --- | --- |
| Tithi boundaries and completeness | The [IMD PAC 1948 English Rashtriya Panchang](https://packolkata.imd.gov.in/download/EnglishRP2627.zip) publishes the consecutive transitions into ordinals 8, 9, 10 and 11. Their continuous order brackets the civil window and both neighboring sunrises. The only target interval runs from 16 Jan 13:43 to 17 Jan 12:27 IST. PAC geocentric endpoints are used independently of its Central Station sunrise times. |
| Delhi sunrise and Paksha | The [Drik Delhi January grid](https://www.drikpanchang.com/panchang/month-panchang.html?date=02/01/2027&geoname-id=1261481&time-format=24hour) and [2027 Delhi Purnimanta PDF](https://www.drikpanchang.com/download/hindu-calendar/drikpanchang-pdf-download.html?lang=en) agree on sunrise at 07:15 IST on 16–18 January, with ordinals 8, 9 and 10 respectively. Only the middle sunrise lies inside the complete Navami interval. |
| Month and intercalation | PAC reports ordinary Pausha throughout the Central Station sunrises between the enclosing conjunctions. During Shukla Paksha the two conventions share the month name. The Delhi PDF January heading includes Pausha, independently corroborating the name. |
| Logical identity | PAC's transition into ordinal 1 on 8 Jan at 01:54 IST identifies the opening new moon. Convert to UTC, subtract the fixed key epoch 2000-01-06 18:14 UTC, divide by 29.530588861 days and round to the nearest integer. The entire conservative publisher-minute band must lie within three days of the cycle center. The opening resolves to 334 and the closing, 6 Feb 21:26 IST, to 335. The phase model supplies no input to this mapping. |
| Disposition | The uninterrupted transition sequence yields exactly one target interval. The prior and next sunrise lie outside it. The independent expected row has one sunrise and remains well clear of civil and sunrise boundaries. The selection is 17 January. |

The published-minute band uses 30 seconds before and 60 seconds after each
displayed instant. A separate fresh process checked the pinned kernel and
installed wheel bytes, compared both actual sunrise hypotheses with both
publisher endpoint bands and checked the interval's overlap with the civil
day. Calculated-minus-PAC endpoint residuals were **+30.013 s and +9.785 s**,
both within the **90 s** publisher diagnostic. The minimum separation in the
combined comparison was **18,630 s**, above the unchanged **300 s** sunrise
guard. The engine's selected forecast margin was 18,728.789 s before the
existing whole-second conversion. See [timing.json](evidence/cal004b/timing.json).

In a fresh process, the normal qualification function matched the **entire**
ordered candidate outcome list to the publisher-derived inventory, then
reverified the pinned environment and reproduced the exact candidate through
the astronomy projector. It emitted one offline receipt with SHA-256
`43b28fecf9d77995f6733f9ba3e50ce7013a3f9832d2357f4e9095d9a04c1ec0`.
The corresponding profile SHA-256 is
`49b98865707634d37f470acb04b0afa3fd1fb59e03582d1944fab592ac66fe26`.
Both outputs are reproduced locally by the commands below.

## Scope and reproduction

The [matrix extension](evidence/cal004b/evidence-matrix.json) adds exactly one
direct rule/window. The wider January window, the Krishna member and paired
rules, other months and conventions, annual recurrence, intercalary months, and
exceptional dispositions have no direct admission entry here. Their existing
research evidence is carried forward. Publication still requires a separate
reviewer grant. Owner scheduling approval and the qualified restore gate still
apply.

Supply `PUBLIC` and `WHEELS` as the already verified OC-001 directories and
`PYTHON` as the isolated CAL-004A-compatible Python 3.12.3 environment
installed from the pinned wheels with `--no-index --no-deps --no-compile`.

```bash
export OPENBLAS_NUM_THREADS=1 PYTHONPATH=.
RUN=$(mktemp -d)
for phase in inventory timing candidate; do
  "$PYTHON" -B tests/cal004b_inventory.py "$phase" "$PUBLIC" "$WHEELS" "$RUN"
done
for file in coverage.json inventory.json observations.json timing.json; do
  cmp "docs/evidence/cal004b/$file" "$RUN/$file"
done
"$PYTHON" -B tests/cal004b_inventory.py qualify "$PUBLIC" "$WHEELS" "$RUN" \
  --inventory-sha256 18d90592c6ac40e75fee34641d9ff8242299d8494c79b84cfb49234919b04085 \
  --timing-sha256 55e8585eb53bdb387da84b032b57b103899abc6f9eb37725d4f51a320ab27621 \
  --candidate-sha256 581cb333c3d182e0be28361922b5cb2c01186ef3d7402dfb8981ca8193fd4b28
PYTHONPATH=.:tests "$PYTHON" -B -m unittest test_cal004b_inventory test_lunar_qualification
sha256sum --quiet -c docs/daily-release.sha256
```

The 14 focused tests cover the real inventory mapping, missing and duplicate
transitions, source disagreement, boundary contact, intercalary rejection,
ambiguous cycle mapping and the existing qualification contract. The CAL-004A
projector sweep, OC-001 benchmark and accepted PG17 runs were carried forward.
