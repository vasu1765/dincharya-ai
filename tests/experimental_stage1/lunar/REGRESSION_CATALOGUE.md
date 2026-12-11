# Lunar regression catalogue (read-only survey)

Gate: `tests/run_offline_gates.py` discovers `test_*.py` in `tests/` and `tests/panchang/` only. Offline = Python, no PostgreSQL. Native = real PostgreSQL via psql inside Docker, driven by `tests/daily_feedback_delta.sh` (modes lunar, lunar-members, lunar-qualification) and `tests/run_supervised_daily.sh`. Native SQL and `.sh` are NOT discovered by the default gate.

No `FakeStore` or in-memory fake store class was found by grep in the lunar tests. `SyntheticLunarPostgres` (prototypes/panchang/postgres_contract) is a mocked-connection adapter used by `test_lunar_postgres.py`, so it proves no schema behaviour.

## A. Offline Python (all run in the default gate; none touch real schema)

| File (tests) | Covers |
|---|---|
| test_lunar_algorithm.py (5) | Lunar calculation algorithm; no write path |
| test_lunar_annual.py (6) | Annual lunar request flow, year revalidation, read-only draft; migration text checks only |
| test_lunar_application.py (15) | Gateway signature, auth and transport gates, ambiguous-storage no duplicate reminder; SDK tests skip if the SDK is missing |
| test_lunar_candidate.py (9) | Candidate projection logic (python) |
| test_lunar_development.py (9) | Dev flow, duplicate approvals, lost-commit retry (duplicate suppression, python only); SDK/astronomy tests skip if deps are missing |
| test_lunar_natural.py (6) | Natural-language request parsing |
| test_lunar_no_safe_occurrence.py (7) | Fail-closed withholding with no review handle (python) |
| test_lunar_persistence.py (5) | Forecast dispositions, identity and withholding invariants (python) |
| test_lunar_postgres.py (12) | Mocked-driver adapter, migration render, packaging; no real DB |
| test_lunar_qualification.py (7) | Publication inputs, digests, pair provenance, margin (python; calendar qualification offline) |
| test_recurring.py (5) | Legacy recurrence (python), duplicate and excess offsets |
| panchang/test_recurrence.py (12) | Recurrence engine incl. sunrise date gate, uncertain sunrise never selects, kshaya fail-closed |
| panchang/test_cycle1_sunrise.py, test_guarded_calendar.py | Sunrise and guarded calendar, offline research |

## B. Native SQL (real PostgreSQL; not in the default gate)

| File | Covers |
|---|---|
| lunar_acceptance.sql | Generic lunar projection (`ui_draft_generic_lunar`), replay or forged-owner rejection, initial overlap becomes conflict, atomic approval and cancellation, withdrawal |
| lunar_verify.sql | Concurrent projection and dedup; withheld conflict not retried (sticky marker); withdrawal fence preserving receipts |
| lunar_members_upgrade.sql | Legacy single profile upgrade |
| lunar_members_acceptance.sql | Paired lunar projection (`ui_draft_lunar_pair`), ineligible pair rejected, pair conflict, replay rejections, pair cancellation |
| lunar_members_verify.sql | Sticky conflict marker (`sticky_conflicts=1`), rolling-horizon duplicate suppression (slots), pair withdrawal fence, window rollback comment |
| lunar_members_concurrent.sql | Concurrent automatic approval, pair |
| lunar_qualification_acceptance.sql | Publication grants, authority separation, withheld forecast count, withdrawn profile not resurrected or reauthorized, legacy compatibility |
| lunar_authorization_race*.sql, lunar_publication_race.sql, lunar_grant_lock_*.sql, lunar_hardening_race_verify.sql, lunar_concurrent_*.sql | Authorization and publication races, lock expiry |
| daily_feedback.sql (lines 78-80) | Legacy annual projection count and slot count |
| cloud_monthly.sql | Monthly dashami policy (sunrise basis) draft, replay, activation |
| native_*_restore.sql, native_*_fence.sql | Restore fence only (not lunar-specific) |

Shell: daily_feedback_delta.sh, daily_gate_delta.sh, daily_sql_delta.sh, run_supervised_daily.sh, native_fresh_recovery.sh and native_recovery_receipt.sh are Docker/psql harnesses, none in the default gate. Python native-adjacent: cloud_lunar_qualification.py, lunar_*_fixture.py and m2_*.py are research or fixture scripts, not `test_*`, so not in the gate.

Native lunar-named SQL files: 15 (lunar_*.sql); 7 are assertion-bearing acceptance or verify files (acceptance, verify, members_upgrade, members_acceptance, members_verify, qualification_acceptance, hardening_race_verify), the rest are race or lock fixtures.

## C. GAP TABLE (required Stage 1 protections)

| Protection | Native test? |
|---|---|
| Generic lunar projection | EXISTS: lunar_acceptance.sql, lunar_verify.sql |
| Paired lunar projection | EXISTS: lunar_members_acceptance.sql, lunar_members_verify.sql |
| Legacy monthly and annual recurrence | PARTIAL: daily_feedback.sql 78-80 (annual), cloud_monthly.sql (monthly dashami). No native legacy monthly or annual lunar regression after the Stage 1 change: MISSING as a dedicated test |
| Calendar qualification (`lunar_rule_allowed` gate, P2001 when strict) | MISSING. grep for `P2001` and `lunar_rule_allowed` finds nothing in tests/. lunar_qualification_acceptance.sql covers grants and publication only |
| Sunrise guard | MISSING natively (no sunrise assertion in lunar_*.sql; only cloud_monthly.sql sunrise policy and python tests) |
| Fail-closed withholding | PARTIAL: lunar_qualification_acceptance.sql withheld forecast count; lunar_verify.sql withheld conflict not retried. Not for unqualified-calendar withholding: treat as MISSING for the strict path |
| Duplicate suppression | EXISTS: lunar_verify.sql (concurrent dedup), lunar_members_verify.sql (rolling_slot_deduplication) |
| Generic re-enable fence | MISSING. lunar_verify.sql only fixture-disables an occurrence (line 28) and tests withdrawal fencing; no re-enable attempt |
| Sticky conflict marker | EXISTS: lunar_members_verify.sql (sticky_conflicts), lunar_verify.sql (line 37-40) |
| Batch-atomic paired rollback | MISSING as an injected-failure test. lunar_members_verify.sql only has a comment/ROLLBACK for the fixture; lunar_members_concurrent.sql tests concurrency, not partial-failure rollback |

MISSING rows: 5 firm (calendar qualification/P2001, sunrise guard, generic re-enable fence, batch-atomic paired rollback, dedicated legacy recurrence), plus fail-closed partial.

## D. Fake or mock only (prove no real-schema behaviour)

test_lunar_postgres.py (mocked connection and Transaction), test_lunar_application.py, test_lunar_development.py (patched DB), test_lunar_persistence.py, test_lunar_no_safe_occurrence.py, test_lunar_annual.py, test_lunar_qualification.py, test_recurring.py, panchang/test_recurrence.py. Their passing in the offline gate is no evidence of PostgreSQL behaviour. test_lunar_annual.py and test_lunar_postgres.py check migration SQL text and rendering only.
