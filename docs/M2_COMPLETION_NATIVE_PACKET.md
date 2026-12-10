# M2 completion native verification packet

**Status:** executed in the authorized window, 10 December 2026 (authorization recorded 18:11:04Z UTC). See
[Execution record](#execution-record). Further execution needs separate authorization. This packet grants no protected-database, archive, signing, production
migration, Telegram, startup, STOP or deployment authority. Acer remains under STOP.

## Candidate

- **Commit:** the exact final commit of `development/m2-complete-01` named in the completion report, on a clean
  checkout (`git status --porcelain` empty).
- **Checksums:** `sha256sum --quiet -c docs/daily-release.sha256` must pass. It covers every runner below, the 53
  release migrations, both pin files and the forecast evidence. `scripts/regenerate-release-manifest.py --check` must
  also pass.
- **Docker:** the pinned daemon `44c1ef83-c50e-4ecc-8f19-4b112bc40f29`, the same daemon as the accepted unified
  attempts.
- **Images, local only (`--pull never`):**
  - PG17 `sha256:ff87138949ad9a46f32ff23bd6852b52ce024a13dffe9b4087be98292cdd3b4f` (`server_version_num` 170011)
  - Application `sha256:fff0b1b58321339ad0de04804548cb8ff14c9a929e6eead08ce3cd96535493ca`
- **Astronomy:** runs 1–3 are SQL-only and need no kernel. The PAN-10 regeneration uses public DE440s `c1c7feea…49f2`
  and the pinned wheel directory.

## Runner inventory and expected results

Every command runs from the candidate root, with the interpreter `python3` set to the m2-context-safe venv.

| # | Command | Schema | Expected |
| --- | --- | --- | --- |
| 1 | `REV=<sha> tests/daily_feedback_delta.sh duration` | 0001–0011 | Exit 0. Ends with `PASS disposable cleanup and unchanged Docker inventory`. |
| 2 | `REV=<sha> tests/daily_feedback_delta.sh preferences` | 0001–0013 | Same as run 1. |
| 3 | `REV=<sha> tests/daily_feedback_delta.sh lunar-qualification` | 0001–0014 | Same as run 1. |
| 4 | `python3 -m unittest tests/integration/rem01_confirmation_native.py` | 0001–0033 | `Ran 7 tests`, `OK` |
| 5 | `M2C_SHOW=1 python3 -m unittest tests/integration/m2_completion_native.py` | 0001–0033 | `Ran 8 tests`, `OK (skipped=1)`: the upgrade class |
| 6 | `M2C_RELEASE_CHAIN=1 M2C_SHOW=1 python3 -m unittest tests/integration/m2_completion_native.py` | 0001–0033, then e0034 and e0035 | `Ran 8 tests`, `OK (skipped=1)` |
| 7 | `M2C_UPGRADE=1 python3 -m unittest tests/integration/m2_completion_native.py` | Populated 0033, then e0034 and e0035 | `Ran 3 tests`, `OK (skipped=1)`: the owner-flow class |

Any skip outside the ones listed means the run is UNVERIFIED, not passed.

**Run 5 owner flows.** These drive the real `LiveReview` path through the journal-backed gateway:
- **Duration and wording.** A 1000-minute isolated block with "at the start", and "1 hour in advance".
- **Rejections.** An invalid clock and an out-of-range duration never create a proposal.
- **Reminder slots.** Daily, weekly and yearly rules: every occurrence clear at approval carries exactly the requested
  offsets.
- **Preferences.** A saved default applies; an explicit `none` overrides it.
- **`/abort`.** It changes no saved row, and the shown preview stays approvable.
- **Stale clarification.** After a lunar clarification, a civil request creates one civil proposal, never a lunar one.
- **Approval contract.** A contradictory answer to the real approval question clarifies and saves no row.

**Run 6** repeats run 5 on the release chain and confirms the conflict router attaches.

**Run 7 (populated upgrade, owner-approved scenario).** Run 5's flows populate a 0033 database. Every `beta` table is
fingerprinted over its 0033 columns: the row count and an order-independent MD5 of the rows. The 20 pinned release
migrations are then installed, and the fingerprints must be identical. The tables under test are rules (`proposal`),
occurrences, reminder slots, preferences (`preference_head`, `preference_revision`), `journal_intent`,
`journal_operation` and `authority`. Each must be non-empty before the upgrade. It also checks:
- every existing occurrence receives `generation = 1` and no `override_offer` (e0034_01);
- the rebuilt active-start index and duration exclusion accept the existing rows (e0034_05);
- the re-added `journal_intent` event check validates existing journal rows (e0035_03, e0035_09);
- no `beta` constraint is left unvalidated.

Run 7 does not replace the restored schema-0032 release rehearsal.

## Release-chain semantics

Runs 6 and 7 apply the promoted migrations as the promotion route
([M2_RELEASE_INTEGRATION.md](M2_RELEASE_INTEGRATION.md)) will:
- **Files and order:** the same pinned bytes, in pin order (`release_chain()` verifies e0034_00–09 then e0035_00–09
  and every digest before any container starts).
- **Applier:** `psql` with `ON_ERROR_STOP=1` as the superuser.
- **Target:** the same database name, which each file checks, on PG 17.0011.
- **Transactions:** each file is one `BEGIN`/`COMMIT` transaction, with no psql meta-commands, so a failure stops the
  chain at a committed file boundary, as in production.

What remains unexercised is real restored data and the 0032→0033 step on it. That is rehearsal prerequisite 4.

## Isolation, resource limits and cleanup

- **Isolation:** every container is `--network none` and `--pull never`. Fixture containers are read-only with
  `--cap-drop ALL` and `no-new-privileges`. The candidate is mounted read-only. Identities are invented (owner 101,
  bot 102), with an in-memory Telegram recorder and a tmpfs journal. No credential, personal database, archive or
  network is reachable.
- **Limits:** every container runs with `--cpus 2 --memory 2g --pids-limit 256`, the accepted Stage 1 limits
  (enforced by `tests/test_m2_completion_native_static.py`). PostgreSQL data is a 1 GB tmpfs, the socket volume is
  32 MB, and each Docker call times out after 300 s. Wrap the packet in `timeout --kill-after=60s 45m`.
- **Cleanup:** every run removes only containers and volumes carrying its own random label mark
  (`org.dincharya.rem01-fixture`, `org.dincharya.feedback-fixture`). After the packet, both commands below must print
  nothing, and `docker image ls` must be unchanged:

  ```bash
  docker ps -aq --filter label=org.dincharya.rem01-fixture --filter label=org.dincharya.feedback-fixture
  docker volume ls -q --filter label=org.dincharya.rem01-fixture
  ```

## Bounded attempts

- **Attempt 1, diagnostic.** Runs 1 to 7 in order, stopping at the first failure. Record the failure, then correct it
  through the original implementing provider with an offline regression test.
- **Attempts 2 and 3.** Only on a new corrected commit, starting from the failed run. Repeat the earlier runs only if
  the correction touches their code.
- **Limit:** three attempts in total. After that, stop and report for PM reassessment. Never rerun the accepted
  conflict-override suite.

## Preserved evidence

The accepted conflict-override native suite (972/972 at `ae68c7f`) and the unified attempts are **not** repeated. This
assignment changes no conflict module or release SQL. Runs 6 and 7 only confirm attachment and data preservation.

## Evidence map for the 27 items awaiting verification

| Item | Offline evidence (this candidate) | Native closure |
| --- | --- | --- |
| SCH-01 | Civil disclosure tests, overnight and truncation regressions | Run 1, with conflict override accepted natively |
| SCH-04 | `test_duration*`, SCH-03 regressions | Runs 1, 5 |
| SCH-06, NLP-03 | `test_m2_context_safe`, `test_lunar_approval_contract` | Runs 5, 6 (stale clarification; contradictory approval answer saves nothing) |
| SCH-07, PAN-09 | Lunar repeat and skip tests | Run 3, then owner real-profile publication |
| SCH-08 | Point and block tests; static checks of the new step | Run 1 (`PASS duration_availability.sql`) |
| REM-01 | Offset tests | Runs 4, 5, 6 (recurrence slot sets), 7 (slots preserved) |
| REM-04 | Silent preview tests | Run 5 (silent annual) |
| REM-07, PREF-01, PREF-03, PREF-06, PREF-07, PAN-12 | `test_preferences*`, settings surface | Runs 2, 5; preferences preserved in run 7 |
| NLP-06 | Historical context tests | Independent review only (offline-scoped) |
| NLP-09, UX-10 | `/abort` tests | Run 5 |
| NLP-10, UX-05 | `test_unsupported_replies` | Independent review only |
| PAN-01 | PAN-01 regressions, signed-clock tests | Run 3 (withheld outcomes) |
| PAN-04, PAN-07 | Publication and Adhika inventory tests | Run 3, then owner publication approval |
| PAN-10 | `test_forecast_inventory_manifest`, byte-identical regeneration | Run 3, then forecast publication (below) |
| UX-01, UX-02 | `test_help_surface`, round-trip regressions | Independent review only |
| SEC-04 | Context isolation tests | Run 5 |

## Forecast publication prerequisites (PAN-10)

Not part of this packet's execution. Publication is never into the protected database without approval.

1. Owner publication approval for the window 16 March to 31 December 2027 and the `inventory.json` digest.
2. Byte-identical regeneration on the final candidate, using the clean astronomy interpreter, the pinned scope
   `c42d4cdf…`, DE440s and the wheels. `test_forecast_inventory_manifest` must pass.
3. Native run 3 must have passed on the final candidate.
4. The personal database at the release schema, and the attended window with the authority journal custodian. The
   route is journal-backed: `grant_authorization` (qualification grant with expiry), then `profile_publication`.
5. A post-publication check that dates outside the window stay withheld, with no fallback.

## Execution record

| Attempt | Candidate | UTC | Result |
| --- | --- | --- | --- |
| 1 (diagnostic) | `be697ae` | 18:12:01–18:16:37 | Offline 1,169 and runs 1–7 passed |
| 2 | `27e436c` | 18:18:59–18:24:41 | Offline 1,172 and runs 1–7 passed |
| 3 (of record) | `8cdd161` | 18:25:32–18:31:32 | Offline 1,172 and runs 1–7 passed; forecast regenerated byte-identical |
| Closure 1 of 2 | `1027820` | 19:03:31–19:07:11 (window 19:02:59–19:47:59) | Offline 1,187 and targeted runs 1, 5, 6 passed; runs 2, 3, 4, 7 retained from attempt 3 |

Attempts 2 and 3 followed parser corrections from narrow Codex checks. After each attempt, protected-container
metadata and the full Docker inventory matched the preflight snapshot, labelled residue was zero and STOP was intact.

## M2 closure targeted packet

Run on the final revision named in the closure report, with the same preflight, limits, isolation and cleanup.

| Run | Why it reruns | Expected |
| --- | --- | --- |
| 1 | New SCH-08 step `tests/duration_availability.sql` | Exit 0; `PASS duration_availability.sql`; cleanup `PASS` |
| 5 | Approval contract replaced the parser rule; new no-write approval scenario | `Ran 8 tests`, `OK (skipped=1)` |
| 6 | The same on the release chain | `Ran 8 tests`, `OK (skipped=1)`; router attached |

Retained from attempt 3 (`8cdd161`), because no later change reaches what they assert: run 2 (preference SQL), run 3
(lunar qualification SQL; the runner change only adds a duration step), run 4 (civil confirmation and a directly
drafted lunar rule, no natural-language approval), run 7 (migration preservation; the added phase scenario writes no
row). Bound: two attempts within one 45-minute window; a failure is corrected offline before the second.

## Evidence storage

Store the raw output privately (mode 600) under `~/dincharya-native-evidence/m2-completion-<sha>/`. Do not publish
raw logs.
