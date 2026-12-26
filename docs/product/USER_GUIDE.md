# Dincharya user guide

**Purpose:** how the owner uses the Telegram bot, with a complete command reference.

**Sources:** `dincharya/daily_live.py`, `dincharya/daily_queries.py`, `dincharya/daily_review.py`, `dincharya/preference_review.py`, `dincharya/lunar_natural.py`, `tests/test_help_surface.py`. Behaviour is described at the base commit; nothing here is a claim of live operation (see [LIMITATIONS](LIMITATIONS.md) and [FS-01](functional/FS-01-telegram-interface.md)).

## Basics
- One owner, private chat only. Everyone else is ignored silently.
- Send one short single-line message (up to 1000 characters). Messages older than 60 seconds are ignored.
- All times are IST (Asia/Kolkata). The panchang location is Delhi.
- Every change shows a preview first. Nothing is saved until you press Confirm.
- Voice, photos, videos and documents are not processed.

## Command reference
| Command | What it does | Reply or error |
| --- | --- | --- |
| `/help` | Shows commands and examples | Help text |
| `/today`, `/tomorrow`, `/upcoming` | Agenda for today, tomorrow, next seven days | Dated list, "No appointments in this window." |
| `/rules [1-17]` | Active rules, six per page, with Modify/Cancel (and Pause) buttons | "No active rules on this page." |
| `/paused [1-17]` | Paused civil schedules with Resume buttons (only when conflict review is enabled) | "No paused civil schedules on this page." |
| `/held` | Review held occurrences (only when conflict review is enabled; see [FS-12](functional/FS-12-held-occurrences.md)) | "Conflict review is not enabled." / "No held schedule needs dismissal." |
| `/date` | Today's date | `Friday, 11 December 2026 · IST` |
| `/status` | Reminders due, delivery uncertain, replies needing review, occurrences withheld by conflict | one line |
| `/panchang [date or question]` | Delhi Tithi for a date (default today) | See [Panchang](#panchang-questions) |
| `/details <question>` | Same with transitions and provenance | longer text |
| `/observance janmashtami 2025` or `2026` | Reviewed observance dates | other years: needs reviewed source |
| `/settings`, `/settings set FIELD VALUE` | Show or change defaults | preview with Confirm/Reject |
| `/abort` | Drop an unfinished question | "Cancelled the unfinished request. Nothing was changed..." |
| `/modify <rule-id> Schedule ...` | Advanced: replace a civil rule by id from `/rules` | prefer the Modify button |
| `/lunar-rule <profile-hash> first\|auto HH:MM TITLE[; duration N][; reminders]` | Advanced: bot-generated form for a reviewed lunar profile | "This profile has no eligible reviewed date." |

`/cancel` is not a command; cancel from `/rules`.

## Buttons
| Button | Where | Effect |
| --- | --- | --- |
| Confirm / Cancel | every schedule preview | Save or discard; press once |
| Modify n / Cancel n / Pause n | `/rules` | Modify: then send `Replace with Schedule ...` within 5 minutes. Cancel: asks Confirm / Keep rule. Pause: reviewed preview |
| Resume TITLE | `/paused` | Reviewed resume preview |
| Confirm / Reject (Hindi: पुष्टि / अस्वीकार) | settings change | Apply or discard |
| Approve conflict override, Details, Keep schedules | clash review | see [FS-11](functional/FS-11-conflict-override.md) |

Rule buttons last 15 minutes; open `/rules` again if they stop working.

## Schedule an appointment
Examples (from `/help`; all are tested to preview):

- Once: `Schedule Dentist tomorrow at 5 PM; 1 hour before`
- Daily: `Schedule Walk every day at 6:30 AM; none`
- Weekly: `Schedule Study every Friday at 4:30 PM; 15 minutes before`
- Yearly: `Schedule Anniversary every year on 07-15 at 7 AM; at start`
- Several reminders: `Schedule Visit tomorrow at 4 PM; 1 day before, 1 hour before`

Also accepted: `on 2026-12-20`, `in 30 minutes`, `please schedule`, `book`, `create`, `add`.

### Natural-language forms

- Duration: `Schedule Review tomorrow at 9 AM for 90 minutes`, `... for one hour`, `... from 6 PM to 7:30 PM` (1 to 1440 minutes; overnight needs start plus duration). Add `; point` for a zero-length appointment (not with a duration).
- Reminders after a `;`: `none`, `at start` (also `on time`, `when it starts`), `15 minutes before`, `1 hour before`, `2 days before` (also `in advance`, `ahead`, `early`). 1 minute to 7 days, up to nine, each once. Without a `;` clause your saved default applies.
- Hindi and Hinglish: `aaj subah 7 baje Walk schedule karo` (today only; `kal` asks for a date), `आज की तिथि क्या है`, `aaj mera schedule kya hai`, weekday names such as `सोमवार`, offsets such as `15 मिनट पहले`.
- Questions, negations and "what if" never schedule: "Can you schedule X?" asks you to state it explicitly.

Typical replies: preview `Title / Once · 15 Dec 2026 · 05:00 PM IST / Reminders: ...`; after Confirm "Confirmed · Title". Clash lines `Conflict: overlaps 'T' at 17:00 (60 min).` and "Time already occupied" if a clash is confirmed. "Replacement confirmed", "Future schedule cancelled", "Preview expired", "Already confirmed".

Common errors: "Give a future appointment time.", "What time should it start in IST?", "Give a duration from one minute to 24 hours.", "Specify reminder offsets, at start, or none.", "This recurrence needs a separate review.", "I couldn't resolve that request safely. Try /help or give an explicit date and time."

## Read commands
Full phrases also work: "What is my schedule today", "What is scheduled for tomorrow", "What are my upcoming appointments", "What recurring activities have I scheduled", "What is the reminder status", "What is the date today", "What can you do". The agenda shows start, end, duration and "Ongoing" or "Time elapsed"; points say "Duration unspecified".

## Panchang questions
- `/panchang`, `/panchang 2027-03-20`, `What was the tithi in Delhi on 6 December 2023 at 7:30 AM?`, `What is the tithi today`, `tithi tomorrow`, then `and at 9 PM`.
- Delhi only; years 1900 to 2100. Dates close to a Tithi change at sunrise are shown as withheld.

## Lunar (Tithi) reminders
- After a Panchang answer: `Remind me "Anniversary" every year at 7 AM; Purnimanta; ordinary; review` (this year, next year, every year, every month).
- Direct: `Schedule yoga every Krishna Dashami at 7 AM`, `... every Dashami in both Pakshas at 6 AM`, `... every Shukla Purnima at 6 AM`. The bot asks one missing question at a time, then: "Approve the first occurrence only, or automatic future occurrences?" Answer `first only` or `automatic`.
- Historical: `I was born on 6 December 2023 at 7:30 AM in Delhi. Remind me every year at 7 AM; Purnimanta; ordinary; review` (event sentence, then request).
- Options: Amanta/Purnimanta, ordinary/Adhika, repeat review/first/last, instant/sunrise basis.
- Dates without published reviewed coverage, skipped, repeated or too-close-to-sunrise dates are withheld, never replaced by a civil date. Festivals, fasting and observance scheduling are unavailable.
- Errors: "No unique qualified lunar profile is available for this rule. No schedule was proposed.", "Reply first only or automatic.", "Give one answer."

## Settings
`/settings` lists: language (en, hi, hinglish), location (delhi), timezone (Asia/Kolkata), lunar_convention, intercalation, repeat_policy, birth_basis, observance_preferences, default_duration (minutes or `point`), reminder_offsets. Change: `/settings set default_duration 30`, then Confirm. `unset` resets. Applies to new proposals only.

## If something goes wrong
Send `/abort` to drop a half-finished request; it never changes saved schedules. Unknown or unclear input gets a single short clarification. See [TROUBLESHOOTING](../operations/TROUBLESHOOTING.md) and [GLOSSARY](GLOSSARY.md).

## Open inconsistencies
- `/help` lists commands without `/held`, `/paused`, `/modify`, `/lunar-rule`; those are reachable but not in help text.
- Hindi/Hinglish support is limited to the phrases above.
