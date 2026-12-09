# Unified M2 native execution request (packet)

State: prepared. **NOT READY**: this packet must not be finalized or authorized until every family in `docs/M2_UNIFIED_NATIVE_COVERAGE.md` is COVERED-SQL-UNEXECUTED (or an owner-accepted GAP) and the pins, migration hashes, runner hash and label counts below (stale: 15 unified labels; the tree now has 175) are regenerated from the final commit. No PostgreSQL, Docker, psql, pg_dump, Telegram, network or Codex has been executed for this packet. Native execution
needs a separate bounded owner authorization of the exact values below. Every value was read from the repository or computed by
command; no pin is invented.

## Candidate revision

- Candidate commit: `53c4793daba321ec98adde8f6ea0931c87647752` on `development/m2-conflict-override-unified`; Git tree
  `fa17697771cb275fff8e1f12948c098754075d66`.
- Published checkpoint (earlier, superseded as candidate): `a71d76aa4d14a31199ac8ea1083149065ada5c19`. The candidate adds two matrices,
  two offline test files and one runner edit (stale unified offline count 3 replaced by 114). It adds no SQL.
- The commit that adds this packet is docs-only and a descendant; it is not the candidate. Authorize the candidate commit and tree above.
- Runner `tests/experimental_stage1/native/run_stage1.sh` sha256 at the candidate:
  `6411b67e94e31bea77d8b7279fef55f8519302d99a3bf1bdbe4761594f2af91b` (at `a71d76a`: `d3b2ffb2613cdb721a104dde3e3916cbce157110b759175e828494b2fb7f5c6e`).
- Mode: `run_stage1.sh --unified` (also runs every Stage 1 group first).

## Migration sequence (`sha256sum` output; equals `MIGRATION_PINS.txt` and `MANIFEST.sha256`)

Base: `database/personal/0001` to `0033` in order (33 files, pinned in `database/experimental/stage1/archive_lifecycle/MIGRATION_PINS.txt`).
Stage 1 accepted ten files, `database/experimental/stage1/migration/`:

| # | File | sha256 |
| --- | --- | --- |
| 34 | e0034_00_restore_validator.sql | 0df96f1ac8c4ecaef41577382b70a654cdee293e981addb0d66977781411116e |
| 35 | e0034_01_objects.sql | a8bbfbbe027c16057fd9e196b87eee60efded32c2b6277c640785dbf0f2eb5d1 |
| 36 | e0034_02_enumerator.sql | 5dac0d4be1ec3c320c45292c88597c89d0744a3a2ac95715b9d18f1271a8b00c |
| 37 | e0034_03_materializer_and_planner.sql | 4700f432175bf2065a1b857d845dcde4cbfd9d5bec80d33d556328f277d300fd |
| 38 | e0034_04_journal.sql | 9e0f69116c1515fb129a8c5e2a9613ac500c2753b60edaf609f611e18b23d937 |
| 39 | e0034_05_guard_and_activation.sql | 59b15889582b0eb1a1b2fa8b83f9ae3ff88722f78b1bb1896f909484d1278b8a |
| 40 | e0034_06_lock_order.sql | 58b9d68e3e10a06f4fdbe1b324f9090ad13e99467e5d69fc5424e33fb70223c3 |
| 41 | e0034_07_offer_lifecycle.sql | bdff8c8a42e51b862d38456e26852a2ef902bd3df6aaf37d13a2538fed5503fd |
| 42 | e0034_08_ordinary_decision.sql | f9103165e6d780b1cdd821da52881151c470fa438b8548467b4de8a483706014 |
| 43 | e0034_09_privileges.sql | 29513dbe53c7f20ffc4de3cf2cb9a7fc7023529968ce4bb2e3fa2b3c22110b4a |

Unified, `database/experimental/unified/` (MANIFEST.sha256 sha256 `f2283b818682d7776f92d3af26de6e7c13d2014c37391e18a70311b40602db9a`):

| Ordinal | File | sha256 |
| --- | --- | --- |
| 00 | e0035_00_candidate_enumeration.sql | 22c681df649d8a25689639c6a0589659a6a5f0bf2439730075713ab5fc0a54ae |
| 01 | e0035_01_occurrence_review_inbox.sql | 4d74c63e200dc60e6fd1484d034e3391342a629521c7dbed49a2571d5e82a3a4 |
| 02 | e0035_02_review_notice.sql | cfe5812288897de197354a21ce7b65718a9fbfc46e151cd77ea53565deb39182 |
| 03 | e0035_03_occurrence_decision.sql | 677b1b27f001452d3c8d36262f0ca5ef905faecc0c76ea04fcfe47d4af80018c |
| 04 | e0035_04_skip_recovery_archive.sql | 24158d06fef80f94830be36d0ef3f9915e2328938def6874c1dc6a99a19fc7af |
| 05 | e0035_05_lunar_approval.sql | 804c18c5c8c5790b152a74261807a05baf38bac5b58aa9f0c224a9201bcee32c |
| 06 | e0035_06_pause_resume_modify.sql | 85226ee2ee4ceb4b2537ab04ff86d08b7bdba59cc4c45ad02979df121698a0a2 |
| 07 | e0035_07_gateway_actions.sql | 95f1bc2bd87b69962052aa57526d42e034a9fbbfb32c1d36ef5ae6be2f44cc73 |

There is no `e0035_08`: the lunar matrix found no gap needing SQL, and the runner asserts exactly 8 unified files (`ordinal == 8`).
The first PostgreSQL parse of every `e0035_*` file happens in this run; a parse or install failure is the most likely first finding.

## Pins read from the Stage 1 runner and its draft

- PostgreSQL image (local, linux/amd64, `--pull never`): `sha256:ff87138949ad9a46f32ff23bd6852b52ce024a13dffe9b4087be98292cdd3b4f`;
  server version number 170011 (17.11); `pg_dump` and `pg_restore` 17.11.
- Python 3.12 with psycopg 3.2.13; DE440s kernel sha256 `c1c7feeab882263fc493a9d5a5b2ddd71b54826cdf65d8d17a76126b260a49f2`;
  pypdf 6.1.1 wheel `7781f99493208a37a7d4275601d883e19af24e62a525c25844d22157c2e4cde7`; Node
  `d931c649850ffa7155b8ceffb400dc916ef325866e509cc52ae36e33e8fbb9a9`; OC-001 publications `EnglishRP2627.zip`
  `fe3cb9fc27647fafc92cedfab3e25d53d19bbfb49e4949a8436312641174a835` and `iskcon-2026.html`
  `fb5c572c1a6b9e19e7b4ac0f2a1aee8381017ac9c23b7f4d47bbe76e789d200b`.

## Isolation and limits (copied from the runner `boot()` and offline step)

One container at a time; `--network none`; `--cpus 2 --memory 2g --pids-limit 256`; tmpfs PGDATA `size=1g`; PostgreSQL socket on tmpfs
(16m) or, for the gateway and REM-01 groups, a per-run bind directory; candidate source is a read-only bind of `git archive` of the
exact commit; `listen_addresses` empty; label `org.dincharya.stage1.native=<run>`; name `stage1-<run>-<group>`; `docker stop --time 20`
then `rm -f` after each group; evidence directory outside the repository, mode 0700; offline gate inside a loopback-only user and
network namespace under `timeout 35m`. Guard variables: `STAGE1_NATIVE_ALLOW=disposable-only`, `STAGE1_NATIVE_REV`,
`STAGE1_NATIVE_TREE`, `STAGE1_NATIVE_RUNNER_SHA256` plus the Python, kernel, public-dir, wheel, node and evidence inputs.

## Expected inventories (counts from commands; see `docs/M2_UNIFIED_NATIVE_COVERAGE.md`)

- Offline: `tests` 871, `tests/panchang` 86 (from the runner; not re-run here), `tests/experimental_unified` 114
  (`python3 -B tests/run_offline_gates.py tests/experimental_unified` run this session: failures 0, errors 0, skipped 0).
  Zero skips required in every set.
- Accepted Stage 1: 620 labels = archive 77 + contract 106 + lunar guard 17 + lunar regression 122 + gateway 11 + planner 287
  (`grep -cvE '^\s*$|^#'` per EXPECTED file). LU-10 is a separate required label with its exact P2001 message. Stage 1 planner, lunar
  regression and lunar guard are repeated on the unified overlay and must equal the pre-overlay label sets.
- Unified SQL labels: 15 (7 `UC-`, 8 `UR-`) in `tests/experimental_unified/EXPECTED_LABELS.txt`, checked by `run_native.sh`.
- REM-01: mandatory group of exactly 7 assertions (`tests/integration/rem01_confirmation_native.py`, run on the unified socket by
  `rem01_on_runner_socket.py`); require discovery of exactly 7, all passing, zero skipped, zero other results.
- Limit of this evidence: the 15 unified labels cover candidate selection, review capture and notices. A green run proves the
  chain installs and those labels pass. It does not execute decision, skip, recovery, transition or disclosure SQL (see GAP list in
  the coverage matrix). Report that statement with any result.

## Bounded attempts

Proposed: at most 3 fresh disposable attempts within one 120-minute attended window plus bounded cleanup (the Stage 1 second-cycle
precedent), counting diagnostic, remediation and final runs together. At least one attempt is reserved for a complete final
`--unified` run from a clean published commit that is not edited between attempts. A failure stops the attempt and triggers cleanup;
remediation happens offline, produces a new commit and new pins for the packet, and then re-authorizes. No attempt beyond 3, no run
outside the window, no targeted wrapper unless pinned in the authorization. The owner may substitute different bounds.

## Protected-environment and cleanup checks (before and after every attempt)

- STOP file present in the operator directory (mode 0600 inside a 0700 directory), unchanged.
- Snapshot of the four protected container records (state, start time, restart count) plus `docker ps -aq --no-trunc`,
  `docker network ls`, `docker volume ls` and image IDs; the after-snapshot equals the before-snapshot.
- No residual container labelled `org.dincharya.stage1.native=<run>`, no `stage1-<run>-*` name, no leftover `/tmp/dincharya-stage1-native.*`
  directory; the runner removes each group's container and verifies absence.
- Production database and relay unreachable; no Telegram; no shared production mounts, published ports or retained volumes.
- Stop on any protection discrepancy, time or attempt limit, capacity or tooling blocker, or a complete pass.
