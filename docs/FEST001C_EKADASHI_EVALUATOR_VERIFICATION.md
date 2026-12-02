# FEST-001C — independent Ekadashi evaluator verification (2027)

Status: **verification only.** No evaluator change, scheduling activation, migration, Docker, database, transport or live delivery is authorized. This continues FEST-001B on branch `development/festival-evidence` from `bd1067cdb5b670e9d4e28fa2bfde7104dd91b6f6`.

## Scope and method

- Uses the existing OC-001 pinned astronomy environment and the existing conservative evaluator without modification.
- Performs an independent 2027 rolling-window scan for both Smarta and ISKCON profiles before comparing with the published fixture.
- Does not supply expected published observance dates to the prediction process.
- Does not inject `mahadvadashi_excluded` merely because a source row has no Mahadvadashi label.
- Reports Parana only as published evidence, never as a calculated rule.
- Counts withheld outcomes as non-matches.
- Explicitly separates the 2026 Shat Tila example from the corrected 2027 Shat Tila row.

The compact machine-readable result is [`ekadashi-2027-benchmark.json`](../prototypes/panchang/ekadashi-2027-benchmark.json). The benchmark runner is [`benchmark-ekadashi-2027.py`](../scripts/benchmark-ekadashi-2027.py).

## Source integrity and authority

All three source snapshots used in FEST-001B were independently re-verified against the recorded SHA-256 digests during the benchmark run. The source bytes are not committed.

| Source | Verification | Authority |
| --- | --- | --- |
| Drik Smarta 2027 | verified | Drik Panchang, New Delhi, Asia/Kolkata; primary Smarta list, not independent corroboration by itself |
| Drik ISKCON 2027 | verified | Drik Panchang, New Delhi, Asia/Kolkata; ISKCON-specific supplement, not GCal |
| ISKCON Gurugram 2027 | verified | official ISKCON temple publication using standard GCal rules, Gurugram/Delhi NCR, Asia/Kolkata; not canonical GBC GCal |

The original 2026 Shat Tila example remains a 2026 published fact and is explicitly not used in the 2027 benchmark. The corrected 2027 Shat Tila row is Krishna Ekadashi, ordinal 26, on 2027-02-02.

## Benchmark outcome

| Profile / source | Matched | Withheld | Additional/incorrect | Missing | Evidence-assisted |
| --- | ---: | ---: | ---: | ---: | ---: |
| Smarta / Drik Smarta 2027 | 22 | 0 | 1 | 3 | 0 |
| ISKCON / Drik ISKCON 2027 | 0 | 25 | 0 | 0 | 0 |
| ISKCON / ISKCON Gurugram 2027 | 0 | 25 | 0 | 0 | 0 |

No withheld outcome is counted as a successful match. The ISKCON profile withholds all 25 dates because the existing evaluator requires explicit `mahadvadashi_excluded` evidence that is not independently supplied. The Smarta profile independently matches 22 dates, selects 2027-01-19 instead of the published Smarta 2027-01-18, and has three additional missing occurrences at 2027-01-18, 2027-03-04 and 2027-07-29.

The eight differing Smarta/ISKCON observances are recorded with both sunrise hypotheses, the relevant Arunodaya interval and the calculated Tithi interval. These are Pausha Putrada, Pandava Nirjala, Kamika and Rama Ekadashi in both Smarta-only and ISKCON-only published positions.

## Focused verification

`tests/test_ekadashi_2027_evidence.py` and `tests/test_ekadashi_2027_benchmark.py` pass **15/15** focused offline checks. The benchmark scan itself completed in approximately **22.7 seconds** on the pinned public astronomy environment.

The benchmark script and result are independent verification artifacts. They do not change the evaluator, shared runtime, database schema, transport or scheduling behavior.

## Limitations and policy requirements

- Canonical ISKCON/Gaudiya GCal remains unresolved.
- Independent Smarta corroboration beyond Drik is still required.
- Mahadvadashi and Parana rules require separate authoritative tradition-specific policy.
- The 96-minute Arunodaya window is a repository research policy, not an established universal rule.
- The current evaluator's ISKCON profile is not qualified for automatic selection without explicit source-bound ritual evidence.
- No persistent scheduling, notification, gateway wiring or live delivery is authorized.

## Proposed narrowly scoped next work

1. Add a separately reviewed source-bound evidence contract for non-Mahadvadashi Ekadashi cases, without using absence of a Mahadvadashi label as evidence.
2. Add a separate Mahadvadashi policy only after canonical GCal and authoritative rule review.
3. Keep Parana as published evidence until an independent rule source is reviewed.
4. Preserve the existing evaluator and astronomical guards; do not weaken the 300-second sunrise guard or the existing fail-closed behavior.
