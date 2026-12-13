# Package A handoff

Branch `development/m2-l1l2-a-worker` starts at `004fd0aecbf6b2540479518d5c564c0ba29f0d9e`. Codex implemented the offline candidate. Claude's independent review, the reviewed archive and exact native authorization remain open. The worktree changes are uncommitted.

## Changed files

| File | What changed |
| --- | --- |
| `tools/uat/isolated/native_worker.py` | Disposable archive witness, real parked cutover, gated worker startup, real-clock worker cases, and SQL/journal/receipt evidence validation. |
| `tools/uat/isolated/worker-functional-manifest.json` | Eight exact mandatory result IDs. |
| `tools/uat/isolated/environment.py`, `tools/uat/isolated/__main__.py` | Offline plan pins, reviewed archive preflight, bounded CMS roundtrip and transactional cluster restore. |
| `tools/uat/isolated/native_functional.py` | Route the worker profile to its own harness, manifest and evidence checks. |
| `tests/test_uat_native_worker.py`, `tests/test_uat_civil_functional.py` | Fake SQL and launcher checks, cutover and startup ordering, case-specific oracle mutations, fault labels, rejection paths, and the existing civil plan checks. |
| `tools/uat/isolated/NATIVE-WORKER.md`, `tools/uat/isolated/NATIVE-FUNCTIONAL.md` | Archive contract, timing, evidence, and exact plan and native invocation. |
| `docs/HANDOFF.md`, `docs/ROADMAP.md` | Package A status and handoff link. |

The worker plan uses the existing 53-migration smoke chain. All database migration bytes and the accepted civil and lunar manifests match the base. Package C owns the final integrated-schema regression.

## Design and cases

The exact native plan binds the independently reviewed custom dump and source-history hashes. The launcher restores verified bytes in the owned cluster and supplies the matching CMS artifact to the cutover. A direct backup connection verifies the restored history and a separate administrator checks database identity, parked sessions and committed and finalized rows. The reviewed `PlannedCutover` path prepares, commits and finalizes while both runtime sessions are closed. The gateway checks `assert_daily_binding` and the harness binds real runtime custody before opening the daily gate.

| Case | Evidence |
| --- | --- |
| `WORKER-BIND` | Restore, exact parked cutover, final journal record, and gated runtime. |
| `WORKER-MISSED` | An archived overdue slot is canceled under the existing five-minute lookback without acquiring a lease. |
| `WORKER-DUE` | Real early and due ticks, lease and reservation, synthetic send, journal outcome, exact positive receipt, SQL finish, and an unchanged future slot. |
| `WORKER-DUPLICATE` | Repeat makes no request and a concurrent session cannot obtain the worker lease. |
| `WORKER-CANCELLED-STALE` | No request for canceled and superseded rules after both original slots become due. |
| `WORKER-PRE-SEND` | Bounded fault before the recorder, authenticated rejection in the isolation adapter, no positive receipt, and the existing 30-second SQL retry state. The immutable reservation is retained. |
| `WORKER-INTERRUPTED` | Bounded interruption after the durable sent outcome and before SQL finish. A new worker backend makes no send and finishes the exact still-live lease with verified receipt custody. |
| `WORKER-UNKNOWN` | Bounded timeout after the synthetic request, uncertain quarantine, readiness and claim fencing after restart, and refusal by the reviewed receipt entry point without positive evidence. |

The slots share two adjacent real due minutes under the existing 300-second child deadline. The launcher retains the 900-second overall deadline and 60-second cleanup reserve. Each case checks actual row identities and unrelated state through the independent oracle. The pre-send adapter uses the existing authenticated rejection contract. The interrupted case uses the existing exact finish for a still-live lease. The prior disabled-epoch receipt permit rehearsal retains its existing scope.

## Offline evidence

- Worker-specific tests passed, 12 cases. These use fake SQL and fake launcher commands with the real journal and custody code. The parked cutover test calls the real `PlannedCutover` against fake SQL with a separate backup baseline and administrator observation.
- The focused civil, worker, reminder, planned-cutover, journal-delivery and journal-runtime suite passed 69 tests. UAT discovery passed 180 tests.
- The requested full command stalled in existing asynchronous SDK teardown when the event loop waited for an executor notification. A process-local 20 ms selector wakeup completed discovery of all 1,254 tests. The suite reported 10 existing skips and seven errors from local TCP socket creation or binding denied by the sandbox. Those errors were in the unchanged attended CONNECT, diagnostics, operator and TLS tests and the laptop TLS test. The same discovery excluding those seven exact cases completed 1,247 tests with 10 skips and no failures. No repository tests or runtime checks were relaxed for the diagnostic.
- The explicit safe-source scan and `git diff --check` passed. The diff against the base for all database files and the accepted civil and lunar manifests is empty.

| Offline plan evidence | SHA-256 |
| --- | --- |
| Manifest | `0ad5d4648dd6c89e225eec5fdb37b21418e50da109ce68a2b1b7a62fbd34f8a5` |
| Template without archive pins, refused for execution | `daa0d725f07f14a4fc7de4446ffe5cc2cb0033766118f192ee534e2133fa0449` |
| Illustrative template | `546d56feef806055243dd8226c37cc679d572ca20cfba94e42e9a28a459302c1` |
| Illustrative approval digest | `576af24bae96c03c901f526f6d6fec396d516462ae2088488913c9b75dcecbc1` |

The illustrative values use 64 `a` characters for the raw dump pin, 64 `b` characters for the history pin, and a 40-zero candidate. An executable approval digest requires the actual reviewed archive pins and immutable candidate. See the exact commands in the [worker runbook](../../../tools/uat/isolated/NATIVE-WORKER.md).

## Open validation and risks

- No reviewed archive satisfying the synthetic source contract was available in the worktree. A raw backup stays outside Git. The final candidate requires independent review of the archive contract, dump contents and source history before exact owner authorization.
- Docker, PostgreSQL, network, credentials and production paths were outside execution scope. The CMS and PostgreSQL restore path, native role and trigger behavior, real-clock bounds and cleanup remain unverified on Acer.
- The completed worker path is Level 1 synthetic transport. The pre-send and interruption results require native execution of their bounded fault injections. The ambiguous attempt stays quarantined under the existing policy.
