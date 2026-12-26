# M2 conflict override Stage 1: disposable prototype execution request

State: **prepared, not dispatched.** Nothing has been executed. Companion to `docs/M2_CONFLICT_STAGE1_PACKET.md` section D.

## Regeneration rule

The values below describe the working tree at base commit `18b501533fe9f1f9307964c65d50d62c1f19b02c` plus UNCOMMITTED hardening edits. Committing
changes HEAD, so this request must be **regenerated from the final committed revision** before approval. Compute the values from a clean
checkout of that commit (the script refuses a dirty prototype directory):

```
cd prototypes/conflict_override_stage1
git rev-parse HEAD                                                          # EXPECT_REV
sha256sum run_prototype.sh | cut -d' ' -f1                                  # EXPECT_RUNNER_SHA
printf '%s\n' run_prototype.sh schema.sql tests/*.sql tests/EXPECTED_LABELS.txt \
  | LC_ALL=C sort | xargs -d '\n' sha256sum | sha256sum | cut -d' ' -f1     # EXPECT_TREE_SHA
```

Checksums at the time of writing (uncommitted tree; runner and tests are what will be committed unless edited again):

- runner `run_prototype.sh`: `ffd9d5cef5491fc4a327aff64f155371f075784a97b8e0d579a9169759c75598`
- `schema.sql`: `229252b7f0d7821db7715bc9159ac62682b75057d23e9eec846a234c2b9c2dab`
- tree checksum (sha256 over the sorted listing of runner, schema, `tests/*.sql`, `tests/EXPECTED_LABELS.txt`): `750ed7db3ed4025803aaade3564bc1bd7035c4d443b86a39e7963622b157e061`
- `tests/EXPECTED_LABELS.txt`: `c6c7f7231f3e855b284560850afdde5e9a166139bd8cf21c001280cc12c782f4` (93 labels)
- `tests/00_helpers.sql` 41c8c6af..., `04_concurrent_a.sql` b12830dd..., `04_concurrent_b.sql` bce4a7b0..., other test files are listed in full by the runner at start-up.

EXPECT_REV for the base commit is `18b501533fe9f1f9307964c65d50d62c1f19b02c` but will differ after commit; do not use it for the run.

## Commands the owner would approve

Operator only, one run, after confirming no existing Orkestra or Docker job for this project:

```
cd prototypes/conflict_override_stage1
bash -n run_prototype.sh
mkdir -p <EVIDENCE_DIR>        # absolute path outside the repository and outside any temp directory the run creates
ALLOW_EXECUTE=1 EVIDENCE_DIR=<EVIDENCE_DIR> EXPECT_REV=<value> EXPECT_RUNNER_SHA=<value> EXPECT_TREE_SHA=<value> \
  timeout 600 ./run_prototype.sh
```

The script also re-executes itself under `timeout -k 30 600`. It refuses (exit 65) on any mismatch, a dirty prototype directory, or an
`EVIDENCE_DIR` inside the prototype, the repository or the run temp directory. Without `ALLOW_EXECUTE=1` it exits 64 before any docker or git call.

## What the run does

- Image: local ID `sha256:ff87138949ad9a46f32ff23bd6852b52ce024a13dffe9b4087be98292cdd3b4f`, `--pull never`; the runner verifies the local ID and records it.
- PostgreSQL: expected 17.x; the exact string from `SELECT version();` is read inside the container at runtime and recorded. Anything other than `PostgreSQL 17.` is a FAIL.
- Isolation: `--network none`, no published port, tmpfs data directory, no volumes, `no-new-privileges`, random password never printed or stored, label `org.dincharya.cd-proto=<nonce>`, synthetic data only.
- Limits: 512 MiB memory (swap equal), 1 CPU, 256 pids, 600 s wall clock.
- Concurrency: two background psql sessions; both are waited on and must exit 0. Session B must be observed queued on the lock (SQL-side, bounded 60 s) before session A commits, otherwise FAIL.
- Expected rejections are asserted in SQL by SQLSTATE plus label (23P01, 23505, 25000, P0001, 22023, 55000, 22003, 42501; per scenario in the README). Any other psql error is an infrastructure FAIL.
- Verdict requires exactly the 93 labels in `tests/EXPECTED_LABELS.txt`, all PASS, 29 SQLSTATE assertions with got equal to want.

## Protected-container check

Before and after the run the script records, read-only via `docker inspect`, for `dincharya-personal-db-1`, `dincharya-personal-relay-1`,
`dincharya-ai-postgres-1`, `dincharya-ai-n8n-1`: container ID, State.Status, State.Health (if any), RestartCount, StartedAt. A container that is absent is
recorded as absent and must be absent after. Any difference is a FAIL. The container/volume/network inventory must also be unchanged. No `psql` is run against any existing database.

## Cleanup scope

A trap on EXIT, INT and TERM removes only the container whose ID was recorded for this run (cidfile) and whose label equals this run's nonce, and the run temp
directory. It never removes by name pattern, never prunes, and touches no volumes or networks (the run creates none: tmpfs and `--network none`). Raw logs stay in the
temp directory and are deleted with it.

## Evidence

Sanitized file `$EVIDENCE_DIR/cdproto-evidence-<nonce>.txt`: labels with PASS/FAIL, SQLSTATEs, totals, image ID, PostgreSQL version, git HEAD, all checksums, protected-container
before/after records, verdict. No password, no raw logs. The operator reports this file's contents (not raw logs) with the standard evidence fields.

## Stop-and-preserve

Any FAIL, missing label, inventory or protected-container difference, timeout or unexpected resource: the script cleans up its own container, writes evidence and exits non-zero.
The operator stops, preserves the evidence file, and reports. There is **no automatic rerun**; a second run needs fresh authorization.

## Meaning of a pass

A passing run is prototype evidence only. It shows this model behaves as designed on one PostgreSQL 17 instance. It does not validate the real `beta.*` schema, role
grants, `pg_restore` ordering, the real fence, or any production behavior, and it is not a migration or acceptance of Stage 1.
