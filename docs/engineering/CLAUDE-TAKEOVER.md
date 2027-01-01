# State and open work, 1 January 2027

Claude is the only provider (D37). This page replaces the state in the [Codex handoff](CODEX-HANDOFF.md); its rules, commands and database steps (sections 3 to 5) still hold.

## Releases

| | Revision | State |
| --- | --- | --- |
| M1 to M7 | | Accepted |
| M8 Vittiya | `dfbf65a`, PR #66 | Installed on 31 December. Acceptance held by two defects |
| M8 corrective release 1 | `dbb797597c4b`, PR #77 | Qualified. Code only, no database step. Next owner installation, see below |
| M9 Atma-Chintan | `b106130f3860`, PR #79: PR #67 and the M8 corrections | Qualified, folder ready. Install after M8 is accepted. The older folder `febc954a045f` must **not** be installed: it has the two defects |
| M10 | `development/m10-integration-01`, in work | The drafts below as one release with one database step |

## Installing the M8 corrective release (owner, about ten minutes)

```bash
P=~/venvs/m2-context-safe/bin/python
cd ~/dincharya-release-dbb797597c4b &&
  "$P" -B scripts/personal-operate.py disable &&
  "$P" -B scripts/upgrade-session.py upgrade &&
  "$P" -B scripts/personal-operate.py enable
```

Type `upgrade` and `enable` when asked. Not between 02:45 and 04:15, and not just before a reminder. Then check:

1. Send `/help`, `/rules`, `/settings`, `/arogya`, `/bills`, then the same five again quickly. Each gets one reply.
2. Send `/settings vittiya off` and confirm. "Track the electricity bill" answers that bills are off. Turn bills on again.
3. Do the five [M8 checks](M8-RELEASE.md).

Report `M8 fix 1-3 PASS`, or the number that failed.

Evidence: 3,098 offline tests; on a disposable PostgreSQL with a simulated Telegram: reliability 14, vittiya 7, arogya 7, ux 24, companion 16, study 29, language 35; the code-only upgrade from a filled M8 database, with
an interrupted cutover. Two tests first failed for reasons of their own (weekday, order within one minute), were corrected and passed.

## Drafts

| PR | What the owner gets | Where it goes |
| --- | --- | --- |
| #69 | Upcoming festivals, "What is Ekadashi?" | M10 |
| #70 | Report of the space used by backups; deletes nothing | M10 |
| #71, #73 | Own question cards `/card`, `/recall`; `/yesterday` | M10 |
| #72 | Help in Hindi and Hinglish | M10, after its missing lines for the newer parts |
| #76 | Own steps for a routine, `/steps` | M10 |
| #74 | Compare several study times | Later: nothing can be saved yet. Finish one Confirm for the whole week first |
| #75 | The bot still hears the owner when Telegram's message numbers restart after a quiet week | Later, as its own release on top of the M8 corrections; it changes the receiving loop |

PR #75 was checked as a cause of the lost messages of 31 December. It is a different defect and leaves the faulty time check unchanged.

## Not started, most useful first

Things without a date, with Done · reminders a month ahead · "pause until Monday" · change the time of a lunar schedule · warn when a checked Ekadashi date is missing ·
reminders at sunrise or sunset · several times a day · lunar schedules with an end · Nakshatra and Pradosh times · a weekly intention.

**Dates:** the approval ends on 4 February 2027; every installation renews it. Publish the 2028 lunar dates by 2 November 2027.
