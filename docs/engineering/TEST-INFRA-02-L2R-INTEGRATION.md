# TEST-INFRA-02 L2R integration (TEST-INFRA-COMPLETION-02, Track C)

## Branch and history

The integration branch is `development/m2-tic02-l2r-integration`. It starts
from the PR #53 head `39e26aba` and merges, without rewriting either:

- C1 provisioning, `3097c7f`, documented in [TEST-INFRA-02-L2R-PROVISIONING](TEST-INFRA-02-L2R-PROVISIONING.md);
- C2 fault and acceptance, `c40a0a3`, documented in [TEST-INFRA-02-L2R-ACCEPTANCE](TEST-INFRA-02-L2R-ACCEPTANCE.md).

The remote PR #53 history, the cycle-1 record and earlier review evidence are
unchanged. Nothing was pushed.

State: **source-complete (logic only)**. It has not been independently
reviewed, environment-qualified or native-accepted. Every aggregate built
offline returns `LOGIC-ONLY-NOT-LEVEL2`.

## Integration findings resolved here

| # | Finding (source) | Resolution | Tests |
| --- | --- | --- | --- |
| I-1 | No reviewed path delivered the per-run nonce and HMAC channel key into a guest, so `guest_main.main` returned 64 (C1 blocker) | See "Run-binding delivery" below | `tests/test_uat_l2r_run_binding.py` (`RunBinding.*`) |
| I-2 | Manifest v4 `L2-CIVIL-MONTHLY-APPROVE` titled its rule `rent review {tag}`, which contains the `L2-MODIFY-CANCEL` match fragment `review {tag}`. The rules page offered two matching controls, so the case failed closed (C2) | Manifest **v5** renames the monthly rule `rent {tag}`, in both the step text and `title_contains`. The C2 harness substitution is removed and the harness uses the approved manifest unmodified | `Harness24.test_manifest_v5_has_no_ambiguous_rule_match_fragment` checks every `match` fragment against every other case's rule title, and `L2-MODIFY-CANCEL` reaches FAKE-PASS on the real manifest |
| I-3 | The aggregate accepted the store cleanup records `{opening, units, closed, readback}` without C1's process, connector, media and scratch witnesses | `verify_cleanup` also requires C1's `cleanup_profile` record under `profile`. The record must have status `clean`, the recovery closed and no reasons. For every role the unit must be stopped, QEMU exited, the connector gone, the credential media `zeroized-removed` or `absent` and scratch `removed`. The nonce must equal the opening | `Aggregate.test_missing_or_unverified_cleanup_fails_every_profile` (5 new negatives) |
| I-4 | C1's `startup_gate` (interrupted-run residue) was not wired before admission | `admission.admit(store, runtime_fd, …)` runs `startup_gate` under the shared lock, then `consume`. Orphan runtime directories, unresolved recovery state or unknown entries block admission, and the one-shot record stays pending | `StartupGate.*` |

### Run-binding delivery (I-1)

The host creates `runtime/<nonce>/<role>/control/binding.json` exclusively,
with mode 0600, using `guest_main.write_binding`. The file holds:

- the role;
- the nonce;
- `role_key(secret, nonce, role)`, the **role-derived** key, never the run
  secret.

As a result, neither guest can authenticate frames for the other role.

Delivery path:

- QEMU receives exactly one
  `-fw_cfg name=opt/io.systemd.credentials/dincharya-l2r-binding,file=<that path>`.
  The value never appears on argv or in the environment, and
  `provision.assert_host_clean(argv)` passes.
- systemd 252 or later imports fw_cfg credentials under that prefix.
- The guest agent unit carries `LoadCredential=dincharya-l2r-binding`.
- `guest_main.main(["serve", "--role", R])` reads it from `$CREDENTIALS_DIRECTORY`.
  It must be a private regular file of at most 512 bytes with exactly the fields
  version 1, the same role, a 32-hex nonce and a 64-hex key. The agent then
  serves the virtio port with `serve_bound`.

Exit codes and teardown:

| Exit | Condition |
| --- | --- |
| 64 | wrong usage |
| 65 | absent, malformed or wrong-role binding |
| 69 | native handler adapters not installed (unchanged native gate) |

The zeroization plan now also overwrites and unlinks the run-binding file after
QEMU and the connector have exited.

The binding is separate from the Telegram credential disk, so the rule that the
app guest receives only the bot token is unchanged.

## Interface notes and open mapping

- C1 mapped Codex O-1 to adapter wiring and O-3 to the journal marker. That
  mapping is **provisional**. The consolidated cross-provider review must confirm
  it against the original O-series text.
- The native adapter must:
  - subclass `vmhost.NativeOps`;
  - provide `database_id(admission)`;
  - implement the guest `TransportWitness`, `WorkerProcess`, `Cluster`,
    `Reservations` and `Fencer`;
  - wire `AppAgent(worker=WorkerFaultController, reader=HandoffStatusReader)`.

  No such adapter exists. The `vmhost.main` exit-65 fence is unchanged.

## Tests (offline)

```
V=$HOME/venvs/m2-context-safe/bin/python
PYTHONDONTWRITEBYTECODE=1 $V -B -m unittest discover -s tests -p 'test_uat_l2r*.py'                 # 184 OK
PYTHONDONTWRITEBYTECODE=1 $V -B -m unittest discover -s tests -p 'test_uat_isolated_telegram*.py'   # 128 OK
```

## Native-only remainder (unchanged from C1/C2, plus I-1)

- **Run binding:** systemd fw_cfg credential import in the sealed guest image,
  checked by readback of `$CREDENTIALS_DIRECTORY` permissions.
- **Native adapters:** the transport wrapper, process controller and recovery
  launcher.
- **Telethon:** timing and message-id domains, and reconnects under the
  connector caps.
- **Database:** real PostgreSQL 17 permissions and the read-only evidence
  identity.
- **Host boundary:** real systemd, cgroup and BPF readback, and the over-limit
  probe.
- **Guest device handling:** udev, sysusers and credential-device behaviour in
  the guest.
- **Custody and storage:** tmpfs noswap, journal-tip custody and exact owner
  grants.
- **Review:** cross-provider review.
