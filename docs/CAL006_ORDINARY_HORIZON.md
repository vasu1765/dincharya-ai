# CAL-006 ordinary Delhi lunar qualification

Thirty ordinary monthly Delhi Purnimanta rules independently qualified for
**[1 January, 29 March 2027) IST**, one for each Tithi ordinal. Both Pakshas
are included. All 15 complementary pairs passed the shared-coverage and
disjoint-selected-date checks. Across the 30 rules, the complete inventory
contains 81 selected, three repeated and four skipped outcomes. Repeated
and skipped outcomes remain withheld. There were zero guarded or unsupported
outcomes inside this window. The largest absolute endpoint residual was
32.867 seconds.

The new independent source is the [IMD PAC Chaitra supplement](https://packolkata.imd.gov.in/panchang/en/chaitra2).
Its per-day Julian entries establish 22 March through 20 April 2027.
The generic extraction retains Central Station sunrise, exact published
month labels and all consecutive Tithi endpoints, including post-midnight
IST and multi-endpoint days. The original PAC publication's last date
was 21 March. The two sources meet at the day boundary, so the existing
inventory can now locate the conjunction after the March lunation.

The Delhi corridor still uses the pinned monthly HTML and the 2027 PDF.
The accepted March HTML stops on 31 March. A request for the April HTML
returned HTTP 403. The half-open trial window leaves the existing neighboring
sunrise padding inside the pinned March HTML. The PDF's longer date
coverage alone supplies no additional qualification. The unchanged
300-second sunrise guard, 90-second publisher diagnostic and conservative
rounding bands all apply independently. No runtime publication was made.

The [source and inventory](evidence/cal006/independent.json),
[coverage input](evidence/cal006/coverage.json) and
[result matrix](evidence/cal006/matrix.json) preserve exact scope and
receipt digests. The CAL-005A coverage and independent inventory regenerated
byte-for-byte with its original input and date window.

## Reproduce

Supply the previously pinned astronomy interpreter, public source directory
and wheel directory. Fetch the supplementary HTML from the URL above and
verify SHA-256
`08295af093b1abced86bc695aebd943fc7dba586800d42cf5808d6cc5b917b5e`.
Use a fresh output directory and run each phase in a new process.

```bash
export PYTHONPATH=.:tests OPENBLAS_NUM_THREADS=1
RUN=$(mktemp -d)
for phase in inventory candidate qualify; do
  "$PYTHON" -B tests/cal006_inventory.py "$phase" "$PUBLIC" "$PAC_SUPPLEMENT" "$WHEELS" "$RUN"
done
for name in coverage.json independent.json matrix.json; do
  cmp "docs/evidence/cal006/$name" "$RUN/$name"
done
```

42 focused tests passed. The 30 generated receipts are offline evidence
for these exact windows. Annual and intercalary coverage and religious
observance rules require their own direct evidence.
