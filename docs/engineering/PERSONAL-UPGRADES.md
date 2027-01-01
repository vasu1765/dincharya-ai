# Personal checks and upgrades, 29 December 2026

M4 was running at the last recorded check. The [seven decisions](../PERSONAL_ROADMAP.md) are settled. The owner can report all three outstanding Telegram results together.

## Three results still needed

- **M3, guided.** Send `/learn Sanskrit`, then `31st December 2028`, `beginner`, `4 hours a week.` as separate answers.
- **M3, one message.** Send `/learn Sanskrit by 31 December 2028, beginner, 4 hours a week.` including the full stop.
  Both previews should say **31 Dec 2028**, beginner and four hours per week. Choose **Don't save** on each. If Sanskrit already exists, use earlier observations if available.
  The duplicate title check runs before the preview. Keep the existing goal. A duplicate warning alone leaves that parser check open.
- **M4, step 14.** Send one ordinary request in your own words. Expect the intended answer, preview or a sensible clarification. Reject any preview.
  Report whether each worked. If one failed, a fictional version reproducing the problem is enough for a regression test.

[M3](M3-RELEASE.md) has the successful operational report, learning journey and restore check. [M4](M4-RELEASE.md) has ten core Telegram checks.
Commit `d495bac` on `development/m4-01` records maintenance on 29 December at 03:30 IST, bot running, STOP absent and weekly restore passed on 28 December.
The combined branch carries this record forward. Close each release only after the corresponding owner report.

## One release per installation

Allow about 15 minutes for each attended upgrade, outside 02:45–04:15 IST and clear of upcoming reminders and engineering test runs.
The owner authorizes and runs each one after the preceding release passes personal checks. Use the exact release directory.
M5 has a prepared folder. M6 and M7 need a clean detached checkout at the named revision when due.

| Next | Installed → target | Revision and folder suffix | Owner checks after enabling |
| --- | --- | --- | --- |
| [M5](M5-RELEASE.md#2-personal-acceptance) | M4 e0039 → e0040_00 | `e63985edc0f0` | Seven checks. Compare today and rules, inspect health, defer a water reminder once by ten minutes, press Done, confirm the morning time and verify the private export. |
| [M6](M6-RELEASE.md#2-personal-acceptance) | M5 e0040 → e0041_00 | `95a539772795` | Six checks. Compare schedules and health. Combine sleep, missed reminder and a message during sleep in one interval. Separately verify a short outage, ten-date preview and sunrise answer. |
| [M7](M7-RELEASE.md#2-personal-acceptance) | M6 e0041 → e0042_00 | `47d016d37d71` | Seven checks. Compare schedules, verify routines are off, enable, track an existing schedule, check Done, typed minutes and Undo, then the next morning’s line. |

Use the linked tables for exact requests, times and expected results. Collect screenshots or notes privately if helpful. Report successes by step number.
The M5 export is readable plaintext. Use a fresh private folder. The M6 Drive copy stays off through these checks.
A pending or uncertain send at M5 needs investigation before M6. Keep ordinary operation between releases and record problems during use.

**Owner only.** Replace REV with one suffix from the table. From the normal WSL environment, first check the target without stopping operation.

```bash
REV=e63985edc0f0
P=~/venvs/m2-context-safe/bin/python
cd ~/dincharya-release-"$REV" &&
  test "$(git rev-parse HEAD | cut -c1-12)" = "$REV" &&
  "$P" -B scripts/regenerate-release-manifest.py --check
```

Only after success and approval, in that same directory and shell, run these commands. Answer the prompts. Wait for `PASS upgrade session` before enabling.

```bash
"$P" -B scripts/personal-operate.py disable &&
  "$P" -B scripts/upgrade-session.py upgrade &&
  "$P" -B scripts/personal-operate.py enable
```

The enable command prints status. Check the running state after the approval opens, STOP absent, expected release and next expiry. Use this folder's tools from then on.
For an ordinary interruption, rerun `upgrade` from the same directory. A failed or interrupted migration needs the [owner recovery procedure](M3-RELEASE.md#1-upgrade-about-ten-minutes).
Rollback is possible only before cutover and before further use. Keep the original volumes. After cutover, repair forward.

## Why sequential

A single installation could save two cutovers and two opening waits of roughly ten minutes each.
The three versions of `scripts/upgrade-session.py` select exactly one stage each (4, 5 and 6 respectively) from
`scripts/rehearse-release-migration.py`. Each stage expects the preceding schema. Each session rehearses on a restored backup,
compares existing rows, snapshots the current database, applies its own pinned file and verifies the upgraded backup before cutover.
The M7 executable alone starts with e0041. A direct M4 → M7 command cannot run e0040 and e0041.

Combining would need a new resumable upgrade path, evidence of rollback at each intermediate failure and the three sets of personal checks.
A single final run could hide M5 delivery failures behind M6 recovery and would lose the opportunity to use each release before the next.
Keep the three rehearsed paths. The M8 and M9 drafts likewise start at e0042 and e0043 respectively. Save time by preparing the next checkout and checking its manifest while the current release runs.
