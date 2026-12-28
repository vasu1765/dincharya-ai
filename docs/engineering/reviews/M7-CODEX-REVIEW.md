# Codex reviews of Milestone 7 Arogya, 28 December 2026

Read-only, as returned; file links are shortened. **Design check:** taken over where it agreed with the code ([design](../M7-AROGYA.md) on `development/m7-arogya-01`). **Code review** of `5732cc4`:
no defect in counting; findings 1 to 6 are fixed in `0dbb337`; finding 7 (more than eight schedules of one name) is an accepted limit.

## Design check

### 1. What the proposal gets wrong

- **Section 2, lines 44–50.** Multiple times produce a list of requests. Each needs its own preview and confirmation. Lunar schedules also lack the ordinary edit path. `dincharya/daily_choices.py:291–294,559–560`
- **Line 56.** `closed='done'` records a message’s final state. `pressed_at` can be the original Later press. Done can also close other waiting rows. The export already shows Done for some Later rows, but omits direct Done presses. `database/experimental/m5/e0040_00_daily_companion.sql:68–76`, `scripts/personal-export.py:78–86`
- **Lines 63–67.** Widening both validators still leaves study settings overwriting every other domain. Learning can consume a record before calendar parsing, including during follow-ups. `dincharya/adhyayan/gateway.py:194–218,678–679`, `dincharya/daily_live.py:548–552,626–632`
- **Lines 79–103.** “Five times” promises sessions. One per date measures **days**. The acceptance test should count distinct dates across both sources. Undoing typed minutes leaves a same-day Done intact. Adhyayan’s `current_rule` returns only one active or paused rule, so it misses earlier versions and parallel schedules. `database/experimental/adhyayan/e0038_00_learning.sql:89–102`

### 2. Weekly counting rules

I’d use Monday through Sunday in `Asia/Kolkata`, counting **one day per routine**.

- Join `daily_notice.slot → slot.occurrence → occurrence.rule`. Use the occurrence’s IST start date, even for advance reminders, late Done, or Sunday’s Later answered Monday. Keep future dates out until they arrive. Done accepts old messages even after cancellation or pause. `e0040_00_daily_companion.sql:37–42,59–81`
- Collapse repeats, multiple offsets, separately linked morning/evening schedules and typed entries by routine and date. Sum only reported minutes. A Monday typed entry and Sunday’s late Done count on separate days unless the owner explicitly dates the entry Sunday.
- Follow successful `beta.ui_change` replacements forward from each linked proposal, retaining predecessors. Require an explicit link after cancellation and recreation. Start tracking on confirmation. Keep earlier days when a rule changes midweek. `scripts/personal-export.py:34–38,56`
- For “not marked,” use elapsed, enabled occurrences. Exclude skipped dates, paused dates and disabled move sources. Use the final destination, even across weeks. A resumed rule can regain future dates. Avoid reconstructing history from today’s rule or the future-only preview. `database/experimental/gregorian/e0036_01_occurrence_exceptions.sql:158–164,194–198`, `dincharya/daily_choices.py:680–683`
- A weekly target alone specifies no weekdays. Omit “not marked” for unlinked routines and dates still ahead. `/week` rolls forward seven days. `dincharya/daily_queries.py:113–115`

### 3. Smallest model

- `arogya.routine(id, name, weekly_goal_days, created_at, archived_at)`
- `arogya.link(routine_id, proposal_id, first_day, end_day_exclusive)` — one row per explicitly chosen schedule, with replacement history derived.
- `arogya.log(id, routine_id, day, minutes, telegram_update_id UNIQUE, recorded_at, removed_at)` — allow one live typed entry per routine/day. Undo targets its ID.

Reuse notices for Done. Omit copied completions, weekly totals, generated calendars, notes, and generic measurement tables. Show the current goal or omit historical targets.

### 4. Five likely regressions

1. Toggling study silently disables Arogya. `dincharya/adhyayan/gateway.py:679`
2. Routine matching steals learning reports, calendar titles or pending answers. `dincharya/daily_live.py:537–552,626–632`
3. Undo clears an unrelated preview. `dincharya/daily_live.py:1207–1215`
4. Changing shared reminder buttons breaks Later or study reports. `dincharya/journal_runtime.py:122–129`
5. Adding the morning count truncates agenda or study text. `dincharya/daily_notice.py:35–47`

Read-only inspection only. I ran no tests.


## Code review

I found seven functional defects. I reproduced the message-routing cases with the repository’s in-memory handler. I reviewed SQL, export, and upgrade paths statically. No Docker, databases, or services were used.

1. **Certain — A study report silently saves a routine record.** With a routine named `Yoga` and a study topic named `My Yoga`, “I completed my yoga 30 min” saves 30 minutes against Yoga. With routines off, it opens the My Yoga study preview. The routine parser strips “my” before checking for a matching topic. Resolve the original sentence against saved study topics before saving, and ask which meaning the owner intended when both match. [arogya.py:173](../../../dincharya/arogya.py)

2. **Certain — A pending Save can change routines after they’re switched off.** Open `/settings arogya off`, leave its confirmation pending, then send “Track walking daily.” Confirm the earlier settings change and press Save on the Walking preview. The button still writes the routine. Recheck `enabled()` before acting on routine answers and expire pending routine choices when the setting turns off. [arogya.py:239](../../../dincharya/arogya.py) · [daily_live.py:1238](../../../dincharya/daily_live.py)

3. **Certain — A calendar request becomes routine setup.** “Track practice Sunday noon” normally previews Track practice for Sunday at noon IST. With routines on, it asks how many days a week. Check for a calendar date or clock time using the existing calendar parser before claiming a Track sentence. [arogya.py:78](../../../dincharya/arogya.py)

4. **Certain — Choosing Study topic after midnight shifts the report into another week.** Send “did yoga yesterday 40 minutes” at 11:59 PM Sunday IST and choose Study topic just after midnight Monday. The study preview now says Sunday instead of Saturday. For “did yoga 40 minutes,” Sunday becomes Monday. Preserve the original message timestamp for resolving the study date, as the Routine choice already does. [arogya.py:174](../../../dincharya/arogya.py) · [arogya.py:242](../../../dincharya/arogya.py) · [daily_choices.py:158](../../../dincharya/daily_choices.py)

5. **Certain — A natural goal sentence drops the schedule link and subsequent marks.** With a daily “do yoga” reminder, “Track yoga for five days a week” previews `Yoga for`. Saving creates an unlinked routine, so Done presses and “yoga done” miss it. Include the optional “for” in the weekly goal match. [arogya.py:30](../../../dincharya/arogya.py) · [arogya.py:77](../../../dincharya/arogya.py)

6. **Certain — A typed record discards an unanswered calendar question.** After “Schedule tea tomorrow at 6,” send “yoga done.” The record saves, but the original 6 AM and 6 PM buttons expire. The current test explicitly expects closure. Keep the existing choices open when a record needs only an Undo reply. [daily_choices.py:139](../../../dincharya/daily_choices.py) · [daily_live.py:552](../../../dincharya/daily_live.py)

7. **Certain — The ninth matching schedule cannot be selected.** With nine active schedules titled Yoga 1 through Yoga 9, “Track yoga daily” offers only the first eight. Choosing “None of these” leaves Yoga 9 unlinked, so its Done presses never count. Page through all matches or add a More button. [arogya.py:218](../../../dincharya/arogya.py)

**Other areas checked without a defect found** include IST week boundaries and event dates, duplicate Done and Later presses, typed minutes and Undo, replacement chains, moved and skipped dates, pause and resume, reminder callbacks, morning message assembly, export coverage, restore fencing, and the e0041→e0042 migration and pre-cutover rollback paths.

