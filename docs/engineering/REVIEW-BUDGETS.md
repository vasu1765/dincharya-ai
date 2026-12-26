# Independent review cycles and remaining budget (as of TEST-INFRA-TARGETED-CORRECTIONS-03)

Recorded before any further independent review, as the Project Director's TC-03 directive requires.

The **round 2** consolidated Codex review consumed the single authorized consolidated review allocation. Its
sanitized verbatim record is [reviews/TEST-INFRA-COMPLETION-02-CODEX-REVIEW-ROUND2.md](reviews/TEST-INFRA-COMPLETION-02-CODEX-REVIEW-ROUND2.md).

TC-03 authorizes targeted source corrections and deterministic verification only. It grants no automatic further
review allocation for any package. Every next independent review needs a new allocation from the Project Director's
disposition.

## Rounds

| Round | Scope | Source |
| --- | --- | --- |
| Round 1 | The first consolidated Codex review of HYBRID-04, TEST-INFRA-02-VM, LUNAR-SUCCESSOR-01 and WORKER-RECOVERY-OFFLINE-01 | Director disposition only. The raw reviewer text was not committed. |
| Round 2 | The consolidated Codex review at handoff commit `4652c67`, manifest `f781038b…bdbd62` | Verbatim record linked above |

## Cycles per package

| Package | Independent review cycles consumed (this workstream) | Last verdict | Remaining allocation |
| --- | --- | --- | --- |
| HYBRID (02 to 04) coordinator | HYBRID-03 cross-review of the Codex handoff; round 1 Codex (HYBRID-04) | CHANGES REQUIRED | **Exhausted.** Parked; no remediation cycle authorized. |
| TEST-INFRA-02-VM (and corrections) | Round 1 (package); round 2 (VM-CORRECTIONS-01 `9bf3a88`) | CHANGES REQUIRED (V-5 accepted) | **Consumed.** TC-03 corrections are source plus deterministic verification only. |
| VM-INTEGRITY-01 | Round 2 (`bc47372`) | CHANGES REQUIRED | **Consumed.** Same restriction. |
| Telegram L2R native (`5bd121a..70ec901`) | Round 2 | CHANGES REQUIRED (T-01 to T-09) | **Consumed.** "Remaining authorized budget" is the Director's to state. No automatic review. |
| G-1 evidence contract | Round 2 | CHANGES REQUIRED; substitution not adopted | **Consumed.** |
| LUNAR-SUCCESSOR (01 to 03) | Round 1 (astronomical qualification PASSED); round 2 (`6d70b1c` CHANGES REQUIRED for review enforcement only; `9fac720` record ACCEPT) | Partial | **Consumed.** The LUNAR-SUCCESSOR-03 candidate awaits a Director disposition. The window closes 2027-01-02T18:30Z. |
| Lunar into L2R | Round 2 | ACCEPT (lunar source scope) | Closed |
| WORKER-RECOVERY (01 to 03) | Round 1 (W-01 to W-04 raised); round 2 (`8cd683f`) | CHANGES REQUIRED (W-01 accepted) | **Consumed.** |
| R-1 history reconciliation | Round 2 (`0d6b87b`) | ACCEPT | Closed. The owner decides on the push. |

Earlier review cycles on the L1/L2 packages (for example, the PR #53 L2R cycles) follow their own ledgers under
`docs/evidence/l1l2/`. They are not recounted here.

## TC-03 final dispositions (Project Director, 19 December 2026, under D26)

| Package | Verdict | Recorded |
| --- | --- | --- |
| LUNAR-SUCCESSOR-03 (`bcad599`, digest `efe3a600…0fcee8`) | **ACCEPTED** | `docs/evidence/l1l2/LUNAR-SUCCESSOR-03-ACCEPTANCE.md`; owner adoption pending |
| WORKER-RECOVERY-03 (`a6cfbce`) | **ACCEPTED** (offline scope) | Integrated; follow-up WORKER-RECOVERY-04 (`e741d32`) adds same-cluster adapters, OD-09 wiring and the dead-slot `retry_after` fix. OD-27 stays open. |
| VM corrections (`2efbfc5`) | One blocking defect, VM-03-01 | Fixed in `ce3058d`; no further VM hardening cycle |
| Telegram L2R VM stack | Superseded as the active path by D26 | Parked, fence unchanged; see `D26-SIMPLIFICATION.md` |

Accepted packages are not re-reviewed. Further independent review is risk-based and focused (D26).

## PERSONAL-L2R review (Codex, 19 December 2026, under D26)

**Accepted:** the simplified D26 testing architecture, the T-05 product changes, the VM cleanup correction
(VM-03-01), the offline worker recovery implementation (WORKER-RECOVERY-04), the lunar successor and the bounded
asyncio diagnostic.

Blocking findings, corrected on `development/m2-personal-l2r` (details in `PERSONAL-L2R-FINAL.md`):

| Finding | Defect | Correction |
| --- | --- | --- |
| L2-01 | The readiness check used in-container TCP, which `pg_hba` trusts, so a wrong password passed | `Postgres.authenticated()` connects from the host with the generated password; other `psql` calls use the local socket (`90eef80`) |
| L2-02 | `LiveApi.last_poll` started at `time.time()`, so readiness passed with no worker contact | Readiness requires the worker's own `getMe` and `getUpdates` offline, or a bot reply to a probe live (`90eef80`) |
| L2-03 | Kill-after-send passed on any startup exception | Asserts the specific inspection reason, `recording_ready()` false, identical attempt, reservation, slot and journal rows, and no resend (`90eef80`) |
| L2-04 | `docker rm -f` results were ignored | Return code checked and removal verified; failure prints `CLEANUP-FAILED` and exits 1 (`90eef80`) |
| L2-05 | The procedure omitted `UAT_ISOLATED_ALLOW=disposable-only` | `docs/QUALIFICATION.md` rewritten; every command checked against its parser |

Accepted, unchanged packages are not re-reviewed.

## PERSONAL-L2R live integration closure (Codex acceptance of `544b4d5`, 19 December 2026)

Codex accepted the local harness corrections at `544b4d5325fc0789846984129816b510ccd02a9b`. These bounded live
integration corrections follow; no further comprehensive review was requested.

| Defect, reproduced on `544b4d5` through the old live entry point with fakes | Correction |
| --- | --- |
| Live selected 20 cases, including L2-SLOW-DUPLICATES and L2-DISCONNECT-RESTORE | `live.LIVE_SKIP` has 5 local-only cases, so exactly 18 run live; requesting a local-only case live is refused |
| L2-LUNAR-SCHEDULE ran in the shared live environment with no lunar fixture (`lunar=()`) and no precheck | Live uses the shared dispatcher (`scripts/l2test.py run_cases`): the fixture precheck (missing or expired means NOT-RUN, exit 3) and its own environment with the accepted fixture published |
| Live exited 0 after a container cleanup failure | The shared dispatcher reports CLEANUP-FAILED and exits 1 |

Regression tests: `tests/test_l2_live_dispatch.py`. The Telegram adapter and Docker are fakes at their boundaries;
the dispatcher is the real code.

