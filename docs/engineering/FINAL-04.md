# M2 FINAL-04 · closure record

Historical. [M2 exit](M2-EXIT.md) is the current status and holds the current owner actions.

**HOLD · personal STOP · 26 December 2026.** Claude is the primary engineer. Codex did the focused reviews.

## Status

| Work | State |
| --- | --- |
| A. VM qualification | Grants rendered and unused. Restart WSL and rerun the calibration first. See the evening update. |
| B. Publication | Done. R `85a3a2c` is on `development/m2-personal-l2r`, with draft [PR #54](https://github.com/vasu1765/dincharya-ai/pull/54). |
| C. Level 3 | Upgrade session rehearsed and its plan rendered for approval. The L3 digest is rendered at the end of that session. |
| D. M3 | [Assignments](M3-ADHYAYAN-ASSIGNMENTS.md) are ready. Implementation is held until M2 is accepted. |

The [reconciliation](M2-REQUIREMENTS-RECONCILIATION.md) count is unchanged: 37 accepted, 19 deferred, 14 open.

## A. Clock diagnostic

**Native result** (probe claimed once, sealed media, normal date):

| vCPUs | Fast TSC calibration | Log clock | Boot |
| --- | --- | --- | --- |
| 2 | failed, HPET reference used | back 15,969 us, record 119 to 120 | 15.8 s |
| 1 | passed, using PIT | no reversal, normal phase completed | 18.2 s |

**Cause.** Linux stamps early log records from jiffies until it enables the TSC, then restarts that clock near zero.
If fast calibration fails, the switch comes late, after jiffies has advanced, and the log steps back. The pair is
`tsc: Detected` then `clocksource: tsc-early`, before a second CPU starts. So it is neither concurrent logging nor a
drifting guest clock. The four guest clocks agreed within the 2 s limit in both boots.

**One vCPU does not remove the cause.** With the PIT disabled under software emulation, the same 6.1.0-29 kernel
stepped back about 27.5 ms in 4 of 4 one-CPU boots and 4 of 4 two-CPU boots. Without that, one-CPU boots stayed clean
in 8 of 8 runs. The native one-CPU boot passed because its calibration passed. That is one sample.

**Decision.** The owner chose one vCPU with every acceptance check unchanged. Codex: ACCEPT. It is bound into both
digests and all five boots, and reuses the sealed media. Deadlines stay: 18.2 s against 420 s per phase and 900 s
overall. `scripts/vm-tsc-calibration.py` first compares the two topologies under KVM. It uses no sealed media, grant
or ledger, and it is not a failure rate for the sealed guest.

If one-vCPU calibration also fails there, do not spend the clock grant. The remaining choice would be the owner's:
accept exactly that one kernel transition pair in the log check, or use another host.

**The stopped cleanup.** The "QEMU process is running" refusal came from Claude's own unprivileged emulator tests,
which ended at 05:00:05 to 05:00:07 while the probe's readback ran at 05:00:06. No QEMU process or FINAL-02 unit
remained at 05:04. That readback therefore did not re-hash the sealed media, list the ledger or record the spent
marker. `renew-clock` now repeats all of those checks and records the marker only if the ledger holds exactly the two
spent clock grants and the probe. Codex: ACCEPT.

**Predicted digests** for `run-3`. The method reproduced both digests of the previous renewal. The packet that
`renew-clock` prints is authoritative.

- Clock, three boots: `c6df69a3129ca0320c6b2c44e4d63a7f5cd3ac293fda78ae56ee09f7f72f9121`
- Adhika, two boots: `b3ecfb480ef9c44adbe55b516cc67636d1e1fe72652e94f8de546b61a58532dd`

## B. Publication

**Authorization.** On 26 December the owner was asked about the [inspection](M2-L3-ATTENDED-APPROVAL-PACKET.md) and
the [publication request](FINAL-03.md#source-closeout-and-publication-request). The third option was "Authorize parked
inspection and the draft PR as scoped". The owner confirmed that choice in the FINAL-04 instruction. It covers R only.

Before the push, all 152 commits were scanned for credentials and for the bot and owner identifiers. None were found.
The closeout, manifest and 202 focused tests passed at R. The PR states that the reviews were local and that none was
submitted to #52.

## C. Parked inspection

Read-only, STOP present, nothing started.

| Item | Finding |
| --- | --- |
| Host | Preflight passes at R: source, daemon, three local images, STOP. |
| Containers | Database and relay stopped since 14 December, with the expected images and volumes. |
| Installed release | `b7bc839`. Its approval and launch custody expired on 18 December. |
| Installed schema | Through `e0035_09`, from the migration record. Every file matches R's bytes. |
| Missing | `e0036_00`, `e0036_01`, `e0037_00`. |
| Not observed | Live migration history, row state and ownership. They need the database started. |

**Defect.** `rehearse-release-migration.py` could only upgrade 0032 to e0035. Nothing could take the installed database
to R, so A0 to A8 could not have passed.

**Correction.** The tool has a second stage for those three pinned files, with the same capture, rehearsal, migration
and refusals. The new disposable case `L3-RELEASE-UPGRADE` passed in 239 s on PostgreSQL 17 with the real worker:
871 rows in 68 tables unchanged, a repeat migration refused, and a reminder delivered afterwards. Each file commits
separately, so a failure part way keeps STOP and restores from the captured archive.

**Successor candidate `6808465`** (local, not published). Codex: ACCEPT after one correction. The full offline suite ran
2,554 tests with no failure and 10 skipped. The closeout and the 327-entry manifest pass.

This changes the release, so R needs that successor before L3. The attended digest also needs a migrated database, a new
finite approval and new custody. It cannot be prepared honestly before those exist.

## Evening update, 26 December

**Release revision for the upgrade and Level 3: `419323661ffb9d4a2b7375233c35169bef496f1b`.** Clean checkout:
`~/dincharya-release-419323661ffb`. Later commits are documentation. PR #54 was moved to `3d7ac8b` as authorized;
this newer revision is local until the owner authorizes another push.

### VM grants

**Superseded by [FINAL-05](FINAL-05.md).** The clock grant is spent. Do not run the VM steps below.

The renewal succeeded and both rendered digests equal the predictions above. Both are unused and executable: five
one-CPU boots, run root `run-3`, unchanged limits, and a ledger of exactly the two spent clock grants and the probe.

- **Calibration without a result.** The script stopped because no "Fast TSC calibration" line was in the boot log. It
  then discarded that log, so why the line was missing cannot be established. It never reached the check that matters,
  the log-clock step. It now measures that step in every boot and keeps the logs. Codex: ACCEPT.
- **Is the single diagnostic enough?** It shows that one CPU can pass. It is one sample and the plans need five clean boots.
  Both earlier two-CPU boots with a record failed fast calibration, and a failed calibration reverses the log on one CPU too.
- **New host fault.** Since 07:30 UTC, after the laptop resumed, the WSL wall clock steps back about 1.2 s every 31 s.
  The qualification refuses a boot in which the host clock moves more than 2 s. The 05:00 probe recorded 0.0 s.
  Restart WSL before any grant is spent. The calibration script now reports this too.

### Upgrade and Level 3

- **Defect found.** The attended runner required the daily approval to end inside its window of at most six hours. The
  cutover and migration 0030 accept only seven days, so A5 would always have refused. The runner now accepts the
  seven-day approval, and a separate guard restores STOP when the attended window ends. Codex: ACCEPT.
- **One session, one digest.** [M2-UPGRADE-SESSION](M2-UPGRADE-SESSION.md) covers the backup, restore proofs, rehearsal, volume
  snapshot, migration, cutover, parking and rollback. Codex: ACCEPT after corrections to resume and rollback.
- **Rehearsed.** `L3-UPGRADE-SESSION` passed on PostgreSQL 17 with the pinned cutover image and the real worker: a
  migration that failed after its first file, an interrupted rollback, four interrupted cutovers including an
  expired one, a complete session, and one delivery under the renewed approval. `L3-DUPLICATE-WORKER` passed again.
- **Offline.** 2,566 tests, no failure, 10 skipped. Closeout, 327-entry manifest and the laptop preflight pass.
- **Why the runtime stopped on 12 December.** It exited two seconds after the journal scrub became 24 hours old, which is
  its designed limit. The session scrubs first. It also refuses if any delivery is uncertain.

## Owner actions

1. **Restart WSL** from Windows PowerShell with `wsl --shutdown`, then reopen the terminal and Docker Desktop.
2. **VM: withdrawn, see [FINAL-05](FINAL-05.md). Do not run this step.** Kept as a record:

   ```bash
   cd ~/dincharya-release-419323661ffb
   sudo -g kvm python3 -B scripts/vm-tsc-calibration.py
   ```

   Only if it prints `ONE CPU: CLEAN` and `HOST CLOCK: STEADY`:

   ```bash
   python3 -B scripts/vm-final02.py execute \
     --clock-grant c6df69a3129ca0320c6b2c44e4d63a7f5cd3ac293fda78ae56ee09f7f72f9121 \
     --adhika-grant b3ecfb480ef9c44adbe55b516cc67636d1e1fe72652e94f8de546b61a58532dd
   ```

3. **Upgrade session**, after approving plan `9c9503bc13c238e818da392f73956361eb5d9fcc76c878231928e60a676f4f2c`
   (valid until 29 December 08:07 UTC):

   ```bash
   cd ~/dincharya-release-419323661ffb
   V=~/venvs/m2-context-safe/bin/python
   P=~/dincharya-m2-session/upgrade-plan.json
   D=9c9503bc13c238e818da392f73956361eb5d9fcc76c878231928e60a676f4f2c
   $V -B scripts/upgrade-session.py run --plan $P --approve $D
   ```

   Only if the migration or its verification fails: the same command with `rollback` in place of `run`.
4. **Level 3**: render the plan with the command the session prints, then run it with the digest it shows.
5. **Exit decisions.** BL-10, BL-11, BL-12, OPS-03, OPS-06, the OD-19 waiver and the six M3 defaults.
