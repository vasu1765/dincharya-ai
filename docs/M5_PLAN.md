# Milestone 5: plan for a decision

**Status: prepared 27 December 2026. Not assigned.** It starts after M4 is accepted.

## The question first

The [roadmap](COMMERCIAL_MVP_ROADMAP.md) has M5 "Trust and configurability" and M6 "closed beta". Most of that serves other users: tenant separation,
quotas, consent, onboarding. On 19 December the owner decided that the owner is and stays the only user (D26). So these parts have no use now.

| Option | What it gives the owner | Size |
| --- | --- | --- |
| **A. Daily companion (recommended)** | The bot becomes useful on its own each day, reports its own health, and the data can be taken out | M |
| B. Arogya first | Wellness routines and simple logs. Most of it can already be done with ordinary schedules | M |
| C. Roadmap M5 as written | Preparation for other users | L |

**Recommendation: A, then B.** A improves every day of use, needs no language model, and B builds on its morning message and reminder buttons.

## Packages of option A

| | Package | Why | Database |
| --- | --- | --- | --- |
| P1 | **Morning message**, off by default. At a chosen time: today's schedule, learning that is due, Tithi and sunrise | Today the owner must ask `/today` | One small step |
| P2 | **Buttons on reminders:** Later (10 minutes, 1 hour) and Done | A reminder at a bad moment is lost today | One small step |
| P3 | **Health in Telegram.** `/status` shows the last backup, the restore check and the end of the approval; one message when something needs the owner | These are only in a terminal and in a Windows message | None expected |
| P4 | **Take the data out.** One command writes schedules, learning and history as readable files | The encrypted backup can only be read by this program | None |
| P5 | **Calendar for 2028.** Rehearse the yearly refresh of lunar dates and the festival table (BL-15) | Dates end on 31 December 2027 | None |
| P6 | **Sentences that failed in real use** since M4, each kept as a test | Real use finds what invented sentences miss | None |

Order: P3 and P4 first, because they are useful under every option and change no database. Then P1 and P2 together, with one migration. P5 has time until November 2027.

**Done when:** the morning message arrives once and never twice, also after a restart; Later sends exactly one new reminder; a failed backup or an approval that
ends soon is told in Telegram; the exported counts equal the database; the full suites and the upgrade rehearsal pass; and a week of the owner's own use shows no lost reminder.

## Decisions for the owner

1. Option A, B or C?
2. The morning message: which time, and which of the three parts?
3. Should Done on a reminder keep a history, or only close the message? Recommended: only close it.

## Not planned

A language model (D32), other users, a web page, or passive tracking.
