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
Off and question removal invalidate pending tickets. Changing time after delivery or re-enabling after a restore respects any earlier start that day in the database.

The export adds `reflection-questions` and `reflection-days`, including retired questions and only the days with a mark.
Keep the export private. A backup contains the whole history. Recovery before cutover uses the captured M8 database and its matching
program. After cutover use forward recovery. To stop prompts use `/chintan off`.

## Implementation review and evidence

A separate Codex review identified an important rehearsal detail. The rows already in daily_notice must compare equal on all
their original columns. M9 also checks that every old reflection field starts null. The rollback check compares the full original inventory.
A second review covered start and finish replay and the single-day rule after a restore. The status list shortens long questions
so ten emoji-heavy questions fit Telegram. The removal preview displays the complete prompt.

The focused offline run passed 261 checks. It substituted a fixed loopback port for allocation in the L3 harness because the
environment denies socket creation. This covers the harness logic only. Use PostgreSQL 17 for migration and delivery evidence.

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
Run CH-JOURNEY and CH-DELIVERY separately from the owner checks. All migration, recovery and owner checks are pending.
