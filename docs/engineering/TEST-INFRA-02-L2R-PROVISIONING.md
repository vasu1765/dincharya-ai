# TEST-INFRA-02 Track C1: L2R provisioning, identities, credentials, boundaries and cleanup

Scope: offline logic only. Every command, file system and unit readback is injected or mocked. Passing these tests proves logic and fail-closed behaviour only. It never satisfies Level 2, which still needs the native, owner-run readbacks listed under "Native-only gates". The Package D and VM entry exit-65 fences are untouched, `netns_helper.py` and any sudoers line are not installed, and no credential value is read, printed or argv-passed anywhere.

## What was built

| Area | Module | Content |
| --- | --- | --- |
| Identity schema | `vm/provision.py` | `parse_identity_config(raw, deny)` with a strict member set, numeric bot and test-user ids, `api_id`, pinned `api.telegram.org`, DC 1..5, distinct public Bot API and DC IPv4. Owner deny pins refuse any overlap across bot and user lists, fixture ids, personal username markers and listed usernames. Credential values and secret-like keys are refused. `grant_fragments()` yields the exact `identities` and `endpoints` binding sections. |
| Credential separation | `vm/provision.py`, `vm/custody.py` | `credential_plan`, `validate_credential_separation`, `zeroization_plan`, `assert_host_clean`, `scan_for_credentials`. `custody.read_credential_disk` is the guest-side role-exact parser. A blank disk is the credential-free state. |
| Guest provisioning | `vm/provision.py`, `vm/guest_main.py` | `guest_files(role, config)` renders deterministic, credential-free files: agent and credential-stage units, a launcher, sysusers, udev rules, sysctl and coredump settings. The app guest also gets the worker boundary drop-in, `/etc/hosts` pin and the read-only evidence role SQL, `pg_hba` and `pg_ident` fragments. `Installer` writes, enables, reads back JSON and rolls back. `guest_main` provides `stage_credentials` and `serve`. |
| Host provisioning | `vm/provision.py` | `host_files` emits the reviewed `render_units` texts, role sysusers and tmpfiles. `provision_run_tree` and `verify_run_tree` create and read back setgid role directories, the role-writable `control` directory and root-owned `relay/stream-N` slots. |
| Boundary readback | `vm/provision.py` | `verify_unit_readback(role, systemctl_show, pins)` compares to the rendered plan for user, `IPAddressDeny=any`, exact `IPAddressAllow`, address families, empty capabilities, `NoNewPrivileges`, `ProtectSystem=strict`, `PrivateTmp`, `TasksMax`, `MemoryMax`, `MemorySwapMax=0`, `LimitNOFILE`, `LimitNPROC`, `LimitCORE`. `over_limit_plan` and `verify_over_limit` specify and check the refusal probe. |
| Evidence reader | `vm/provision.py` | `EVIDENCE_READBACK_SQL`, `EVIDENCE_EXPECTED`, `verify_evidence_readback(role_row, socket_stat)`. |
| Cleanup | `vm/cleanup.py` | `zeroize`, `RunMedia.residue/zeroized`, `cleanup_profile`, `scan_residue`, `startup_gate`, `owner_confirm_cleanup`. |
| Port wiring | `vm/provision.py` | `make_guest_port(admission, key, role_uids, deadline=...)` builds a `GuestPort` with the oracle's `ChannelValidator`. |

Existing signatures and record formats are unchanged. Additions only.

## Findings and dispositions

| Finding | Disposition | Tests |
| --- | --- | --- |
| Claude cycle-0 High 1 (A, B, C, D, F, G), validator and envelope, joint schema, `Ports.facts`, seam test | Already closed by cycle-1 code (`ChannelValidator`, `VmPorts` with `facts=self.status`, framed adapter test). This track adds the factory `make_guest_port` and an explicit port test. | `ChannelAndFactory.test_guest_port_factory_binds_run_nonce_validator_and_role_uids` |
| High 1 E (provenance: every VM run is labelled `FAKE-`) | NOT MINE: `telegram/e2e.py` is C2's. Open for C2 or the coordinator. | none here |
| Medium 2 (`TasksMax`, `MemoryMax`, `MemorySwapMax=0`, `LimitNOFILE`, `LimitNPROC`, connector cap) | Units and probe fields existed. Added a reusable `systemctl show` comparison and an over-limit probe plan with a verifier. The real over-limit run is native-only. | `BoundaryReadback.test_every_boundary_property_failure_is_refused`, `test_second_allowed_address_duplicate_key_and_cross_role_pin_are_refused`, `test_over_limit_plan_covers_every_limit_and_report_must_show_denial`, `test_guest_agent_units_carry_boundary_and_two_stream_style_caps`, `RunTreeAndRelay.test_provisioned_tree_has_root_owned_fixed_relay_slots_and_role_control` |
| Medium 3 (`GuestPort` accepted any validator result `is not False`) | Already `is None`. Added a regression test with a lax validator. | `ChannelAndFactory.test_request_validator_result_must_be_none_not_merely_truthy` |
| Medium 4 (`recover` ignores grant digest) | Digest is bound in `VmPorts.execute` (`approval_digest = selector`). The guest echo check lives in `fault.py`/`l2r_protocol` (C2). | not mine |
| Lows: failed `reserve_units` leaves no stop by pattern | Covered by the `.open` fence. New `startup_gate` plus `scan_residue` detect orphan runtime directories with no records and block until owner confirmation. | `VerifiedCleanup.test_interrupted_run_residue_blocks_startup_until_owner_confirms` |
| Lows: credential `BufferedWriter` copy; descriptor readback | The staging path writes with `os.write` on a descriptor. Credential media are zeroized, read back and unlinked on cleanup. Inherited-descriptor readback remains native. | `CredentialSeparation.test_guest_staging_writes_only_own_role_fields_and_reports_names_only`, `VerifiedCleanup.test_credential_media_is_zeroized_before_unlink` |
| Lows: Telethon persistent stream vs 60 s and 8 MiB caps | Recorded in `over_limit_plan(...)["persistent_stream"]` as NATIVE-ONLY. No behavioural claim. | none |
| Codex O-1 (adapter wiring), O-3 | The two review documents carry no O-numbered items; I mapped O-1 to finding 1 (adapter and factory, closed as above) and O-3 to finding 3 (journal marker, receipts: C2). Coordinator to confirm the mapping. | see above |
| OD26 cycle 1: guest service, real permission readback | Rendered and verified offline. Native readback remains. | `EvidenceReader.*` |
| OD26 cycle 1: root-owned relay slots | `provision_run_tree` plus readback. | `RunTreeAndRelay.*` |
| OD26 cycle 1: interrupted-run recovery | `scan_residue`, `startup_gate`, `owner_confirm_cleanup`. | `VerifiedCleanup.*` |
| Requirement 2 | Strict schema, deny pins, personal username refusal, no values. | `IdentityConfiguration.*` |
| Requirement 3 | Separate per-role disks and fields, validator. | `CredentialSeparation.*` |
| Requirement 1 | Guest files, installer, readback JSON, rollback, credential-free content. | `GuestInstaller.*` |
| Requirement 11 | Verified cleanup record. | `VerifiedCleanup.*` |

## Owner-run provisioning procedure

Claude never sees a credential value. The owner performs steps 5 to 7 from the dedicated test identities.

1. Write the identity file with the owner's own editor from `render_identity_config` shape. It holds ids, `api_id`, DC and IPv4 pins only. The deny-pins file is the owner's existing one. Run `parse_identity_config` to validate.
2. Build the application guest and client guest images from the pinned bundle. The owner runs the generated installer inside each disposable build copy as root: `Installer(RealFs("/"), subprocess_runner).install(guest_files(role, cfg), enable=[...], masks=MASKS)`. Save `readback_json(report)` as the install readback. The client guest receives no PostgreSQL files. On failure the installer rolls back what it created.
3. Host: install `host_files(cfg)`, then verify each role's `systemctl show` with `verify_unit_readback`. Create each run tree with `provision_run_tree` and keep `verify_run_tree` output.
4. App guest: run `readonly-role.sql` as the PostgreSQL superuser, append the `pg_hba` and `pg_ident` fragments, run `EVIDENCE_READBACK_SQL` and `stat` of the socket directory, then `verify_evidence_readback`.
5. Credential injection: the owner places the bot token in one 0600 file and the MTProto session and API values in two 0600 files, owned by the owner, outside the repository. `custody.inject` copies by descriptor into the matching role's `credential.raw` only after the credential-free probe passes. Neither guest ever sees the other role's disk. No value goes through argv, environment, logs or evidence.
6. Seal: both credential disks are read-only block devices to QEMU. The stage unit copies the role's fields to a tmpfs 0400 file owned by the consumer. Image digests are recorded before injection and are unchanged after.
7. Cleanup: `cleanup_profile` with the systemd witness and the owned-PID and cgroup witness. The credential disk is zeroized, read back, unlinked, and the role tree removed. Residue after an interruption blocks `startup_gate` until `owner_confirm_cleanup`.

## API contract for C2

- `provision.parse_identity_config`, `IdentityConfig.grant_fragments()`, `IdentityConfig.endpoint_pins()`.
- `provision.make_guest_port(admission, key, role_uids, deadline=..., monotonic=..., dial=...)` returns a `channel.GuestPort`.
- `cleanup.cleanup_profile(recovery, media, run=..., readback=..., process=...)` returns this record. Fields are only ever added:
  `{"version":1,"profile":run,"nonce":...,"status":"clean|uncertain","recovery_closed":bool,"reasons":[...],"roles":{role:{"unit_stopped","qemu_exited","connector_gone","credential_media","scratch"}}}`.
  The aggregate should require `status == "clean"` for all three profiles.
  `process[role]` is `{"role","unit","invocation","owned_pid_alive":false,"cgroup_procs":[],"connector_procs":[]}`.
- `cleanup.startup_gate(store, runtime_fd)` must run under the shared lock before `LockedStore.consume`. `vmhost` is C2's, so wiring it is open. `LockedStore.consume` itself is unchanged.
- `guest_main.serve(role, nonce, key, handler, source, sink)` serves `GuestDispatcher`. `AppAgent` and C2's client handler plug in as `handler`. `guest_main.main` returns 64 until the run-binding gate below is accepted.

## Native-only gates (not proven here)

- Real `systemctl show`, cgroup and BPF readbacks on the owner host, and the actual over-limit probe.
- Persistent MTProto stream and reconnect behaviour against the 60 s and 8 MiB connector caps.
- Real udev, sysusers and credential device behaviour inside the guest. QEMU, KVM and slirp restrictions.
- Real PostgreSQL permission readback and Unix socket ownership.
- Delivery of the per-run nonce and HMAC channel key into each guest. The accepted design does not define it, so `guest_main.main` fails closed. Adding a field to the credential disk would break the "bot token only" rule for the app guest. This needs a coordinator decision.
- tmpfs `noswap`, dumps and snapshot custody, and process-exit PID and cgroup witness production.
