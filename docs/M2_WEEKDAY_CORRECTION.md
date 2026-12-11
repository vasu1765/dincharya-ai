# M2 weekday and relative-date correction

Scope: prevent misleading proposals. Where syntax is unsupported or conflicting the parser asks for clarification
instead of guessing. No new language capability beyond the PD product decision.

## Convention

Weeks are ISO Monday-Sunday in IST. A bare singular weekday ("Friday") is ONE appointment on the soonest date
whose start time is still in the future (today counts if the time has not passed). "this Friday" is the Friday
of the current week (clarify if already past); "next Friday" is the Friday of the following week. "every/each/
weekly on/plural" ("Fridays", "हर शुक्रवार") stay weekly. "the day after tomorrow" (any spacing) is today+2 in the
`at` form. Implemented in `recurring_intent.weekday_date` / `parse_recurring` and `feedback_intent.civil_relative`.

## Behaviour (now = Fri 2026-12-11 10:00 IST)

| Input | b7bc839 | Now |
|---|---|---|
| Schedule yoga Friday at 7 AM | weekly 12-18 | once 12-18 |
| Schedule yoga Friday at 11 AM | weekly from 12-11 | once 12-11 |
| Schedule yoga every Friday at 7 AM | weekly | weekly (unchanged) |
| Schedule yoga Fridays at 7 AM | clarify | weekly |
| मुझे योग शुक्रवार को 11:00 बजे | weekly | once 12-11 |
| Schedule a call next Friday at 5 PM | weekly, title "a call next" | once 12-18, "a call" |
| Schedule a call this Friday at 9 AM | weekly, "a call this" | clarify (past) |
| Schedule a call the day after tomorrow at 8 AM | once 12-12, "a call the day after" | once 12-13, "a call" |
| Schedule a call day  after tomorrow at 8 AM | once 12-12 | once 12-13 |
| Schedule a call on Friday at 8 AM | weekly, "a call on" | once 12-18, "a call" |
| Schedule a 15 minute standup tomorrow at 9 AM | once, duration in title | clarify "for 15 minutes" |
| Schedule a seventy minute call Friday at 8 AM | weekly, duration in title | clarify |
| Schedule a call at 9 AM Friday at 8 AM | weekly, "a call at 9:00 AM" | clarify |
| Schedule yoga each day tomorrow at 8 AM | once, "yoga each day" | clarify |
| Schedule each Friday at 8 AM | weekly, title "each" | clarify |
| Schedule a call Monday every Friday at 8 AM | weekly, "a call Monday" | clarify |
| Schedule yoga next Fridays at 8 AM | clarify | clarify |
| Schedule Turn the lights on daily / every Friday at 8 AM | daily / weekly, title kept | identical |
| Schedule "30 Minute Meals" daily at 8 AM (quoted) | daily, title kept | identical |
| Schedule Turn the lights on tomorrow from 8 AM to 9 AM | resolved, 60 min | identical |
| ... the day after tomorrow from 8 AM to 9 AM | resolved, title "a call the day after" | clarify |
| Schedule a call parso at 8 AM; मुझे योग परसों को ... | clarify | clarify (explicit message for Schedule form) |
| Book yoga Friday / parso at 8 AM | clarify (no deterministic preview) | identical |

Residue rule: an unquoted title may not contain a duration (any token before min/hour units, English or
Hindi/Hinglish), a clock time, an ISO date, a weekday word, today/tomorrow/day after (tomorrow)/parso, this/next
before a weekday, or each/every day or daily. A quoted title ("..." or curly quotes) is never rewritten or checked.
Model fallback: a `civil_weekly` model result is refused when the request names a singular weekday outside quotes
without every/each/weekly/daily/plural/"once a week"; definitive parser clarifications (`DefinitiveClarify`) are
not offered to the model.

## Deliberately removed (relative to review cycle 1)

- "Book" to "Schedule" rewrite in `civil_relative`: "Book ..." behaves as at b7bc839.
- `parso`/`परसों` resolution (CIVIL_WHEN, Hinglish, `civil_relative`, ranges): `Schedule ... parso ...` now
  clarifies; other forms are unchanged from b7bc839.
- Day-after-tomorrow and extra relative clauses in `from ... to` ranges: clarify (residue), only
  today/tomorrow ranges work as before.
- Trailing-"on" residue rule and the `on` prefix before every/each (only `on <weekday>` and
  `on this/next <weekday>` consume "on").

## Known limitations

- Unquoted titles containing weekday words, "Happy hour"-style unit words, or clock digits now clarify; quote them.
- "Fridays" plural is now accepted as weekly (it clarified before).
- Transliterated weekday names (shukravar) still clarify; Hindi "कल/आज" unchanged.
- `Book ...` weekday and `parso` forms still reach the model fallback as at b7bc839 (guard prevents weekly for
  singular weekdays); `Schedule ... parso` clarifies without the model.
- Source-adoption SHA pins (`docs/m2-release-readoption.json`) need owner re-adoption for the edited files.

## Proposed verification scope for an independent reviewer

1. Run `tests/test_m2_weekday_dates.py` and the table above through `civil_relative` + `beta_preview.preview`.
2. `daily_live.LiveReview.model_candidate` returns None for `Schedule yoga this Monday at 8 AM`; `model_result`
   refuses weekly for `Put "Each Breath" on my Friday at 8 AM` and accepts it for `... Friday at 8 AM, repeating once a week`.
3. `local_intent.recognize(..., allow_duration=True)` for the three range inputs above and `Book a 15 minute call
   tomorrow at 8 AM` (clarify).
4. Regression sample of accepted grammar: daily, every Friday, `on YYYY-MM-DD ... for 45 minutes`, `from 9 AM to 10 AM`,
   Hinglish `kal/aaj`, `every year on MM-DD`, lunar, quoted titles.
