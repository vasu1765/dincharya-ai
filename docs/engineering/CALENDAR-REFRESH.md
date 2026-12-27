# Yearly calendar refresh (BL-15)

Once a year, for the next year. **For 2028: publish by 2 November 2027.** It can be done earlier. The policy is
[M2_CALENDAR_ALGORITHM_POLICY](../M2_CALENDAR_ALGORITHM_POLICY.md); details of publishing are in [LUNAR-PUBLICATION](LUNAR-PUBLICATION.md).

## Steps

| | Who | What | Time |
| --- | --- | --- | --- |
| 1 | Engineering | `python -B scripts/refresh-lunar-calendar.py 2028 ~/calendar-2028` in the usual environment. Offline. It must end with `Record:`; any `STOP:` ends the refresh | 1 minute |
| 2 | Engineering | Compare the Ekadashi dates with Drik Panchang (below). Commit `docs/evidence/forecast-2028/inventory.json`, regenerate the release manifest, then run `scripts/rehearse-lunar-publication.py ~/calendar-2028/bundle`. It must end with `PASS` | 10 minutes |
| 3 | Engineering | Add the festival rows of the year from two public sources to `dincharya/daily_observance.py`. They reach the bot with the next ordinary release | 30 minutes |
| 4 | Engineering | Prepare the publication plan (at most two hours valid) and the exact container command for the owner | With the owner present |
| 5 | **Owner** | Read the withheld dates and approve the year | 5 minutes |
| 6 | **Owner** | Stop operation (`personal-operate.py disable`), approve the plan's SHA-256, run the prepared command: `60 published` | 10 minutes |
| 7 | **Owner** | `python -B scripts/lunar-coverage.py` in the checkout of step 2 must print `VALID` with 31 December of the new year. Then `personal-operate.py enable` | 5 minutes |

Schedules whose preview said "It continues by itself" go on into the new year without a new request, and one message says so.
Dates appear up to 400 days ahead. For an older schedule, press **Continue until** in its warning.

Keep `~/calendar-2028` private until step 6 is done. If it is lost, step 1 makes the same files again.

## State for 2028 (27 December 2026)

Done: steps 1 and 3, and step 2 up to the real release manifest. 744 rows: 684 dates, 60 withheld (26 skipped, 14 repeated, 20 within five minutes
of sunrise). The smallest sunrise margin is 593 seconds; the guard is 300. The reviewed 2027 files were reproduced byte for byte, and every
rule joins 2027 without a missing or double lunar date. 2028 has no Adhika month.

The rehearsal passed on a disposable database: 60 rules published in 2 seconds, a second run changed nothing, and an Ekadashi schedule made with the
2027 calendar continued by itself with 8 and 22 January 2028, the dates within 400 days. Later 2028 dates were not materialised in it.

**Withheld, no reminder.** Both month namings withhold the same days. They stay withheld:

| Why | Dates in 2028 |
| --- | --- |
| No sunrise falls in the Tithi | 12 Jan Krishna Pratipada · 7 Feb Shukla Dwadashi · 13 Feb Krishna Chaturthi · **5 Apr Shukla Ekadashi** · 7 May Shukla Chaturdashi · 29 May Shukla Shashthi · 29 Jun Shukla Ashtami · 22 Jul Shukla Pratipada · 22 Aug Shukla Tritiya · 17 Sep Krishna Chaturdashi · 18 Oct Shukla Pratipada · 3 Dec Krishna Dwitiya · 16 Dec Shukla Pratipada |
| Two sunrises fall in it | 21 Feb Krishna Dwadashi · 24 Mar Krishna Chaturdashi · 10 Jul Krishna Chaturthi · 4 Sep Krishna Pratipada · 29 Oct Shukla Dwadashi · **1 Dec Purnima** · 19 Dec Shukla Chaturthi |
| It changes within five minutes of sunrise | 30 Jan Shukla Chaturthi · 1 Feb Shukla Panchami · **11 Mar Purnima** and Krishna Pratipada · 16 May Krishna Ashtami · 17 May Krishna Navami · 14 Aug Krishna Navami · 15 Aug Krishna Dashami · **13 Nov Krishna Ekadashi** and Krishna Dwadashi |

**Comparison, for information only.** The [Drik Panchang list for New Delhi](https://www.drikpanchang.com/vrats/ekadashidates.html?geoname-id=1261481&year=2028)
has begin and end times for the 25 Ekadashis of 2028. The Delhi sunrise of each of the 23 selected dates lies inside its time. On 5 April none does, and
on 13 November the Tithi ends at 6:41 AM, at sunrise. Fast days can be the day before (6 February, 12 November).

**Independent check, 28 December 2026.** The coordinator, not the author, recomputed all 744 rows with another astronomy library (PyEphem 4.2.1):
[script](../evidence/forecast-2028/independent-check.py), run with the bundle folder as its argument. Every selected date and month, every skipped and repeated
row and all 20 rows within five minutes of sunrise agree. The sunrise margins differ by at most 11 seconds.

**Festivals.** Six rows, each the same in [Drik Panchang](https://www.drikpanchang.com/calendars/hindu/hinducalendar.html?geoname-id=1261481&year=2028) and
[timeanddate.com](https://www.timeanddate.com/holidays/india/2028): Maha Shivaratri 23 February, Raksha Bandhan 5 August, Janmashtami 13 August, Ganesh
Chaturthi 23 August, Dussehra 27 September, Diwali 17 October. timeanddate.com says that some of its dates can be preliminary. A few small websites
have 12 or 14 August for Janmashtami. **Ram Navami is left out:** 3 April (Smarta) has both sources, but 4 April (ISKCON) has only Drik Panchang.

## Missing

- **Owner approval** of the 2028 period and of the publication plan.
- **The release manifest.** The rehearsal used a manifest made in a throwaway copy.
- **The container command and access.** The rehearsal used the real publisher and journal, but not the owner's container or `publication-custody` folder. Check
  that its two database passwords still work after the upgrades.
- **Publisher evidence for 2028.** The Rashtriya Panchang and the government holiday list do not exist yet. The policy does not need them for the lunar
  dates. When the list appears (the one for 2027 came in July 2026), check the festival rows and add Ram Navami.
- **For 2029:** the rehearsal takes its earlier periods from the reviewed test files. Add the two 2028 Ekadashi files there first.
