# UAT-ISOLATED-01 inventory (base 8bdf970; application baseline b7bc839)

Executable source equals the release: `git diff b7bc8394036b60a03441ea30d2e8b8239851a824 HEAD -- dincharya database scripts` is empty
(verified; the whole PR44 diff only adds tools/uat, docs and tests). No existing file was modified by this assignment.

## Reused (imported or referenced, not rewritten)
| Path | Role | Gap |
|---|---|---|
| tools/uat/comprehension/catalogue.json (289) | full case catalogue | 24 controlled-mutation cases cannot be verified without real persistence |
| tools/uat/comprehension/catalogue-functional.json (125) | function-first subset = 113 live + 12 fixed stage-A cases (the assignment's "113") | stage A needs the live runner's fixed checkpoint |
| comprehension/{catalogue,accounting,offline}.py | schema, buckets, real LiveReview dispatcher with in-memory fakes | fakes raise NeedsLiveData for any DB/calendar branch (reported as blocked) |
| comprehension/{matrix,score}.py, tools/uat/{transport,runner,comprehensive,local,preview}.py | live Telegram transport/runner (PR44) | live only; its seven open findings are mapped in LIVE-PLAN.md; not executed |
| tests/experimental_unified/{gateway_journey.py,run_native.sh,*.sql} | real gateway/router/journal on a PG17 socket | requires db name dincharya_personal_candidate and a socket env; not run here |
| tests/native_fresh_recovery.sh | pinned PG17/app digests, --network none, tmpfs, nonce labels, label-scoped cleanup | pins copied into target.py and asserted equal by a test |
| scripts/rehearse-release-migration.py | release chain order/pins (0033, e0034_00..09, e0035_00..09), ROUTER_FUNCTIONS | imported via runpy; its restore path is not used |
| dincharya/lunar_candidate.py, tests/calendar_publication_inventory.py, docs/evidence/forecast-2027/inventory.json | real coverage gate and the two reviewed windows | profiles and the astronomy kernel are not in the repository (digests only) |

## New (this assignment): tools/uat/isolated/
target.py (fail-closed binding), environment.py (plan + digest + gated execute + scoped cleanup), runner.py, oracle.py, pan.py + catalogue-pan-regression.json,
report.py, __main__.py, telegram/{config,logic}.py, LIVE-PLAN.md; tests/test_uat_isolated.py, tests/test_uat_isolated_telegram.py.

## Gaps and findings
1. Pinned release migrations hard-code `current_database()<>'dincharya_personal_candidate'` (41 occurrences incl. every e0034/e0035 file). Operator decision
   (routine engineering): inside the disposable cluster the database is named exactly `dincharya_personal_candidate`, as tests/native_fresh_recovery.sh does,
   so the pinned bytes run unmodified (no migration byte is changed). Isolation is proven by CLUSTER IDENTITY, not by name: the Target records the nonce label,
   the container ID, the PG `system_identifier` captured at creation, and a socket path under the test-owned root; `verify_observed` requires all of them
   (plus owner/bot ids and compose project) to match, and the target rejects the production compose project, any production socket path, and any cluster whose
   system_identifier differs from the recorded one.
2. The real-persistence lifecycle driver (lifecycle.py) exists as control flow tested with fakes only (UNEXECUTED); the concrete PgHarness is missing.
3. Baseline: `python3 -B -m unittest discover -s tests` = 1056 tests OK, skipped=10 (before this work). tests/experimental_unified needs PG17 and is not discovered.
