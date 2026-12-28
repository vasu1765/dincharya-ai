# M2 exit

**The owner accepted Milestone 2 on 26 December 2026** with the recommendations, limitations and waiver below, and the six M3 defaults
([D28](../DECISIONS.md)). Production is under STOP until the owner starts regular operation.

## Evidence

- **Release `902282c` is installed.** The owner ran the approved [code-only session](M2-UPGRADE-SESSION.md#code-only-session-bl-17)
  (plan `39d7e01a…`): seven of seven steps, with a fresh backup restored and compared.
- **Levels 1 and 2** passed earlier. See the [reconciliation](M2-REQUIREMENTS-RECONCILIATION.md).
- **PAN-07** is accepted. Further lunar publication is a separate release step, not an exit condition (D27).
- **Level 3 passed** in three attended runs of the same release:

| Run (plan) | Passed | Stopped by |
| --- | --- | --- |
| 1 (`11f7fdd3…`) | A0 to A6: backup of 4,213 rows in 69 tables restored and equal, real reboot with nothing changed, start, second runtime refused | A7: the owner sent the probe to the acceptance test bot. No rule was created. |
| 2 (`cf43be28…`) | A0, A5, A6 | A7: a test-tool defect. Its wait used elapsed time while WSL stepped the clock back, so it checked 9 seconds early. |
| 3 (`71fb1aca…`) | A0, A5, A7, A8. A1 to A4 and A6 are carried over and marked with their origin. | Nothing. Complete. |

The final report is `l3-attended-report.json`, SHA-256 prefix `3e5484d7c9b9bcec`, in the private evidence folder. It was checked against the
database and the journal afterwards:

- The last probe had two reminders. The one missed while the runtime was down was cancelled unsent. The other was sent once, at 21:52:09 IST for
  a 21:51 event. The delivery record and the journal name the same message, and the owner saw exactly one.
- The interrupted probe of run 2 sent nothing. Both of its reminders are cancelled.
- The journal replays 573 entries. No delivery is uncertain, no test container is left, and STOP is present.

This closes REM-08, OPS-01, OPS-02, OPS-04 and OPS-05. The test tool's wait is corrected on the branch with a regression test. The release is unchanged.

## Owner decisions

All recommendations in this table were accepted.

| Item | Position | Recommendation |
| --- | --- | --- |
| OPS-03, 03:30 maintenance | The same backup and journal check ran on the real database on 11 December at 22:47 IST and on 26 December at 19:01 IST. Neither ran at 03:30. | Accept M2 without it. The first night of regular operation runs it at 03:30; record that. |
| OPS-06, signed approval expiry stops delivery | Not observed. The 3/3 expiry profile tested a database lease, which is a different expiry and does not count here. The runtime and the database both check the end time. | Accept M2 without it. The approval ends on 2 January at 19:12 IST; record what happens. |
| OPS-07, seven-day observation | OD-19 waived the remaining elapsed days. | Record the waiver. |
| BL-10, festival-named yearly rule with an explicit date | It creates an ordinary rule for that date. A test pins this. | Keep. |
| BL-11, send failures | The worker holds any failed send for inspection and never resends it. | Keep. Consider safe retry in M5. |
| M2 | All three levels passed. | Accept. |

An earlier version of this page recommended accepting the 3/3 profile for OPS-06. That was wrong; see D9 in the reconciliation.

### Six M3 defaults

| | Default | In plain words |
| --- | --- | --- |
| A-1 | One calendar rule per study plan | All study days of a plan share one start time and length |
| A-2 | Fixed revision steps `leitner.v1` | Review after 1, 3, 7, 14, 30 and 60 days. 80% or more moves up, 50% to below 80% stays, below 50% starts again. The owner made these values settings |
| A-3 | A separate `adhyayan` schema | Learning data stays apart from the calendar tables |
| A-4 | Preferences version 2 | Adds optional study settings. Existing settings keep working and learning is off until enabled |
| A-5 | Three invented test learners | Student, professional and optional spiritual study use the same code |
| A-6 | No lunar study dates | Study plans use ordinary dates only |

Details are in the [M3 assignments](M3-ADHYAYAN-ASSIGNMENTS.md#decision-card-for-the-m2-exit-session). Work starts with WP2, plain Python without a database.

Merging PR #54 stays a separate decision.

## Regular operation

This describes the Milestone 3 release. Release `902282c` still has seven-day approvals (the present one ends on 2 January at 19:12 IST) and no weekly
check; [the upgrade](M3-RELEASE.md) brings both.

Once, in a terminal:

```bash
cd ~/dincharya-personal
~/venvs/m2-context-safe/bin/python -B scripts/personal-operate.py enable
```

Typing `enable` is the approval to lift STOP until the approval ends or you run `disable`. The terminal can then be closed.
Use the same line with another last word:

| Word | Effect |
| --- | --- |
| `status` | Running or not and since when, last maintenance, end of the approval, last reason for stopping. Works without Docker. |
| `disable` | Stops the bot, puts STOP back, removes the autostart. |
| `renew` | A new 35-day approval, below. The bot goes on by itself afterwards. |
| `start` | The same operation in this terminal instead, until Ctrl+C. Run `disable` first if it is enabled. |
| `check` | Read only: the installation and the database. |

- **How it starts by itself:** `enable` puts a shortcut named Dincharya in your own Windows Startup folder. It needs no administrator rights. At each
  Windows login it starts the bot inside WSL without a window, and keeps WSL awake. Docker Desktop must start at login too, as it does now.
- **What it does:** runs the installed release. Every night at 03:30 IST it stops the runtime, makes an encrypted backup, checks the journal and starts
  again. If the last 03:30 run was missed, it does this before starting.
- **After a reboot or power loss** it puts STOP back, waits up to an hour for Docker and the database, then goes on. It also waits for the
  internet, and for Docker if that restarts.
- **It stops and stays off** if the runtime stops five times in a row, maintenance fails, or STOP is put in place by hand. From [Milestone 6](M6-RELIABILITY.md) on, a delivery with an unknown result does not stop it.
  A login does not try again. Read `status`, solve the cause, then run `enable`.
- **While it is off, or the laptop sleeps,** nothing is sent. Reminders more than five minutes late are cancelled, not sent later.
- **Before installing a release or any attended test,** run `disable`. Otherwise a login could lift STOP in between.
- **Weekly restore check:** after the nightly work, once every seven days, a new encrypted backup is restored into a disposable database without a
  network and every row is compared. The passphrase comes from Windows, as for a renewal. It takes a minute or two. If it fails, reminders go on,
  a Windows message and `status` say so, and it is repeated every night.
- **When the approval ends,** operation stops. `status`, the log and a Windows message warn during the last five days. A Windows message also appears
  when the background run stops by itself.
- **In Telegram** (from the first M5 release): `/status` shows the last maintenance, the restore check and the end of the approval. One message per
  problem comes when the approval ends within five days, or the restore check or the maintenance failed. [Design](M5-HEALTH.md).
- Backups go to `daily-backups` and `weekly-backups` in the release's private state folder and are not deleted automatically. The background log is
  `operation-background.log` in the private state folder. Model use stays mock-only.
- **Tested** with a fake installation and clock, and with real processes around a stand-in runtime: a detached run outlives its shell, SIGTERM puts STOP
  back, `disable` ends it, also after its supervisor was killed. A read-only `check` ran here. **Not tested:** the Windows shortcut (only parsed), a real
  login or reboot, and any run on the personal installation. If Windows does not start it within 90 seconds, `enable` undoes itself.
  After the first `enable`, close every terminal, wait ten minutes and look at `status`.

### Taking the data out

```bash
cd ~/dincharya-personal
~/venvs/m2-context-safe/bin/python -B scripts/personal-export.py ~/dincharya-export-1
```

This writes schedules, single-date changes, coming dates, reminders and learning as CSV and JSON into a new private folder, and the coming dates as
a calendar file (`.ics`). It reads once, changes nothing and does not stop the bot. It prints the counts and compares them with the database. It never
overwrites: name a new folder each time. The files are not encrypted. Do not run it during an upgrade. Lunar and other repeats are in the calendar
file as single dates, so it ends with the last date planned so far.

### Renewing the approval

```bash
cd ~/dincharya-personal
~/venvs/m2-context-safe/bin/python -B scripts/personal-operate.py renew
```

- **Typing `renew` is the one approval.** It stops the bot, then records a new 35-day approval for the same installed release. The passphrase comes
  from Windows. Stop an operation started with `start` first, with Ctrl+C.
- **What it does:** the installed release's own code-only session: journal check, encrypted backup, a restore test in a disposable database, the
  journaled cutover and new launch files. No migration, no change to reminders or settings, and nothing is sent.
- **After it:** the new approval opens ten minutes after the cutover. An enabled bot goes on by itself then, also if the old one had already ended.
  Otherwise STOP stays in place; run `enable` or `start`.
- **If it is interrupted,** run `renew` again. It finishes a cutover that had begun, however late, or makes a new renewal. The bot stays stopped until then.
- **Tested:** `L3-RENEWAL` ran two sessions in a row for one release on a disposable database, and a reminder then arrived once under the second
  approval. The choice of session, continuing and refusals have offline tests. On the personal installation only the paths were checked, read only.
  Codex: ACCEPT after four corrections.

