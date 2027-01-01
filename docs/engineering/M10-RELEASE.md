# Milestone 10 release and personal acceptance

Six finished drafts in one release, on top of Milestone 9 with the M8 corrective release. Not installed and not accepted.
M9 is accepted. No language model and no new account.

## What is new

| You send | You get |
| --- | --- |
| `/card Topic \| Question \| Answer` | A preview. **Save** keeps the card. Learning must be on |
| `/recall Topic` | One of your questions, then **Reveal**, then **Recalled** or **Again**. It does not change your progress or plan |
| `/yesterday` or "What did I have yesterday?" | Yesterday's appointments, each with its reminders: sent, unconfirmed, missed or failed |
| `/steps Yoga \| First step \| Next step` | A preview, then your own steps for that routine. `/steps Yoga` shows them, `/steps Yoga \| -` clears them. Routines must be on |
| `/observance upcoming` or "Which festivals are coming?" | The checked Delhi dates, with every tradition. Gaps are named |
| "What is Ekadashi?" | A short explanation |
| `/help` | Hindi or Hinglish when that is your language in `/settings`. `/help en`, `/help hi` and `/help hinglish` change one reply |

The question "Which day?" also follows the saved language. Other questions stay in English. Hindi and Hinglish help name learning, routines,
bills and reflection when they are on. The personal export contains the cards, your ratings and the steps.

A new schedule that overlaps others on more than 50 dates (two daily schedules at the same time) used to get no preview, only
"My answer … may not have arrived". Now the bot says so and asks for another time or an end date.

On the laptop: `scripts/daily-retention.py FOLDER --summary-only` counts old backups and their size. `--protect NAME.cms` always keeps that one.
It deletes nothing.

Details: [cards](A13-CARDS.md), [yesterday](A14-YESTERDAY.md), [steps](AROGYA-STEPS.md). Their separate upgrade cases are replaced by the one below.

## 1. Installation (about fifteen minutes)

One database step, from Milestone 9 (`e0044`) to Milestone 10. It applies four files in this order, all in `database/experimental/m10`:

1. `e0045_00_cards.sql`: cards and answers
2. `e0045_01_reveal_receipts.sql`: an answer counts as shown only after Telegram confirmed it
3. `e0046_00_yesterday.sql`: one function that only reads
4. `e0047_00_routine_steps.sql`: the steps

Existing rows stay as they are, and the three new tables start empty. An older database than M9 is refused.
Only the owner installs, outside 02:45 to 04:15 IST. Replace REV with the revision of the release folder:

```bash
REV=REV        # write the folder suffix here, twelve characters
P=~/venvs/m2-context-safe/bin/python
cd ~/dincharya-release-"$REV" &&
  test "$(git rev-parse HEAD | cut -c1-12)" = "$REV" &&
  "$P" -B scripts/regenerate-release-manifest.py --check
```

Only if that succeeds:

```bash
"$P" -B scripts/personal-operate.py disable &&
  "$P" -B scripts/upgrade-session.py upgrade &&
  "$P" -B scripts/personal-operate.py enable
```

Wait for `Upgrade complete. STOP is in place.` After an interruption run `upgrade` again. If a database file failed, run `"$P" -B scripts/upgrade-session.py rollback`:
it puts the Milestone 9 database back. This is possible only before the cutover. After it, repairs go forward.
More in the [usual procedure](PERSONAL-UPGRADES.md#one-release-per-installation).

## 2. Owner checks

| # | You do | You should see |
| --- | --- | --- |
| 1 | `/today`, `/rules`, `/status` and `/bills` | The same as before the upgrade |
| 2 | `/yesterday` | Yesterday's appointments and what happened to each reminder |
| 3 | `/card` with one of your topics, a question and an answer. Save. `/recall` with the topic, **Reveal**, **Recalled** | Your question, your answer, your rating |
| 4 | `/steps` with one of your routines and two steps. Save. `/steps` with its name, then `/arogya` | Your two steps, and the same count as before |
| 5 | `/observance upcoming`, then "What is Ekadashi?" | Festival dates with their source, then a short explanation |
| 6 | `/settings set language hi`, confirm, `/help`, then "Schedule Reading at 7 pm" and `/abort` | Hindi help that names the features you use. The question about the day is in Hindi |
| 7 | `/settings set language` with your usual language, confirm | Your usual language again |
| 8 | The next morning | The usual morning message and reminders, each once |

Report `M10 1–8 PASS`, or the number of the step that failed and what you saw instead. Leave out private text.

## Evidence

Only invented data, disposable PostgreSQL 17 databases and a simulated Telegram were used.

| Test | Result |
| --- | --- |
| All offline tests | 3,144, no failure |
| Live journeys: cards, yesterday, steps | all passed |
| Live journeys: study 29, arogya 7, reflection 2, bills 7 | all passed |
| Morning message, Later and Done (16) | passed before the last corrections, which do not touch them |
| Language journeys: 38, calendar journeys: 24 | all passed; one language test needed a correction of its own |
| Upgrade from a filled M9 database, with an injected failure, rollback and retry | passed |
| Renewal of the approval, and an upgrade without a database step | passed |

An independent Claude review found no blocker and six small points; all are corrected. The language journeys then found one real defect, the missing answer about many overlaps
described above; it is corrected and tested.

## Known limits

- A card or a list of steps cannot be edited. Send the steps again; a card stays as it was saved.
- `/yesterday` shows at most 15 appointments and only that one day. "Kal" alone can mean tomorrow, so it is asked about.
- Festival dates are only those in the checked table. Nothing is calculated.
