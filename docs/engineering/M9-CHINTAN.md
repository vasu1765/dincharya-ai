# M9 Atma-Chintan · daily reflection

The first version in [personal requirements B §5](PERSONAL-REQUIREMENTS-B.md) asks one of the owner's own questions each day.
It starts off. The journal stays on paper or in a local file. The owner sees a privacy note before saving a prompt or turning it on.
Telegram and the backups contain the questions. A button saves just a mark against the day and question. There is no diary reply mode.

## Owner journey after installation

1. Open `/chintan`. It shows the current time or off, the questions, and counts for the last seven Indian dates including today.
2. Send `/chintan add What went well today?` and press **Confirm**. Add a different question the same way.
3. Send `/chintan time 9:30 PM` and confirm. If the time has passed today a question can arrive now. The time is IST.
4. Write outside Telegram. Press **Written** or **Not today**. Check the count in `/chintan`. The first choice counts once.
   Leaving the question alone adds no mark. A missed day brings no extra prompt.
5. `/chintan remove 1` retires the first question on the list after confirmation. `/chintan off` stops prompts after confirmation.
   Earlier records stay. Long questions are shortened in the numbered list. The preview of a removal shows the full question. Removing the last question also turns prompting off. To resume choose a time again.

Up to ten active questions, each one line of 1 to 200 printable characters. The least recently asked comes first, in creation order on ties.
Adding an existing question reactivates it. Removing and re-adding keeps its original place. Prompts and answers accept explicit commands
and buttons. No model, passive tracking, scoring or weekly intention in this step.

## Delivery and recovery

`database/experimental/m9/e0044_00_chintan.sql` follows e0043. The setting belongs to the current epoch, so a restored copy starts with prompts off.
The owner scope keeps questions and earlier counts available. The three new columns on `beta.daily_notice` default to null.
Only `kind='reflection'` uses them. A separate unique day key lets morning and evening coexist on the same date.
The sender checks ordinary notices first, then calls `beta.reserve_reflection`. It reuses durable start, receipt validation,
finish and the per-ticket retry window. A definite refusal permits a retry. A crash or unknown delivery leaves a started ticket
that cannot send again. No button works without the receipt's message number, owner chat, current epoch and today's IST date.
Turning prompts off and removing a question cancel pending tickets. Any unanswered button for that question stays closed after re-enabling. Changing time after delivery or re-enabling after a restore respects any earlier start that day in the database.

The export adds `reflection-questions` and `reflection-days`, including retired questions and only the days with a mark.
Keep the export private. A backup contains the whole history. Recovery before cutover uses the captured M8 database and its matching
program. After cutover use forward recovery. To stop prompts use `/chintan off`.

## Implementation review and evidence

A separate Codex review identified an important rehearsal detail. The rows already in daily_notice must compare equal on all
their original columns. M9 also checks that every old reflection field starts null. The rollback check compares the full original inventory.
A second review covered start and finish replay and the single-day rule after a restore. The status list shortens long questions
so ten emoji-heavy questions fit Telegram. The removal preview displays the complete prompt.

WSL baseline: both journeys passed using PostgreSQL 17 and the real local worker behind simulated Telegram.
L3-M9-UPGRADE passed in 342.0 s including injected failure, rollback, successful retry and delivery after the migration.
The disposable inventory at exit was empty. No personal bot or account took part.

A fresh Codex reviewer identified a stale-button defect after disabling and re-enabling a prompt. CH-DELIVERY reproduced
the invalid acceptance on e0044 before the fix. It now verifies off/on and removal/re-addition separately. Cancellation
retains the delivery marker and prior answers. CH-JOURNEY now simulates a worker death after a send before receipt storage.
Both cases passed against PG17 after the fix. Reminder priority, refusal versus uncertain send and a restart are included.
Only the Telegram transport is simulated. The owner has not installed M9.

## Integrated checks on WSL

- e0044_00 after the reviewed e0043_00 passed CH-DELIVERY and CH-JOURNEY with the active, disabled, duplicate and unknown-outcome checks.
- In the shared notice regression, Later once and morning day rollover passed. The two uncertainty assertions initially still expected
  the M5 label even though M9 counts all daily messages. They now assert the exact label by installed schema. Both passed on worker retest.
- Release rehearsal includes a populated archive, an injected failure with restoration of pre-upgrade rows, a successful second migration and one pending reminder.
  The original M8 payment and daily notice are checked. No live account, backup or bot is part of the rehearsal.

## Installation after M8

Use the clean, verified M9 candidate after M8 owner acceptance. The executor selects stage 8, from e0043_00 to e0044_00 only.
Follow [the attended commands](PERSONAL-UPGRADES.md#single-attended-procedure) and the previous backup and restore gates.
Keep the prior program and snapshot until cutover. A later repair goes forward. Check that the M8 total and the normal
morning and Later/Done paths still work. For a compact personal report use `M9 1–5 PASS` for the five steps above.
Keep the questions, marks and writing private.

## Candidate checks

- Focused offline checks in `tests/test_chintan.py`, `test_daily_notice.py`, `test_help_surface.py` and `test_personal_export.py`.
- Disposable PG17 and synthetic Telegram: `scripts/l2test.py --suite chintan`. CH-JOURNEY checks opt-in, rotation, a restart, duplicate
  and expired buttons, counts, backup access and restore checks. CH-DELIVERY checks the gateway under rollback, off while reserved,
  refusal, uncertainty, saved receipt, repeated presses and removal of the last question.
- Rehearse the M8 to M9 migration and restore using the release tooling. Recheck morning and Later/Done because they share the delivery table.

Run from the pinned M9 checkout on an idle engineering host with the local PostgreSQL 17 image and synthetic identities.
Use the same maintenance exclusions and idle runner as for M8.

```bash
python -B scripts/regenerate-release-manifest.py --check
python -B scripts/l2test.py --suite chintan
python -B scripts/l3test.py rehearsal --case L3-M9-UPGRADE
```

L3 starts with a payment and a morning notice from M8. After injected failure it compares the complete restored inventory.
The second attempt compares all earlier columns, checks new reflection fields, delivers the pending reminder and reads the bill total.
Run CH-JOURNEY and CH-DELIVERY separately from the owner checks. Native rehearsal is recorded above. Personal installation and acceptance are pending.
