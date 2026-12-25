# M2 FINAL-01 worker qualification

The [OD-27 readback](../evidence/l1l2/native/OD27-readback.json) matches all
three retained report digests, source and candidate identifiers, exact case
maps, exit zero, owned cleanup and scratch removal. See the
[native ledger](../evidence/l1l2/native/README.md) for the retry and G5/G6.
The OD-26 timeout remains historical. All three successful invocations are
consumed. The launcher verified the retained [reviewed synthetic dump](../evidence/l1l2/worker/ARCHIVE-QUALIFICATION.md)
against its raw pin offline. Reuse the same dump and history. Keep the dump outside Git.

## New coverage

- `civil-worker-restart` recreates the unknown outcome as a prerequisite on
  the same disposable cluster. It checks worker process death, advisory lock
  release and reacquisition, independent journal head, receipt inventory,
  then reopens runtime custody and executes a product tick against the
  quarantined slot. Inspection must block the tick with zero transport calls
  and no new attempt or journal record.
- `civil-worker-expiry` interrupts a synthetic delivery after a verified sent
  outcome and before SQL completion. It closes the session and journal,
  reopens against the trusted head, waits for the actual database deadline,
  and checks the sweeping tick, next fenced tick, one attempt and zero
  replay. A fresh disabled authority epoch on that cluster exercises reviewed
  receipt settlement. The final slot must be sent with the original chat
  and message. The original attempt remains uncertain. This synthetic
  exercise grants no personal recovery or resend authority.

## Repeatable commands

The commands here describe the consumed initial plans for reproducibility. For the amended
expiry profile, select its exact revision and only its approved mode in the
[grant ledger](FINAL-01-GRANTS.md). Reusing the initial invocation is forbidden.


Run at the clean, reviewed source on the disposable Docker host. Use the two
separately approved plan digests once each, serially. Stop on any failure,
unconfirmed exit or incomplete cleanup. Use the dedicated archive location
below or pass its reviewed absolute path in DUMP. The first commands only
render plans and verify the retained file.

```bash
set -eu
REV=$(git rev-parse HEAD)
test "$REV" = "c1dc089dfda69fa9d248b2bbe5935b20f79e1b8a"
V=$HOME/venvs/m2-context-safe/bin/python
LEDGER=docs/evidence/l1l2/native/OD27-readback.json
DUMP=${DUMP:-"$HOME/dincharya-l1l2-archive-review/civil-worker.pgcustom"}
RAW=$("$V" -B -c 'import json,sys;print(json.load(open(sys.argv[1]))["archive_sha256"])' "$LEDGER")
HISTORY=$("$V" -B -c 'import json,sys;print(json.load(open(sys.argv[1]))["history_sha256"])' "$LEDGER")
"$V" -B -c 'from pathlib import Path; import sys; from tools.uat.isolated.environment import read_worker_input; read_worker_input(Path(sys.argv[1]),sys.argv[2])' "$DUMP" "$RAW"
worker() {
    "$V" -B -m tools.uat.isolated --repo . --candidate "$REV" \
      --worker-archive-sha256 "$RAW" --worker-history-sha256 "$HISTORY" "$@"
}
worker --plan-mode civil-worker-restart plan
worker --plan-mode civil-worker-expiry plan
```

After owner authorization on that revision, use each explicit digest from the grant.
Capture the two reports separately and check all case proofs, child closure,
scoped inventory and root cleanup before continuing.

```bash
UAT_ISOLATED_ALLOW=disposable-only UAT_ISOLATED_PLAN_SHA256="${RESTART_DIGEST:?}" \
    worker native-civil-worker-restart --worker-archive "$DUMP"
UAT_ISOLATED_ALLOW=disposable-only UAT_ISOLATED_PLAN_SHA256="${EXPIRY_DIGEST:?}" \
    worker native-civil-worker-expiry --worker-archive "$DUMP"
```

Offline validation uses `python3 -B -m unittest discover -s tests -p 'test_uat_*worker*.py'`
and `python3 -B -m unittest discover -s tests -p 'test_uat_restart_adapters.py'`.
Read the current [native ledger](FINAL-01.md) for the one-use outcomes. The commands above reproduce the original plans offline only. The original grants are consumed.

## Native disposition

Restart passed all four cases. The first expiry invocation failed at the database boundary.
The [independently reviewed amendment](reviews/FINAL-01-CLAUDE.md) applied the installed
pre-fence validation port and passed all three cases, including reviewed settlement.
All three grants are consumed. [Sanitized report](../evidence/l1l2/native/FINAL-01-results.json).
