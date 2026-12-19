# L2R-SUPERVISOR-01: role supervisor, launcher modes and host G-1 witnesses (source only, FENCED)

State: source-complete and offline-tested (39 tests in `tests/test_uat_l2r_supervisor.py`; baseline 201 L2R and 128 isolated-Telegram
tests unchanged). Not independently reviewed and never run natively. `vmhost.main` still returns 65 for every mode. Nothing here
is Level 2 evidence, and acceptance stays fail-closed: no code reports secrets `removed` from the new witnesses.

Files: `tools/uat/isolated/vm/supervisor.py`, `tools/uat/isolated/vm/host_witness.py`, host methods of
`telegram/vm_native.py` (`cleanup_record`, `_scrub`), dispatch-only change in `telegram/vmhost.py`.

## Fence

`vmhost.main` classifies argv with a pure function and routes every mode (`approval`, `role`, `probe`, `attest`, `database`,
`unknown`) through the single `vmhost.gate(mode)`, which returns 65. Lifting the fence is one reviewed change to `gate`
(owner admission for `approval`, `supervisor.main` with `SubprocessRunner` for the other four). Tests prove 65 for every mode
and that `supervisor.main` is never reached.

## Modes (`supervisor.main(argv, *, runner, roots, clock, sleep, out, probe_env, database_source)`)

Exit codes: 0 ok, 64 usage, 70 refused (nothing launched or printed), 71 guest exited nonzero, 72 deadline.

| Invocation | Principal | Behaviour |
| --- | --- | --- |
| `--role R --run N` | role user (`ExecStart`) | refuses root; waits (to `RuntimeMaxSec - 30 s`) for `control/launch.json`; optional probe phase first (below); launch file must be 0600, owner, nlink 1, canonical JSON list; bundle and pin are parsed from argv and the whole argv must equal `plan.qemu_argv` (so `plan.validate_argv`), `assert_host_clean`; `control/binding.json` 0600, owner, exact fields, role and nonce match; the three media files exist as single regular files; no stale `agent.sock`. Then one `runner.run(argv)` (no shell, clean env, timeout = remaining minus 5 s) and a bounded `control/exit.json` (`exited`/`failed`/`deadline`). |
| `--probe --run N --spec D` | root, child of the owner unit | rebuilds the admission from `consumed/<selector>.json` and `recovery/N.{open,units}` (read-only; the owner unit holds the lock), requires `digest(probe_plan) == D`, writes a 0600 `probe-request.json` per role (pin and cross-role pin), collects each role's `probe-role.json` fragment, adds `systemctl show` readback, `bpftool` cgroup attachments and the libslirp digest, measures the preconditions (lock contention by a second `flock`, recovery fence by `cleanup.require_clear`, distinct principals, no leftover QEMU or connector, both guests booted and overlapping), self-checks with `probe.verify_probes`, and prints canonical JSON. |
| `--attest-storage --run N --role R` | root | prints exactly `{"guest_swap_disabled","probe_guests_gone"}`. Swap: canonical argv has only the four virtio-blk devices and no `-snapshot`, guest policy masks `swap.target` with `MemorySwapMax=0`, and `qemu-img info --backing-chain` of the overlay validates (`plan.validate_qcow_chain`) with no internal snapshots. Guests gone: no QEMU or connector with the run nonce in `/proc` and both role cgroups contain only the launcher. A missing overlay or contrary process yields `false`, never a guess. |
| `--database-id --run N` | root | prints the identifier only from an injected typed source and only if it matches `[1-9][0-9]{0,19}`; with no source it refuses. |

The control socket is created by QEMU (`server=on`) and dialed directly by the coordinator, as `channel.unix_dialer` does. The
supervisor therefore does not relay frames: a second authenticated client would desynchronise the guest dispatcher's sequence
numbers and fence the coordinator's stream.

### Probe phase in the role unit

Only the role's own cgroup can prove egress, so the role supervisor does the measurements while waiting for `launch.json`:
KVM API version via ioctl (12), inherited sockets, the real connector binary for one allowed, two serial and two concurrent
streams plus the stream-cap denial (two real `connector_slot` locks held while a third connector must fail), and eleven
host-unit denial attempts through `SocketNet` (a refused TCP connection counts as reached, never as denied; `abstract-unix` is
a negative scan of `/proc/net/unix` because the unit has no network namespace). Guest-originated facts (booted, credentials
absent, the guest-link denials) come only from an injected `guest_probe`; without it they are `unproven` and `--probe` refuses.

## Host witnesses (`host_witness.observe` before removal, `host_witness.collect` after; `collect` never raises)

```
{"version": 1, "nonce": "<hex32 | invalid>", "status": "removed" | "uncertain",
 "witnesses": { "<name>": {"state": "removed" | "uncertain", "reasons": [fixed strings], "facts": {...}} }}
names: processes, overlays, temp_storage, snapshots, credential_media, persistent_copies
```

* processes: `/proc` scan for the nonce (QEMU, connector, supervisor by argv0), every fd link under the run tree, both role
  cgroups recursively empty, systemd stop readback `populated=false`; unreadable entries make it `uncertain`.
* overlays: identity (dev, inode, size, mtime) and qcow2 chain (`plan.validate_qcow_chain`) read before removal, absence after,
  base image identity unchanged.
* temp_storage: run tree gone and no `systemd-private-*-<unit>-*` directory in the configured temp roots (names only).
* snapshots: canonical argv has no snapshot flags and `-monitor none`, no internal snapshots (`info` JSON and `snapshot -l`),
  no `.vmstate/.snap/.sav` artefact.
* credential_media: `credential.raw`, `binding.json`, `launch.json` observed, zeroize readback recorded by `cleanup.zeroize` /
  `_scrub`, then absent.
* persistent_copies: run tree is tmpfs (`findmnt`), core pattern `|/bin/false` and `suid_dumpable=0`, bounded name-only scan of
  the run tree, the policy's owned roots and the policy's crash directories. Never a home or data directory, never file contents.

`vm_native.cleanup_record` observes before `cleanup_profile` and adds `record["host_witness"]` afterwards. It does not change
`status`, `recovery_closed`, `e2e.cleanup_ok` or the acceptance verifier. `_scrub` now also zeroizes and unlinks `exit.json`,
`probe-request.json` and `probe-role.json` (cleanup refuses unknown control entries) and keeps the bounded exit record in
`NativeVmOps.exit_records`.

## Native-only items and open gaps (found while implementing; need review)

1. Guest probe facts need a guest-side typed probe or an injected `guest_probe`; no such guest command exists, so `--probe`
   refuses in production wiring until one is supplied.
2. `--database-id`: the guest protocol exposes the system identifier only inside a fault handoff, so no typed source exists
   at drive start. The coordinator stream is exclusive, so a second client is unsafe. A guest `status`/`snapshot` field or
   `NativeVmOps.database_id` reading `self.guest` is needed.
3. Nothing creates `root.qcow2` (overlay) or `evidence.raw` before boot; `check_media` and QEMU require both. They must be
   created (root, then chown to the role) in the single fence-lifting change.
4. The supervisor cannot read the owner store (`InaccessiblePaths`), so bundle and pin are taken from the launch argv and held
   to the canonical form; the kernel `IPAddressAllow` readback in `--probe` is the independent check on the pin.
5. Guest swap absence is derived from pinned policy, argv and overlay readback, not from inside the guest.
6. Real connector timing, KVM, bpftool output format, systemd property formatting (`RuntimeMaxUSec`, `DeviceAllow`) and
   crash-directory layout are unverified until a native run.
