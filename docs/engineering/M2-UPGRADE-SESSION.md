# Personal database upgrade and Level 3 session

**Prepared, not executed. STOP stays.** The live approval digests are in [FINAL-04](FINAL-04.md#owner-actions).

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

The recovery passphrase is asked for once per run, hidden, and never stored.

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

## Level 3

The session writes the Level 3 configuration and prints the command that renders its plan. Render it after the session,
because the plan binds the new custody digest and starts its window. Then run A0 to A8 as described in
[L3-OPERATIONAL-ACCEPTANCE](L3-OPERATIONAL-ACCEPTANCE.md#attended-procedure-owner). Entering the printed digest is the approval.

- A5 waits for the approval to open, ten minutes after the cutover step begins.
- While STOP is off, the real bot also handles any other due reminder and any message sent to it. Reminders more than
  five minutes overdue are cancelled, not sent.
- The approval lasts seven days, the only length a cutover accepts. The runner therefore starts a small guard process
  that restores STOP at the end of the approved window, even if the terminal or runner dies.
- STOP is in place at the end. The remaining days are not used without a new decision from you.

The seven-day window does not close OPS-03 (03:30 maintenance) or OPS-06 (signed expiry). Those stay separate observations.
