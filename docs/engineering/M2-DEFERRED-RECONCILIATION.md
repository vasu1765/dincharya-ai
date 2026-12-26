# The 24 deferred Milestone 2 requirements: what exists now

Checked on 26 December 2026 at candidate `30de265` with the date corrections of PR #59, and updated for the fixes made on 27 December.
The installed release is still `902282c`.

## Summary

| State | Count | Items |
| --- | --- | --- |
| Done (in code and tested) | 12 | SCH-02, SCH-09, PREF-05, UX-04, UX-06, UX-07, UX-09, PAN-13, PAN-04, PAN-09, PAN-15, SCH-07 |
| Partly | 9 | NLP-01, NLP-04, NLP-05, NLP-07, PAN-08, REM-06, UX-03, UX-08, PAN-10 |
| Not done | 3 | NLP-02, PREF-02, PREF-04 |
| **Accepted by the owner in Telegram** | **0** | Nothing after `902282c` has been used by the owner. "Done" means tested by engineering only. |

The review found that "What is Purnimanta?" stopped the bot. That and two smaller defects are fixed in this release (below).

## Which 24, and why the numbers differ

| Source | Deferred | Explanation |
| --- | --- | --- |
| Feedback register at `539712a`, class D | 18 | NLP-01, 02, 04, 05, 07; PAN-08; SCH-02, 09; REM-06; PREF-02, 04, 05; UX-03, 04, 06, 07, 08, 09 |
| Requirements matrix, "Deferred" rows | 19 | The same 18 and PAN-13, which the owner added later |
| Reconciliation, update of 26 December | 24 | Those 19, and PAN-04, PAN-09, PAN-10, PAN-15 and SCH-07, moved to deferred by decision D27 |

So 18 + 1 + 5 = 24. The register alone never had 24. The last five waited for lunar publication, not for missing features.

## How to read the table

- **Engineering tests** use invented data. `UX-…` cases are in `tools/l2test/ux.py`, `L2-…` in `tools/l2test/cases.py`. They were read, not run again
  here; PR #55 reports 14 of 14 and 24 of 24 at `30de265`. `LUN-…` are the earlier native cases, taken from the reconciliation.
- Offline tests in `test_telegram_ui.py`, `test_preferences_settings_surface.py`, `test_lunar_coverage.py` and `test_language_corpus.py` were run here and
  pass. Example messages were run through the real message handler with a stand-in database.
- **Owner acceptance is "none" for all 24 rows**, so it has no column. The last column is what the owner still has to try, after the release is installed.
  Press Cancel on every preview you do not want.

## The 24 items

| ID and requirement | State | Engineering | Automated evidence | Owner check: send, then expect | Remainder |
| --- | --- | --- | --- | --- | --- |
| NLP-01 Ordinary sentences instead of fixed wording | Partly. "Can you schedule…" now asks. "I have a dentist appointment tomorrow at 5 PM" and "Remind me to call mom tomorrow at 5 PM" fail | `clarify_options.py`, `local_intent.py` | Language corpus: 107 of 400 right, English 88 of 263. `test_language_corpus.py` only stops it getting worse | `Can you schedule yoga tomorrow at 7 PM?` → a question with a Yes button, then a preview | M4 |
| NLP-02 One consistent way of reading requests | Not done. Five parsers run in turn and differ | `daily_live.py` `message()`; the parsers are unchanged in structure | None | None until built | M4 |
| NLP-04 Hindi | Partly. A few fixed sentences | `lunar_natural.py`, `gregorian_intent.py`, settings labels | Corpus: Hindi 7 of 61 right. Labels: `test_preferences_settings_surface.py` | `मुझे योग हर दिन को 6:00 बजे` → daily preview at 6:00 AM | M4 |
| NLP-05 Hinglish | Partly. "aaj/kal … schedule karo" works; "har somvar", "roz" fail | `local_intent.py` `HINGLISH`, `clarify_options.py` `kal` | Corpus: Hinglish 12 of 75 right | `kal subah 6 baje yoga schedule karo` → asks which day, with buttons | M4 |
| NLP-07 Keep what was answered, ask only what is missing | Partly. Missing day, time, AM/PM and unclear length work. "In the evening" as an answer, or a change after the preview ("make it 6 PM"), starts again | `telegram_ui.Choices`, `clarify_options.py` | `UX-CLARIFY-TYPED`, `UX-CLARIFY-BUTTON`; `test_day_then_time` | `Schedule Dentist`, `tomorrow`, `5:30 PM` → one preview for tomorrow 5:30 PM | M4 |
| PAN-08 Explain lunar words | Partly. `/help lunar` and "What is Purnimanta?" work; other lunar words are not explained | `daily_queries.py` `LUNAR_HELP` | `test_a_question_about_a_lunar_word_is_answered` | `What is Purnimanta?` → a short explanation | M4 |
| SCH-02 Leave out an unspecified length | Done | `telegram_ui.timing`, `agenda` | `UX-CONFIRMATION`, `UX-AGENDA`; `test_agenda_is_short…` | `Schedule Call tomorrow at 11 AM; none` → no line about duration | None |
| SCH-09 Complete summary before confirming | Done | `daily_review.py` preview text | `UX-CONFIRMATION`: days, time, end, first dates, length, reminders | `Schedule Yoga every Monday at 7 PM for 45 minutes; 15 minutes before` → all of these shown | None |
| REM-06 Change reminders in conversation | Partly. "Stop Yoga reminders" asks, then you retype the whole schedule. "Change Yoga reminder to 30 minutes before" does not work | `daily_choices.py` `named_schedule` | `UX-REMINDER-WORDS`; `test_words_that_may_mean_only_the_reminders…` | With a Yoga schedule: `Stop Yoga reminders` → "only the reminders, or the whole schedule?" | M4 |
| PREF-02 Change settings with a sentence | Not done | Only `/settings set …` and its buttons | None. Corpus: settings 0 of 15 right | None until built | M4 |
| PREF-04 Guided first setup | Not done | None | None | None until built | M5/M6; low value for one user |
| PREF-05 Explain settings | Done | `preference_review.py` `EXPLAIN` | `UX-SETTINGS` | `/settings default_duration` → meaning, current value, example, buttons | None |
| UX-03 Plain language | Partly. Most replies are plain. "Please clarify the extra scheduling details." and one generic example for many failures remain | `telegram_ui.py`, `clarify_options.py` | `UX-CONFIRMATION` rejects technical words; `test_unsupported_replies.py` | `/today`, `/rules`, `/settings` → readable without help | M4 |
| UX-04 Answer buttons | Done for the known questions | `telegram_ui.Choices`, `daily_choices.py` | `UX-CLARIFY-BUTTON`, `-OLD`, `-OTHER`; `test_an_option_works_once…` | `Schedule Yoga tomorrow at 6` → 6 AM and 6 PM buttons, then a preview | None |
| UX-06 Short agenda | Done | `daily_queries.py` `agenda` | `UX-AGENDA` | `/week` → grouped by day, one line each | None |
| UX-07 Readable repeats | Done | `daily_live.gregorian_summary`, `repeat_text` | `UX-CONFIRMATION`, `UX-FILTERS` | `/rules` → for example "Every Mon, Wed and Fri at 7:00 PM" | None |
| UX-08 Everything saved is shown after Confirm | Partly. Settings show all. **A repeating schedule loses its reminders line after Confirm**, because Confirm replaces the preview. One-time schedules keep it | `decided_text`, `committed_reminders`, `saved_policy` | `UX-SETTINGS` (approval only). `test_recurring_rules…_keep_existing_text` pins the shorter text | `/settings set default_duration 45`, Confirm → "Now in force" with all settings | Next small release |
| UX-09 Filter schedules | Done | `daily_choices.py` `rules_command` | `UX-FILTERS`; `test_filters_by_name_and_kind` | `/rules weekly` → weekly schedules only | None |
| PAN-13 Sunrise and sunset | Done | `delhi_sun.py`, Panchang reply | `UX-SUN` (a past date and today); `test_sun_times_are_withheld…`. No end-to-end case for a future date | `What is the tithi on 15 August 2027?` → sunrise and sunset in IST beside the Tithi | None |
| PAN-04 Reviewed lunar dates, published | Done. 120 of 120 profiles in the personal database match the reviewed files | `publish-lunar-inventory.py`, `lunar-coverage.py` | `test_all_120_reviewed_profiles…`; publication rehearsal. The read-only check of 26 December is recorded in LUNAR-PUBLICATION | Covered by the PAN-15 check | 2028: due 2 November 2027 |
| PAN-09 Complete preview of a lunar repeat | Done | `lunar_pair_draft`, `generic_lunar_reply` | `L2-LUNAR-PAN15` (real reviewed dates), `L2-LUNAR-SCHEDULE` | Shukla request of PAN-15 → Tithi, month names, first date, reminders, end | None |
| PAN-10 Coverage beyond 15 March 2027 | Partly. Dates reach 31 December 2027, but a rule ends with its own period and nothing refreshes by itself | `e0037_00_lunar_profile_windows.sql` | `test_two_adjacent_periods…`; `L2-LUNAR-PAN15` reserves the next period | The first `/lunar-rule` line in LUNAR-PUBLICATION → 18 March 2027, until 31 December 2027 | BL-15 |
| PAN-15 Ekadashi in both Pakshas | Done | `matching_lunar_draft`, migration `e0037` | `L2-LUNAR-PAN15`: both, Shukla, Krishna | `Schedule UAT-M Yoga every Ekadashi at 6 AM for 1 hour`, then `automatic future occurrences` → before 3 January: Shukla 19 January, Krishna 3 January 2027, until 15 March | None |
| SCH-07 Show the repeat, not only the first date | Done | `gregorian_summary`, `lunar_repeat` | `UX-CONFIRMATION`, `L2-LUNAR-PAN15` | `Schedule Yoga every Monday and Friday at 7 AM; none` → repeat and several first dates | None |

## Defects found or still open

| # | Example | Effect | Recommendation |
| --- | --- | --- | --- |
| 1 | "What is Purnimanta?", "What is a tithi?", "Explain Adhika" | Stopped the bot; new since `902282c` | **Fixed**, with a test through the message handler |
| 2 | A lunar request with "30 mins before", "until 1 March 2027" or "for 3 times" | The extra part was dropped silently | **Fixed.** "mins" and "hrs" are read; what cannot be read is refused with the reason |
| 3 | "Schedule yoga for 45 minutes", "tomorrow", "6 PM" | The title became "yoga at" | **Fixed** |
| 4 | "Schedule Yoga every Ekadashi…" | The lunar title is saved in small letters: "yoga" | M4. Older behaviour; the accepted M2 cases expect it |
| 5 | "Schedule Truth or Dare every Shukla Ekadashi…" | Refused with "Give one answer", because of "or" (TD-03) | Reword the title; M4 |
| 6 | Corpus, 4 wrong: "every Ekadashi except Nirjala", "2 days before every Purnima", "yoga ya gym", "Schedule something" | Part of the request is ignored, or a title is guessed | M4. 0 of 400 draft something you refused. PR #59 removed the wrong dates |

## Limitations that need an owner decision, or that you will notice

| Example | Effect | Decision and recommendation |
| --- | --- | --- |
| The approval ends after 35 days | The bot stops until you run `renew`. It warns for five days | Decided (D30) |
| An Ekadashi rule made now has its last date on 17 February 2027 (BL-15) | It ends quietly; you must ask again from 16 March | **Decide:** let a rule continue into the next period, or only warn. Recommended: a Telegram warning 14 days before first |
| "kal", "parso" | Always asks which day | **Decide (M4):** use tomorrow and the day after, with the date shown |
| "Yoga at 6 AM and gym at 7 PM" | Refused; one request per message | **Decide (M4):** up to three previews, each confirmed separately |
| Festivals: "When is Diwali 2027?" | Refused. Only Janmashtami 2025 and 2026 are known | **Decide (M4):** which festivals and traditions. Recommended: after the language work |
| "Schedule Diwali puja every year on 10-29 at 6 PM" is refused; "Diwali gathering" works | D28 keeps yearly rules on festival names, but some words still trigger the refusal | Write the title in quotes. Align it in M4; no new decision |
| Laptop asleep or bot off | Messages older than 60 seconds get no reply. Reminders more than five minutes late are cancelled, not sent | Accept while it runs on the laptop. Send again if there is no answer |
| A send with an unknown result (BL-11) | Never sent again; background operation stops until you look | Decided: keep. Revisit in M5 |
| Lunar schedules | They can only be cancelled and made again, not modified | Accept for now |
| A paused study plan or schedule | Resume it before cancelling, so also before finishing its goal | **Decide:** allow cancelling while paused. Recommended for the next small release |
