# Lunar calendar: publication, PAN-15 check and refresh

**Nothing needs to be published.** The calendar is already in the personal database and usable through 31 December 2027. What is left for
BL-13 is the owner's PAN-15 check in Telegram.

## Result, 26 December 2026

`scripts/lunar-coverage.py` ran once against the personal database, in one READ ONLY transaction as `personal_backup`:

| Period (last day included) | Rules | Match the reviewed files | Dates | Withheld | Still ahead |
| --- | --- | --- | --- | --- | --- |
| 4 December 2026 to 15 March 2027 | 60 | 60 of 60 | 188 | 16 | 146 |
| 16 March 2027 to 31 December 2027 | 60 | 60 of 60 | 544 | 48 | 544 |

None withdrawn, none overlapping, no unpublished grant. The 120 grants expired by 11 December. That is normal: a grant is needed only at
the moment of publishing.

**Why Ekadashi failed on 12 December.** The second period was published on 11 December. The database of that day refused any rule that had
two usable periods, even adjacent ones. On a disposable database with the same four Ekadashi profiles and without migration `e0037`, the
three requests give the owner's exact replies. With `e0037`, which release `902282c` contains, they pass. The read-only query confirmed that
the fix is in the personal database. The 12 December session itself was not replayed.

## PAN-15 check (owner, about five minutes)

1. Start as usual, in a terminal that stays open. The current approval ends on 2 January at 19:12 IST.

   ```bash
   cd ~/dincharya-personal && ~/venvs/m2-context-safe/bin/python -B scripts/personal-operate.py start
   ```

2. In Telegram send `Schedule UAT-M Yoga every Ekadashi at 6 AM for 1 hour`, then `automatic future occurrences`.
   If it asks for the calendar, send `Purnimanta; ordinary`.
   **Expected before 3 January:** a preview with Shukla 19 Jan 2027, Krishna 3 Jan 2027, common coverage 4 Dec 2026 through 15 Mar 2027 and
   1 withheld. Press **Cancel**.
3. Send `Schedule UAT-M Yoga every Shukla Ekadashi at 6 AM for 1 hour; Purnimanta; ordinary; review`, then `automatic future occurrences`.
   **Expected:** 19 Jan 2027, profile ends 15 Mar 2027. Press **Cancel**.
4. The same with `Krishna`. **Expected:** 3 Jan 2027, 1 withheld. Press **Cancel**.
5. Stop with Ctrl+C, or leave it running.

PAN-15 passes when all three previews appear. Nothing is scheduled without Confirm. To keep an Ekadashi rule, repeat step 2 at the end with
your own title and time, and press **Confirm**.

## What to know when keeping a rule

- **A rule ends with its period.** "Automatic" covers the period shown in the preview. An Ekadashi rule made now has its last date on
  17 February 2027. From 16 March, send the same request again. The bot does not remind you to do this yet (BL-15).
  From the release with `e0039_01`: rules with the new preview text continue by themselves, and earlier rules get a warning with a
  `Continue until` button. See [Lunar continuity](LUNAR-CONTINUITY.md).
- **Or reserve the rest of 2027 now** with the exact profiles, one per Paksha. Both were tested next to the first rule:

  ```text
  /lunar-rule 7905b518dacd3ec7117ce8caf781b426911e679fc74a9582119a3d83f55fec6d auto 06:00 Yoga; duration 60
  /lunar-rule 7d32f11f4275642c083c8e60c29a635977059680ee87f82d28e4b067cf751885 auto 06:00 Yoga; duration 60
  ```

- **Withheld dates get no reminder.** For Krishna Ekadashi these are 3 March 2027 (the Tithi repeats) and 29 July 2027 (skipped at sunrise).
- Between 2 February and 15 March, a request for both Pakshas starts on 18 March, because no Krishna date is left in the first period. It would
  miss 17 February. Ask for Shukla alone to get that date.

## Publishing the next period

Due by **2 November 2027** for 2028. Rehearsed on a disposable database with the real publisher, journal and worker
(`scripts/rehearse-lunar-publication.py`), using the full 2027 bundle:

- **STOP:** publishing is refused while STOP is absent. With STOP it published 60 rules in 3 seconds.
- **Repeat:** a second run published nothing and reported 60 already published.
- **Weekly approval and journal:** publishing changes neither the approval nor its launch files. The worker started again under the same
  approval and continued the same journal, and the PAN-15 requests passed.
- No new release is installed. The publisher runs from its own reviewed checkout.

Steps today:

1. **Engineering:** build the clean astronomy environment and generate the period twice, under `umask 077`
   ([commands](../M2_PANCHANG_FORECAST_REFRESH.md#refresh-procedure)). Generation takes about 12 seconds. The 2028 period already
   generates without error: 120 files. It has not been reviewed or recorded.
2. **Engineering:** commit its `inventory.json`, point `INVENTORY` in `scripts/publish-lunar-inventory.py` and the rehearsal at it, add it to
   `scripts/lunar-coverage.py` and the release manifest, then rehearse.
3. **Owner:** approve the period and the plan digest. With operation stopped and STOP present, run the publisher in the application image as
   on 11 December: the private `publication-custody` folder, the journal, the tip and a plan of at most two hours.
4. **Owner:** `lunar-coverage.py` must print `VALID` with the new end date. Then `start`.

If publishing is interrupted, run it again with a new plan. It continues from the journal. It stops for inspection if a step has no matching
database record, or if a grant expired before its rule was published.

## BL-15 outline: before the calendar runs out

| Need | Proposal | Size |
| --- | --- | --- |
| See the end date | `lunar-coverage.py`: exit 0 usable, 3 refresh due (60 days before the end), 1 not usable. Done. | Done |
| Be warned at the computer | `personal-operate.py check` and `start` print its last line. | One line, in the operations branch |
| Be warned in Telegram | One message 14 days before a lunar rule's period ends, with the request to send again. | Implemented, waits for a release: [Lunar continuity](LUNAR-CONTINUITY.md) |
| One command | `refresh-lunar-calendar.py`: `prepare` does steps 1 and 2 and rehearses; `publish` finds the custody folders from the installed configuration, shows the period and counts, and publishes after the owner types `publish`. | Next milestone work |
| No repeat request | Let an approved rule continue into the next adjacent period. This changes what the approval covers and needs a migration. | Implemented for rules whose preview says so: [Lunar continuity](LUNAR-CONTINUITY.md) |

```bash
~/venvs/m2-context-safe/bin/python -B scripts/lunar-coverage.py      # read only, safe at any time
```
