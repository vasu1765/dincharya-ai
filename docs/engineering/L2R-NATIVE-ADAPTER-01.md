# L2R-NATIVE-ADAPTER-01: native adapter layer (source only, fenced)

State: **source-complete, offline-tested, FENCED**. It has not been independently reviewed or run natively. No test or
output of this layer is Level 2 evidence. `vmhost.main` still prints the block message and returns 65 before argument
parsing; nothing in `vmhost`, `guest_main` or `guest_native` references `vm_native`, and no CLI path constructs it.

Files: `tools/uat/isolated/telegram/vm_native.py` (host), `tools/uat/isolated/vm/guest_native.py` (guest factory),
`tools/uat/isolated/vm/guest_main.py` (`native_handler` now delegates), `tests/test_uat_l2r_native_adapter.py`.

## Injection and safety rules

- `Runner.run(argv, *, timeout, env) -> Completed(returncode, stdout)`. No shell. `SubprocessRunner` is the reviewed
  production form (never constructed here). Every call: `argv` is a list of non-empty strings; `provision.assert_host_clean(env, argv)`;
  the environment is exactly `PATH` and `LC_ALL`; `timeout = min(30 s, end - monotonic())` and the call is refused if
  `end` has passed before or after; nonzero exit, any runner exception, oversized or credential-shaped stdout raise a fixed `Refused`.
- Injected roots: `runtime_fd`/`runtime_root` (replace `/run/dincharya-l2`), `store_root`, `cgroup_root`, `proc_root`,
  `repo`, `read_bytes`, `chown`, `owner_sources_opener`, `dial`, `secret_factory`, `monotonic`, `sleep`.
- The per-run 32-byte secret lives only in memory. Guests get only role-derived keys through `binding.json`.

## Method contract

| Method | Commands and checks | Fail closed when |
| --- | --- | --- |
| `media(nonce)` | `provision_run_tree` (root-owned tree, role-writable `control`, fixed `relay` slots) then `cleanup.RunMedia` | tree readback differs |
| `reserve_units(admission, units, end)` | `units == render_units(pins)`; `systemctl show --no-pager -p Id,InvocationID,ActiveState,ControlGroup,Job,Restart -- dincharya-l2@<selector>.service` must equal the admitted owner invocation; per role `systemctl start --no-block -- dincharya-l2-<role>@<nonce>.service` then the same `show` (state `active`/`activating`, `Restart=no`, fresh 32-hex invocation); result checked by `admission.invocations` | rendered units differ, owner invocation differs, any role not started |
| `probe(spec, end)` | `spec == probe_plan(...)`; `<LAUNCHER> --probe --run <nonce> --spec <digest(spec)>`; stdout must be canonical JSON; judged by `probe.verify_probes` in the journey | spec differs, non-canonical output, nonzero exit |
| `owner_sources(role)` | context manager delegating to the injected opener; `custody.inject` validates the descriptors | opener errors |
| `verify_storage(fd, role)` | `findmnt --noheadings --output FSTYPE,OPTIONS --target <fd path>` (tmpfs and `noswap`), `swapon --noheadings --show=NAME` empty, `core_pattern == "|/bin/false"` and `suid_dumpable == 0`, no `-snapshot/-incoming/-loadvm` in the canonical argv, `validate_credential_separation`; guest swap and probe-guest-gone from `<LAUNCHER> --attest-storage --run <nonce> --role <role>` (exactly two booleans) | any value differs; `custody.inject` compares the nine-key dict exactly |
| `boot(args, admission, invocations, end)` | `plan.validate_argv` and `assert_host_clean` for both roles; then, per role, `guest_main.write_binding` (0600, exclusive, chowned to the role) strictly before launch; role invocation re-read; canonical argv written to `control/launch.json` (0600) for the supervisor; wait for `control/agent.sock`; `provision.make_guest_port` and one authenticated `clock` call per role | non-canonical argv, changed invocation, socket never appears, channel failure (guest closed) |
| `verify_live(guest, admission, proof, end)` | `systemctl show -p <24 properties>` through `verify_unit_readback`; `Id`, `InvocationID`, `ActiveState=active`, `ControlGroup=/system.slice/<unit>`; cgroup members read from `cgroup.procs`: exactly one process whose full argv equals `plan.qemu_argv`, others only connector or launcher; credential separation | any property, identity, process or argv differs |
| `guest_utc(role, result)` | finite non-bool `wall` | otherwise |
| `preflight` / `postflight` | typed `client identity` equal to the granted bot id, test-user id and `BOT_USERNAME`, plus typed app `status` | identity or status differs |
| `application_stack(admission, deadline)` | `provision`/`arm`: typed app `status` must be `running`; `stop`: status mapped to `application`, `postflight`; `secrets` is always `unverified`; `teardown` is `uncertain` | see blocker G-1 |
| `deny_pins(admission)` | read artifact `deny-pins.json`, require its sha256 equals the grant pin, then `provision._deny` shape | digest or shape differs |
| `stop_path(admission)` | `<store_root>/STOP` | none |
| `sleep` | injected, default `time.sleep` | none |
| `host_fault_control(admission)` | pause `systemctl freeze`/`thaw` and `FreezerState` readback; disconnect/reconnect `systemctl set-property --runtime -- <unit> IPAddressAllow=` (empty or `<pin>/32`) with `IPAddressAllow`/`IPAddressDeny` readback; applied to the app role unit | readback differs: returns False |
| `database_id(admission)` | `<LAUNCHER> --database-id --run <nonce>` must be `[1-9][0-9]{0,19}` | otherwise |
| `verified_source(admission)` | `git -C <repo> rev-parse HEAD`, `rev-parse HEAD^{tree}`, `status --porcelain --untracked-files=all` must equal the grant's candidate, tree and be empty | any differs |
| `stop(invocations, deadline)` | `systemctl stop -- <unit>` client then app (60 s cap); per role `show` then cgroup membership and `/proc/*/fd` handle scan; `verify_stopped`; only then `cleanup.zeroize` and unlink of `binding.json` and `launch.json` | stop fails, invocation or state differs, members or handles remain: binding files, media and recovery fence stay |
| `collect_evidence(media, admission, deadline)` | bounded descriptor read of each `evidence.raw`; refuses credential-shaped content; records sha256 per role and optionally hands bytes to an injected sink | missing medium, oversize, credential-shaped |
| `cleanup_record(recovery, media, readback, run=)` | owned-PID, cgroup and connector witness scan, then `cleanup.cleanup_profile`; `clean` only with every witness | any witness missing: status `uncertain`, media kept |

`guest_native.handler_for(role)` returns `None` unless every field file of this role exists under
`/run/dincharya-l2-credential` as a private regular file and `tools.uat.isolated.vm.guest_adapters.ADAPTERS` imports; then
`guest_main` exits 69 as before. App: `AppAgent(reader=HandoffStatusReader(adapters.app()["reader"], controller),
worker=WorkerFaultController(witness, process, cluster, reservations, fencer))`. Client: `agent_client.ClientAgent(adapters.client(), ...)`
where the adapter must be a `userclient.UserClientAdapter`. Telethon is imported only by that future adapters module.

## Verified offline and native only

Offline (fake runner and temporary roots): exact argv and call order, canonical QEMU validation, binding 0600 before dial and
never in argv, ordered teardown, binding zeroization after verified exit, `cleanup_profile` `clean` only with every witness,
every refusal row above, the full `OfflineJourney` against the adapter with `inject` and `drive` patched, the fence.

Native only (not proven): real systemd semantics of starting the template instances and the supervisor consuming
`launch.json` (the reviewed `LAUNCHER --role` entry does not exist yet and is fenced); the `--probe`, `--attest-storage` and
`--database-id` launcher modes; cgroup/BPF behaviour and `findmnt` output on the Acer host; freezer and runtime
`IPAddressAllow` effects; `/proc` handle scan accuracy; udev, fw_cfg credential import and guest device handling; Telethon
and the guest adapters; PostgreSQL permissions; exact owner grants.

**Blocker G-1.** The typed guest schema has no `stop` or secret-removal witness, so `stack.stop()` reports
`secrets: unverified` and `teardown: uncertain`, and `e2e.cleanup_ok` keeps every run `INCOMPLETE`. Closing it needs an
oracle protocol extension (a typed app command or status field), outside this task's ownership. Also: `OfflineJourney` calls
`recovery.finish` directly, so `cleanup_record` (the `cleanup_profile` witness the aggregate requires) must be wired in by
the lift change below.

## Lifting the fence (single reviewed change)

After independent review and one exact owner grant: in `vmhost.main`, after the owner store and admission (`admission.admit`),
construct `NativeVmOps(SubprocessRunner(), ...)` with the real roots and call `OfflineJourney(ops).run`, replacing the 65
return; in the same change make the journey's final step call `ops.cleanup_record(...)` in place of the bare `recovery.finish`.
Nothing else changes. Until then the exit-65 tests and `test_drive_marks_native_ops_live_but_the_cli_stays_fenced` must pass.
