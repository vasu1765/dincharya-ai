# TEST-INFRA-COMPLETION-02 — consolidated independent review brief (Codex)

This is the one consolidated cross-provider review for this cycle. It is the
remaining authorized HYBRID-03 remediation cycle. Earlier package budgets are
not reset.

Review the exact ranges below. Do not rely on the reported test counts: rerun
the deterministic commands. Report findings per package, ranked by severity,
each with a concrete counterexample.

| Package | Branch | Range (base..head) | Record |
| --- | --- | --- | --- |
| HYBRID-04 (Track A) | `development/m2-vm-bootstrap-01` | `13238f5..fb3e2c7` | `docs/engineering/HYBRID-04.md` |
| TEST-INFRA-02-VM (Track B) | same branch, merged at `d686976` | `13238f5..194b0f1` | `docs/engineering/TEST-INFRA-02-VM.md` |
| L2R provisioning (C1) | `development/m2-tic02-l2r-provision` | `39e26aba..3097c7f` | `docs/engineering/TEST-INFRA-02-L2R-PROVISIONING.md` |
| L2R fault and acceptance (C2) | `development/m2-tic02-l2r-fault` | `39e26aba..c40a0a3` | `docs/engineering/TEST-INFRA-02-L2R-ACCEPTANCE.md` |
| L2R integration | `development/m2-tic02-l2r-integration` | `39e26aba..5bd121a` (merges C1 and C2, then I-1..I-4) | `docs/engineering/TEST-INFRA-02-L2R-INTEGRATION.md` |
| L2R native adapter | `development/m2-tic02-l2r-native` | `5bd121a..eb16c24` | `docs/engineering/L2R-NATIVE-ADAPTER-01.md` |
| LUNAR-SUCCESSOR-01 | `development/m2-lunar-successor-01` | `1993a7b..2a7d77d` | `docs/evidence/l1l2/LUNAR-SUCCESSOR-01.md` |
| WORKER-RECOVERY-OFFLINE-01 | `development/m2-worker-recovery-01` | `1993a7b..659402e` | `docs/evidence/l1l2/WORKER-RECOVERY-OFFLINE-01.md` |

## Deterministic verification (offline; no services, network or inference)

```bash
V=$HOME/venvs/m2-context-safe/bin/python
# hybrid and VM branch
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest tests.test_hybrid_launchers tests.test_hybrid_coordinator tests.test_hybrid_owner_qualification   # 98
PYTHONDONTWRITEBYTECODE=1 $V -B -m unittest discover -s tests -p 'test_uat_vm*.py'          # 106
PYTHONDONTWRITEBYTECODE=1 $V -B -m unittest discover -s tests -p 'test_uat_timeshift.py'    # 21
# L2R integration branch
PYTHONDONTWRITEBYTECODE=1 $V -B -m unittest discover -s tests -p 'test_uat_l2r*.py'         # 178
PYTHONDONTWRITEBYTECODE=1 $V -B -m unittest discover -s tests -p 'test_uat_isolated_telegram*.py'  # 128
# lunar successor branch
PYTHONDONTWRITEBYTECODE=1 $V -B -m unittest discover -s tests -p 'test_uat_lunar_functional.py'    # 16
# worker branch
PYTHONDONTWRITEBYTECODE=1 $V -B -m unittest discover -s tests -p 'test_uat_native_worker.py'       # 29
PYTHONDONTWRITEBYTECODE=1 $V -B -m unittest discover -s tests -p 'test_reminder_worker.py'         # 14
```

The real-bubblewrap tests in `test_hybrid_launchers` are skipped where
unprivileged bubblewrap is unavailable. Record whether they ran.

## Focus questions

**HYBRID-04**
1. H03-01: is the stated limitation exact and complete? Can any path let an API
   key, an `apiKeyHelper`, a provider or base URL, or the ordinary CLI homes
   reach either CLI? Is denying the reviewer access to `/run/hybrid-auth`
   sufficient given its read-only, networkless boundary?
2. H03-02: can a launcher, module, policy, interpreter, bubblewrap or CLI file
   change between `binding` and use without the fingerprint changing? Consider
   ctime, hard links, bind-mount aliasing and `__pycache__`. Is any bind source
   non-canonical, or do any targets overlap?
3. H03-03: can a sandbox process escape membership through namespace ancestry,
   undumpable state, uid mapping or `/proc` races? Does every inspection
   failure fail closed?
4. H03-04: does any coordinator Git invocation still read worktree, base or
   global attributes, configuration, replacement objects or submodules, or
   execute a program?
5. H03-05: can a candidate make `complete` true without running the declared
   cases? The in-process forging limit is stated; judge whether it is
   acceptable given review of the diff.
6. H03-10: check parser strictness, the concurrency, idle and byte bounds, and
   whether `close()` leaves no thread or socket behind.

**TEST-INFRA-02-VM**
1. H03-06: can a failed, killed or partial journey leave evidence that
   `read_sealed_evidence` accepts?
2. H03-07: can a runtime or dependency file change, or an unpinned library
   load, without the inventory detecting it? The stated exclusions are
   `ld.so.cache`, `dlopen` and out-of-root hard links.
3. H03-08: check TSC and monotonic validity, the 2 s agreement, and mandatory
   complete kernel logs. Is any warning suppressed?
4. H03-09: check exact image binding, a fresh overlay only, safe argv, and
   retention of media on an unconfirmed exit.
5. Installer: is residual removal confined to the exact cluster? Do readback
   and rollback preserve the original image?

**L2R (C1, C2, integration and native adapter)**
1. Credential separation: does either guest or the host ever see the other
   role's credential, or any value on argv or in the environment? Does the run
   binding (I-1) leak the run key, or let one role forge the other's frames?
2. Fault window: is the kill strictly after transport acknowledgement and
   before durable settlement? Is recovery on the same cluster? Is there no
   resend, with uncertain outcomes quarantined?
3. Aggregate: can any missing, reordered, duplicated or unverified element
   (including the I-3 cleanup witnesses) produce PASS? Can an offline or mock
   run ever be labelled live?
4. Manifest v5 (I-2): confirm the rename is the only semantic change and that
   no rule title contains another case's match fragment.
5. Confirm the C1 mapping of Codex O-1 to adapter wiring and O-3 to the
   journal marker against the original O-series findings.
6. Native adapter: does the exit-65 fence hold? Is every native step
   fail-closed with media retained?
7. Native adapter G-1 (disclosed, held fail-closed). The typed app-guest
   schema has no stop or secret-removal witness. `_GuestStack.stop()` therefore
   reports `secrets: unverified` and teardown `uncertain`, so `e2e.cleanup_ok`
   keeps every native run INCOMPLETE. Proposed resolution, for review before
   any change: in the VM profile, take `secrets: removed` and teardown `clean`
   only from the host `cleanup_profile` record after the credential media are
   zeroized, and wire `ops.cleanup_record` into the journey after
   `recovery.finish`. That is part of the single fence-lifting change. Accept
   or reject the evidence substitution.
8. Native adapter design choices to judge:
   - role units start with `systemctl start` on the installed templates, not
     `systemd-run`;
   - the host hands the validated QEMU argv to the supervisor through a
     private `control/launch.json`;
   - the supervisor (`LAUNCHER --role`), its `--probe`, `--attest-storage`
     and `--database-id` modes, and the native `guest_adapters` module do not
     exist yet.

**LUNAR-SUCCESSOR-01**
1. Independently qualify the regenerated overlap profile. The author's
   `compare_overlap.py` does not count as independent.
2. Check the window [2026-12-21, 2027-01-03) IST: no ambiguous fixed date,
   and the guard and horizon unchanged.
3. Check the separation of historical artifact expectations (20 Dec retained)
   from future materialization.
4. Check that the conflict partner on 2027-01-03 14:30 equals `spec.start`.
5. Verify the pair preview "1 withheld" count against the migration SQL.
6. Check the new hashes, bindings and approval digest. `overlap_review` is an
   explicit PENDING placeholder.

**WORKER-RECOVERY-OFFLINE-01**
1. Is the SQL model in the fake faithful to migrations 0017, 0021 and 0023,
   with the source-text pins sufficient?
2. Is the OD-27 reconciliation accurate: no G4-retry, G5 or G6 records?
3. Accept or reject each of the four product gaps as an owner or Director
   decision.

## Output

For each package, give: findings, then a verdict of ACCEPT or CHANGES
REQUIRED. Report reproduced test counts, and whether the real-bubblewrap tests
ran.
