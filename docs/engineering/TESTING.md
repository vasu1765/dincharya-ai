# Testing

Purpose: the authoritative offline test commands, what the counts mean, test layout, native testing rules, and how to validate documentation-only changes.
Sources: `tests/run_offline_gates.py`, `tests/README.md`, `AGENTS.md`, `docs/M2_CURRENT_STATUS.md`, `docs/M2_UNIFIED_ACCEPTANCE.md`, `docs/M2_RELEASE_INTEGRATION.md`, `docs/M2_COMPLETION_NATIVE_PACKET.md`, `tests/experimental_unified/run_native.sh`, `tests/integration/*native*.py`.

## Mandatory three-level testing strategy

[THREE_LEVEL_TESTING](THREE_LEVEL_TESTING.md) is the canonical testing-environment strategy under OD-22. Level 1 is isolated application testing (including offline and real synthetic native); Level 2 is automated dedicated Telegram end-to-end acceptance; Level 3 is targeted actual personal deployment verification. All three are mandatory M2 exit gates and reusable for subsequent milestones. Do not confuse testing Levels 1–3 with evidence E0–E5 below. Existing exact execution approvals and OD-19 observation waiver remain in force.

## Evidence levels

| Level | Meaning |
| --- | --- |
| E0 Design | Specified or designed only; no implementation at the base commit. |
| E1 Mocked | Implemented; verified only with mocks/fakes (fake stores, mock model provider). |
| E2 Deterministic | Implemented deterministic logic verified by offline automated tests. |
| E3 Synthetic native | Verified on disposable native PostgreSQL 17 / Docker with synthetic data (for example unified 972/972, native attempt 3 at `8cdd161`). |
| E4 Actual-data rehearsal | Rehearsed against a copy of real personal data (release rehearsal Phase A). |
| E5 Live acceptance | Accepted in live operation by the owner. |

"Accepted" in this repository always has a scope, a revision and an authority: the PM or owner accepted a named commit for a named scope (for example `ae68c7f`, conflict override engineering, "development closed"). Acceptance of one revision does not carry to later commits unless the later diff is documentation only. Passing tests alone is never acceptance and never proves a feature is operational. Historical E3 baseline is superseded by reported E4 rehearsal and partial E5 live evidence in [operational evidence](../governance/M2_OPERATIONAL_EVIDENCE.md). Final M2 acceptance remains pending.

## 1. Authoritative offline commands

| Purpose | Command (from repository root) |
| --- | --- |
| Gate for `tests` and `tests/panchang` | `PYTHONPATH=.:tests DINCHARYA_PUBLIC_DE440S=<kernel path> python -B tests/run_offline_gates.py` |
| Gate for the unified override tests | `PYTHONPATH=.:tests python -B tests/run_offline_gates.py tests/experimental_unified` |
| Quick local run (not authoritative) | `PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -v` (omits `tests/panchang`, which has no `__init__.py`, and `tests/experimental_unified`) |
| Release checksums | `sha256sum --quiet -c docs/daily-release.sha256` and `python scripts/regenerate-release-manifest.py --check` (clean tree) |

`run_offline_gates.py` fails on zero tests in any set, on any failure or error, and prints `GATES: OK` or `GATES: FAILED`. With the kernel unset, kernel-gated Panchang tests skip and the run fails closed. `tests/README.md` still shows only the bare `unittest` command; treat it as the quick form.

## 2. What the test counts mean

The numbers differ because they count different sets at different revisions:

| Figure | Revision / source | Composition |
| --- | --- | --- |
| **871 + 86 + 172** | Gate recorded in `docs/M2_CURRENT_STATUS.md` for the unified integration | 871 tests run in `tests` (via the gate runner), 86 in `tests/panchang`, 172 in `tests/experimental_unified` (the `tests/experimental_stage1` group is under `tests`). The 172 is the unified set after the remediation that added e0035_09 tests; earlier it was 144. |
| **1,129** | `ae68c7f` accepted executable revision (`docs/M2_UNIFIED_ACCEPTANCE.md`) | The sum 871 + 86 + 172, zero failures, errors or skips. Also stated for the integration head in `docs/M2_RELEASE_INTEGRATION.md`. |
| **1,169, 1,172, 1,187** | M2 completion native packet: attempt 1 `be697ae`, attempts 2 and 3 `27e436c` and `8cdd161`, closure `1027820` | Offline totals recorded before each native run, after completion work added tests. Their set breakdown is not recorded. |
| **998 + 86 + 172 = 1,256** | Tooling revision (base of this documentation, `b7bc839`), static estimate | 998 is the number of `def test_` methods under `tests/test_*.py` (893) and `tests/experimental_stage1` (105); 86 in `tests/panchang`; 172 in `tests/experimental_unified`. This counts definitions, not executions, so subtests, skips and conditional definitions can make it differ from a gate run. It is higher than 871 + 1129-era counts because completion, rehearsal and publication tests were added after `ae68c7f`. A fresh gate run at the base commit is not recorded; the current run count is unverified. |

Rule: always quote a count with its revision and set breakdown, and rerun the gate at the revision in question rather than reusing a number.

## 3. Test layout

| Path | Contents |
| --- | --- |
| `tests/test_*.py` (about 100 files) | Application unit tests: parsers, dispatcher, reminders, preferences, journal, custody, release tooling, manifests |
| `tests/panchang/` | Astronomy, guarded calendar, recurrence, coverage; kernel-gated; not discovered by `-s tests` |
| `tests/experimental_stage1/` | Stage 1 conflict override: Python tests (disclosure, gateway), SQL contract groups (`contract/`, `planner/`, `lunar_regression/`), `native/run_stage1.sh` |
| `tests/experimental_unified/` | Unified e0035 tests: `test_*.py` (172 offline), SQL groups `run_*.sql`, `run_native.sh`, `run_paired_race.sh`, `EXPECTED_LABELS.txt` |
| `tests/*.sql`, `tests/sql/` | Native SQL acceptance (duration, preferences, lunar, journal, release 2B) |
| `tests/integration/` | Disposable-Docker runners (`rem01_confirmation_native.py`, `m2_completion_native.py`, `release_rehearsal_native.py`) and older m2g/m2h cycles |
| `tests/compose.test.yaml`, `tests/integration/compose.json` | Test-only compose scaffolding (never merge with production compose) |
| `tests/fixtures/`, `tests/panchang/fixtures/` | Invented fixtures |

### Fakes and mocks

Unit tests use `unittest.mock.Mock` connections and dict-backed stores (for example `tests/test_m2_context_safe.py`), `Fake*` classes (`FakeGateway`, `FakeJournal`, `FakePostgres`, `FakeDocker`, `FakeTransport` ...), the in-memory `Recorder`/`RecordedSDK` Telegram transcript (`dincharya/personal_recorded.py`, `daily_sdk.py`) and `httpx.MockTransport` for the model provider (`tests/test_intent_model.py`, `tests/test_cloud_intent.py`). Caution recorded in `docs/M2_CURRENT_STATUS.md`: dict-store "preservation" tests prove only that no decision call happens; they are E1, not proof that saved schedules survive. Database-owned safeguards (conflict constraints, stale revision, replay, receipts) are verified only by SQL tests at E3.

## 4. Isolated native testing

All native work is E3 evidence at most and needs separate, exact owner authorization (commit, image IDs, window, attempt count). The laptop is also the production host, so runs are serialized and must not disturb protected containers.

| Rule | Detail |
| --- | --- |
| Images | Local only, `--pull never`: PostgreSQL 17 image pinned by ID (`sha256:ff87...` in `ops/daily-compose.yaml`; server 17.11) and the application image |
| Container limits | One container at a time, networkless, tmpfs data, bounded CPU/RAM/PIDs, no published ports, read-only source mount |
| Guards | Runners refuse unless exact variables are set (for example `STAGE1_NATIVE_ALLOW=disposable-only`, `PGDATABASE=dincharya_personal_candidate`, socket present) |
| Before and after | Record protected container metadata and Docker inventory; STOP file intact; labelled cleanup and zero residue |
| Evidence | Raw logs private (mode 0600/0700, outside Git); Git holds digests and summaries |
| Attempts | The authorization sets a cap (three for the unified run, two within one 45-minute window for completion closure); a corrected test expectation must be disclosed |
| Chain | `0001..0033`, then e0034, then e0035 for release-chain runs (`M2C_RELEASE_CHAIN=1`); populated upgrade `M2C_UPGRADE=1` |
| Runners | `tests/experimental_stage1/native/run_stage1.sh`, `tests/experimental_unified/run_native.sh`, `tests/daily_feedback_delta.sh duration|preferences|lunar-qualification`, `tests/integration/rem01_confirmation_native.py`, `m2_completion_native.py`, `tests/personal_changed_paths.sh` |

Recorded native results: unified 972/972 assertions at `ae68c7f` attempt 3 (620 Stage 1, 313 unified SQL, 32 gateway/archive, 7 REM-01); completion runs 1 to 7 passed at `8cdd161` (retained for later revisions where no change reaches what they assert), with targeted reruns at `1027820`. Any skip outside the listed ones means UNVERIFIED, not passed.

## 5. Changed-path validation

Run only what the changed paths reach, then the gate. Release-pinned files (`docs/daily-release.sha256`) require the manifest check; SQL changes require the native group that covers them; a change that is documentation only does not invalidate native evidence (later documentation-only commits are checkpoints, not tested executable revisions). Evidence tied to a tree hash (`6fa60e1...` for `ae68c7f`) stays valid only for that tree.

## 6. Validating documentation-only changes

1. `git diff --stat` shows only `docs/**` (and root markdown); no file in `docs/daily-release.sha256` changed. If a pinned doc did change (the manifest lists a few, such as `docs/M2_JOURNAL_REPLACEMENT.md`, `docs/M2_CALENDAR_PUBLICATION_FIX.md`), regenerate the manifest at the final commit and run `--check`.
2. Links resolve and anchors are GitHub style; every cited path exists (`git ls-files`).
3. No secrets, IDs, hostnames, personal names or absolute home paths (grep the diff).
4. Claims cite a path, test or SHA, use the evidence labels above, and do not call a feature operational because tests pass.
5. No execution is needed or allowed for documentation work.

## Open inconsistencies

1. `tests/README.md` and `AGENTS.md` still give the bare `unittest discover` command; `docs/M2_CURRENT_STATUS.md` says it is no longer authoritative.
2. `docs/M2_CURRENT_STATUS.md` quotes 871 + 86 + 172 for the integration branch; later records quote 1,172 and 1,187 without breakdown; the static count suggests more tests now. No current gate run is recorded.
3. `M2_UNIFIED_NATIVE_EXECUTION_REQUEST.md` expects 144 unified tests, `M2_RELEASE_INTEGRATION.md` states 172 after remediation.
4. `docs/M2_NATIVE_ACCEPTANCE_PLAN.md` and older records say native PostgreSQL acceptance "not run"; later packets record it as run (E3).
5. Whether `tests/experimental_stage1` is counted inside the 871 or separately is inferred from `__init__.py` discovery rules, not from a recorded breakdown.
