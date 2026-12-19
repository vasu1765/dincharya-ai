# L2R-NATIVE-COMPLETE-03: the complete native operation graph (source only, FENCED)

State: source-complete and offline-proven end to end, **FENCED**. No QEMU, systemd, PostgreSQL, Docker, network or Telegram
ran; nothing here is Level 2 evidence. `vmhost.main` still returns 65 for every mode. This task closed the two remaining wiring
gaps, added an operation-graph proof and a static completeness proof, and found and fixed one defect (below).
Tests: 380 -> 397 `test_uat_l2r*` (new `tests/test_uat_l2r_native_graph.py` 6, `tests/test_uat_l2r_native_completeness.py` 8, 3 more in
`tests/test_uat_l2r_supervisor.py`), 128 isolated-Telegram unchanged.

## 1. The operation graph

```
vmhost (fenced: gate -> 65)                                  [lift: one change to vmhost.gate]
  owner admission (--approval, owner unit, shared lock)  ->  OfflineJourney(NativeVmOps(SubprocessRunner(), ...)).run
    media(nonce)                       run tree, fixed relay slots, cleanup.RunMedia
    reserve_units                      render_units == installed; start both role units (template instances)
    probe                              LAUNCHER --probe (root child of the owner unit)
        role supervisors (--role R, probe phase, before launch.json): KVM ioctl, connector streams, host-unit denials
          guest facts: wired_probe_env -> typed_guest_probe -> the probe guest's OWN channel (binding.json key,
          channel.GuestPort + ChannelValidator, separate stream; the coordinator's stream is never shared)
    verify_probes                      judged in the journey; custody.inject per role: verify_storage, then owner_sources
    boot(args, ...)                    prepare_media (qemu-img overlay + evidence) -> write_binding (0600, role-owned)
                                       -> launch.json -> wait agent.sock -> GuestPort.call(clock)
        supervisor role_main: launch.json == plan.qemu_argv, binding checked, ONE runner.run(QEMU) -> exit.json
          QEMU --- virtio-serial --- guest: l2r-agent (AppAgent / ClientAgent via guest_native.build_handler)
                                           + l2r-guard (root: worker unit, unstage, witness) + l2r-botapi (forwarder
                                           -> witness bridge) + worker unit (dincharya.personal_service)
    verify_live, clocks.verify, preflight (typed client identity + app status)
    drive: application_stack, deny_pins, stop_path, host_fault_control, database_id (typed ("app","cluster")),
           verified_source -> VmPorts.execute -> e2e.Executor -> stack.provision/arm ... finish
    clocks.verify, postflight
    finally: guest.close -> stop(invocations)      stop client then app units, witnesses, then scrub binding/launch
             -> collect_evidence                   bounded read of evidence.raw
             -> cleanup_record(recovery, media, readback, run=binding["run"])
                  host_witness.observe/collect, cleanup.cleanup_profile (calls recovery.finish ONLY when every witness
                  holds, otherwise status "uncertain" and the fence stays open), record["host_witness"],
                  record["credential_removal"] = credential_removal.evaluate(host, guest_teardowns)
  Executor.finish (inside drive, while the guests are still up): rules, stack.stop (final identity, typed app teardown, THEN
    status), user.disconnect, stack.teardown (typed client teardown; status "uncertain")
  acceptance: e2e.cleanup_ok / l2r_acceptance.verify_cleanup (UNCHANGED) -> verdict INCOMPLETE
```

The journey's final step is now `OfflineJourney._close`: an adapter implementing `cleanup_record` (the native one) is closed
through it; the returned record must be `status == "clean"` and `recovery_closed is True`, otherwise `Refused` (exactly the
failure a bare `finish` raised) and the fence stays open. The record is kept as `OfflineJourney.cleanup`. Adapters without
`cleanup_record` keep the bare `recovery.finish`. `e2e.cleanup_ok` and every `l2r_acceptance` condition are untouched, so a
native result stays INCOMPLETE: `stop.secrets` is `"unverified"` and `teardown.status` is `"uncertain"` by construction.

Probe wiring (gap 1): `supervisor.role_main` now builds its probe environment with `wired_probe_env` whenever none is injected.
The guest hook reads this role's `control/binding.json` (0600, owner, exact fields, role and nonce), builds a `channel.GuestPort`
with `derived={role: key}` (new, role-derived keys only), `ChannelValidator` and `control_dial` (the role's own
`control/agent.sock`, `SO_PEERCRED` must be the role user), makes ONE typed `probe` call and closes the stream.
`typed_guest_probe` turns `denied` into `verified-denied`; a missing binding, an unreachable socket, a differently keyed guest,
a malformed answer or a guest that is not booted leaves `booted`, `credentials_absent` and all eleven guest-link denials
unproven, and `--probe` then refuses in `verify_probes` exactly as before.

## 2. The single fence-lifting change

`vmhost.gate(mode)`: today returns 65 for `approval`, `role`, `probe`, `attest`, `database`, `unknown`. After independent review and
ONE exact owner grant it becomes: `approval` -> owner admission (`admission.admit`) then
`OfflineJourney(NativeVmOps(SubprocessRunner(), <real roots>)).run`; `role`, `probe`, `attest`, `database` ->
`supervisor.main(argv, runner=SubprocessRunner())`; `unknown` stays 65. Nothing else changes: the journey wiring and the probe wiring
above are already in place and inert behind the fence. Until then the 65 tests (every mode, `NativeVmOps` never constructed,
`vm_native` never referenced by `vmhost`) must pass.

## 3. The separately reviewed G-1 adoption change

Not made here. `docs/engineering/L2R-G1-EVIDENCE-CONTRACT.md` (proposed) describes it: after review, derive `secrets` from
`record["credential_removal"]["status"]` in `cleanup_record`, and make `e2e` read `stop.secrets` / `teardown.status` from that record
(moving the aggregate's read of those two keys after `cleanup_record`, since the full host-and-guest join exists only after the
VMs stop). It requires its own independent review (review questions 1 to 3 of the contract) and changes `e2e.cleanup_ok` /
`l2r_acceptance`; it is deliberately a different change from the fence lift.

## 4. Proof in this task

* `tests/test_uat_l2r_native_graph.py`: `NativeVmOps` through the REAL `OfflineJourney.run` (real `custody.inject`, `boot`,
  `verify_live`, `drive` prologue, `cleanup_record`) over a fake Runner and temporary roots. The guest channel is served by the REAL
  `AppAgent` / `ClientAgent` from `guest_native.build_handler` over the real `guest_adapters.Adapters` class with a fake psql runner,
  fake root guard, fake `UserClientAdapter`, fake forwarder bridge and fake `/proc`; the dispatcher key comes only from the binding
  file the host wrote. Asserted: the exact documented call order (24 steps); every `(role, command)` of `l2r_protocol.COMMANDS` seen
  on the real agents (`arm-fault` verified; `kill-worker` and `recover` correctly REFUSED because no transport handoff exists, never
  simulated); media created before the bindings, bindings before launch and dial; both guests' `teardown` called and
  `credential_removal` attached and equal to `evaluate(host_witness, guest_teardowns)`; the real `Executor.finish`/`summary`
  give `run_verdict == "INCOMPLETE"` and `cleanup_ok` fails ONLY on `stop.secrets` and `teardown.status` (setting exactly those two
  makes it pass); no file outside the temporary root changes (repo-wide mtime/size walk) and no report is persisted; the fence
  returns 65 for every mode.
* `tests/test_uat_l2r_native_completeness.py`: AST scan of the 11 native modules for `NotImplementedError`, stub bodies and TODO/FIXME/
  placeholder markers (abstract `Protocol` classes `Runner`, `ProbeEnv`, `GuestAdapters` excepted by name); every op `run`, `_close` and
  `drive` use exists on `NativeVmOps` itself and not on the bare `NativeOps` marker; every typed command has a handler branch
  (`AppAgent`, `WorkerFaultController`, `ClientAgent._<command>`) and both schemas; `Adapters.app` returns exactly `APP_COMPONENTS`;
  every guest and host `ExecStart` resolves to an installed launcher whose module and entry exist.
* `tests/test_uat_l2r_supervisor.py`: production probe wiring (real `ProbeOnlyAgent`/`GuestProbe`/`GuestDispatcher`, both roles),
  every missing or unproven guest fact stays unproven, and `--probe` refuses such fragments.

## 5. Defects found and fixed

1. **`_GuestStack.stop` read the application status before its own teardown stopped the worker** (`vm_native.py`). Every native
   run would have reported `application: "running"`, `postflight: "unresolved"`, so `e2e.cleanup_ok` would fail on three keys, two
   of them for a reason unrelated to G-1, and the G-1 adoption alone could never make a run complete. Fix: final identity read,
   typed app teardown, then status. The assertions are unchanged; the graph test fails without the fix. G-1 semantics unchanged
   (`secrets` stays `"unverified"`).
2. **`OfflineJourney` finished with a bare `recovery.finish`**, so the structured witnesses and the credential-removal join were never
   produced by a journey (gap 2). Fixed as above (`_close`).
3. Not a defect fix but a missing capability: `channel.GuestPort` could only be built from the run secret; it now also accepts
   role-derived keys (`derived=`), which is all a role supervisor holds.

## 6. Native-only facts (one consolidated list; none is proven offline)

Host systemd and QEMU
* systemd semantics of starting template instances and the supervisor consuming `launch.json`; `systemctl show` property formatting
  (`RuntimeMaxUSec`, `DeviceAllow`, `IPAddressAllow/Deny`), freezer and runtime `IPAddressAllow` effects, BPF attachments and
  `bpftool` output format, cgroup and `/proc/*/fd` handle-scan accuracy, `findmnt` output on the Acer.
* KVM, real connector timing and slot semantics, `qemu-img create`/`info` output and qcow2 chain JSON, group-write access of the QEMU
  role user to root-created media, sparse `evidence.raw` on tmpfs and the guest's framing of its 65536-byte size.
* Crash-directory layout and the policy roots scanned by `host_witness`; real `SubprocessRunner` behaviour (stdin hold).
* `bin/vmhost` and `bin/connector` are now rendered by `provision.host_files` (section 7); native-only is that `/opt/dincharya-uat-vm/source`
  (the root-owned checkout the launchers import from, verified by `verified_source`) exists and `python3` at `/usr/bin/python3` is the reviewed interpreter.
* Guest swap absence is derived from pinned policy, argv and overlay readback, not from inside the guest.

Probe guest (closed by L2R-NATIVE-COMPLETE-04; see section 7). Still native-only: whether the probe guest's `probe` answer finishes inside
the channel's per-call bound (11 connection attempts) and the 120 s probe window, and that SIGKILL of the exact-argv probe QEMU frees
`probe/control/agent.sock` handles on a real host.

Guest
* systemd behaviour of every guest unit (socket activation with `Accept=yes`, `StandardInput=socket`, `SO_PEERCRED`,
  `ExecStartPre` ordering, `RuntimeDirectory` modes), fw_cfg credential import, udev and virtio device handling, `LoadCredential`.
* The base `dincharya-l2-worker.service`, its `MainPID`, whether the worker honours `SSL_CERT_FILE` and the `/etc/hosts` loopback map;
  `WORKER_ARGV` (`dincharya.personal_service --recorded`) and running it as the worker user.
* Real Bot API reply framing, first-byte timing and hold behaviour under a real worker kill; the `dincharya` package, certifi and
  `attended_runtime.telegram_tls` under `/opt/dincharya-uat-input`; Telethon and the real session (imported lazily, never offline).
* PostgreSQL: `psql` output parsing (`--quiet --tuples-only`), peer-map login, `personal_worker` journal connection and
  `beta.journal_test_quarantine`, `journal_check` custody, and the real `kill-worker`/`recover` handoff path (offline only the
  refusals run; the exact-lease handoff is covered by the earlier fault tests with fakes).
* Guest probe from the app guest evidences only the agent's own network namespace (`PrivateNetwork`), not the worker's cgroup filter;
  loopback `host` denial there is ECONNREFUSED (`unproven`).
* Privilege (G-1 residual): without the root guard's `unstage` and `CAP_SYS_PTRACE` witness, guest `credential_files` and
  `processes` are `uncertain` and the contract would never report `removed`; the guard's real behaviour is native-only.
* In-memory `Secret` values cannot be zeroized in CPython; teardown relies on process exit and the VM stop.

Owner and acceptance
* Exact owner grants (admission, session manifest, native execution of PostgreSQL/Docker), independent review of the fence lift,
  and independent review of the G-1 adoption. No automated agent dispatch is presumed.

## 7. L2R-NATIVE-COMPLETE-04 (closes the three open items; still FENCED, `vmhost.gate` returns 65 for every mode)

Tests: `test_uat_l2r*` 397 -> 410, isolated-Telegram 128 unchanged.

1. **Probe-guest boot (mandatory).** `NativeVmOps.probe` now: `prepare_probe_guests` (per role, under `<role>/probe`: fresh overlay by
   `qemu-img` with chain readback, BLANK credential medium of `CREDENTIAL_DISK_BYTES` (0440, zero-verified), zero evidence medium, its own
   per-probe binding with a fresh secret written 0600 BEFORE its launch record, `probe/control/launch.json` = `plan.qemu_argv(..., probe=True)`),
   then `LAUNCHER --probe`, then `remove_probe_guests`. The role supervisor's `probe_phase` validates the probe launch record (`parse_launch(probe=True)`,
   pin equals the request's), binding and media (`check_probe_media`, stale probe socket refused), starts ONE QEMU through the same runner
   (`ProbeGuest`), measures meanwhile, waits for `probe/control/agent.sock`, dials it through `wired_probe_env`/`control_dial` (probe socket and
   probe binding only), then SIGKILLs the exact-argv process via `roots.kill`, joins and rescans; a survivor refuses and no fragment is written.
   The real boot's paths (`control/agent.sock`, `control/binding.json`) are untouched, so `check_media`'s stale-socket rule still holds.
   After `--probe` returns, no probe-argv process may exist and `cleanup.remove_probe` zeroizes the blank credential medium and the binding,
   unlinks media/socket/launch record, removes the tree and returns a witness per role (`ops.probe_witness`, `cleanup_record["probe_witness"]`).
   `verify_storage`'s `probe_guests_gone` now also requires that witness, and `--attest-storage` also requires no `probe` subtree. Any deviation
   raises and keeps media; `RunMedia._remove_role` removes (with witnesses) a probe tree a refused probe left, only after the units stopped.
   `plan.qemu_argv/validate_argv/validate_qcow_chain` gained `probe=False` (default output, and `template_digest`, unchanged).
2. **Host launchers.** `provision.host_files` renders `bin/vmhost` and `bin/connector` (`host_launcher`: root, 0755, `#!/usr/bin/python3 -I -B`,
   explicit source root, `runpy.run_module(<exact module>, run_name="__main__")` = `-m` semantics, since `-I` ignores cwd and PYTHONPATH). The
   Installer readback (mode and digest) covers them; the completeness test now requires every unit ExecStart and the QEMU `-cmd:` connector to
   resolve to a RENDERED launcher with exact mode, owner and content.
3. **Fault-profile graph.** `FaultGraph` in `tests/test_uat_l2r_native_graph.py`: fault-unknown drives a real handoff (fake forwarder bridge ->
   real `GuestTransportWitness` request and first-byte response), real `arm-fault`, `kill-worker`, `recover` through the real agents and
   `VmFaults`; `fault_barrier.require_unknown_window` passes, recovery is on the same cluster, no resend (one worker start, one held send, no
   user send, only quarantine statements). fault-presend drives `disconnect-egress`, an unheld failed send, `fault_presend_outcome`, release.
   Both end INCOMPLETE with `cleanup_ok` failing only on `stop.secrets` and `teardown.status`.
   Test-infrastructure note: the graph's host and guest wall clocks now advance with the fake monotonic clock (a constant wall failed the
   post-drive clock gate once the 181 s observation window elapsed; test fixture only, no product change).

Defects found: none in product code beyond the open items. The replaced/strengthened assertions are listed in the commit message.
