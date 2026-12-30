# Milestone 3 release and personal acceptance

**Release `759800b` was installed on 27 December 2026.** Its personal acceptance found two failures in learning requests. This corrective release fixes them.
It changes no database file, so the upgrade is shorter. The owner installed the correction on 28 December.

## Result of the personal acceptance

Corrective release `ad4bb3f` was installed by the owner on 28 December 2026 (IST); every stage passed. The approval ends on 1 February 2027, 00:12 IST.

The owner reported on 28 December that these work in the personal Telegram: the Sanskrit goal and its topics, a recurring study session, the reminder on time
with the right topic, reporting it as done, the next revision date, the next topic, progress and history.

The first nightly maintenance and the first weekly restore check passed on 28 December: the restored backup equals the database (4,555 rows in 79 tables).
The owner confirms operational acceptance: poller and worker healthy, no pending, uncertain or unsettled delivery.

**Observation, not a release blocker:** maintenance completed at 05:43 IST instead of shortly after 03:30, and the bot ran again at about 08:58. The laptop
slept in between. No action is planned.

**Milestone 3 closes** when the owner confirms both original messages (step 4, and one line ending with a full stop). The [combined checklist](PERSONAL-UPGRADES.md) gives both forms. The learning journey above proves operational use. The two parser examples still need personal confirmation.

## Corrective release

| You sent | What happened | Cause |
| --- | --- | --- |
| `/learn Sanskrit`, then `31st December 2028` | The Panchang of that date | An answer to "By when?" counted only when it began with "by", and ordinals were not read. The unread date was passed on as a new message |
| `/learn Sanskrit by 31 December 2028, beginner, 4 hours a week.` | The general `/learn` example | The full stop was read as part of "4 hours a week" |

Now ordinary date forms, punctuation and phrasings are read, in commands and in answers. A date that cannot be used gets a question about that date, and the
goal keeps waiting for the answer. A numeric date that can be read two ways (`05/06/2028`) is never guessed. An unrelated request still goes to its own part.

## 1. Upgrade (about ten minutes)

From the prepared release folder. `disable` stops the bot and its autostart first:

```bash
cd ~/dincharya-release-<revision>
P=~/venvs/m2-context-safe/bin/python
$P -B scripts/personal-operate.py disable
$P -B scripts/upgrade-session.py upgrade
$P -B scripts/personal-operate.py enable
```

Typing `upgrade` is the one approval. It checks the installation, backs up, proves the backup restores, renews the approval for 35 days and prepares the new
release. When a release changes the database, it also tries the change on a copy, keeps a copy of the current database and compares every existing row.
STOP stays in place until you type `enable`.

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
| 4 | `/learn Sanskrit`, then `31st December 2028`, `beginner`, `4 hours a week.` | A preview with 31 Dec 2028; press Don't save |
| 4b | `/learn` with your real goal in one line, ending with a full stop, then Save | The goal |
| 5 | `/topics GOAL: first; second`, then Save | Topics saved |
| 6 | `/plan GOAL` with today's weekday, a time 10 minutes from now, `20 min for 1 session` | A preview; confirm it |
| 7 | Wait for the reminder | One reminder that names the first topic |
| 8 | Press Done, then Save | Report saved, with the next revision date |
| 9 | `/progress GOAL` and `/history` | One topic done, 20 minutes |

Milestone 3 is ready to accept when all nine work and the next morning's `personal-operate.py check` shows a maintenance run. That run backs up the
learning data; the first weekly restore check, the same night, proves that it restores (`status` shows it). To leave learning unused, send `/settings study off`.
