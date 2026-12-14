# Package A handoff

Branch `development/m2-l1l2-a-worker` starts at `004fd0aecbf6b2540479518d5c564c0ba29f0d9e`. Codex implemented the initial offline candidate at `c34f336`. Claude reviewed the initial candidate and Cycle 1. [Cycle 2](#cycle-2) records the current corrections and native execution gates.

The 53-migration plans below are historical Package A checkpoints. The
integrated worker source and restore templates use the final 56 migrations.
[I-1 handoff](I1-handoff.md)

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

## Initial design and cases at `c34f336`

The exact native plan binds the independently reviewed custom dump and source-history hashes. The launcher restores verified bytes in the owned cluster and supplies the matching CMS artifact to the cutover. A direct backup connection verifies the restored history and a separate administrator checks database identity, parked sessions and committed and finalized rows. The reviewed `PlannedCutover` path prepares, commits and finalizes while both runtime sessions are closed. The gateway checks `assert_daily_binding` and the harness binds real runtime custody before opening the daily gate.

| Case | Evidence |
| --- | --- |
| `WORKER-BIND` | Restore, exact parked cutover, final journal record, and gated runtime. |
| `WORKER-MISSED` | An archived overdue slot is canceled under the existing five-minute lookback without acquiring a lease. |
| `WORKER-DUE` | Real early and due ticks, lease and reservation, synthetic send, journal outcome, exact positive receipt, SQL finish, and an unchanged future slot. |
| `WORKER-DUPLICATE` | Repeat makes no request and a concurrent session cannot obtain the worker lease. |
| `WORKER-CANCELLED-STALE` | No request for canceled and superseded rules after both original slots become due. |
| `WORKER-PRE-SEND` | The initial harness synthesized an authenticated rejection and asserted a 30-second SQL retry. Claude found this bypassed the released runtime. See Cycle 1 for the corrected result. |
| `WORKER-INTERRUPTED` | Bounded interruption after the durable sent outcome and before SQL finish. A new worker backend makes no send. The harness invokes the exact finish with verified receipt custody. |
| `WORKER-UNKNOWN` | Bounded timeout after the synthetic request, uncertain quarantine, readiness and claim fencing after restart, and refusal by the reviewed receipt entry point without positive evidence. |

The slots share two adjacent real due minutes under the existing 300-second child deadline. The launcher retains the 900-second overall deadline and 60-second cleanup reserve. Each case checks actual row identities and unrelated state through the independent oracle. The initial pre-send result was rejected in review. The interrupted case exercised an explicit harness finish. The prior disabled-epoch receipt permit rehearsal retains its existing scope.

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

## Open validation at initial handoff

- No reviewed archive satisfying the synthetic source contract was available in the worktree. A raw backup stays outside Git. The final candidate requires independent review of the archive contract, dump contents and source history before exact owner authorization.
- Docker, PostgreSQL, network, credentials and production paths were outside execution scope. The CMS and PostgreSQL restore path, native role and trigger behavior, real-clock bounds and cleanup remain unverified on Acer.
- The worker candidate uses Level 1 synthetic transport. Native acceptance of the fault cases needs their bounded injections. The harness explicitly finishes the interrupted send while the lease is live. Pre-send and unknown outcomes both quarantine in the released runtime.

## Cycle 1

Applied one offline correction batch against `c34f336` for all seven
[Claude findings](A-review-claude-cycle0.md). The batch landed at `8409523`.
Product source under `dincharya/`, all migration bytes and the accepted
civil and lunar manifests are unchanged. The smoke, civil-functional and
lunar-functional plan template digests match `c34f336`.

| Finding | Correction | Offline evidence |
| --- | --- | --- |
| F1 | `WORKER-PRE-SEND` runs through `RuntimeCustody.worker` with an exception before the synthetic request. It observes `uncertain`, `recording_ready=false` and no positive receipt. PRE-SEND and UNKNOWN have separate manifests, plans and grants. The released runtime lacks authenticated pre-send rejection for recorder exceptions. | The persistence fake drives the released custody and journal worker in both profiles, proves zero versus one synthetic request, checks the reservation and receipt inventory, and verifies restart fencing. Cross-profile grants are refused. |
| F2 | `worker-source` pins the checked-in seed with a fixed 1 January 2026 missed slot and the same 53 migrations. It parks the disposable source, captures the direct-backup baseline and publishes a data-only beta archive and TOC after clean removal. The runbook covers TOC, row values, sequences, baseline, digests and mode-0700 storage outside Git. | The exclusion test derives all five migration insert targets, including conditional backfills. The launcher fixture covers source identity, seed bytes, binary archive and baseline/TOC evidence, private output and publication refusal on bad evidence or cleanup failure. |
| F3 | `WORKER-INTERRUPTED` identifies the exact finish as harness-performed and checks that the original lease deadline is still in the future. The lease expiry, uncertain transition and reviewed receipt permit path is outside this profile. | The expiry regression refuses finish at the lease deadline. Hosts reject proof that omits the live-lease result or reports a restart send. |
| F4 | Due time comes from PostgreSQL at `prepare()` entry. Tick windows and child-budget checks guard the early, due, adjacent and fencing paths. | The prepare fixture shifts the clock after suite construction and verifies the due anchor. Timing tests refuse an early due tick, thin margin and insufficient child budget. |
| F5 | `WORKER-BIND` carries the raw archive pin and CMS digest. The launcher checks `/usr/bin/openssl` for OpenSSL 3.0 or later and removes the ephemeral key after decryption. | The launcher tests reject an unsupported version and altered roundtrip bytes. The host rejects either digest mismatch. |
| F6 | The offline fixture calls the real `prepare()` through signed dispatch to a fake review endpoint. | The ordinary profile checks exact due slots, cancellation, revision replacement and confirmations. Each fencing profile checks one prepared fault slot and refusal before dispatch on insufficient budget. |
| F7 | The runbooks and handoff identify the initial commit, corrected pre-send outcome, harness finish, source review and separately authorized profiles. | Manifest and CLI plan rendering passed and the documented plan SHA-256 values were reproduced offline. |

### Validation

- All 188 UAT tests passed, including 20 worker tests. The explicit safe-source
  scan and `git diff --check` passed.
- The exact full-suite command
  `~/venvs/m2-context-safe/bin/python -B -m unittest discover -s tests` stalled
  after 58 tests and hit the 45-second diagnostic timeout. A process-local
  20 ms selector wakeup completed all 1,262 tests with 10 existing skips and
  seven errors from denied local TCP socket creation or binding in the
  unchanged attended and laptop tests. On the first run excluding those
  seven cases, the unchanged supervised-bootstrap STOP timing test
  returned 143. All five supervised-bootstrap tests passed in isolation.
  A second run excluding the same seven TCP cases completed 1,255 tests
  with 10 skips and no failures. The diagnostic used no changes to
  repository tests or runtime checks.

### Offline SHA-256 pins

| Profile | Manifest or seed | Template without archive pins | Illustrative pinned template |
| --- | --- | --- | --- |
| `worker-source` | `af8a5a8a9db6a17a36974238c82a513385ac5f7e131913b0a891f443211fed82` | `ad98b9cfea7aec7ce348213c29eda4f245d8dbd939f063d4b734a486cbc49159` | Same source template |
| `civil-worker` | `a407fa379280b46ea14f6a912c0751ae8e87a4970c62f82df7fec9debd9d47b1` | `8946d025ad3ad5ee481fd20bf92d806880d5cc3a4100e8b849456a367dd68b73` | `5dfc273ab665325296dd37ebea7f75e0f793fa6f956e6f93980df24ac2df7dfe` |
| `civil-worker-pre-send` | `1e443b5f4835cb494eb8546b4bda05b1817d9594c327877c3fd952e79007a3af` | `a32781f00d7100ba134a1c4c7502e0d83c5c7a21e45d7c3d49a531865ee550f8` | `1dc20352ea170fb36e0edf77822214dfbe3122adcf076225af33bb07fcd6729e` |
| `civil-worker-unknown` | `ae0c46d83dfde98457dc544f32e712d4fe1edb7c876ab28ba5361c706338f6f3` | `d3e201357bb5cb9cfc3397f172bf80f4efa2925c636741ab748aa53323791b07` | `345be1f80336917d11cca6c50ef4433bc296e85a6b27544a5f54b337796e5be0` |

The illustrative templates use 64 `a` characters for the raw dump pin and 64
`b` characters for the history pin. The table binds those templates to a
40-zero placeholder candidate.

| Profile | Illustrative approval digest |
| --- | --- |
| `worker-source` | `eb90de9e689395259b52508b146e59b9b334ea54aea7f53cf967123d8958a09e` |
| `civil-worker` | `a02add8033a5a4fd044efb1f0bd7650acdd8d3a3ff81a5d5a7d5f55f4f2f5b7c` |
| `civil-worker-pre-send` | `34602172faba92fa565261a79a41b25b220f78f90f421be5ae1aa70cd7a8d4ea` |
| `civil-worker-unknown` | `727555ef7a3be270677f1e07fb7c7f6bec2c96c90dbb08fd43f936a4a53bf017` |

The restore templates without archive pins refuse execution. Exact grants
require an immutable reviewed candidate and, for each restore, the reviewed
archive and history pins. Validation stayed offline. Archive production,
independent review and owner adoption, and all native results remain pending.
[Worker runbook](../../../tools/uat/isolated/NATIVE-WORKER.md)

## Cycle 2

Remediation cycle 2 of 3 applies the requested findings from the [Cycle 1 independent review](AC-review-claude-cycle1.md#a-cycle-1-offline-pass-with-findings-native-plan-pass-with-findings-fix-t1-1-before-worker-source-grant) on `8409523`. T1-7 refers to Package C integration and remains open there.

| Finding | Fix or disposition | Offline evidence |
| --- | --- | --- |
| T1-1 | The `worker-source` plan includes a script-only `pg_restore` step on the same bytes used for the TOC. `archive-review.sql` is the fourth mode-0600 output and gets its own SHA-256 after verified cleanup. The reviewer can inspect rows and sequences from that file. | The launcher fixture checks the script-only command, identical dump input, exact output bytes and hash, private publication, and refusal on command, output or cleanup failure. |
| T1-2 | The duplicate and canceled/stale ticks use the next-slot margin. The fenced restart checks the expected SQL refusal within the child budget. The 30-second due window still applies to sending ticks. | A delayed-clock regression runs both no-send checks and both fenced restarts after the send window. The tick guard test verifies timing and budget refusals. |
| T1-3 | The TOC validator allows `ENCODING`, `STDSTRINGS` and `SEARCHPATH` metadata while keeping the data-entry and exclusion checks. | A PG17-format fixture covers the three metadata rows. Bad metadata and excluded table data block publication. The actual PG17 TOC remains pending native verification. |
| T1-4 | The source plan checks for actual rows in each included `beta` table before seeding, covering rows created by migration triggers. | The static test still verifies all five exclusions across the 53-migration chain. The launcher fixture checks the guard SQL and verifies that guard failure aborts before seeding or publication. |
| T1-5 | The [M2 exit matrix](../../M2_REMAINING_GATES.md) records the product limitation. The released worker quarantines both exceptions, retains the reservation, fences recording and has no positive receipt. Authenticated pre-send rejection and safe retry require a future product change. | The released-worker fixture observes zero requests for pre-send and one for unknown delivery, with quarantine and restart fencing in both cases. Documentation only. |
| T1-6 | The handoff now identifies `8409523` as the Cycle 1 commit and describes the quarantine and harness-performed finish accurately. | Checked against branch history, the worker runbook and the case evidence. |

All 189 focused UAT tests passed, including 21 worker tests. The requested full-suite command using `~/venvs/m2-context-safe/bin/python` timed out after 55 seconds at 58 tests. With a process-local 20 ms selector wakeup, all 1,263 tests ran with 10 existing skips and seven errors from sandbox-denied local TCP sockets in unchanged attended and laptop tests. A diagnostic rerun excluding those seven exact tests completed 1,256 tests with 10 skips and zero failures. The diagnostic used the requested interpreter and left the repository tests and runtime checks intact.

### Offline SHA-256 pins

| `worker-source` evidence | SHA-256 |
| --- | --- |
| Seed | `af8a5a8a9db6a17a36974238c82a513385ac5f7e131913b0a891f443211fed82` |
| Cycle 2 template | `45692cae499c94faf97cc7a7d5b1a2da1bafc01f894e504d241b5de98d21ea66` |
| Illustrative approval using a 40-zero candidate | `24c210452051e584e1f89d99242e55eaa7a4559ab4a55be9bd9676bc4d19f5ee` |

CLI rendering against the Cycle 1 Git export and the Cycle 2 worktree verified matching smoke, civil-functional, lunar-functional and all three worker restore templates, including the illustrative pinned restore variants. Cycle 2 was committed at `b861b72`. The explicit safe-source and whitespace checks passed. The protected `dincharya/` and database paths and accepted civil and lunar manifests match the Package A base. Independent review, immutable candidate binding, exact native grants and actual archive output hashes remain pending.
