# Claude cross-provider review of L2R-VM (cycle 0) at `8ace448`

**Reviewer:** Claude Sonnet, read-only. **Verdict: CHANGES-REQUIRED.**

The VM boundary design is sound and fails closed. Its VM-only offline claims hold. The VM and oracle halves do not integrate, and the reviewer confirms the Codex ORACLE review's Blocker from the VM side.

**Confirmed integration Blocker**

1. **Validator signature mismatch.** `channel.py` calls `validate_request(role, command, args)`, but `l2r_protocol` only has envelope-based `validate_request(obj)`.
2. **Envelope never built or parsed.** `call` and `timeout_s` are never sent. Guest error codes (`uncertain`/`timeout`/`refused`) collapse into a generic `Refused`.
3. **Fault witnesses missing from the schema.** `fault.py` needs these fields, and none exist in the `arm-fault`/`kill-worker`/`recover` schemas:
   - identity: `database`, `slot`, `attempt`, `operation`, `worker_pid`, `worker_start_ticks`, `witness_id`
   - handoff and settlement: `transport_handoff`, `settlement_barrier_held`, `durable_settlement`
   - outcome: `exact_process_gone`, `database_alive`, `quarantined`/`worker_fenced`
4. **Control-flow mismatch.** `Executor.apply_fault` expects a single `faults.apply(kind, case_id, {rule, deadline})` that returns `{verified, lease, kill_wall}`. `WorkerFault.kill_worker` instead needs a pre-known target.
5. **Supplies missing on the VM side:**
   - no `Ports.facts`;
   - no `faults.apply` / `release` / `recover` adapters;
   - `recover` echoes the owner-record selector, not the grant digest;
   - `e2e.provenance` only recognises D's port classes, so every VM run is labelled `FAKE-`.
6. **`vmhost` returns raw `ops.drive` output.** No `Executor` runs, and no binding is passed.
7. **No VM test crosses the VM–oracle seam.** The `fault.py` tests use a test-local `FaultWire`.

**Dispositions:**

| Finding | Status |
| --- | --- |
| Item 1 | CLOSED offline |
| F3 and F5 (design) | CLOSED offline |
| F11 | CLOSED offline |
| F9 VM mechanics | CLOSED offline |
| Clocks and budgets | CLOSED. Probe margins: main 615 s, presend 600 s, unknown 1,440 s; the 960 s expiry wait fits. |
| Transport MAC/framing/replay | CLOSED |
| Helper Blocker | CLOSED by design |
| Entry fence | CLOSED |
| F2 (owner principal; Profile A lock) | RESIDUAL-ACCEPTABLE |
| Native boundary and custody proofs | RESIDUAL-ACCEPTABLE |
| Startup-interruption cleanup | RESIDUAL-ACCEPTABLE |
| Adapter integration | OPEN |

**New findings**

- **High 1:** the integration Blocker restated. Fix items A–G: adapter/validator, joint schema, `vm/ports.py`, provenance, `Executor` drive, 180 s observation window, seam test.
- **Medium 2:** role units have no `TasksMax`, `MemoryMax`, `MemorySwapMax=0`, `LimitNOFILE` or `LimitNPROC`, and the connector has no concurrency cap. Add these, read them back in the probe, and probe refusal beyond N streams.
- **Medium 3:** `GuestPort` accepts any validator result `is not False`. Require the normalised object or `is True`.
- **Medium 4:** `recover` ignores the grant digest. Bind `approval_digest == admission.selector` and require the guest to echo it.

**Lows and residuals**

- A failed `reserve_units` leaves no stop by pattern; it is fenced by the `.open` record.
- Connector 60 s and 8 MiB caps cut Telethon's persistent MTProto stream. Native probing needs a long-lived stream, and reconnect plus `getDifference` is unproven.
- Inherited-descriptor readback is needed.
- The `BufferedWriter` copy of credentials persists until garbage collection.
- Hardening options: `SystemCallFilter`, `RestrictNamespaces`, `MemoryDenyWriteExecute`.
