# State and open work, 1 January 2027

Claude is the only provider (D37). This page replaces the state in the [Codex handoff](CODEX-HANDOFF.md); its rules, commands and database steps (sections 3 to 5) still hold.

## Releases

| | Revision | State |
| --- | --- | --- |
| M1 to M7 | | Accepted |
| M8 Vittiya | `dfbf65a`, corrected by `dbb797597c4b` (PR #77) | Accepted (D39) |
| M9 Atma-Chintan | `b106130f3860`, PR #80 | Accepted (D39) |
| M10 | `12ed12ce06b9`, PR #81 | **Installed**, accepted (D40) |
| R1, quiet week | `development/idle-cursor-02` | In qualification |
| M11 Android foundation | `development/m11-*`, PR #82 | In development |

The evidence of the M8 corrections is in `M8-FIX-01.md`. Do not install the older M9 `febc954a045f`.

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

## Not started

Every open requirement has its place in the [Android-first roadmap](ANDROID-FIRST-ROADMAP.md#unfinished-requirements-and-where-they-go).

**Dates:** the approval ends on 4 February 2027; every installation renews it. Publish the 2028 lunar dates by 2 November 2027.
