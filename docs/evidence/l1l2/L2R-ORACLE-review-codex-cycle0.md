# Codex cross-provider review of L2R-ORACLE (cycle 0) at `88e0c9e`

**CHANGES-REQUIRED** for L2R-ORACLE at `88e0c9e`. Offline probes produced PASS with substituted callback origins, missing kill and grant evidence, and an incomplete aggregate. The mandatory conflict case also rejects the C-5 page format.

| Owned finding | Disposition |
|---|---|
| Item 6 — Cross-API correlation | **OPEN** |
| F6 and D High — Approval journal | **OPEN**. The SQL join matches migration 0019. The decision and outcome checks remain incomplete. |
| F7 and D High — Clocks and waits | **OPEN** |
| F8 and D High — Lunar expectation | **CLOSED** for the producer. Digest-verified Purnimanta and Amanta fixtures and the pinned Delhi expectation independently yield `2026-12-20`. VM wiring remains open. |
| F9 — Unknown and pre-send recovery | **OPEN**. The manifest correctly adopts OD-25 quarantine and removes the later-delivery expectation. |
| F10 and D High — Aggregate completeness | **OPEN** |
| C-5 transferred High — Conflict heading | **OPEN** |

### Findings and exact fixes

1. **Blocker — VM and Oracle have no working adapter.** `vmhost` returns `ops.drive()` output. `GuestPort` expects a three-argument request validator, while the Oracle takes an envelope and the client agent returns another envelope. The schema also lacks the exact worker handoff and kill witnesses that `FaultWire` requires. Implement and test one framed request/response adapter through both guest handlers and `Executor`. Wire typed facts, snapshots, lunar pins, deadlines, and VM-backed provenance into the aggregate. Keep the exit-65 fence. [VM host](tools/uat/isolated/telegram/vmhost.py:99) · [Channel](tools/uat/isolated/vm/channel.py:106) · [Fault interface](tools/uat/isolated/vm/fault.py:108)

2. **High — Substituted callback origins pass.** Replacing every callback fact’s `message_id` still produced a COMPLETE run. Require the callback update’s bot-side origin to map to the exact user-side target, including wrong-origin tests. Validate receipt chat and timing, and bind observed edit versions to bot-side edit facts. [Correlator](tools/uat/isolated/telegram/correlate.py:90) · [Executor](tools/uat/isolated/telegram/e2e.py:1013)

3. **High — Conflict approval can pass without its journal marker.** The oracle makes the marker optional and accepts any nonempty outcome. Require one route-specific marker joined to the consumed offer’s operation, attested receipt, decision, and exact SQL outcome. Apply the corresponding outcome check to ordinary approvals and expiry. [Oracle](tools/uat/isolated/telegram/receipts.py:219) · [Override SQL](database/experimental/stage1/migration/e0034_04_journal.sql:245)

4. **High — Fault evidence can pass without proving the kill or recovery.** Missing kill time and grant passed. A wrong grant echo and an extra pre-send attempt during recovery also passed. Require a finite verified kill witness and exact grant echo. Join the reservation to the leased occurrence, offset, attempt, and token. Preserve that fingerprint from before recovery through the closing sample. Reconcile the Oracle’s 120-second post-recovery wait with the VM’s required 180 seconds. [Fault executor](tools/uat/isolated/telegram/e2e.py:756) · [Lease oracle](tools/uat/isolated/telegram/receipts.py:470)

5. **High — Closing-fetch and late-reply checks remain incomplete.** An in-window row found on the closing fetch still leaves the turn `uncertain`. The late-reply path also passed with an impossible DB delta. Use one host monotonic deadline across the driver, fault, RPC, and closing sample, and apply the standard DB assertions to late replies. Test the final verdict as well as row collection. [Driver](tools/uat/isolated/telegram/userclient.py:470) · [Late reply](tools/uat/isolated/telegram/e2e.py:851)

6. **High — Aggregate PASS still accepts missing and contradictory evidence.** A late step marked platform-refused with missing observations, swapped update IDs, and contradictory fault observations passed. Deleting the offline case also passed against the same binding. Validate every step’s evidence, compare updates in execution order, reconcile delivery counts with observations, and verify the exact approved 24-case manifest bytes. [Aggregate](tools/uat/isolated/telegram/e2e.py:1204)

7. **High — C-5 conflict pages classify as `malformed-controls`.** Accept a single structural `Conflicts: Page` line after the optional preview or summary heading. Preserve page, offer, and button checks, and replay the actual prefixed renderer output in the regression test. [Classifier](tools/uat/isolated/telegram/e2e.py:485)

The checked-in manifest retains all 24 cases. The pre-send regression now checks quarantine in line with OD-25. **77 focused offline tests passed** with sockets disabled and temporary paths replaced by a read-only test path. The explicit source scan and `git diff --check` passed. The worktree is clean.
