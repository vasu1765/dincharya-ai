# L2R-G1-EVIDENCE-CONTRACT: corrected credential-removal acceptance contract (TC03-B, for independent review)

Status: PROPOSED, supersedes the 70ec901 text. Source only, fenced, offline-tested. `e2e.cleanup_ok`, `l2r_acceptance`, the
stack's `secrets` value (stays `"unverified"`), the `teardown` status and `vmhost.gate` (65) are unchanged. Nothing is adopted.
Implementation: `vm/credential_removal.py` (`evaluate`), `vm/host_witness.py`, `vm/guest_witness.py`, `vm/guest_guard.py`,
`vm/cleanup.py`, joined in `vm_native.NativeVmOps.cleanup_record`. Findings and reproductions: `docs/engineering/TC03-B.md`.

## Rules (apply to every row below)

1. **Positive evidence only.** A witness is `removed` only from evidence it collected: a wipe record, a mount-table row, a
   systemd readback, an identity diff, a `/proc` read. The absence of a file name, a "no `*.session`" or "no credential-named
   file" scan, an absent path, or a Boolean claim is never evidence. No name pattern is used anywhere as proof.
2. **Unverified is uncertain.** Any inaccessible, unreadable, truncated, over-bound, raced or malformed evidence (process table,
   descriptor table, cgroup subtree, mount table, swap table, limits, unit property, wipe record) makes the item `uncertain`.
   `None` is not an answer: a stop callable that returns anything but `True` is not a stop.
3. **Exact binding.** Process termination is bound to the exact role invocation (`unit` and `InvocationID` of the recorded
   readback, `media_handles == []`, `recursive_members == []`, cgroup walked without error). Wipe records are bound to the
   inode and size observed before removal. The run nonce is attached host-side on the nonce-bound authenticated role channel
   (exact request/response binding is independently established there).
4. **Fence rule.** The durable recovery fence closes only after `credential_removal.evaluate(...)["status"] == "removed"`.
   `Recovery.finish(readback, media, evidence)` removes the media, evaluates `evidence()` (the host witnesses need the removed
   state), and writes the `.closed` record only if it returned exactly `True`; an exception or any other value leaves the fence
   open. `cleanup_profile(..., evidence=...)` then reports `status: "uncertain"`, `recovery_closed: false`, reason
   `credential removal evidence incomplete`, and `vmhost._close` refuses. Owner-confirmed interrupted-run cleanup
   (`owner_confirm_cleanup`) has no guest evidence by construction and keeps its separate owner procedure (boundary B-2).

## Inventory: credential-bearing processes

| Process | Holds | Termination / accounting evidence required |
| --- | --- | --- |
| Guest agent (app, client; includes Telethon `MemorySession`) | token or session and API id/hash in memory; staged fds while reading | The caller cannot prove its own exit. Required: no fd in the stage directory, RLIMIT_CORE 0/0 read from `/proc/<pid>/limits`, `LimitCORE=0` unit readback, guest swap off, and the HOST proof that the QEMU process of this invocation exited (cgroup empty and walked, no fd on the run tree, readback bound to the invocation). The client stop callable must return `True` (see B-1). |
| Application worker | bot token (environment/argv of the worker) | Not alive (worker uid and marker scan), `stop-worker` readback, `LimitCORE=0` unit readback |
| Bot API forwarder (`dincharya-l2-botapi`) | the token in the request path, in memory | Its uid is a consumer uid (added by `consumer_uids`); the guard stops its socket and service (fixed argv) before wiping; the process scan must find none; `LimitCORE=0` readback |
| Guard (root) during `unstage`/`witness` | transient wipe buffers only | no staged fd after the call; its own RLIMIT_CORE 0/0 |
| Host supervisor / connector | media fds, binding secret | no process classified by script path (interpreter-backed processes expose the interpreter as `argv[0]`, so the script path is matched in the first four argv elements) holds the run nonce or an fd under the run tree |
| Host QEMU per role | the credential disk and overlay fds | exit bound to the invocation; no fd under the run tree; cgroup walk complete |

## Inventory: writable stores and required positive evidence

| Store | Positive evidence required (host record fact or guest item) |
| --- | --- |
| Host credential media (`credential.raw`, `binding.json`, `launch.json`, per role) | one **wipe record** each from `cleanup.zeroize`: `{name, size > 0, inode, readback_sha256, zero_sha256}`; the digest is of bytes READ BACK after fsync and `evaluate` recomputes the digest of `size` zero bytes; for `credential.raw` the inode and size equal the identity observed before removal; plus `absent_after`. Absence before observation is NOT evidence; a medium nobody saw has no record and is uncertain. |
| Host overlays (`root.qcow2`) | validated qcow2 chain (identity), base identity unchanged, no internal snapshots, overlay removed |
| Host run tree (staged tmpfs) | `findmnt` FSTYPE is tmpfs, swap proven off (`/proc/swaps` has no entry, or the mount is `noswap`), tree removed |
| Host unit private tmp | `systemctl show -p PrivateTmp` reads `yes` for both role units (a leftover-name scan is only an extra negative check) |
| Snapshots | the argv the supervisor ACTUALLY launched (read from `launch.json` before it is scrubbed) equals the planned canonical argv, has no snapshot flag and `-monitor none`; the planned argv alone is not evidence |
| Core dump locations | `core_pattern` is the reviewed pipe, `suid_dumpable` 0; every crash directory is diffed by identity against the listing taken before the run (any NEW entry, whatever its name, is uncertain) |
| Guest staged credential files | one verified wipe record per field of the role (`bot-token`; `mtproto-session`, `mtproto-api`): zero overwrite, fsync, **read back as zeros**, truncate, unlink, lstat absent; `scanned` equals the field count (compared by `evaluate`); an already-absent field has no record and is uncertain; the stage directory is empty |
| Guest tmpfs roots and stage directory | mount table (`/proc/self/mountinfo`) says tmpfs/ramfs, guest swap off, and an exact inventory: in a strict root any entry not in the explicit allow list is unexplained (so a renamed copy is detected regardless of its name); in `/run` only consumer-owned entries outside the allow list |
| Guest session persistence (Telethon `MemorySession`) | every declared writable root is memory-backed, read-only or absent, and holds no unexplained entry |
| Guest persistent roots and root file system | read-only or memory-backed (or an overlay whose upper layer is memory-backed) |
| Guest overlay / persistent disks | discarded: host overlay chain identity + removal; no guest-side claim |
| Guest swap | `/proc/swaps` read: header only |
| Guest core dumps (historical) | `LimitCORE=0` read back for EVERY consumer unit (agent, worker, forwarder: the unit setting applies from the start of every process of the unit), plus RLIMIT_CORE of the guard and the requesting agent |
| Host snapshots / savevm files, swap, persistent disks | argv proof above; swap proof above; persistent disks: none are attached (planned argv equality) |

## Output and join

`evaluate(host_record, guest_teardowns)` is unchanged in shape: `{"version", "nonce", "status", "items": {host, guest},
"guests_stopped", "reasons"}`, never raises, withholds on a credential-shaped value, and is `removed` only when every host
witness holds with the facts above re-derived, both guests answered with the same nonce, `stopped is True` and every item
`removed` with `scanned >= 1` (and `credential_files.scanned == len(FIELDS[role])`). Host zeroization alone is never sufficient.
Reasons are fixed strings, one per failed condition.

## Remaining qualification boundaries (what offline tests cannot show)

* **B-1** The client `stop` (`TelethonUserClient.disconnect`, bound in `guest_native`) returns `None` today, so the client role
  reports `stopped: false` natively. It must return `True` only after the connection is proven closed (not owned here).
* **B-2** Interrupted-run `owner_confirm_cleanup` closes without guest evidence by design.
* **B-3** The guest image must mount the persistent roots and the root file system read-only or memory-backed and carry the
  allow list names; otherwise the guest items are honestly `uncertain` and the fence stays open.
* **B-4** Real-guest facts remain unobserved offline: `/proc` visibility under the guard's capabilities, mountinfo of the real
  image, systemd unit properties, `qemu-img` snapshot listings on real overlays. `LimitCORE` is the configured unit value, not a
  kernel history; a mid-run reconfiguration is outside the proof. The agent's in-memory credential is covered only by the
  host's QEMU-exit and memory-backing evidence.
* **B-5** Adoption (`secrets`/`teardown` reporting) is not done and needs this contract reviewed first.

## Review questions

1. Is the host-attached nonce on the authenticated role channel acceptable (the guest schema still carries no nonce)?
2. Is the exact-inventory rule (strict roots, allow list) acceptable for `/tmp` and `/dev/shm`, with `/run` limited to
   consumer-owned entries, or is a boot-time inventory snapshot required?
3. Is `LimitCORE=0` unit readback sufficient for historical dump protection, or is a boot-time limits record per process needed?
