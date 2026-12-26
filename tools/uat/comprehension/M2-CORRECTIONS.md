# M2 mandatory corrections from the comprehension baseline (prepared, not implemented)

Source: offline dispatcher evaluation of release b7bc839 (mock model mode), categories per
`matrix.CATEGORY_RULES`. Only category 2 (misleading proposal) findings are listed; categories 5–8 are
deferred by the PD's feature-first direction. Implementing these changes the live release and therefore
needs its own assignment, independent review and attended release; nothing here is deployed.

## Findings (category 2: functional correctness, M2-mandatory: fix or safely reject)

| Case | Input (tag elided) | Preview produced | Wrong |
|---|---|---|---|
| DT-013 | Schedule a call the day after tomorrow at 8 AM | "a call the day after", once, **tomorrow** 08:00 | date (one day early), title |
| DT-011 | Schedule a call next Friday at 5 PM | "a call next", **weekly** every Friday | frequency, title |
| DT-014 | Schedule a call next Monday at 8 AM | "a call next", **weekly** every Monday | frequency, title |
| NL-EN-027 | Schedule a 15 minute standup tomorrow at 9 AM | "a 15 minute standup", once, no duration | duration ignored, title |

Deferrable (category 8, usability): UNS-010 "Schedule something tomorrow at 5 PM" previews the title
"something". The preview is a literal reading the owner can cancel; no date, time or recurrence is wrong.

## Root cause (one site)
`dincharya/recurring_intent.py` civil parser (`~l.135–152`): the lazy title group `(.+?)` takes all text
before the recognised date word (`tomorrow` after upstream normalisation, a bare weekday, `on YYYY-MM-DD`).
The title guard at `~l.148` rejects only recurrence words (`every|daily|weekly|…`), so relative-date and
duration words remain in the title, and a bare weekday preceded by `next` is read as a weekly rule.

## Minimum correction (safe rejection, no parser rewrite)
Extend the existing `civil_only` title guard (`~l.148`) to raise the existing clarification
`"Give one activity, one recurrence and one start time."` (or a dedicated "Give an exact date as
YYYY-MM-DD, today or tomorrow, and a duration as 'for N minutes'.") when the extracted title contains:
- relative-date residue as a whole word at its end or anywhere: `next|this|coming|following|after|before|
  day after|tonight|today|tomorrow|yesterday|parson|परसों|kal|कल` or a weekday name;
- duration residue: `\d+\s*(?:-\s*)?(?:minutes?|mins?|hours?|hrs?|मिनट|घंटे|घंटा)`.
Result: DT-011, DT-013, DT-014 and NL-EN-027 become correct clarifications instead of misleading
previews. Supporting "next Friday" or "15 minute" properly is a later comprehension enhancement.

## Product question for the PD (not a defect)
A bare weekday (`Schedule yoga Friday at 7 AM`) creates a weekly rule. If the owner expects a single
occurrence, that is a functional-correctness issue; if weekly is intended, the preview's "Every Friday"
line already discloses it. Recommend confirming the intended meaning before changing it.

## Required regression tests (with the fix)
The four inputs above yield a clarification and no `reserve_preview`; existing accepted forms
(`Schedule X tomorrow at 9 AM`, `Schedule X every Friday at 7 AM`, `Schedule X on YYYY-MM-DD at HH:MM
for 45 minutes`, Hinglish `kal subah 7 baje X schedule karo`) still preview unchanged; titles that merely
contain such letters inside a word (e.g. "Nextcloud sync", "Afterschool") are unaffected (word boundaries).
