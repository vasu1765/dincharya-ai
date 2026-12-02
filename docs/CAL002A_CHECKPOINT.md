# CAL-002A checkpoint

OC-001 provides partial calculation evidence, not profile admission authority.
The 2026–2027 Delhi daily ordinal grid covers all 30 ordinals and both Pakshas.
All 12 ordinary month names are represented, but annual month/ordinal cross
products are incomplete. Purnimanta evidence extends through 2027, while
Amanta naming after the documented 2027 overlap remains incomplete. Adhika
observations are partial. Repeated, skipped and sunrise-sensitive dates remain
subject to review. Event-instant and sunrise-basis evidence includes a public
regression, not general scheduling qualification. Kshaya and unresolved month
boundaries are unsupported. No general profile is directly qualified for
scheduling by OC-001.

`dincharya.lunar_candidate.prepare` constructs a deterministic offline envelope
around an already validated synthetic profile. It verifies the exact engine,
source manifest, kernel and pinned wheel bytes, rejects expired candidates and
retains all forecast dispositions and rule parameters. The envelope explicitly
has no authority and is not accepted by the runtime admission API. It does not
create a forecast from the astronomical projector or authorize real profiles.

## CAL-002B offline projector adapter

Use `dincharya.lunar_candidate.prepare_projected(rule, first, end, **pins)`
with Python dates and a typed rule dictionary. The rule fields are
`frequency`, `ordinal`, `month`, `convention`, `intercalation`, `repeated`
and `birth_basis`, as in the synthetic profile contract. The end is exclusive.
The supported calculation window is bounded to 366 days within 1901–2099.
The caller supplies an explicit `as_of` date and a profile whose window
ends on or before that date is rejected. The existing `prepare` API still
wraps validated synthetic bundles.

The `pins` arguments are `coverage` (canonical JSON bytes),
`coverage_digest` (the independently reviewed SHA-256 of those bytes),
`source_manifest` (bytes), `kernel` (local path), and `wheels` (exact
pinned filenames mapped to local paths), plus `as_of`. The coverage document
has these exact fields:

| Field | Value |
| --- | --- |
| `version` | Integer 1 |
| `engine_sha256`, `source_sha256` | Hash of the engine file set and hash of the exact source manifest bytes |
| `location`, `timezone` | `delhi`, `Asia/Kolkata` |
| `guard_seconds`, `publisher_seconds` | Integers 300 and 90 |
| `entries` | Unique entries with exactly `rule`, `first`, `end`, and `evidence` |

Every requested rule and exact half-open window must match one entry. There
are no wildcard rules, unions of windows, or inferred coverage. The two
evidence labels, `direct` and `partial`, are reviewed claims about the input
evidence. A digest binds the bytes and does not prove their scientific claims.
Even a direct entry produces an unqualified research envelope with no
admission authority. A source manifest can pin the existing OC-001 reference
and result files. The package ships no real scope entries inferred from those
results.

The adapter invokes the accepted dual-sunrise projector using local pinned
artifacts. Forecasts preserve selected dates, explicit repeated selections,
skips, unresolved repeats and guarded or unsupported outcomes. They retain
the projector reason and exact reported margin. The whole candidate is
rejected if identity is unstable or a selected date crosses the 300-second
guard. The 90-second publisher diagnostic stays part of the pinned policy.
An empty valid projection remains an explicit research result.

`prepare_pair(shukla, krishna, first, end, **pins)` uses the same evidence
document and common window. The second ordinal must be the first plus 15 and
all other rule fields must agree. Both entries must independently match.
Mismatched provenance or selected dates that collide reject the pair.
Each API returns canonical envelope bytes and their SHA-256, or two such
results for a pair. Projected profiles carry the `research` scope and fail
the existing synthetic admission contract even when extracted from the envelope.

Focused offline verification uses synthetic inputs and checks the adapter
call, deterministic output, evidence and provenance mismatches, coverage
expansion, expiry, ambiguity, and the sunrise guard. Run:

    PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -p test_lunar_candidate.py -v

Qualification still requires direct evidence for the specific rule and window,
including incomplete Amanta naming, annual month and ordinal combinations,
and exceptional months and repeated or skipped outcomes. Any future runtime
review must separately approve evidence, provenance and an admission contract.
No OC-001 astronomical qualification was rerun for this package.
