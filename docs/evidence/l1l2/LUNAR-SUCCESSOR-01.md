# LUNAR-SUCCESSOR-01: successor lunar fixture clock window

Status: source-complete successor candidate on branch `development/m2-lunar-successor-01`. Base is the frozen L1 candidate `1993a7b0f120fc62501b74446e1f1d5af0d03cc8`, which is not replaced or altered. Source commit: `66be672` (this record is the following documentation-only commit). **Independent cross-provider review and owner adoption are required before any grant or native execution. This package grants nothing, ran no native plan, and the expired plan was not run.**

## Window and rationale

| | Frozen | Successor |
| --- | --- | --- |
| `FIXTURE_CLOCK` (IST date, half open) | `[2026-12-12, 2026-12-20)` | `[2026-12-21, 2027-01-03)` |
| Overlap profile `[first, end)`, `as_of=first` | `[2026-12-12, 2027-02-01)` | `[2026-12-21, 2027-02-01)` |

- Start 21 December. On 20 December the Shukla Ekadashi 2026-12-20 (06:00 and 08:00 starts) is today or elapsed depending on the start time, so the date is ambiguous. From 21 December it is uniformly elapsed. The window may not begin on 20 December.
- End 3 January (exclusive). Krishna Ekadashi 2027-01-03 (06:00 start) must be strictly future at every test start. The last permitted IST date is 2 January. After that the Krishna first occurrence would move to 2027-02-02 and every Krishna expectation would change.
- No fixed positive date (2026-12-20, 2027-01-03, 2027-01-19, 2027-02-02, 2027-02-17, repeated 2027-03-03) lies inside the window (asserted by `test_published_and_future_materialization_expectations_are_separate`). Window length is 13 IST dates. The 300 s sunrise guard (`guard_seconds` 300 in every profile, selected margin of the overlap day 2120.569 s) and the 400-day horizon (`last_day = today + 400`, now 2028-01-25 to 2028-02-06, still beyond the 2028-01-01 forecast end exactly as before) are untouched.
- Alternatives rejected: starting at 20 Dec (ambiguity above); a later window [2027-01-04, 2027-01-19) would also be valid but cannot be used before 4 January and leaves no executable day before it. Regenerating the incident window was not needed: its as_of is 2026-12-04, below the clock start.

## Separation of published and future expectations

`INCIDENT_SHUKLA` (`2026-12-20, 2027-01-19, 2027-02-17`), `INCIDENT_KRISHNA`, `INCIDENT_REPEAT` and `incident_expectations()` still describe the published pinned artifacts, including 20 December 2026, and are byte-for-byte unchanged in value. New `MATERIALIZED_SHUKLA = (2027-01-19, 2027-02-17)` and `MATERIALIZED_KRISHNA = (2027-01-03, 2027-02-02)` are derived from them as the dates `>= FIXTURE_CLOCK[1]`, and drive previews, drafts and materialization.

Recalculated expectations (all 13 case IDs and the manifest are unchanged):

| Item | Old | New |
| --- | --- | --- |
| Shukla draft dates (Purnimanta 06:00, Amanta 08:00) | 12-20, 01-19, 02-17 | 01-19, 02-17 (2 occurrences) |
| Krishna draft dates | 01-03, 02-02 | unchanged |
| Pair automatic dates and count | 5 | 4: 01-19, 02-17, 01-03, 02-02 |
| Pair first-only dates | 12-20, 01-03 | 01-19, 01-03 |
| Pair preview line | `Shukla: 20 Dec 2026` | `Shukla: 19 Jan 2027` (Krishna `03 Jan 2027` unchanged) |
| Proposal start date (`least(first_days)`) | 2026-12-20 | 2027-01-03 |
| Common coverage and withheld count | 04 Dec 2026 - 15 Mar 2027, 1 withheld | unchanged (withheld counts NULL forecasts, clock independent) |
| Publication expectations incl. elapsed 12-20, `04 Dec` Krishna row, repeated 03-03 | as pinned | unchanged |
| Ordering and identities | by forecast cycle | unchanged, minus the 12-20 identity |
| Overlap forecasts | 12-20, 01-19 (2 rows) | 01-19 (1 row) |
| Withdrawal (amanta-26 withdrawn after preview) | same | same |
| Conflict partner "UAT Overlap Partner" 14:30 for 15 min | 2026-12-20 | **2027-01-03** |

Partner date. The prior proposal named 2027-01-19. That would be wrong: the harness overlap check (`check_materialization(overlapping=draft.spec.start)`) and `draft_lunar_pair_scope_base` (`least(first_days)`) put the earliest paired start, and therefore the single overlapped occurrence, on 2027-01-03 (Krishna 14:00 for 60 min; the 14:30 partner is inside it, `pair_count=1`). With a 01-19 partner the overridden occurrence would be a different start than `spec.start` and the case would fail. 2027-01-03 14:30 is future at every start in the window. Pinned by `test_conflict_partner_day_is_the_earliest_materialized_paired_start` and the partner preview test.

## Changed artifacts (SHA-256 old -> new)

| Path | Old | New |
| --- | --- | --- |
| `tools/uat/isolated/fixtures/lunar/negative/overlap.profile` | `01968b334c483b32e6940c9a03b91d347b9261536c335a866fc92aa89e146212` | `1037a332691955c30258e4c1a3822e324adaf7f782d5c482023d9d0fed1aeb70` |
| `tools/uat/isolated/fixtures/lunar/negative/overlap.qualification` | `07344d0d3ab71f832acbf271ffa3d9e3e63eb21d6d2e5000539a94ee15be86de` | `8aaed93a82a071508668666fa56732d063c0c5fd5a9f897d1e50d3440222469e` |
| `tools/uat/isolated/fixtures/lunar/index.json` (fixture index) | `4626fefc80bb54136dd4f5c08ea29f3b68268e1b47f20029f636c9a5ad63f3a7` | `72236b1a885923dfc84923b9dcb6e5d753a66e28b5e12c8787b164d9de61fad8` |
| `docs/evidence/lunar-functional/review-pins.json` (re-pinned `overlap_qualification_sha256`, `overlap_review`) | `46f647f5ad67c9f2b1e5bc3524bc31fbe8c0f1db2c98a14c251d519c93d19173` | `3be29002364c9f85ecdba7a234b5eaf2fafa40c81a99830f134ba227779de51b` |
| `tools/uat/isolated/lunar_fixture.py` | `507b9f658cae4ab92eabdbbd9071593e334f8ba26a56803b998f47f51f1112f4` | `b76b2da32db35518dbe21d56aa0b38244ba9321e252d5df1eb0128d6678d95c4` |
| `tools/uat/isolated/native_lunar.py` | `76e05312059004dfcef30395ca71de01c18b9ba39541a6980a7e656ca5508379` | `7046d1e5b905c6a8dc45ce4f832190e2eb7033d24b22383be933c205cde9dc03` |
| `tests/prepare_lunar_functional_fixtures.py` | `24ae6ae5ff8c55d84b0549360f6be9b32c989e8e750f5fd1365ef433dfca1868` | `e1fd3425c5c394c58432bfe0b36ef15a9a626a2eff6b84a7359a99d7f4a129fb` |
| `tests/test_uat_lunar_functional.py` | `99dc4fc494aa62d504106e63b8cb2f75c315615490c2abfdb8e6c1eb7fda2d81` | `82d1d48a2d50f1e577445eb7fe04aad413cb99f29060a870516d76b799b9f26d` |
| `tools/uat/isolated/NATIVE-LUNAR.md` (one sentence on the successor clock; not a plan pin) | n/a | n/a |
| `docs/evidence/lunar-successor/compare_overlap.py` (new) | none | `0f3d2e27c555960c80d397f980718ea3ef467b331a7995e28bba2dc498bc4d6b` |

`lunar_fixture.load` now also refuses an overlap profile whose window differs from `OVERLAP` (a strengthened check). The `test_overlapping_eligible_profiles_remain_ambiguous` SQL ranking test is unchanged; a successor-window test was added beside it. The older `independent-review.json`, `adoption-review.*`, `compare_*.py` and `incident-inventory.json` stay unchanged as historical evidence of the frozen pack and still describe the 12-12 overlap.

## Plan and approval digests (offline render, `python3 -B -m tools.uat.isolated plan --plan-mode lunar-functional --candidate <sha>`)

| | Frozen at `1993a7b` | Successor at source commit `66be672` |
| --- | --- | --- |
| Lunar template (plan) digest | `4212b776bd554b1ad45ed43c8cf73361f3259adc3276e15b6718e9bab7f5421c` | `a86d51c4c67de0d521988f5c48766c4f1410c83170d32aea75fb454abed89060` |
| Lunar approval digest (template + candidate sha) | `4330bb3352ef2e95b15874e23d3903933dbad377d4d68157deb2623adf6e9fdd` | `37a97916d8060e35c819ee88358c281d30230e0d71cb4c25e58d1461bef03c55` |
| `fixture_index_sha256` | `4626fefc...63f3a7` | `72236b1a...61fad8` |
| `calendar_review_pins_sha256` | `46f647f5...19173` | `3be29002...de51b` |
| `fixture_clock_ist_half_open` | `[2026-12-12, 2026-12-20]` | `[2026-12-21, 2027-01-03]` |
| `case_manifest_sha256` (13 cases) | `1012b789...2c55` | `1012b789...2c55` (identical) |

The approval digest is candidate-bound: any later commit (including this documentation commit) changes it. The template digest does not depend on the commit and must remain `a86d51c4...89060` across documentation-only commits. The coordinator must re-render the approval digest at the exact candidate the owner adopts. The frozen lunar plan and its digest `4330bb33...` are untouched.

## Immutable set verification (successor HEAD vs `1993a7b`)

- `database/` tree object identical: `f1bd2ef307818acb70472b76c2feea1a43c42b73` (120 tracked files, `git diff` empty). The plan's `migration_chain_sha256` (56 files) is `5044109f812c3f26e1cdf5837ddf5c1feb6b45fd3fb25fb420bf81770d16efa9`, identical in both renders.
- Civil: `civil-functional-manifest-v2.json`, `civil-functional-manifest.json` and `native_functional.py` have identical git object ids. The civil plan renders 22 mandatory cases with template digest `3e4f9de89e8d41e316c06d0ee4d26591fc046903b6e27acb7a69db4f7e69ffe8` in both trees and `case_manifest_sha256` `3262a968...eacc` in both. The civil approval digest at the frozen candidate `1993a7b` re-renders as `80275dc1f7b684ea5e801e9ab6d9ff08181f89d95f499c307099ebb0079c547d` (unchanged); at the successor commit it is candidate-bound and is `ba43e22b...9339`, same template.
- Identical tree objects: `docs/evidence/forecast-2027` (inventory), `docs/evidence/algorithm` (rehearsal, adhika, scope), `lunar-historical-expectations.json`, `lunar-functional-manifest.json`, `prototypes/panchang/ephemeris.json`, and the fixture subtrees `incident/`, `forecast/`, `annual/`, `historical.json`, `guard-expectation.json`, plus `incident-inventory.json`. `git diff 1993a7b..66be672 --name-only` lists exactly the nine paths in the table above.

## Independent qualification of the overlap profile

1. Deterministic regeneration with pinned inputs. Public assets verified (`--verify-assets`: DE440s and the six wheels match the pins). Isolated venv from the six wheels with `--no-index --no-deps --no-compile`. Baseline check: with the old 12-12 window the same toolchain reproduces the frozen `overlap.qualification` `07344d0d...` and profile `01968b33...` exactly. The successor (`first=2026-12-21`) was generated twice into separate directories: `diff -r` empty, profile `1037a332...`, qualification `8aaed93a...`, both byte-equal to the committed files. All 120 incident artifacts were also regenerated from the same venv (window 2026-12-04 to 2027-03-16): zero differences against `incident-inventory.json`, so the 120 incident artifacts need no change.
2. Independent cross-check of the expected date, `docs/evidence/lunar-successor/compare_overlap.py`, which does not call the profile projector. It uses raw `prototypes.panchang.astronomy` phase crossings and both sunrise models (`upper_limb_50`, `pac_47_hypothesis`) for every IST day in `[2026-12-21, 2027-02-01)`, and the repository's Drik Delhi HTML/PDF publisher ordinals. Result: the only Shukla Ekadashi sunrise day in the window is 2027-01-19 (margin 2120.569 s, above the 300 s guard) and the only Krishna Ekadashi sunrise day is 2027-01-03; 42 of 42 publisher ordinals match the astronomy; no fixed positive date lies in the clock window; the overlap `forecasts` equal the subset of the incident `purnimanta-11` forecasts with `first <= anchor < end`; 2026-12-20 is elapsed before the window. This is the primary engineer's own check and is not a substitute for the independent review.
3. Offline unit evidence: see below.

## Tests

- `tests/test_uat_lunar_functional.py`: 16 tests OK (baseline 12; four added: successor ranking ambiguity, separation of published and materialized expectations plus clock-window exclusion, overlap fixture binding, partner day). `tests/test_forecast_inventory_manifest.py`: 2 OK. Full offline suite `unittest discover -s tests`: 1432 tests OK, 10 skipped.
- `scripts/check-safe-source.py` passes for the changed source, test, evidence script and pin files. It rejects the generated `overlap.profile` fixture as an input, as it does for the frozen original; the pack is reviewed by hash instead. `index.json` passes.

## Open items

1. Independent cross-provider review of the successor overlap, clock window and the partner-date change (the `overlap_review` pin is a pending placeholder, not a review).
2. Owner adoption, then re-render the approval digest at the adopted candidate and obtain the exact owner grant. Native lunar execution must fall on an IST date in `[2026-12-21, 2027-01-02]`.
3. L2R lunar expectations and `tools/uat/isolated/NATIVE-TELEGRAM.md` line 174 still cite the frozen window; they are outside this package.
4. The native PostgreSQL behavior (first-future selection, withheld counts, override pairing) is derived from the migration SQL and has not been executed natively.
