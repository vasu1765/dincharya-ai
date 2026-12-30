# Personal checks and upgrades

**Owner acceptance recorded.** Both [M3](M3-RELEASE.md) Sanskrit previews passed, guided and single-line.
The [M4](M4-RELEASE.md) request in the owner's own words also passed. The owner confirmed all required maintenance, restore and functional checks.
These gates are closed. [D35](../DECISIONS.md#d35) authorizes preparation in order.

## Starting point

On WSL the complete copy is `~/dincharya-upgrade-guide/docs/engineering/PERSONAL-UPGRADES.md`. Open the guide there.
Run each release command in its own detached release directory. The first block below verifies M5 while the installed bot runs.

M4 is the installed release. The pinned schemas below cannot be skipped. M5 is next.
M5 through M9 are prepared in detached release folders, all verified clean with the release manifest check.
Use one folder per release. Avoid 02:45–04:15 IST, imminent reminders and a test or maintenance session.
Allow about fifteen minutes per transition, plus the normal wait for the new approval.

## One release per installation

Use the target directory, detached revision and owner-operated tool for that release.
All five release manifests passed on clean WSL checkouts. The personal database still needs each
built-in rehearsal, snapshot and restore check. Keep Drive copying off by default.

| Next | Installed → target | Revision and folder suffix | Owner checks after enabling |
| --- | --- | --- | --- |
| [M5](M5-RELEASE.md#2-personal-acceptance) | M4 e0039 → e0040_00 | `e63985edc0f0` | Seven checks. Compare today and rules, inspect health, press **Later 10 min** on one water reminder, press Done, confirm the morning time and verify the private export. |
| [M6](M6-RELEASE.md#2-personal-acceptance) | M5 e0040 → e0041_00 | `95a539772795` | Six checks. Compare schedules and health. Combine sleep, missed reminder and a message during sleep in one interval. Separately verify a short outage, ten-date preview and sunrise answer. |
| [M7](M7-RELEASE.md#2-personal-acceptance) | M6 e0041 → e0042_00 | `47d016d37d71` | Seven checks. Compare schedules, verify routines are off, enable, track an existing schedule, check Done, typed minutes and Undo, then the next morning’s line. |

## One report per release

Use the numbered checks in the linked tables above. Keep the schedule comparison and status together after each installation.
Each line below is enough for all the linked steps if everything passed. Otherwise give the release and failed numbers only.

| Release | Combine these actions | Report |
| --- | --- | --- |
| M5 | Use one water reminder for delivery, **Later 10 min** and **Done**. Enable the morning message once. Export to a fresh private directory and compare counts. | `M5 1–7 PASS` |
| M6 | Use one sleep interval for the late reminder and stale request. Keep the short internet outage separate. Reject the ten-date preview. Check the sunrise answer. | `M6 1–6 PASS` |
| M7 | Use one existing routine for the preview, Done, typed time and Undo. Finish on the next morning with the routine line. | `M7 1–7 PASS` |

If an M5 send is unsettled, resolve it before upgrading to M6. Keep the bot in ordinary use between releases.
Account connection, external uploads and transferring private exports remain separate decisions.

## Single attended procedure

**Owner only.** Replace REV with one suffix from the table. From the normal WSL environment, first check the target without stopping operation.

```bash
REV=e63985edc0f0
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

**M5 only.** In the M5 target directory above, choose a new folder for the readable export. Keep the contents private.

```bash
"$P" -B scripts/personal-export.py "$HOME/dincharya-export-$REV"
```

## Later installations after acceptance of the preceding release

Use REV=`dfbf65a214d6` for M8 and REV=`febc954a045f` for M9. Both detached checkouts match the exact source trees qualified on WSL. Use the same commands above,
against the clean detached target. Check the current schema first. A draft branch head is not an installation pin.

- [M8 after M7](M8-RELEASE.md): e0042 → e0043_00. Check a single scheduled bill, payment, Undo, total and disable. Report `M8 1–5 PASS` if all five checks pass.
- [M9 after M8](M9-CHINTAN.md): e0043 → e0044_00. Keep the bill total and morning message. Add two questions, confirm the time,
  try one answer twice, check counts and switch off. Keep writing out of chat. Report `M9 1–5 PASS` if all five checks pass.

## Why sequential

A single installation could save two cutovers and two opening waits of roughly ten minutes each.
The three versions of `scripts/upgrade-session.py` select exactly one stage each (4, 5 and 6 respectively) from
`scripts/rehearse-release-migration.py`. Each stage expects the preceding schema. Each session rehearses on a restored backup,
compares existing rows, snapshots the current database, applies its own pinned file and verifies the upgraded backup before cutover.
The M7 executable alone starts with e0041. A direct M4 → M7 command cannot run e0040 and e0041.

Combining would need a new resumable upgrade path, evidence of rollback at each intermediate failure and the three sets of personal checks.
A single final run could hide M5 delivery failures behind M6 recovery and would lose the opportunity to use each release before the next.
Keep the three rehearsed paths. The M8 and M9 drafts likewise start at e0042 and e0043 respectively. Save time by preparing the next checkout and checking its manifest while the current release runs.
