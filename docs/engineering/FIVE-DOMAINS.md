# What each of the five personal domains can do

The [personal roadmap](../PERSONAL_ROADMAP.md) and [decisions D32–D35](../DECISIONS.md) set the order and limits.
The [Dincharya and Adhyayan assessment](PERSONAL-REQUIREMENTS-A.md) and the [other three domains](PERSONAL-REQUIREMENTS-B.md)
describe the M5 baseline. Their examples include suggestions. Use the release records below to tell which features actually shipped.

**Personal acceptance through M4.** The owner passed both Sanskrit requests in M3 and the ordinary request in M4, plus all required maintenance,
restore and functional checks. M4 is the last recorded installation. The [sequential upgrades](PERSONAL-UPGRADES.md) start at M5.
M5, M6 and M7 passed engineering qualification. M8 and M9 passed disposable PG17 worker journeys and upgrade rehearsals, including rollback and recovery. Use the fixed revisions in the sequential procedure. Each milestone delivers one usable part of the personal roadmap.

## Dincharya · calendar and daily operation

- **In use through M4.** Civil and supported lunar schedules, reminders, previews, changes, skip or move a date, agenda, Panchang,
  checked festival dates and lunar continuation. English, Hindi and Hinglish requests use deterministic parsing. See [M4](M4-RELEASE.md).
- **Qualified for later installation.** [M5](M5-RELEASE.md) adds Later and Done, an optional morning message, Telegram health and personal export.
  [M6](M6-RELEASE.md) isolates uncertain sends, lists missed reminders after waking, handles messages from downtime and alerts on stops.
  The encrypted Drive copy starts off. Connecting the account and uploading personal backups require separate owner approval.
- **Development drafts.** #69 lists reviewed Delhi dates and explains Ekadashi. #72 adds Hindi help and a reminder example.
  #70 shows logical archive bytes and can protect a named restore. Deletion and automatic cleanup stay separate.
  A14 (#73) reads yesterday’s retained appointments and the worker status of each ordinary reminder associated with those appointments.
  Message confirmation only indicates whether Telegram acknowledged the send.
- **Open work.** Broader everyday language, translated follow-ups, history by specific past weekday and handling a lower update number after inactivity.
  #75 reproduced a dropped message through the simulated Telegram adapter. No owner incident is known. See [daily work](PERSONAL-PACKAGES.md#daily-operation-and-telegram).
- **Calendar gaps.** [Packages 10, 16–19 and G1–G5](PERSONAL-PACKAGES.md#calendar-and-reminders) cover changing lunar rules, limits and exceptions,
  advance warnings for withheld dates, broader festival coverage, Panchang terminology, undated tasks, timed resumption, longer notice, sunrise or sunset
  scheduling and within-day intervals. A sunrise lookup already works. A daily event that follows changing sunrise times is separate.
  [Package 22](CALENDAR-REFRESH.md) still requires publication of the 2028 lunar data by 2 November 2027.

## Adhyayan · learning

[M3](M3-RELEASE.md) supports opt-in goals, topics, resource references, a confirmed weekly plan, topic reminders, explicit progress reports,
history and deterministic spaced revision. M6 adds dated reports for yesterday and easier access to references.
The [plan allocator](../../dincharya/adhyayan/plan.py) uses one start time and duration across a plan's selected weekdays.
A preview can show a study window or limit without enforcing it. Explanations and quizzes use a small fixture set.

[Package 13](PERSONAL-PACKAGES.md#adhyayan) has an optional draft in #71. Save an owner-authored question and answer with `/card`,
then use `/recall` to reveal and rate it once. Ordinary `/quiz` still works. Both synthetic worker journeys, export and migration recovery passed.
#74 adds a weekly preview for two or more times. Saving the group with one confirmation, moving one member and retaining all earlier reports across a group replacement remain open.
The [original learning scope](../M3_ADHYAYAN_SPEC.md#2-scope) also discussed broader learning content.
Uploaded materials, model-written lessons and generated assessment stay deferred. Owner-authored cards need no inference.

## Arogya · routines

[M7](M7-AROGYA.md) counts distinct Indian dates toward a weekly goal. A Done on a chosen reminder and a typed report on the same date count once.
Undo removes the typed record. This week, last week, the morning line and export use these records.
An unmarked day says nothing about what happened. [Requirements B §4](PERSONAL-REQUIREMENTS-B.md#4-arogya-wellness-yoga-nutrition)
also suggests meal notes, owner-written steps and numeric water or sleep records. These remain optional extensions. Medical guidance and passive tracking stay outside scope.

## Vittiya · bills

[M8](M8-RELEASE.md) links a bill to a schedule and accepts a full amount with Undo. The design covers due-date choice, including early and overdue payments,
open bills, the next date, calendar-year totals by payment date and export. **Done closes the reminder. Only an explicit payment closes the bill.**
The [bill journeys](../../tools/l2test/vittiya.py) passed on disposable PostgreSQL. Coverage includes duplicate requests, Undo after restart, moved and skipped dates, replacements and export totals.
[Limits of the first version](M8-VITTIYA.md) include partial payments, expected amounts, notes and bills without schedules.
The invoice register and budgets are separate possibilities in [requirements B §6](PERSONAL-REQUIREMENTS-B.md#6-vittiya-personal-finance-administration).
The accepted scope is bills first. No money movement, bank connection or financial advice.

## Atma-Chintan · daily reflection

[M9](M9-CHINTAN.md) rotates the owner's questions at one chosen time. The first Written or Not today button records one mark.
The owner can inspect seven-day counts, retire a question or turn delivery off. Questions and marks appear in Telegram and backups.
The journal stays outside the chat. The [reflection journeys](../../tools/l2test/chintan.py) passed with restart, unknown outcomes, stale buttons, duplicate presses, off and the morning message.
The weekly intention and its later check-in in [requirements B §5](PERSONAL-REQUIREMENTS-B.md#5-atma-chintan-private-reflection) remain a possible second step.
Private journal analysis, passive monitoring and scoring stay outside scope.

## Choosing further work

Start with a reproducible daily inconvenience from the [work packages](PERSONAL-PACKAGES.md).
Keep separate changes independently testable. Preserve confirmed schedules, payment and learning history on upgrades.
Keep inference deferred and the product personal. Prior commercial numbering, paid services and multi-user features do not determine the release order.
