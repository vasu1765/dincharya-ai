# L2R-G1-EVIDENCE-CONTRACT: proposed credential-removal acceptance contract (for independent review)

Status: PROPOSED. Source only, fenced, offline-tested. Nothing consumes it: `e2e.cleanup_ok`, the stack's `secrets` value and
the `teardown` status are unchanged and stay fail-closed. Implementation: `tools/uat/isolated/vm/credential_removal.py`
(`evaluate(host_record, guest_teardowns)`), joined in `vm_native.NativeVmOps.cleanup_record`.

## Input

* `host_record`: `host_witness.collect(...)` output (`version`, `nonce`, `witnesses`). Its own `status` field is ignored.
* `guest_teardowns`: `{"app": {"nonce": N, "teardown": R}, "client": {"nonce": N, "teardown": R}}`. `R` is the typed guest result
  `{"role", "stopped": bool, "items": {processes, credential_files, temporary_storage, session_persistence,
  persistent_copies, core_dumps: {"state": "removed"|"uncertain", "scanned": int}}}`. `N` is attached by the host that issued
  the command on the run's nonce-bound authenticated channel (the guest schema carries no nonce).

## Output

```
{"version": 1, "nonce": "<32 hex>|invalid", "status": "removed"|"uncertain",
 "items": {"host": {<6 witnesses>: "removed"|"uncertain"},
           "guest": {"app"|"client": {<6 items>: {"state": "removed"|"uncertain", "scanned": int}}}},
 "guests_stopped": {"app": bool, "client": bool}, "reasons": [sorted fixed strings]}
```

`evaluate` never raises, reads no file and no credential, and withholds the record (all `uncertain`, reason `record withheld`)
if it would contain a credential-shaped value. `status` is `removed` only when ALL of the following hold; otherwise
`uncertain`, with a reason per failed condition. A malformed, missing or extra field is a failed condition, never an error.

## Required positive evidence per item

Host (each witness must have `state == "removed"`, empty `reasons`, AND these facts, re-derived by `evaluate`):

| Witness | Positive evidence required |
| --- | --- |
| processes | `processes_scanned >= 1`; `qemu_pids`, `connector_pids`, `supervisor_pids`, `media_holders` all empty; both role cgroups present in `roles` with empty `cgroup_procs` |
| overlays | both roles `chain_validated` and `removed`; `backing_identity_unchanged` |
| temp_storage | `run_tree_removed` and `private_tmp_leftovers == 0` |
| snapshots | `argv_snapshot_free` (no snapshot flags, monitor none) |
| credential_media | per role, per `credential.raw`, `binding.json`, `launch.json`: `zeroized_before_unlink` and `absent_after` |
| persistent_copies | `tmpfs`, `dumps_disabled`, `roots_scanned >= 1` |

Guest (for BOTH roles, every one of the six items): `state == "removed"` AND `scanned >= 1` (an integer, not a bool, at most
10,000,000); the result has exactly the keys above, `role` equals the addressed role and `stopped is True`.

Cross conditions: the host record nonce is a 32-hex run nonce; both guest entries carry the same nonce; both roles are present
and no other role. Host media zeroization alone is never sufficient: every guest item and every host witness must hold.

## The adoption change (one line of cleanup reporting)

Today `_GuestStack.stop()` returns `"secrets": "unverified"` and `_GuestStack.teardown()` returns `{"status": "uncertain", ...}`.
Adoption would change cleanup reporting so the values derive from the joined record. In `vm_native.NativeVmOps.cleanup_record`
(after `record["credential_removal"]` is computed) the single reporting change is:

```python
record["secrets"] = "removed" if record["credential_removal"]["status"] == "removed" else "unverified"
```

together with `e2e` reading `cleanup["stop"]["secrets"]` and `cleanup["teardown"]["status"] == "clean"` from that record.
Because the full join exists only after the VMs stop (the host witness needs removed media), the adopting change must also move
the aggregate's `stop`/`teardown` read after `cleanup_record`, or have the journey patch those two keys from it. Neither was
done: `e2e.cleanup_ok` and `l2r_acceptance` conditions are untouched here by ownership and by design.

## Review questions

1. Is the nonce attached host-side acceptable, or should the guest result carry the nonce (protocol change)?
2. Guest `credential_files` and `processes` are expected `uncertain` natively without a root-run unstage step and
   `CAP_SYS_PTRACE` (see L2R-GUEST-ADAPTERS-01). Does review accept that the contract then never reports `removed`, or does it
   require the privilege change first?
3. Ordering: the guest teardown runs while the guests are still up (after the final application status and identity read), the
   host witnesses run after QEMU stops. Is a guest that is gone before the host observes it sufficient (the guest answer is
   the only guest evidence)?
