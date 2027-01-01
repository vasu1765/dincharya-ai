# State and open work, 1 January 2027

Claude is the only provider (D37). This page replaces the state in the [Codex handoff](CODEX-HANDOFF.md); its rules, commands and database steps (sections 3 to 5) still hold.

## Releases

| | Revision | State |
| --- | --- | --- |
| M1 to M7 | | Accepted |
| M8 Vittiya | `dfbf65a`, PR #66 | Installed on 31 December. Acceptance held by two defects |
| M8 corrective release 1 | `development/m8-fix-01` | Code only, no database step. Details: `docs/engineering/M8-FIX-01.md` on that branch |
| M9 Atma-Chintan | `development/m9-chintan-02` = PR #67 and the M8 corrections | Installed after M8 is accepted. The older folder `febc954a045f` must **not** be installed: it has the two defects |
| M10 | `development/m10-integration-01`, in work | The drafts below as one release with one database step |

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
