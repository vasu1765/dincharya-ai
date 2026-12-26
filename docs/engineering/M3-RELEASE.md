# Milestone 3 release and personal acceptance

**Not run.** It needs the owner's approval. It replaces release `902282c` and adds three small database files (`e0038_00` to `e0038_02`).

## 1. Upgrade (about ten minutes)

From the prepared release folder. `disable` stops the bot and its autostart first:

```bash
cd ~/dincharya-release-<revision>
P=~/venvs/m2-context-safe/bin/python
$P -B scripts/personal-operate.py disable
$P -B scripts/upgrade-session.py upgrade
$P -B scripts/personal-operate.py enable
```

Typing `upgrade` is the one approval. It checks the installation, backs up, proves the backup restores, tries the change on a copy, keeps a copy of the
current database, applies the change, compares every existing row, renews the approval for 35 days and prepares the new release. STOP stays in place
until you type `enable`.

- **Stopped or interrupted:** run `upgrade` again. Before the renewal it starts afresh with a new backup; after that it finishes the same renewal.
- **It says the migration failed:** run `$P -B scripts/upgrade-session.py rollback`, which puts the earlier database back, then `upgrade` again or stay on
  the earlier release. If the bot was used after the change, rollback refuses, because it would lose that use; `upgrade` finishes instead.
- The bot does not start while a failed migration waits for its rollback.
- From now on run `personal-operate.py` from this release folder. The copy in `~/dincharya-personal` works again once that checkout has this release.
- The copy of the old database is a Docker volume named `dincharya_personal_pg17_pre_<revision>`. Remove it when you are satisfied.

## 2. Personal acceptance (about fifteen minutes, in Telegram)

| # | You send | You should see |
| --- | --- | --- |
| 1 | `/today` and `/rules` | The same schedules, in the new layout |
| 2 | `/learn Test` | "Learning is off" |
| 3 | `/settings study on`, then Save | Learning settings, on |
| 4 | `/learn` with a real goal, then Save | The goal, after any questions |
| 5 | `/topics GOAL: first; second`, then Save | Topics saved |
| 6 | `/plan GOAL` with today's weekday, a time 10 minutes from now, `20 min for 1 session` | A preview; confirm it |
| 7 | Wait for the reminder | One reminder that names the first topic |
| 8 | Press Done, then Save | Report saved, with the next revision date |
| 9 | `/progress GOAL` and `/history` | One topic done, 20 minutes |

Milestone 3 is ready to accept when all nine work and the next morning's `personal-operate.py check` shows a maintenance run. That run backs up the
learning data; the first weekly restore check, the same night, proves that it restores (`status` shows it). To leave learning unused, send `/settings study off`.
