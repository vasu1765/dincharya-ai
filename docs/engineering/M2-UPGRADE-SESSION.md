# Personal database upgrade and Level 3 session

**The database upgrade is complete (26 December 2026). STOP stays.** What remains is the short
[code-only session](#code-only-session-bl-17) that installs the BL-17 journal correction, then Level 3.

## Completed upgrade

Revision `4193236`, plan `9c9503bc…`, all twelve steps, finished at 10:00 UTC. Checked afterwards from the live database and files.

| Item | Result |
| --- | --- |
| Migrations | `e0036_00`, `e0036_01`, `e0037_00`. 4,205 rows unchanged |
| Backup before | `ff5d3eef…`, restored and compared: 68 tables |
| Backup after | `6f768290…`, restored and compared: 69 tables |
| Snapshot | Volume `dincharya_personal_pg17_pre_419323661ffb`, kept. It can no longer be used for a rollback |
| Cutover | Operation `c61ae661…`, daily approval 26 December 10:10 UTC to 2 January 10:10 UTC |
| State | Parked, same authority epoch, no client session, no uncertain delivery, 28 pending slots |

Its Level 3 plan `f177a3f1…` was **never run and must not be**: A3 reboots the laptop, and that release can refuse its own journal
afterwards.

## Code-only session (BL-17)

`upgrade-session.py plan` now renders the code-only procedure: PREFLIGHT, START-DB, SCRUB, NEW-BACKUP, NEW-RESTORE, CUTOVER, PARK.
You type one word, `cutover`. There is no migration, rehearsal, snapshot or rollback. It refuses if any file under `database/`
differs from the installed release, or if the installed approval, launch file or migration record differs from the completed session.

- **Why another backup:** a cutover accepts only an archive that no earlier cutover used and whose history equals the database
  now. The first cutover added its own records, so `6f768290…` does not qualify. It takes seconds and changes no data.
- **If it stops before CUTOVER:** the installed release is unchanged. Run the same command again.
- **Proof:** the disposable case `L3-CODE-SESSION` runs the whole session, changes the journal's device number twice,
  interrupts the cutover and requires one delivery of a reminder that was pending. Only `cutover_*` tables change.

### Owner packet, 26 December

**Done.** The owner ran this plan on 26 December, 13:31 to 13:32 UTC. All seven steps passed. Do not run it again. See [M2 exit](M2-EXIT.md).

Release `902282c`, checkout `~/dincharya-release-902282c53126`, plan `~/dincharya-m2-session/release-plan.json`, which was valid
until 29 December 10:16 UTC. Approval digest `39d7e01aad1f062f6fd44958fd09ce6f5444f531ab05be3e29aea2801538412b`.

Verified: 2,581 offline tests, no failures, 10 skipped; `L3-CODE-SESSION` at this commit; Codex ACCEPT; preflight, database state,
recovery pins and all 565 journal entries checked read-only on the laptop. The only runtime module that changes is
`dincharya/segmented_journal.py`.

```bash
V=~/venvs/m2-context-safe/bin/python; cd ~/dincharya-release-902282c53126
$V -B scripts/with-recovery-key.py scripts/upgrade-session.py run --plan ~/dincharya-m2-session/release-plan.json \
  --approve 39d7e01aad1f062f6fd44958fd09ce6f5444f531ab05be3e29aea2801538412b
```

The Level 3 plan binds the launch file that this session writes, so its digest exists only afterwards:

```bash
W=~/.local/state/dincharya-personal/m2-release-902282c53126
$V -B scripts/l3test.py attended plan --config $W/l3-config.json --out $W/l3-plan.json --hours 6
$V -B scripts/with-recovery-key.py scripts/l3test.py attended run --plan $W/l3-plan.json --approve <printed digest>
```

## The migration session

`scripts/upgrade-session.py` runs the whole upgrade under one approved plan digest. It adds no release logic: it calls
the reviewed release tool and `daily-cutover.py` in order and keeps their refusals. It never removes STOP, never starts
the application or relay, and sends nothing to Telegram.

## Steps

| Step | What happens | Personal effect |
| --- | --- | --- |
| PREFLIGHT | Exact revision, manifest, closeout, daemon, images, STOP, container and volumes | None |
| START-DB | Starts the parked database. Requires e0035, no session, no uncertain delivery and the expected epoch | Database runs |
| SCRUB | Checks the whole authority journal | Its 24-hour scrub stamp is refreshed |
| BACKUP | `daily-backup.sh` archive, encrypted, with a capture | New ciphertext |
| BACKUP-RESTORE | Restores that archive into a networkless disposable PostgreSQL; rows, sequences and history must match | None |
| REHEARSE | Restores it again and applies the three migrations there; every existing row must be unchanged | None |
| SNAPSHOT | Clean stop, byte-verified copy of the volume, start | New volume, about 72 MB |
| MIGRATE | You type `migrate`. Applies `e0036_00`, `e0036_01`, `e0037_00` and verifies the result | **Schema changes** |
| NEW-BACKUP, NEW-RESTORE | Archive of the upgraded database, restored and compared | New ciphertext |
| CUTOVER | You type `cutover` after reading the window and digests. Journaled seven-day approval | **Release and journal change** |
| PARK | Release export, launch custody, compose environment, approval file and Level 3 configuration | Private files; the old approval is kept |

The recovery passphrase is asked for once per run and hidden. [The launcher](#backup-restore-stops-with-invalidtransition) supplies it from Windows.

## If something stops

| Where | What to do |
| --- | --- |
| Before MIGRATE | The data is unchanged. Run the same command again; finished steps are skipped. |
| MIGRATE | Never repeated. Inspect, then run `rollback` with the same plan and digest. |
| NEW-BACKUP, NEW-RESTORE | Run again, or roll back. |
| CUTOVER | Run again: it only completes an exact committed cutover. If it still refuses, keep STOP and follow [planned cutover](../M2_PLANNED_CUTOVER.md#interruptions). |
| PARK | Run again. |

**Rollback** checks the snapshot digest, keeps the current volume as `<snapshot>_failed`, copies the snapshot back,
requires the inventory and history to equal the backup capture, and stops the database. You type `rollback`.
It is refused once CUTOVER starts, because the journal has moved on and going back could repeat a delivery.
After that point recovery is forward only: keep STOP and inspect. The encrypted archives stay either way.

Delete the snapshot volume only after you accept Level 3. It holds the database unencrypted, like the live volume.

### SCRUB stops with AuthenticationError after a WSL restart

Seen on 26 December and repaired that day with `scripts/restamp-journal.py` (commit `8cc5ecd`). WSL gave the disk another device
number, which the signed journal manifest records. Revision `4193236` has this fault. The installed `902282c` recovers by
itself (BL-17), so the restart in Level 3 step A3 is expected.

### BACKUP-RESTORE stops with InvalidTransition

Seen on 26 December. The cause is `CMS decryption failed`: the typed passphrase was wrong. Nobody chose that passphrase. It is
a random value sealed to the owner's Windows account (DPAPI) when the key was made. Run the same approved plan through the
launcher, which supplies it without showing it. Any wrong guess is harmless: the step stops before a database is created.

```bash
R=~/dincharya-release-419323661ffb
cd ~/dincharya-personal && ~/venvs/m2-context-safe/bin/python -B scripts/with-recovery-key.py $R/scripts/upgrade-session.py run \
  --plan ~/dincharya-m2-session/upgrade-plan.json --approve 9c9503bc13c238e818da392f73956361eb5d9fcc76c878231928e60a676f4f2c
```

**Fallback.** A second recovery key exists in `~/.local/state/dincharya-personal/recovery-20261226`, with a backup taken at 09:45 UTC
that restored completely (68 tables, 4,205 rows, equal history). Its passphrase is in `~/dincharya-recovery-passphrase.txt`. Plan
`upgrade-plan-2.json`, digest `6c3b520cbaff4a5aa6ff1aebb99116a508f080a44e52f1d64f36e4cca698d85d`, runs the same upgrade with that key.
It is **not approved** and is needed only if Windows does not release the old value. All earlier keys and archives are kept.

## Level 3

The session writes the Level 3 configuration and prints the command that renders its plan. Render it after the session,
because the plan binds the new custody digest and starts its window. Then run A0 to A8 as described in
[L3-OPERATIONAL-ACCEPTANCE](L3-OPERATIONAL-ACCEPTANCE.md#attended-procedure-owner). Entering the printed digest is the approval.

- **A5 and the seven days.** The approval must be exactly seven days, the only length a cutover accepts, and open: it opens ten
  minutes after the cutover step. Level 3 itself has its own window of at most six hours. A5 needs 20 minutes left in
  both. An earlier plan text said that the daily window ends within the plan; that was wrong, the check was not.
- **Do Level 3 within 18 hours of the session.** The runtime refuses a journal whose full scrub is over 24 hours old. A0 now refuses
  before the reboot if that would happen inside the window. To scrub again, with STOP in place, from the release checkout:

  ```bash
  C=~/.local/state/dincharya-personal; J=$C/m2-stage1/replacement-0031
  ~/venvs/m2-context-safe/bin/python -B scripts/rehearse-release-migration.py scrub --container $(docker inspect -f '{{.Id}}' dincharya-personal-db-1) \
    --operator-root $C/operator --journal $J/journal-parent/authority --tip $J/tip --journal-custody $J/renewal-<revision>/launch-custody
  ```
- While STOP is off, the real bot also handles any other due reminder and any message sent to it. Reminders more than
  five minutes overdue are cancelled, not sent.
- The runner starts a small guard process
  that restores STOP at the end of the approved window, even if the terminal or runner dies.
- STOP is in place at the end. The remaining days are not used without a new decision from you.

The seven-day window does not close OPS-03 (03:30 maintenance) or OPS-06 (signed expiry). Those stay separate observations.
