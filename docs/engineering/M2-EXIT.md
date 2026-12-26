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

In a terminal that stays open:

```bash
cd ~/dincharya-personal
~/venvs/m2-context-safe/bin/python -B scripts/personal-operate.py start
```

Typing `start` is the approval to lift STOP. `check` instead of `start` only shows the state.

- **What it does:** runs the installed release. Every night at 03:30 IST it stops the runtime, makes an encrypted backup, checks the journal and starts
  again. If the last 03:30 run was missed, it does this before starting.
- **Ctrl+C or closing the terminal** stops it and puts STOP back. If Windows or WSL is shut down, run the command again afterwards.
- **While it is off** nothing is sent. Reminders more than five minutes late are cancelled, not sent later.
- **Tested** with a fake installation, a real Ctrl+C on a stand-in process, and a read-only `check` here. `start` has not run on the personal
  installation. Codex: ACCEPT after six corrections.
- **It gives up and leaves STOP in place** if a delivery is uncertain or the runtime stops five times in a row.
- **The approval ends on 2 January at 19:12 IST** and operation stops then. Renew it as below, before or after it ends.
- Backups go to `daily-backups` in the release's private state folder and are not deleted automatically. Model use stays mock-only.

### Renewing the weekly approval

Stop operation with Ctrl+C, then:

```bash
cd ~/dincharya-personal
~/venvs/m2-context-safe/bin/python -B scripts/personal-operate.py renew
```

- **Typing `renew` is the one approval.** It records a new seven-day approval for the same installed release. The passphrase comes from Windows.
- **What it does:** the installed release's own code-only session: journal check, encrypted backup, a restore test in a disposable database, the
  journaled cutover and new launch files. No migration, no change to reminders or settings, and nothing is sent.
- **After it:** the new week starts ten minutes after the cutover. STOP stays in place; run `start`, which waits for the new week to open.
- **If it is interrupted,** run `renew` again. It continues the same renewal. If its cutover began and 24 hours have passed, it stops for inspection.
- **Tested:** `L3-RENEWAL` ran two sessions in a row for one release on a disposable database, and a reminder then arrived once under the second
  approval. The choice of session, continuing and refusals have offline tests. On the personal installation only the paths were checked, read only.
  Codex: ACCEPT after four corrections.

