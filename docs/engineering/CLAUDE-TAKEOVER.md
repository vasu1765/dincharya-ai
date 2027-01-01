# State and open work, 1 January 2027

Claude is the only provider (D37). This page replaces the state in the [Codex handoff](CODEX-HANDOFF.md); its rules, commands and database steps (sections 3 to 5) still hold.

## Releases

| | Revision | State |
| --- | --- | --- |
| M1 to M7 | | Accepted |
| M8 Vittiya | `dfbf65a`, PR #66 | Installed on 31 December. Acceptance held by two defects |
| M8 corrective release 1 | `dbb797597c4b`, PR #77 | Installed 1 January, 11:35. Code only, no database step. Personal checks in progress |
| M9 Atma-Chintan | `b106130f3860`, PR #80: PR #67 and the M8 corrections | Qualified, folder ready. Install after M8 is accepted. The older folder `febc954a045f` must **not** be installed: it has the two defects |
| M10 | `development/m10-integration-01` | The drafts below as one release with one database step. See [M10-RELEASE](M10-RELEASE.md) |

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

## Follow-up work, not in M10

**F1, PR #75: still hear the owner after a quiet week.** Telegram can restart its update numbers lower after a week without any message. The bot then waits for higher numbers and hears nothing.
It was reproduced only in a simulation. It changes the receiving loop, so it gets its own release, before Android work that touches message handling.
To do: bring the branch onto M10 (its dispatch changes meet the M8 corrections); check that a slow laptop clock cannot repeat a message at the upgrade; one step e0048 after M10;
suites reliability and the RL-IDLE cases, L3-POLL-UPGRADE; independent review. Until then: after a week without using the bot, send a message; if nothing answers, tell Claude.

**F2, PR #74: plan several study times at once.** It can only compare times; nothing can be saved, and saving all sessions together exists only as a test. It belongs to M14 (Adhyayan 2.0: several sessions with one confirmation).
To do there: one Confirm that saves or replaces the whole week or nothing, then reading and changing single dates.

Both pull requests stay open as drafts.

PR #75 was checked as a cause of the lost messages of 31 December. It is a different defect and leaves the faulty time check unchanged.

## Not started, most useful first (to be placed in M11 to M17)

Things without a date, with Done · reminders a month ahead · "pause until Monday" · change the time of a lunar schedule · warn when a checked Ekadashi date is missing ·
reminders at sunrise or sunset · several times a day · lunar schedules with an end · Nakshatra and Pradosh times · a weekly intention.

**Dates:** the approval ends on 4 February 2027; every installation renews it. Publish the 2028 lunar dates by 2 November 2027.
