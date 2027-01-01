# Personal checks and upgrades

**M1–M6 accepted.** The owner confirmed all seven M5 checks and all six M6 checks, including real sleep, missed reminders,
an offline command and recovery from an internet outage. Backup, restore, rehearsal, migration and cutover passed.
Keep the [M3–M4 evidence](../DECISIONS.md#d35) and [M5–M6 evidence](../DECISIONS.md#d36) closed.

## Starting point

On WSL the complete copy is `~/dincharya-upgrade-guide/docs/engineering/PERSONAL-UPGRADES.md`. Open the guide there.
Run each release command in its own detached release directory. The first block below verifies M7 while the installed bot runs.

M6 `95a539772795` is installed at e0041. M7 Arogya is next. Wait for each personal acceptance before the following release.
M7 through M9 are prepared in detached release folders, all verified clean with the release manifest check.
Use one folder per release. Avoid 02:45–04:15 IST, imminent reminders and a test or maintenance session.
Allow about fifteen minutes per transition, plus the normal wait for the new approval.

## One release per installation

Use the target directory, detached revision and owner-operated tool for that release.
The candidate manifests passed on clean WSL checkouts. Each remaining step includes its own
rehearsal, snapshot and restore check. Keep Drive copying off by default.

| Next | Installed → target | Revision and folder suffix | Owner checks after enabling |
| --- | --- | --- | --- |
| [M7](M7-RELEASE.md#2-personal-acceptance) | M6 e0041 → e0042_00 | `47d016d37d71` | Seven checks. Compare schedules, verify routines are off, enable, track an existing schedule, check Done, typed minutes and Undo, then the next morning’s line. |

## One report per release

Use the numbered checks in the linked tables above. Keep the schedule comparison and status together after each installation.
Each line below is enough for all the linked steps if everything passed. Otherwise give the release and failed numbers only.

| Release | Combine these actions | Report |
| --- | --- | --- |
| M7 | Use one existing routine for the preview, Done, typed time and Undo. Finish on the next morning with the routine line. | `M7 1–7 PASS` |

Keep the bot in ordinary use between releases.
Account connection, external uploads and transferring private exports remain separate decisions.

## Single attended procedure

**Owner only.** Replace REV with one suffix from the table. From the normal WSL environment, first check the target without stopping operation.

```bash
REV=47d016d37d71
P=~/venvs/m2-context-safe/bin/python
cd ~/dincharya-release-"$REV" &&
  test "$(git rev-parse HEAD | cut -c1-12)" = "$REV" &&
  test -z "$(git status --porcelain)" &&
  "$P" -B scripts/regenerate-release-manifest.py --check
```

The owner runs each step. Use the target release folder's tools throughout. Type `upgrade` at the upgrade prompt. Wait for
`Upgrade complete. STOP is in place.` Enable only on success. Type `enable` at that prompt.
The new approval opens within ten minutes. If any stage stops, use the recovery section below and leave the next stage alone.

```bash
"$P" -B scripts/personal-operate.py disable &&
  "$P" -B scripts/upgrade-session.py upgrade &&
  "$P" -B scripts/personal-operate.py enable
```

The enable command prints status. Check the running state after the approval opens, STOP absent, expected release and next expiry. Use this folder's tools from then on.
For an ordinary interruption, rerun `upgrade` from the same directory. A failed or interrupted migration needs the [owner recovery procedure](M3-RELEASE.md#1-upgrade-about-ten-minutes).
Rollback is possible only before cutover and before further use. Keep the original volumes. After cutover, repair forward.

## Later installations after acceptance of the preceding release

M8 `dfbf65a214d6` is installed. Next: `REV=dbb797597c4b` (M8 corrective release 1), then after M8 is accepted `REV=b106130f3860` for M9. Do not use the older M9 `febc954a045f`. Both detached checkouts match the exact source trees qualified on WSL. Use the same commands above,
against the clean detached target. Check the current schema first. A draft branch head is not an installation pin.

- [M8 after M7](M8-RELEASE.md): e0042 → e0043_00. Check a single scheduled bill, payment, Undo, total and disable. Report `M8 1–5 PASS` if all five checks pass.
- [M9 after M8](M9-CHINTAN.md): e0043 → e0044_00. Keep the bill total and morning message. Add two questions, confirm the time,
  try one answer twice, check counts and switch off. Keep writing out of chat. Report `M9 1–5 PASS` if all five checks pass.

## Why sequential

Each target expects precisely the preceding schema. The M7 procedure applies only e0042_00, M8 applies e0043_00 and M9 applies e0044_00.
Each step captures a backup, rehearses the change on a restore, compares the prior rows, verifies the upgraded backup and tests the new features.
Use one owner report per release. Keep the [historical M5](M5-RELEASE.md) and [M6](M6-RELEASE.md) checks as evidence.
