# Milestone 2 integrated engineering checkpoint

This is the historical integrated checkpoint through migration 0027. See the
[final engineering report](M2_FINAL_ENGINEERING.md) for later changed-path
results and the owner-approved calendar policy.

The tested release source is `ca1005801fea0e19949346d24c35fb16f44d95a1`
on `development/m2-integrated`, under [draft PR #23](https://github.com/vasu1765/dincharya-ai/pull/23).
The report and task-register commit follows that source revision. The engineering
checkpoint is available for review. Milestone 2 exit is open.

## Sequential results

| Stage | Status and exact evidence |
| --- | --- |
| 1 · INT-006 | Integrated reviewed recovery candidate `27920b09d93b77dcd417a403af5a0049da4c3deb` from [draft PR #27](https://github.com/vasu1765/dincharya-ai/pull/27), checkpoint `1624d4f9e11ed86785011331bb0ba8118f6a3788`. The approved `c0c1f5dcdd02a83b8845612623167688fe0167ec` base is an ancestor. Migrations 0001–0018 and the accepted calendar engine and qualification evidence were byte-identical at adoption. Recovery adds 0019–0026. [Review and runtime boundary](INT005_RECOVERY_READINESS.md). |
| 2 · PERF-001 | Authenticated segmented journal and replay index integrated at `9c48ba32c02d4b186648a28555bf6560d356fa84`. 55 focused tests included three SIGKILL boundaries, missing/altered history, rollback, membership and absence proofs, and v1 migration preserving the tip. [Method, measurements and limits](PERF001_SEGMENTED_JOURNAL.md). |
| 3 · REC-006 | Fresh independent cluster and populated upgrade passed at `e798d909e4a577ccc20aea1120f7e8deec25bc25` and were reverified through migration 0027 at the release source. [Coverage and gaps](REC006_FRESH_CLUSTER.md). |
| 4 · CAL-006 | 30 ordinary monthly Delhi Purnimanta rules and 15 compatible pairs independently qualified for the finite IST window **1 January through 28 March 2027**. There were 81 selected, three repeated and four skipped outcomes, with the latter two dispositions withheld. The earlier CAL-005A inventory reproduced byte-for-byte. 42 focused tests at `4cc24fa511a60f53c0395b9d647ef16c5628a42f`. [Evidence and coverage](CAL006_ORDINARY_HORIZON.md). |
| 5 · CAL-007 | Eight ordinary annual offline profiles for named rules, both conventions and both Pakshas, with historical event-instant and sunrise origins in the same finite future window. Four historical Adhika comparisons remain research only. 45 focused tests at `87e2222cc6eaa5fdc464b6192f39dcebbd8b85a6`. [Event mappings and withheld cases](CAL007_ANNUAL_EVIDENCE.md). |
| 6 · FEST-003 | Tradition-specific source review and fail-closed routing regressions. 39 focused tests at `2da38569d211797df27b464c3de656c396b9ed80`. Actual observance automation remains unqualified. [Sources and missing rule evidence](FEST003_OBSERVANCE_REVIEW.md), [draft PR #24](https://github.com/vasu1765/dincharya-ai/pull/24). |
| 7 · Functional | Signed recorded dispatcher and PG roles exercised at `492ccd6d01253a3fa8b0611b7232bef08ed1956a`, then at the release source. 46 focused tests. Typed lunar and both-Paksha persistence use prior native evidence and the recovery journey. Existing historical/SDK and multilingual cases carry forward. The new native journey uses an invented historical answer. The offline astronomy suite checks actual calculations. |
| 8 · OPS-003 | Local encrypted checkpoint and 7-daily/4-weekly retention planning integrated at the release source. 27 focused tests included an actual local CMS round trip, STOP, recipient and DB-head mismatches, corrupt ciphertext and retention invariants. Parked snapshot and read-only replica ports were exercised with synthetic adapters. The production adapter, independent custody, unattended scheduling, authorized deletion, closed-lid operation and off-device storage remain open. [Attended checklist](OPS003_LOCAL_CHECKPOINTS.md). |
| 9 · INT-007 | Three disposable PG17 modes passed through migration 0027. 660 distinct offline tests passed across discovery and scoped reruns. Selective source corruption was rejected. Exact commands and coverage limits follow. |
| 10 · M2-EXIT | Review package prepared. Source adoption, broader lunar and religious coverage, and production operational qualification remain open. [Exit matrix](M2_REMAINING_GATES.md). |

## Integrated acceptance

The checked-in [release manifest](daily-release.sha256) has 204 unique entries
including every personal migration 0001–0027. All matched. In fresh scratch copies,
one appended newline in migration 0027 and then one in `dincharya/daily_checkpoint.py`
independently made `sha256sum -c` exit 1 while the other entry continued to pass.
This checks artifact verification. It does not establish database-side detection
of corruption in a migration already applied to a personal cluster.
The explicit source scan found one pre-existing match in `personal_service.py`.
Baseline, reviewed recovery revision and release source have the same computed
credential-file reference and no embedded credential at that match. The
scanner remained unchanged. The exit documentation passed its explicit scan.

Native runner on Acer WSL used Docker daemon `44c1ef83-c50e-4ecc-8f19-4b112bc40f29`,
local PG17 image `sha256:ff87138949ad9a46f32ff23bd6852b52ce024a13dffe9b4087be98292cdd3b4f`
and app image `sha256:fff0b1b58321339ad0de04804548cb8ff14c9a929e6eead08ce3cd96535493ca`.
The three modes exited 0. Each compared full before/after container, volume,
network and image inventory and removed its own fixtures. No personal ledger,
volume or runtime was opened. All earlier acceptance ledgers were preserved by
fixture isolation. Their current private contents were outside verification scope.

```bash
export REV=ca1005801fea0e19949346d24c35fb16f44d95a1
sha256sum -c docs/daily-release.sha256
for mode in journey upgrade functional; do
  bash tests/native_fresh_recovery.sh "$mode" || exit "$?"
done
```

| Mode | Observed results |
| --- | --- |
| `journey` | Independently initialized origin and restore clusters with distinct system IDs, six direct authenticated logins and six cross-role denials per cluster, no copied memberships, and fenced CMS AES-256-GCM restore. Valid scoped startup succeeded, legacy and unscoped startup were rejected, and no synthetic profile was admitted under unscoped production-like authority. One original reservation and one fake transport call, one receipt reconciled after restoring before the send, one expired permit denied and one permit consumed. Two process SIGKILLs tested the activation boundary. One activation committed with zero transient permits and no replay. Missing journal and stale independent tip were rejected. One uncertain delivery remained quarantined, one post-checkpoint withdrawal was applied, one burned request was preserved, and zero restored future rules were active. |
| `upgrade` | Exact before/after digest for populated schedule and delivery history. 114 pending slots, one sent and one uncertain. Two legacy grants remained without usable epochs. Four legacy entry points were denied and one reviewed new decision worked. |
| `functional` | 10 signed read requests, four civil recurrence classes, two slots at distinct offsets and zero silent slots. Overlap rejected. Two modifications approved, rejected cancel preserved the schedule, and approved cancel applied. One preference revision persisted. Zero model calls and unsupported proposals. The fixture also checked forged/foreign requests and competing worker exclusion. |

The new journey reuses the accepted migration and permission contracts. Earlier
native cases cover publication-grant epoch denial, and offline cases cover
authenticated divergence and checkpoint-only activation denial. This fresh-cluster
rehearsal did not include a populated second-cluster dump with an unexpired grant
bound to the pre-renewal epoch. It used fake delivery and simulated independent
custody. The offline rollback check is the fenced restore to a pre-send state
with exact-tip validation, receipt recovery and old-binary denial. It does not
qualify a live in-place downgrade.

### Offline results and environment dispositions

At the exact release source, discovery with the pinned public kernel and reviewed
SDK had 642 passes, 16 errors and one skip across 659 reported entries. Seven
errors were denied loopback bindings. The approved rerun bound local test sockets
only and passed all seven. Six SDK errors were missing the legacy job-queue extra.
Two gateway preflight tests and the baseline diagnostics import required the
reviewed Psycopg binary support. The one loader placeholder expanded to two actual
tests after installing the reviewed dependency overlay. The skipped offline JS
fixture passed using the existing Node 26.13.1 binary. All six SDK tests and five
legacy tool cases passed in focused reruns. One in-sandbox legacy run finished
successfully after a slow asyncio executor shutdown. The same six SDK tests
completed in 0.36 seconds with the approved local execution environment. No
application, dependency pin, fixture assertion or authentication was relaxed.
The reconciled total is **660 distinct tests passed, 0 unresolved errors, 0
unresolved skips**. There is no single green discovery invocation.

The legacy Telegram regression used `python-telegram-bot==21.11.1` with the
reviewed `APScheduler==3.11.3`, `tzlocal==5.4.5`, `psycopg-binary==3.2.13` and
`python-dotenv==1.0.1` overlay. The daily paths retain their separate accepted
runtime pins. Astronomy used the pinned public DE440s kernel. The controlled
PDF input used `pypdf==6.1.1`. To reproduce offline discovery and the scoped
reruns, set paths to the reviewed local artifacts. Run the seven loopback-only
IDs with the required execution permission where the sandbox blocks binding.

```bash
env -i PATH="$NODE_BIN:/usr/bin:/bin" LC_ALL=C.UTF-8 \
  PYTHONPATH="$SDK_OVERLAY:$PDF_OVERLAY:.:tests" OPENBLAS_NUM_THREADS=1 \
  DINCHARYA_PUBLIC_DE440S="$KERNEL" DINCHARYA_OC001_PUBLIC_DIR="$PUBLIC" \
  "$PYTHON" -B -m unittest discover -s tests -v

env -i PATH="$NODE_BIN:/usr/bin:/bin" LC_ALL=C.UTF-8 \
  PYTHONPATH="$SDK_OVERLAY:.:tests" "$PYTHON" -B -m unittest -v \
  test_lunar_application.GatewaySDKTests test_m2h_baseline_diagnostics \
  test_reminder_gateway_preflight \
  test_integration_runner.ApiSessionTests.test_session_reuse_restart_login_and_http_errors_without_services

env -i PATH=/usr/local/bin:/usr/bin:/bin LC_ALL=C.UTF-8 PYTHONPATH=.:tests \
  "$PYTHON" -B -m unittest -v \
  test_attended_connect.BoundaryTests.test_httpx_connect_carries_end_to_end_tls \
  test_attended_diagnostics.OperationDiagnosticsTests.test_success_fields_only \
  test_attended_diagnostics.OperationDiagnosticsTests.test_timeout_localized_without_leaking_exception_or_retrying \
  test_attended_operator.OperatorTests.test_forged_and_valid_loopback \
  test_attended_operator.OperatorTests.test_unverified_relay_reply \
  test_attended_trust.RuntimeTests.test_tls_handshakes \
  test_laptop_profile.LaptopProfileTests.test_direct_tls_ignores_ambient_proxy
```

## Corrections and operational limits

The initial independent restore fixture lost its shared socket/custody tmpfs
mount when the last container exited. A networkless, read-only keeper preserves
the custody mount across database phases. Migration 0027 disambiguates agenda
bound variables exposed by the added lunar joins. The first draft attempted to
recreate an existing role (`42710`). The accepted migration preserves that role
and all previous migration files. The dispatcher now retains a relative date in
`/modify` and asks for a missing clock deterministically. Named observance text
cannot turn into a civil draft or application model request.

At 100,000 records on Acer, p95 append was 30.68 ms locally and 41.46 ms with a
synthetic durable independent pin. Healthy reopen p95 was 5.99 ms. At one
million records the exploratory run measured 40.96 ms, 50.64 ms and 13.06 ms,
with a 741-second full scrub, 224-second rebuild and 3.53 GB on disk. Rollover,
scrub and rebuild were single samples. The million-record observation predates
final integrity refinements. Actual independent storage and power-loss behavior
require qualification. See the [performance report](PERF001_SEGMENTED_JOURNAL.md).

## Single continuation checkpoint

Keep the draft integrated candidate and historical branches. Close the source
adoption disposition, obtain the independent evidence listed in the exit matrix,
and wire and qualify the real parked backup/health adapters with scoped custody.
Exercise exact archived-history and rollback limits in a separate candidate
before personal provisioning. Then use the [attended provisioning checklist](OPS003_LOCAL_CHECKPOINTS.md)
for the release-specific decisions. Leave real profiles, application model
providers, off-device transfer and personal activation disabled until their
respective gates close. No Milestone 3 implementation is part of this checkpoint.
