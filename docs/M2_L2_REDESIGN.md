# Level 2 redesign package (L2R): VM-isolated dedicated Telegram acceptance

**Authority:** OD-25 (governance `75bb886`), Part 4. This is offline engineering only. Up to three automatic remediation cycles follow the initial implementation, with cross-provider review.
**Architecture:** Profile B of the [shared VM assessment](M2_L1_L2_VM_ASSESSMENT.md), including every adopted correction.
**Scope:** the complete 24-case Level 2 manifest (`telegram-e2e-manifest.json` v4). No case may be dropped or weakened.

## Hard rules for every implementer and reviewer

- Offline only: no Docker, PostgreSQL, QEMU or VM execution, network contact, privileged installation or host clock change.
- Never open `$HOME/.local/state/dincharya-acceptance/`, `$HOME/.config/dincharya-acceptance/` or any personal Telegram, Dincharya or database data. Never print, copy or argv-pass a credential.
- Keep D's execution fence (exit 65) and the do-not-install notice on `NATIVE-TELEGRAM.md`. Do not install or adopt `netns_helper.py` or its `sudoers` line. The new path gets its **own** fence until it is independently accepted and granted.
- Preserve historical migrations, accepted evidence, the Level 1 candidate `ed534b5` and its profiles, Package B's timeshift design, and the 400-day and 300 s safeguards.
- Mocked transport does not satisfy Level 2. Offline tests prove logic only, and the docs must say so.

## Components kept from Package D

These are kept only where the final review closed or accepted them: the credential boundary (`credentials.py`), the Bot API wrapper (`botapi.py`), the manifest and its case scope, `logic.py`, and the parts of `receipts.py` and `e2e.py` not named below. Anything reused must survive the new review.

## Topology contract

```
owner command ──> dincharya-l2@<approval>.service   (root-owned admission + orchestrator, no network)
                    ├─ admission: verify & atomically consume owner record; cross-profile flock; nonce; invocation IDs
                    ├─ dincharya-l2-app@<run>.service    (uid dincharya-l2-app, QEMU app guest, slirp restrict=on,
                    │                                     guestfwd 10.0.2.100:443 -> cmd connector -> Bot API IPv4:443 only,
                    │                                     IPAddressDeny=any + IPAddressAllow=<bot api ipv4>)
                    ├─ dincharya-l2-client@<run>.service (uid dincharya-l2-client, QEMU client guest, slirp restrict=on,
                    │                                     guestfwd 10.0.2.101:443 -> cmd connector -> DC IPv4:443 only)
                    └─ control/witness: one virtio-serial AF_UNIX socket per guest, HMAC-framed JSON lines, per-run key
```

- **App guest:** the candidate application, worker, PostgreSQL 17 and the synthetic authority. Bot token is on its credential disk only. It runs a thin control agent: `status`, `snapshot-sql`, `arm-fault`, `kill-worker`, `recover`, `clock`.
- **Client guest:** the dedicated test-user MTProto session only, plus a thin Telethon agent: `send`, `press`, `fetch`, `clock`. It holds no oracle logic.
- **Orchestrator:** the driver, correlator, waits, oracle and aggregate run host-side. All deadlines use **one host `CLOCK_MONOTONIC`**. Guest and Telegram timestamps are evidence only and are compared under a declared skew bound.

## File ownership

| Workstream | Implementer | Reviewer | Owns |
| --- | --- | --- | --- |
| **L2R-VM** (execution identity, isolation, custody, control channel, cleanup and recovery ownership) | Codex | Claude | New `tools/uat/isolated/vm/` package (common QEMU argv builder, unit and admission model, connector, control-channel framing, cleanup and recovery record); new `telegram/vmhost.py` (orchestrator entry replacing `live.py`/`host.py` for the VM path); `NATIVE-TELEGRAM-VM.md`; manifest `environment`/`runs` budget fields; `tests/test_uat_l2r_vm.py` |
| **L2R-ORACLE** (correlation, oracle, waits, lunar expectations, fault semantics, aggregate) | Claude | Codex | `telegram/receipts.py`, `telegram/e2e.py` (oracle and aggregate only), `telegram/userclient.py` (split into a pure correlator and a thin guest agent), `lunar_fixture.py` expected-date producer, manifest `cases`; new `telegram/correlate.py`, `telegram/agent_client.py`; `tests/test_uat_l2r_oracle.py` |

**Shared interface, split by layer:**

- **Transport framing (VM).** `tools/uat/isolated/vm/channel.py` implements HMAC-framed JSON lines over AF_UNIX, with sequence numbers, replay refusal, a size cap and a per-call monotonic deadline. It exposes `GuestPort.call(role, command, args, deadline) -> dict`.
- **Command schema (ORACLE).** `telegram/l2r_protocol.py` defines the typed requests and results for the commands above and validates every result before the oracle uses it.

Neither side edits the other's file. Schema changes go through the coordinator.

## Findings to close

Sources: [D final review](evidence/l1l2/D-review-codex-cycle3-final.md) and [VM review](evidence/l1l2/VM-review-codex-cycle0.md).

| Area | Findings | Owner |
| --- | --- | --- |
| Exact source and execution identity | F2; item 1 (export mutable at import and mount) | VM. The input image is assembled from the verified export and hashed. The guest mounts it read-only, and the approval binds it. |
| Network and credential isolation | F2, F3, F5; VM review Blockers 2 and 4 | VM |
| Inbound message and callback correlation | Item 6 | ORACLE. Prove the cross-API ID mapping: user-side sent ID ↔ bot-side update; journal receipt bot-side ID ↔ user-observed message; callback data token ↔ offer. Use a serial correlator with exact uniqueness. |
| Approval and journal oracle | F6; new High (rejects legitimate approval operations) | ORACLE |
| Wait and timeout clocks | F7; new High (incompatible clocks; lease wait outlives window) | ORACLE (waits) and VM (monotonic source and budgets) |
| Independently expected lunar dates | F8; new High (no producer) | ORACLE. The producer derives dates from the reviewed fixture index and is checked independently of the app. |
| Unknown-delivery recovery | F9; VM review Blocker 5 | VM (kill and recover mechanics) and ORACLE (expectations: zero or one delivery, quarantine, no resend through the post-recovery window, no later pre-send delivery expectation) |
| Complete evidence validation | F10; new High (aggregate accepts missing evidence) | ORACLE. Each mandatory case requires its full evidence set; PASS needs every case PASS. Platform refusals and the offline foreign-actor case stay labelled and never count as a live PASS. |
| Cleanup and recovery ownership | F11; VM review High 4 | VM |
| Helper bootstrap and `sudoers` | New Blocker | Retired by design. Nothing from `netns_helper` or `sudoers` is used. |

## Deliverables per implementer

1. Code and tests in the owned files.
2. A handoff, `docs/evidence/l1l2/L2R-<VM|ORACLE>-handoff.md`, mapping each owned finding to CLOSED (with test name) or RESIDUAL (reason and fail-closed check).
3. Clean output from `scripts/check-safe-source.py` on the changed files.
4. A full offline suite run (the coordinator re-runs it outside any sandbox).

No commits by implementers; the coordinator commits.

## Adapter contract (coordinator ruling after cycle-0 reviews)

The cycle-0 Codex review found no working adapter between the two halves. The following is binding for remediation cycle 1:

1. **Channel boundary carries `(role, command, args)` and `(role, command, result)` only.** `vm/channel.py` keeps all framing, sequence, MAC and nonce handling. `telegram/l2r_protocol.py` (ORACLE) provides `class ChannelValidator` with:
   - `validate_request(role, command, args) -> None` (raises `ProtocolError`);
   - `validate_result(role, command, result) -> dict` (typed, validated).

   `GuestPort` (VM) calls both. Envelope helpers in `l2r_protocol` stay internal to the guest agents and are never sent over the channel.
2. **Guest handlers.** `agent_client.ClientAgent` (ORACLE) and the app-guest agent (VM, new `vm/app_agent.py`) expose `handle(command, args) -> result`. VM tests must drive one framed request/response through `GuestPort` into both handlers, using the real `ChannelValidator`.
3. **Fault witnesses.** `vm/fault.py` (VM) publishes the exact witness fields it needs for handoff, kill and recovery: worker generation, lease token, attempt, `kill_wall`, process-death proof, DB identity and grant echo. `l2r_protocol` (ORACLE) adds them to the `arm-fault`, `kill-worker` and `recover` result schemas, and the oracle requires every one of them.
4. **Executor wiring.** A new `vm/ports.py` (VM) implements the executor's `Ports` (send, press, fetch, facts, snapshot, faults and recover) over `GuestPort`. `vmhost.ops.drive` builds `e2e.Executor` with those ports, the approval digest, the lunar expectation from `lunar_fixture.expected_inputs()` and the single host-monotonic deadline. It returns the oracle's aggregate, never the raw drive output. `e2e.provenance` (ORACLE) recognises `vm.ports.VmPorts` as the only live port class for the VM path.
5. **One post-recovery window: 180 s.** This is the VM requirement. ORACLE sets the manifest fault cases to 180 s, and the VM budget accounts for it.
6. **One clock.** A single injected host `CLOCK_MONOTONIC` deadline flows from `vmhost` through ports, the driver, fault waits, RPC deadlines and the closing sample.

### Ruling refinements after the Claude VM review

7. **Guest outcomes are not stream failures.** A guest result may be `{"error": "uncertain"|"timeout"|"refused"}`. `ChannelValidator.validate_result` raises `l2r_protocol.GuestOutcome(code)`, and `GuestPort` re-raises it **without** fencing the stream. MAC, sequence, framing and schema failures still fence. `GuestPort` uses the normalised object `validate_result` returns, never a truthiness check (fixes Medium 3). The executor maps `uncertain`/`timeout` to INCONCLUSIVE.
8. **Fault control flow is a single `faults.apply` call.** For kill-unknown it arms, discovers the target through a `handoff` result, waits for the lease within the deadline, kills, and returns `{verified, lease, kill_wall, witness}`. `pause-application` (late reply) pauses the app guest through the host's QEMU control. `disconnect-egress` (pre-send) stops the app role's connector unit. Both are reversed by `faults.release`. Only kill-unknown needs the grant-bound `recover`. Pre-send quarantine is the product's own conservative behaviour; the oracle verifies it and no recovery grant is involved.
9. **Grant identity.** `binding.approval_digest` must equal `admission.selector`. It is asserted once in `vmhost`, and the guest echo of `recover` must equal it (fixes Medium 4).
10. **Resource limits.** The VM side adds `TasksMax`, `MemoryMax`, `MemorySwapMax=0`, `LimitNOFILE`, `LimitNPROC` and a connector concurrency cap, with probe readback (fixes Medium 2).
