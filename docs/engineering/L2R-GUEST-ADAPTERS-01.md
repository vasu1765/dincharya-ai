# L2R-GUEST-ADAPTERS-01: native guest adapters, stage CLI and the G-1 teardown witness

Offline only. Every external effect (psql, the worker child, the journal connection, /proc, file systems) is injected and
faked in `tests/test_uat_l2r_guest_adapters.py`. No PostgreSQL, systemd, QEMU, Docker or Telegram was executed and nothing
here is Level 2 evidence. Telethon is imported only inside `TelethonUserClient.connect`.

## Files

* `tools/uat/isolated/vm/guest_adapters.py` (new): `ADAPTERS` (`app`, `client`, `teardown`).
* `tools/uat/isolated/vm/guest_witness.py` (new): `GuestTeardown`.
* `guest_native.py`: `build_handler` passes the teardown hook; `handler_for` also maps `OSError`/`ImportError` to `None` (exit 69).
* `guest_main.py`: `stage --role R --owner UID` (exit 64 bad arguments, 65 refused disk, 69 device or directory unavailable,
  0 including a blank disk); `serve` semantics and codes unchanged.
* `app_agent.py`, `agent_client.py`, `l2r_protocol.py`: additive `teardown` command (existing commands and validators unchanged).
  `tests/test_uat_l2r_oracle.py` gained two entries in its command-completeness table (it enumerates `COMMANDS`).

## Components (`ADAPTERS.app(stage_dir)` returns exactly `APP_COMPONENTS`)

| Component | Implementation |
| --- | --- |
| `reader` `EvidenceReader` | `app_evidence.READS` only; `psql` fixed argv (`--host <socket dir> --username <evidence login>`), script on stdin: `REPEATABLE READ READ ONLY`, `SET LOCAL statement_timeout`, identity row `system_id\|login\|on` checked against the cluster, then the pinned statement; `receipts.parse_snapshot`; optional `journal_check` for host-held journal custody; `status` = process state, snapshot cursor, witness update and sent facts |
| `witness` `GuestTransportWitness` | the `TransportWitness` Protocol; `observe_request`/`observe_response`/`observe_update` are what the Bot API wrapper calls (True = withhold the response); only the armed rule's reserved send is held |
| `process` `ReminderWorker` | child process (`WORKER_ARGV`), exact pid plus `/proc` start ticks before SIGKILL, death proof, `stop()` (SIGTERM then SIGKILL) |
| `cluster` `PostgresCluster` | system identifier via psql; postmaster pid from the socket lock file and its start ticks from `/proc` |
| `reservations` `SnapshotReservations` | `receipts.lease_of` over the independent snapshot; exactly one reservation for the current attempt or `None` |
| `fencer` `JournalFencer` | `PostgresJournalDelivery.quarantine` (reviewed `beta.journal_test_quarantine`); `worker_fenced` only if the worker child is gone |

`client(stage_dir)` reads `mtproto-session` and `mtproto-api` (private regular files, `O_NOFOLLOW`), applies the same checks as
`credentials.read_session` / `read_mtproto`, and returns `TelethonUserClient(session, mtproto, BOT_USERNAME, e2e.MTPROTO_DCS)`.

## Teardown result schema (`teardown`, args none, both roles)

```
{"role": "app"|"client", "stopped": bool,
 "items": {"processes", "credential_files", "temporary_storage", "session_persistence", "persistent_copies",
           "core_dumps": {"state": "removed"|"uncertain", "scanned": int 0..10000000}}}
```

Exact keys, `bool` is not `int`, role must match the guest, and `removed` requires `scanned >= 1`. Names, types and counts only.
`stopped` is the result of stopping the worker (app) or disconnecting the client.

## Native-only remainder and blockers

* **Privilege (G-1 residual).** The agent unit has `ReadOnlyPaths=<stage dir>` and an empty capability set, and the app
  credential files are owned by the worker user. The agent therefore cannot overwrite or unlink staged files, so
  `credential_files` will report `uncertain` natively. Closing it needs a root-run unstage step (stage-unit counterpart) or
  dropping the read-only path for teardown in `provision.py`, which this task did not own.
* **Processes.** An unprivileged agent cannot read other users' `/proc/<pid>/fd`; root-owned userspace processes make
  `processes` `uncertain` unless the witness runs with `CAP_SYS_PTRACE`, `hidepid=0` readable fd tables or as root.
* The Bot API wrapper (plaintext forwarder that calls the witness hooks and withholds the response) is not implemented here.
* `WORKER_ARGV` (`dincharya.personal_service --recorded`) and running it as the worker user (the agent cannot change uid) need
  native confirmation; the unit-level worker service may need to own the process instead.
* `psql` output parsing (`--quiet --tuples-only`), peer-map login, the worker-role journal connection (`personal_worker`),
  `journal_check` custody, `/proc/sys` values, declared writable roots (`TMPFS_ROOTS`, `PERSISTENT_ROOTS`) on the real image.
* In-memory `Secret` values cannot be zeroized in CPython; teardown relies on process exit and the VM stop.
