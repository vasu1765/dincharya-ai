# TEST-INFRA-02 track C2: L2R Telegram acceptance infrastructure

**Status:** offline engineering only. Nothing here was executed against Telegram, a VM, Docker or PostgreSQL. **Mocked
transport never satisfies Level 2.** Every test below drives invented fakes, so it proves host-side logic and fail-closed
behaviour, not live behaviour. Package D and the Profile B entry keep their exit-65 fences (`vmhost.main()` still returns 65
before reading anything; a test asserts it). No product code under `dincharya/` was changed and no migration was touched.

## What was built

| File | Purpose |
| --- | --- |
| `tools/uat/isolated/vm/fault_barrier.py` (new) | Pure judge of the settlement-barrier witness: ordering classes `UNKNOWN-OUTCOME-WINDOW`, `PRE-SEND`, `POST-SETTLEMENT`, `INVALID`, and same-cluster continuity. |
| `tools/uat/isolated/vm/fault_controller.py` (new) | The guest-side external seam: `WorkerFaultController` (the app guest's `arm-fault`, `kill-worker`, `recover`), `HandoffStatusReader`, and the four narrow collaborator protocols. |
| `tools/uat/isolated/vm/fault_ports.py` | `VmFaults` now requires the witness ordering, the independently read database id, the same-cluster proof and a recorded fault trail (`evidence()`). Fixes the snapshot lease check (finding F-A). |
| `tools/uat/isolated/telegram/l2r_protocol.py` | Optional `witness` (ordered events and cluster) on `kill-worker` results and optional `cluster` on `recover` results. Backward compatible: results without them still validate. |
| `tools/uat/isolated/telegram/e2e.py` | `provenance` recognises the VM path (finding F-B). |
| `tools/uat/isolated/telegram/vmhost.py` | `NativeOps` marker and `LIVE_TOKEN`; `drive` passes the independent database id to `VmFaults`. |
| `tools/uat/isolated/telegram/l2r_acceptance.py` (new) | Fail-closed aggregate: `cross_check`, `verify_cross_check`, `verify_fault`, `verify_cleanup`, `collect_profile`, `accept`. |
| `tests/uat_l2r_world.py` (new, test support) | Logic-only fakes: `ManifestWorld` (all 24 manifest behaviours), fake process controller, witness, cluster, host control and the `Harness`. |
| `tests/test_uat_l2r_fault.py` (new, 27 tests), `tests/test_uat_l2r_acceptance.py` (new, 28 tests) | The regressions and the end-to-end harness. |

## Automated acceptance flow

1. The owner-gated launcher (not in this repository) admits one grant per profile `main`, `fault-presend`, `fault-unknown`.
   Each runs `vmhost.OfflineJourney.run`, which reaches `vmhost.drive`.
2. `drive` builds `VmPorts` over the framed `GuestPort` (real HMAC frames, real `ChannelValidator`) and `VmFaults` (host
   pause/egress controls plus the app guest's worker commands), then the shared `e2e.Executor` runs the profile's cases from
   `telegram-e2e-manifest.json`. Only an instance of `vmhost.NativeOps` earns `live` provenance; any mock or fake is labelled
   `fake-transport` and its states carry the `FAKE-` prefix.
3. After the run, before teardown, `l2r_acceptance.collect_profile` reads the read-only SQL snapshot, the bot-side facts, the
   client's own message ledger and the fault trail into one `ProfileEvidence`.
4. After verified teardown the per-profile cleanup record of `vm.cleanup` is attached.
5. `l2r_acceptance.accept(profiles, manifest, binding)` returns the aggregate. It never raises on bad evidence: every problem
   is a reason and the verdict is `NOT-PASSED`.

The 24 cases are the 21 `main` cases, `L2-FAULT-PRESEND`, `L2-FAULT-UNKNOWN-OUTCOME` and the offline `L2-FOREIGN-ACTOR`.
`L2-BIND` also opens each fault profile. The foreign-actor case stays an offline negative: it is reported only under
`offline_cases`, never in a live profile, and a live relabelling of it fails.

## Evidence and aggregate format

`accept` returns `{schema, candidate, manifest_sha256, profiles, offline_cases, evidence_class, verdict, reasons,
aggregate_sha256}`. `profiles[run]` holds the profile's approval digest, provenance, a digest of every case result, the
processed-update ledger and the digests of its cleanup, cross-check and fault records. `aggregate_sha256` is the canonical
digest of everything else. `evidence_class` is `LEVEL2-LIVE-CANDIDATE` only for live provenance, otherwise
`LOGIC-ONLY-NOT-LEVEL2`, and a logic-only aggregate is never `PASS`.

`verdict` is `PASS` only if all of the following hold, each re-derived from raw facts rather than trusted from a flag:

- exactly the three mandatory profiles, each bound to the candidate, the manifest digest and its own distinct approval digest
  (`e2e.level2_verdict`, which also requires the approved manifest bytes, exact case order, per-step evidence, a consecutive
  update ledger, no platform refusal and live provenance);
- cross-check: SQL receipts equal the bot-side sends (plus at most the executor-counted unknown-outcome delivery), the client
  observed each receipted message exactly once with the bot-side content digest, nothing unexplained, no reminder text
  delivered twice, the bot-side update ids equal the executor's ledger, the journal is bound to the independently supplied
  trusted tip, and the SQL system id equals the independently read one;
- fault evidence re-classified by `fault_barrier` (ordering, process-death instant), the cluster unchanged from kill to recovery,
  handoff, evidence reader and SQL naming one database, the grant echo equal to the profile's approval digest, and at least 180
  seconds from the verified kill to recovery;
- the `vm.cleanup` record (opening, units, closing digest, role shutdown readback) verified against the profile's selector,
  with distinct nonces; a missing or unverified record fails.

## Fault seam design (requirement 7): external, no product change

The seam is a guest-side transport wrapper plus process controller; no product code, flag or configuration is added.

- The wrapper sits on the worker's Bot API stream, forwards the request, records `send-begin`, records `transport-ack` at the
  first upstream response byte and then withholds the response from the worker (`barrier-held`). The worker therefore cannot
  commit a settlement. It owns one strictly increasing witness counter.
- The process controller identifies the worker (pid and start ticks), records `kill-issued`, delivers the kill and records
  `process-gone` with the death instant.
- Valid window: `send-begin < transport-ack < barrier-held < kill-issued < process-gone` for this operation, attempt and lease,
  with no `settlement-commit`. A kill before the acknowledgement is `PRE-SEND` (a quarantine case, never the unknown-outcome
  verdict); a commit before the kill is `POST-SETTLEMENT`. Both, and any other ordering, are INCONCLUSIVE.
- The host judges the guest, never the reverse: `VmFaults.apply` checks the handoff against the independent SQL reservation,
  the independently read database id, the witness ordering and the death instant, and the recovery against the cluster at the
  kill and the grant digest.
- Requirement the wrapper must meet: the application dies before recording the send, so the wrapper must report the held
  send (`sent_fact`) through the guest `status`. A wrapper that cannot see the plaintext cannot qualify the seam.

## Findings and disposition

| Finding | Disposition | Tests |
| --- | --- | --- |
| O-1 adapter and VM-backed provenance (the VM path was always `fake-transport`) | CLOSED offline | `Harness24.test_all_24_cases_run_automatically_through_the_shared_executor`, `test_mock_and_fake_ops_never_claim_live_provenance_only_the_native_adapter_marker_does` |
| O-2 callback origin, digest, chat and version bindings (carried from cycle 1) | CLOSED offline, now also through the framed guest channel | `Correlation.test_a_substituted_callback_origin_never_passes`, `test_a_substituted_content_digest_never_passes`, `test_a_receipt_in_another_chat_never_passes`, `test_an_edit_bound_to_another_content_version_never_passes`, `test_a_send_that_maps_to_no_bot_side_update_never_passes` |
| O-4 fault evidence: verified kill, grant echo, lease, 120 versus 180 s | CLOSED offline | `VmFaultsEndToEnd.*`, `BarrierOrdering.*`, `Aggregate.test_the_fault_and_recovery_evidence_is_re_derived_not_trusted` |
| O-5 one host monotonic deadline across driver, fault, RPC and closing sample | CLOSED offline | `Correlation.test_every_guest_call_is_bounded_by_the_one_host_monotonic_run_deadline`, `test_a_run_deadline_that_cannot_cover_the_waits_stops_the_run_never_passes` |
| O-6 aggregate accepts missing or contradictory evidence | CLOSED offline | `Aggregate.*` (every mutation refused) |
| Claude 3 and Medium 4: grant digest echo, normalised result | CLOSED offline | `VmFaultsEndToEnd.test_a_recovery_without_a_cluster_witness_or_with_the_wrong_grant_echo_is_refused` |
| F-A (new): the pinned snapshot has no slot `lease` column, so `VmFaults.apply` would refuse every real handoff | FIXED: the lease token is bound to the reservation's own `lease` and to an attempt-row token | `StatusReaderAndLease.test_the_pinned_snapshot_has_no_slot_lease_so_the_lease_token_is_bound_to_reservation_and_attempt` (reproduced first by the full-profile harness run) |
| F-B (new): kill result carried no ordering witness and recovery no cluster proof | FIXED | `BarrierOrdering.*`, `VmFaultsEndToEnd.test_recovery_on_a_different_or_recreated_cluster_is_refused`, `test_a_kill_without_any_witness_is_inconclusive` |
| F-C (new): the unknown-outcome delivery needs a bot-side send fact the dead application cannot supply | Design requirement on the wrapper (`sent_fact`) | `StatusReaderAndLease.test_the_status_reader_adds_the_handoff_and_the_held_send_only_when_they_exist`, `Aggregate.test_an_unexplained_delivery_is_allowed_only_as_the_counted_unknown_outcome` |
| F-D (new, **manifest defect, not modified**): the monthly case's rule title `rent review {tag}` contains the modify/cancel case's match fragment `review {tag}`, so `L2-MODIFY-CANCEL` meets two matching controls and fails closed (`rule list does not identify exactly one owned rule`) | OPEN for the coordinator: rename the monthly rule, for example to `rent {tag}`. The harness manifest applies exactly that one substitution; a test proves it is the only difference | `Harness24.test_the_documented_manifest_ambiguity_is_isolated_to_one_substitution` |

Requirements 8 and 9 tests: `VmFaultsEndToEnd.test_recovery_on_a_different_or_recreated_cluster_is_refused`,
`NoResend.test_a_resend_at_recovery_is_never_a_pass`, `test_a_delivery_through_the_post_recovery_window_is_never_a_pass`,
`test_a_pre_send_kill_leaves_the_slot_quarantined_and_it_is_never_replayed`,
`VmFaultsEndToEnd.test_zero_or_one_delivery_is_counted_from_the_client_side`,
`Aggregate.test_a_duplicate_user_visible_delivery_fails`. Requirement 12 negatives: `Aggregate.test_missing_or_unverified_cleanup_fails_every_profile`,
`test_an_extra_missing_or_reordered_case_fails`, `test_a_platform_refusal_or_a_labelled_non_pass_can_never_pass`,
`test_a_missing_duplicate_or_extra_profile_fails`, `test_the_binding_to_candidate_manifest_and_per_profile_grants_is_exact`.

## Remaining native-only gates (not provable offline)

- Real Telethon send, press and fetch timing, message-id domain equality and edit versions on real Telegram.
- The real transport wrapper (plaintext visibility of request and response, the first-byte acknowledgement and the response
  hold), the real process controller (exact pid and start-tick kill, death proof) and the real recovery launcher.
- Real PostgreSQL 17: the pinned snapshot SQL, repeatable-read read-only identity, system id and postmaster identity, journal
  tip custody supplied independently of the app guest.
- Guest clock skew, pause and resume races, the 180-second windows on real time, and the guest `status` size cap at full run length.
- Installation and qualification of the read-only evidence reader, per-profile cleanup readback, and the owner grants.
- Independent cross-provider review of this track, then a Level 2 run under the exact owner authorization. Until then the
  aggregate of any offline run is `LOGIC-ONLY-NOT-LEVEL2`.

## C1 interfaces consumed (no C1 file was edited)

- `vm.cleanup`: the closing record `{status: media-removed, opening_sha256, invocations_sha256}`, the opening
  `{version, selector, nonce, owner_invocation}`, `verify_stopped(units, readback)` and `admission.invocation_map`. The aggregate
  expects the launcher to pass `{opening, units, closed, readback}` per profile. The harness builds it with `cleanup._closing`.
- `vm.channel.GuestPort` and `GuestDispatcher`, `vm.app_agent.AppAgent(reader, worker)` and `vm.ports.VmPorts` (its `guest`,
  `user`, `faults`, `snapshot`, `status` and `token` attributes). The native adapter is expected to subclass `vmhost.NativeOps` and
  provide `application_stack`, `deny_pins`, `stop_path`, `sleep`, `host_fault_control` (with `pause`, `resume`, `disconnect`,
  `reconnect`), `verified_source` and **`database_id(admission)`** (the system identifier read through the separate read-only
  evidence identity). Without `database_id` an unknown-outcome kill is refused.
- Guest collaborators for `fault_controller`: `TransportWitness`, `WorkerProcess`, `Cluster`, `Reservations`, `Fencer`. C1 or the
  native guest owns their implementation and the `AppAgent(worker=WorkerFaultController(...), reader=HandoffStatusReader(...))`
  wiring.
