# L2R-VM offline engineering handoff

**NOT EXECUTED.** Branch `development/m2-l2r-vm`, base `971b1bc`. The Profile B
entry point exits 65 before handling an approval selector. Coordinator
integration, independent review and exact owner authorization remain pending.

**Template SHA-256**
`06e523643b8f179e56a4c571edc843b9a7f57a8eaf552f355675774f0541a5b6`

The digest covers the canonical unbound service and argv templates, Profile B
limits and shared lock path. `template_digest(pins)` derives a distinct digest
for the exact rendered role addresses. The manifest SHA-256 for this delta
before Oracle integration is
`752b5c697f4036b46d91b2811a4a12d86cfc88afb55982db53211ae4565c4d2a`.
Only its `environment` field changed here. Preserve the 24 cases when
combining the two workstreams.

| Finding | Disposition | Offline evidence or residual gate |
| --- | --- | --- |
| F2 and VM review Blocker 1, owner authority and one-shot activation | CLOSED offline | `test_exact_record_one_shot_selector_and_shared_lock`, `test_wrong_grants_fail_before_artifact_verification`, `test_admission_rejects_symlink_and_unstable_owner_record`, `test_manifest_budget_and_unconditional_cli_fence`. Exact owner record, expiry, artifact binding, exclusive consumption, nonce, and expected systemd invocation identity. |
| F2/Blocker 1, owner principal and cross-profile deployment | RESIDUAL | Profile A's external launcher has no adopted lock implementation at this revision. Require proven contention on `/var/lib/dincharya-uat-vm/vm-profile.lock`, recovery fencing across both launchers and an owner-controlled principal separate from agent sudo/Docker/WSL authority. Missing preconditions refuse probe qualification. |
| Item 1, execution identity | CLOSED offline | `test_verified_export_and_image_readback_bind_exact_bytes`, `test_overlay_refuses_external_storage_and_changed_backing`. Git commit/tree check, immutable export snapshot, raw image hash, independent filesystem readback contract and read-only guest mount check. |
| Item 1, actual mount/boot | RESIDUAL | Supply the trusted ext4 builder/readback, pinned bootstrap and guest checks under native review. Exact input media, mount and services must pass live readback before any Telegram use. |
| F3, VM Blocker 2, role-specific egress | CLOSED offline | `test_canonical_qemu_per_role_and_one_connector`, `test_template_binds_static_units_and_role_ips`, `test_connector_dials_only_numeric_pin_and_caps_both_directions`, `test_boundary_probes_require_effective_filters_and_distinct_streams`. Distinct role UIDs, one slirp cmd forward per role, IPv4-only numeric relay on TCP 443 and no network chardev backend. |
| F3/F5 and VM review KVM feasibility, actual boundary | RESIDUAL | No WSL2 KVM boot, actual slirp behavior, effective BPF program attachment, combined memory load or denial of inherited and reachable sockets has been witnessed. Systemd's IP filter is address-based. The role-unit probe also has to demonstrate Unix socket isolation, including abstract sockets. Credential loading requires fresh scoped probe proof and the CLI remains fenced. |
| F5 and VM review High 4, credential custody | CLOSED offline | `test_credentials_open_only_after_probes_and_exact_role_storage`, `test_orchestrator_probe_failure_prevents_credential_access_and_live_boot`. Deferred descriptors, role field allowlists, exclusive staged disk, redaction and required no-swap/no-dump/no-snapshot checks. |
| F5/High 4, runtime custody | RESIDUAL | The installed descriptor loader, per-role key bootstrap and guest disk readers still require review. Verify tmpfs by descriptor, no swap and no dumps across WSL/host and guest, distinct role access, and stopped probe guests before credentials. Missing attestations block custody. |
| F11 and VM review High 4, cleanup ownership | CLOSED offline | `test_cleanup_requires_both_qemu_and_connector_exit_and_fences_later_runs`, `test_role_directory_replacement_and_symlink_media_fail_closed`, `test_orchestrator_orders_probe_custody_live_drive_and_teardown`. Exclusive persistent records, fd-relative media handling and a full two-role shutdown precondition. |
| F11, systemd teardown and interrupted startup | RESIDUAL | Native readback must corroborate no queued restart, recursive descendants or media handles for either recorded invocation. An incomplete invocation or cleanup record fences later runs and needs attended recovery. |
| F9 and VM review Blocker 5, unknown delivery mechanics | CLOSED offline | `test_kill_after_exact_handoff_recover_same_db_and_observe_from_verified_kill`, `test_wrong_lease_or_completed_settlement_never_kills`, `test_unverified_process_death_or_database_replacement_fences_recovery`. Authenticated app control models a handoff and settlement barrier, exact worker kill, unchanged DB, live client cursor and grant-bound quarantine. |
| F9, native fault execution and delivery proof | RESIDUAL | The guest must supply the actual worker process-generation check, atomic settlement barrier and same-DB recovery. Late-reply and pre-send fault hooks require integration. The Oracle owns attempt correlation and the full post-recovery no-resend proof. The VM model requires a verified kill before starting observation and explicit Oracle confirmation before marking observation complete. |
| F7 and VM clock review, monotonic budgets | CLOSED offline | `test_manifest_budget_and_unconditional_cli_fence`, `test_guest_clock_skew_or_host_suspend_is_inconclusive`, `test_channel_rejects_bad_mac_invalid_json_oversized_frames_and_late_result`. The 960-second expiry observation fits Profile B's finite main budget. Guest UTC differences or host clock/suspend divergence fail closed. |
| Shared control transport | CLOSED offline | `test_channel_authenticates_both_directions_and_validates_schema`, `test_channel_rejects_replay_role_direction_and_command_substitution`, `test_channel_rejects_bad_mac_invalid_json_oversized_frames_and_late_result`. GuestPort authenticates role, direction, nonce and sequence and takes an injectable Oracle validator. |
| Package D helper bootstrap and sudoers Blocker | CLOSED by design | `test_template_binds_static_units_and_role_ips`, `test_manifest_budget_and_unconditional_cli_fence`. Profile B has its own static topology and entry fence. D's live, host, helper and runbook files are preserved. |

The [Profile B runbook](../../../tools/uat/isolated/NATIVE-TELEGRAM-VM.md) has
the owner provisioning sequence, grant shape and adapter responsibilities.
The offline journey only takes injected adapters. In particular, it does not
construct a systemd launcher, shell out to an image builder, execute guest
commands or claim a native Level 2 result.

## Validation

- The requested interpreter passed all 22 tests in `test_uat_l2r_vm.py` using
  transport and native-boundary fakes. The coordinator will re-run the full
  suite outside the socket-restricted sandbox.
- The explicit safe-source scan and diff whitespace checks passed. The
  historical Package B files and the Package D execution fence were preserved.
- No commits, systemd activation, Docker, PostgreSQL, QEMU, network contact,
  privilege escalation, installations or clock changes took place.
