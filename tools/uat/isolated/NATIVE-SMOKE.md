# UAT-ISOLATED-03 PostgreSQL smoke

The attended run at `defca9cb235a7cac9bbf7adb856a95e9bc1e6825` verified isolation, all 53 migrations, router availability and owned-resource cleanup. It exited 1 in 13.564 seconds after `LIFECYCLE-bind` reported `ValueError`. The six civil lifecycle steps were skipped and the one-run authorization was consumed. Gate B remains parked. Calendar qualification, calendar publication, reminder delivery timing and the CP6 production receipt remain open at their prior scope.

The original smoke fixture passed a 29-character signing string to `LiveReview`. With synthetic SQL responses and the actual journal and runtime binding, the existing 32-character minimum reproduced the `ValueError` before the review identity query. The harness now generates a disposable in-memory signer and still requires the real review identity query. A binding failure records the substage, exception class, SQLSTATE when available, and the innermost project source location. The report includes only allowlisted exception messages. Fresh exact authorization is required for native verification of the corrected fixture.

The smoke creates a fresh PostgreSQL 17.11 cluster, applies all 53 reviewed SQL files (0001–0033, e0034_00–09 and e0035_00–09), then exercises the real daily dispatcher with synthetic owner and bot IDs. It uses the gateway, worker, attestor and operator session roles, the configured unified router and journal runtime, and the existing in-memory Telegram receipt recorder. It schedules a 30-minute civil one-off with two reminder slots, checks the stored preview and committed state, reads the active rule, cancels it through its own rule-list callback and distinct confirmation, checks the final SQL state, then reads the empty active list. The separate read-only SQL session checks complete scheduling rows and fingerprints unrelated beta tables at each step. The gateway checks use the actual signed envelope and callbacks. The relay argument verifies the generated signature locally. The n8n webhook, signed HTTP request and response, relay deployment and restart, Telegram HTTP/SDK, poller, real delivery worker, custody recovery and conflict-specific decisions are outside this smoke.

## Reviewed infrastructure and changes

The pin set and synthetic journal setup come from [fresh recovery](../../../tests/native_fresh_recovery.sh) and its functional fixture. The [Stage 1 launcher](../../../tests/experimental_stage1/native/run_stage1.sh) supplies the reviewed private-parent bind socket and final-postmaster readiness test. The [unified gateway journey](../../../tests/experimental_unified/gateway_journey.py) supplies role-separated PostgreSQL sessions and bounded SQL. The smoke uses SET SESSION AUTHORIZATION on the disposable socket as in the unified journey. Direct-login authentication and recovery credential custody remain outside scope.

A split create and start permits inspection before any container workload. The launcher records a full ID only on successful creation, verifies the ID, image, exact name and nonce before any deletion, and uses readback of configured and actual network and mounts before operations. PG retains the pinned entrypoint's privileges to set socket and data ownership and drop to postgres. The app has all capabilities dropped and mounts source and socket read-only. Commands have an overall 900-second monotonic budget including export and polls, with 60 seconds reserved for cleanup. PostgreSQL readiness has a 60-second limit and must observe the final postgres PID 1 and a successful socket-local query. The application command is bounded to 300 seconds within the overall deadline.

Only the two invocation-owned container IDs may be stopped or removed. The plan creates no standalone volumes or networks. A timed-out or ambiguous create leaves the run root for inspection and prevents success. A nonce collision or precheck failure grants no cleanup authority. Require the full ordered host and child steps, child connection close, positive removal evidence for both IDs, empty final nonce inventory, independent absence of the owned IDs and removal of the host scratch root. A failure report includes the sanitized child outcomes that were available and the ownership ledger.

## Attended commands

Use the exact 40-character candidate and digests in the consolidated report. The Docker socket is the local Unix endpoint. The required daemon ID is `44c1ef83-c50e-4ecc-8f19-4b112bc40f29`. Images must already be present by these IDs.

| Image | ID |
| --- | --- |
| PostgreSQL | `sha256:ff87138949ad9a46f32ff23bd6852b52ce024a13dffe9b4087be98292cdd3b4f` |
| App | `sha256:fff0b1b58321339ad0de04804548cb8ff14c9a929e6eead08ce3cd96535493ca` |

From the Git repository, load the host launcher from a private export of the reviewed commit. The launcher independently exports and verifies the complete commit tree before Docker, checks each file against its Git blob and mode, and mounts that second export read-only. The reported source digest is SHA-256 of `git ls-tree -r -z "$rev"` for the verified export. The approval digest binds the reviewed plan template to the commit, and the reported rendered digest binds the plan to the fresh run.

```bash
set -euo pipefail
umask 077
repo="$PWD"
rev='<exact reviewed candidate>'
bootstrap=$(mktemp -d /tmp/uat-launch.XXXXXXXX)
git --no-replace-objects -C "$repo" archive --format=tar "$rev" | tar -xf - -C "$bootstrap"
cd "$bootstrap"
python3 -I -B -c 'import runpy, sys; sys.path.insert(0, "."); runpy.run_module("tools.uat.isolated", run_name="__main__")' \
  plan --repo "$repo" --candidate "$rev"
```

After ChatGPT acceptance and exact owner approval, start the native smoke from the same private launcher directory. Preserve its JSON output in the attended evidence location. Compare the returned candidate, source digest, seven child step IDs, system identifier and cleanup results against the approval record.

```bash
UAT_ISOLATED_ALLOW=disposable-only UAT_ISOLATED_PLAN_SHA256='<approved digest>' \
  python3 -I -B -c 'import runpy, sys; sys.path.insert(0, "."); runpy.run_module("tools.uat.isolated", run_name="__main__")' \
  native-smoke --repo "$repo" --candidate "$rev"
```

The functional expansion remains a draft and cannot run through this launcher. It retains the earlier lifecycle and catalogue regressions. The first native smoke provides evidence for this one civil persistence journey.
