# M4 work packages: understanding ordinary sentences

**Built** on `development/m4-01`, all packages; [release and owner steps](M4-RELEASE.md). The owner lifted the wait for M3 acceptance for this branch only. The text
below is the plan it was built from. Design:
[M4 specification](../M4_INTELLIGENCE_SPEC.md). Its section 8 has the seven decisions (D1 to D7 below), all approved as recommended (decision D31). Where the two differ, this file and section 8 are right.

**Who:** Claude implements and reviews every package. A second Claude session, which did not write the parser, writes the unseen sentences and does the
review. Codex does one review of the whole of M4 before its release, not one per package.

**Database:** one migration step for all of M4, in `database/experimental/m4`. It holds WP9, single dates of
plain schedules (for WP4) and, if necessary, WP10. The parser itself needs none.

## Start point

Measured on 27 December 2026 with `scripts/corpus-report.py` on the installed release `759800b`, after WP0:

- All 400 cases: 90 right, 307 ask, 3 wrong, 0 unsafe. Hindi 6 of 61, Hinglish 9 of 75.
- The 364 cases for M4: 75 right. The report prints the target of each package.
- The 100 unseen sentences: 8 right, 92 ask. `scripts/corpus-report.py --unseen` prints totals only.
- The numbers in section 1 of the specification, and "today" in the packages below, are older.

## Order

| | Package | Size | Needs | Decision | Can run at the same time as |
| --- | --- | --- | --- | --- | --- |
| WP0 | Unseen sentences and test suite | S | M3 accepted | none | everything |
| WP1 | One entry point, clear refusals | M | M3 accepted | D7 | WP0 |
| WP2 | Dates, times and words in three languages | L | WP1 | D1, D2, D3 | WP0, WP7 part a |
| WP3 | Open question and last draft | M | WP2 | D3 | WP7 |
| WP4 | Find and change saved schedules | M | WP3 | none | WP5, WP7 |
| WP5 | Several items, learning sentences | S | WP3 | D4 | WP4, WP7 |
| WP6 | Evaluate a local model | M | WP5 | D5 | WP8 |
| WP7 | Festival dates from a table | S | a: WP1, b: WP2 | D6 | WP2 to WP5 |
| WP8 | Last fixes and release | M | WP4, WP5 | none | WP6 |
| WP9 | Cancel a paused schedule | S | none | approved | all |
| WP10 | Lunar expiry warning, then continuation | M | none | approved | all |
| WP11 | Remove the three parser approval locks | S | M3 accepted | approved | before WP1 |

Packages that run together use separate branches. Only one of them edits `daily_live.py` at a time. Merge WP4 before WP5.

## Every package must pass

- `tests/test_language_corpus.py`: nothing unsafe, no crash, no case worse than before.
- The target below, and on its 20 unseen sentences the same percentage minus 10 points.
- The offline tests, and the three existing real-database suites: `scripts/l2test.py --suite m2`, `study` and `ux`.
- Its new `NL-` cases in `scripts/l2test.py --suite language`. These use the real worker and PostgreSQL with invented data.

## Packages

**WP0. Unseen sentences and test suite.** Write 20 invented sentences for each of WP1 to WP5 in `tests/corpus/unseen.json`. The author of the parser does not
read them before the package is measured. Add the empty suite `tools/l2test/language.py` and a corpus-report option for the second file.

**WP1. One entry point, clear refusals.** New `dincharya/intents.py` (the list of intents) and `dincharya/plain_text.py` (spelling, digits, negation, quotes,
left-over words). Move the routing out of `daily_live.py`; the old parsers stay behind it. Edit `local_intent.py`, `recurring_intent.py`, `beta_preview.py`, `feedback_intent.py`.
- Target: negation, quoted, confirm and out-of-scope, 43 of 50 right (12 today). No single message gives a wrong result.
- Also correct the festival reply that says lunar scheduling is withheld.
- `NL-REFUSE`, `NL-QUOTED-TITLE`, `NL-LEFT-OVER-WORD`.

**WP2. Dates, times and words.** New `dincharya/read_fields.py`: finds date, time, length and reminder anywhere in English, Hindi or Hinglish.
Edit `local_intent.py`, `clarify_options.py`, `gregorian_intent.py`, `lunar_natural.py`, `daily_queries.py`, `historical_intent.py`, `preference_review.py`.
- Target: create, datetime, reminder, read, settings, panchang and lunar, 146 of 182 right (40 today). Hindi and Hinglish each 75% of these.
- D1: a kal or parso preview has the line "Kal = tomorrow". Test 11:30, 00:15 and 04:00 with a fixed clock.
- `NL-HINDI-CREATE`, `NL-HINGLISH-REMINDER`, `NL-KAL`, `NL-CAN-YOU`, `NL-READ-DAY`.

**WP3. Open question and last draft.** New `dincharya/conversation.py`, in memory only, 15 minutes. Edit `telegram_ui.py`, `daily_choices.py`, `daily_live.py`.
Extend the answer buttons that M3 already has; do not build a second kind.
- Target: incomplete, followup and edit-draft, 62 of 72 right (15 today).
- A change withdraws the old draft first, then shows the new preview. Use the existing cancel path with the saved message number.
- Typed answers such as "6pm", "PM", "yes" and "tomorrow" work since the M3 release. Keep them working for the new questions.
- `NL-EDIT-DRAFT`, `NL-OLD-DRAFT-BUTTON`, `NL-ANSWER-TYPED`, `NL-RESTART-FORGETS`.

**WP4. Find and change saved schedules.** New `dincharya/find_schedule.py`. Edit `daily_choices.py`, `daily_queries.py`. Use today's replacement, skip, move and
free-time database functions.
- Target: manage, question and hypothetical, 41 of 51 right (6 today). The corpus runner has invented saved schedules for this.
- `NL-MOVE-RULE`, `NL-SKIP-ONE-DAY`, `NL-TWO-MATCHES`, `NL-AM-I-FREE`, `NL-CANCEL-ALL-ASKS`.
- One date of a plain daily, weekly or yearly schedule can now be skipped or moved too (`e0039_02`, `UX-SKIP-PLAIN`). Before, only extended rules could.
- A schedule or study plan with a skipped or moved date can be changed as a whole (`e0039_03`, `UX-REPLACE-AFTER-SKIP`). The preview names up to
  three single-date changes that are not kept. The new schedule applies to all its dates.
- `/held` asks the longest waiting overlap question again, with a working Review button, and says how many more are waiting (`UX-SKIP-HELD`).

**WP5. Several items, learning sentences.** Edit `intents.py`, `conversation.py`, `adhyayan/intent.py`, `adhyayan/gateway.py`.
- D4: one list with a button for each item, up to three. A button that was used does not close the others.
  Do not try to prepare two previews for one message: `beta.proposal.request_id` is unique.
- Target: several, 7 of 9 right (0 today); study, 9 of 10 (7 today, with learning on).
- `NL-TWO-ITEMS`, `NL-LEARN-OR-SCHEDULE`.

**WP6. Evaluate a local model.** Prepared now as `scripts/model-eval.py`; it runs after WP5 has been measured. Two separate questions:
- **Sentences the parser does not understand.** The model only proposes typed fields; the same checks, preview and Confirm follow. To be used, it must gain
  10 points on the unseen sentences, with nothing unsafe and nothing worse.
- **Adhyayan explanations and assessments.** Marked against reference answers. The model never changes a score or a topic by itself.
- Candidates must fit the laptop (6 GB of graphics memory) and leave the bot and its database enough memory. If the model is off or slow, everything
  else works as before. The owner sees the result, with its speed and memory, before a model becomes part of regular operation.

**WP7. Festival dates from a table.** Change `daily_observance.py` into one small table: festival, year, tradition, date and source. (a) "When is Diwali in 2027?".
(b) "2 days before Diwali at 9 AM": one ordinary dated preview that names the festival date.
- Target: 20 of the 25 festival cases. First update the cases that expect a refusal and now have a date. A year that is not in the table is refused.
- `NL-FESTIVAL-DATE`, `NL-BEFORE-FESTIVAL`. This package may ship after M4.
- Built on `development/m4-recurrence-01`. The table has Diwali, Janmashtami, Ram Navami, Maha Shivaratri, Ganesh Chaturthi, Raksha Bandhan and
  Dussehra for 2026 and 2027, with the source of each date. Holi is left out, because the sources differ for 2027. Add the next year's rows by hand.
  "On Diwali", "a week after Diwali" and `/observance diwali 2027` work too.
- Also built: "When is the next Ekadashi?" and other read-only questions about Tithi dates (`/tithi`, `NL-NEXT-EKADASHI`). They read the published
  lunar dates through `beta.ui_lunar_dates` in `e0039_03`. A withheld date is named as such, and nothing outside the published period is guessed.

**WP8. Last fixes and release.** The targets above add up to 299 of 364, and M4 needs 310 (85%). So plan one round of fixes for about 11 cases.
- M4 is ready when 310 of 364 are right, Hindi and Hinglish are each 80%, nothing is wrong or unsafe, and all four suites pass.
- Then the one Codex review, its corrections, and the owner's short personal run in Telegram. The owner installs the release.

**WP9. Cancel a paused schedule.** Built on `development/m4-01`: Cancel beside Resume in `/rules paused`, "Cancel yoga" also finds a paused one, a paused
study plan can be cancelled, and a paused lunar schedule is listed so that it can be cancelled. `e0039_00`, `UX-CANCEL-PAUSED`.

**WP10. Lunar schedules that run out.** (a) One Telegram message 14 days before the last date. (b) Automatic continuation into the next adjacent, qualified and
published period. No gap, no repeated date, and never past published dates.

**WP11. Remove the approval locks.** Done, see [the note](M4-PARSER-UNLOCK.md). Three M2 locks refuse any edit to the old parser. The byte comparison goes for `recurring_intent.py`, `beta_preview.py` and
`test_beta_cycle1.py` only; their tests, the other 69 reviewed files and review stay.

## Do not build

- A cloud or paid model, a confidence score, or a parser that learns from messages.
- A second set of buttons, tables or approval steps. Confirm stays the only way to save.
- Memory of conversations in the database, or a log of the owner's sentences.
- Calculated festival dates, yearly festival reminders, fasting rules, or places other than Delhi.
- New Python packages, or a rewrite of the lunar calculation.
