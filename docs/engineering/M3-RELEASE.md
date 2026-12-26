# Milestone 3 release and personal acceptance

**Not run.** It needs the owner's approval. It replaces release `902282c` and adds two database files (`e0038_00`, `e0038_01`).

## 1. Upgrade (about ten minutes)

Stop the bot first (Ctrl+C, or `personal-operate.py disable`). Then, from the prepared release folder:

```bash
cd ~/dincharya-release-<revision>
~/venvs/m2-context-safe/bin/python -B scripts/upgrade-session.py upgrade
```

Typing `upgrade` is the one approval. It checks the installation, backs up, proves the backup restores, tries the change on a copy, keeps a copy of the
current database, applies the change, compares every existing row, renews the approval for seven days and prepares the new release. STOP stays in place.

- **Interrupted:** run the same command again.
- **Failed before the renewal:** `scripts/upgrade-session.py rollback` puts the earlier database back. The earlier release still works.
- **Failed after the renewal began:** leave STOP in place and ask for an inspection. There is no automatic way back from there.
- The copy of the old database is a Docker volume named `dincharya_personal_pg17_pre_<revision>`. Remove it when you are satisfied.

Then start the bot as usual.

## 2. Personal acceptance (about fifteen minutes, in Telegram)

| # | You send | You should see |
| --- | --- | --- |
| 1 | `/today` and `/rules` | Your schedules as before |
| 2 | `/learn Test` | "Learning is off" |
| 3 | `/settings study on`, then Save | Learning settings, on |
| 4 | `/learn` with a real goal, then Save | The goal, after any questions |
| 5 | `/topics GOAL: first; second`, then Save | Topics saved |
| 6 | `/plan GOAL` with today's weekday, a time 10 minutes from now, `20 min for 1 session` | A preview; confirm it |
| 7 | Wait for the reminder | One reminder that names the first topic |
| 8 | Press Done, then Save | Report saved, with the next revision date |
| 9 | `/progress GOAL` and `/history` | One topic done, 20 minutes |

Milestone 3 is ready to accept when all nine work and the next morning's `personal-operate.py check` shows a maintenance run. That run backs up the
learning data; the next weekly renewal proves that it restores. To leave learning unused, send `/settings study off`.
