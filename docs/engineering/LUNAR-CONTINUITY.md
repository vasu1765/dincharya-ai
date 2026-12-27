# Lunar continuity: warning and continuation

Problem: a repeating lunar rule ended silently with the calendar period it was created in, although the next checked period was published.

## Which design fits the approval contract

An approval covers a typed rule (Tithi, Paksha, month naming, time, length, reminders) and "first only" or "later dates too". The bot already
adds later dates under that approval without a new journal entry: a yearly rule is projected 400 days ahead by `roll_forward`. Continuing a
lunar rule into the next checked period is the same kind of projection, **if the preview said so**. Previews until now named an end date.

| Rule | What happens |
| --- | --- |
| Confirmed with the new preview text | Continues by itself. One message says what was added, until when, with a Cancel button. |
| Confirmed earlier ("until 15 March 2027") | Never extended without a tap. The warning has one button, `Continue until …`, which opens the ordinary preview. Confirm creates a new rule for the next period, through the ordinary journaled approval. |
| First date only, or one-time | No continuation and no warning. |

Rejected: extending old rules in place (the owner approved an end date), and creating new rules automatically (a journal approval without a tap).

## Continuation

- The same rule gets one more member per Paksha in `beta.lunar_rule_member`. Projection, conflict review, withdrawal and the delivery check
  already work per member, so few functions change. Added members use positions 0, -1, … (first Paksha) and 3, 4, … (second),
  so `position > 1` still means "both Pakshas". There is no fixed number of periods.
- The next period must be published, qualified, not withdrawn, start exactly on the day the last one ends, and be the only one covering its
  days. A lunar date chosen by both periods stops the continuation. Both Pakshas continue together or not at all, and
  both next periods need the same kind of evidence, as for a new request.
- It happens at the next hourly projection, not at the boundary, so the times are reserved and conflicts appear early (400-day horizon).
- A conflict is an ordinary one: nothing is double-booked and the usual conflict message asks. Only the overlapping date is held, also for
  a "both Pakshas" rule (`e0039_03`). Skip leaves out only that date. If the overlap ends before the owner answers, the next hourly
  projection adds the date by itself. Each date counts by itself, also when only one Paksha still has dates ahead. Only the first
  approval needs a date for both.
- A question about a whole "both Pakshas" batch that was open before `e0039_03` still covers that batch, as its message says.
- An error in one schedule leaves only that schedule as it was. Other schedules and due reminders go on. The worker log has a line
  `operation=projection`, `/status` names the schedule, and the update is tried again every hour.
- If the next period is published only after the old one ended, the rule still continues with the dates ahead.

## Warning

- From 14 days before the last covered day until that day: active, automatic rules whose calendar cannot be continued by itself.
- Not when another active schedule with the same title and time already covers the following period for each Paksha. If that
  schedule starts so late that known dates in between are missing, the warning is sent.
- Late after downtime, never after the last covered day, never under STOP.

## Delivery

`beta.lunar_notice` holds one row per rule, kind and end date. The row is committed first, and `started_at` immediately before the
message goes to Telegram. After a crash, a message that was not started is sent, and a started one is never repeated. The cost: if the
process dies in the instant between the start and the network, the message is lost. When Telegram
certainly got nothing (STOP, no connection, a refusal), the row is removed and the message is tried again after five minutes.

## Database file

`database/experimental/m4/e0039_01_lunar_continuity.sql` is needed: the approved wording and the sent messages must survive a restart and a
restore, and the projection functions live in the database. It adds two tables and changes no stored row. Without it the bot behaves as before.

Tests: `scripts/l2test.py --suite lunar` and `tests/test_lunar_continuity.py`.

## Limits

- Not covered: the older rules made from a past date (`lunar_schedule`, monthly Dashami). They do not use calendar periods.
- Withdrawing any period of a continued rule stops the whole rule, as it already does for "both Pakshas".
- If the bot stays off for one complete later period, continuation stops there: the periods are no longer adjacent.

**Accepted limits.** A stop of the program in the moment between "sending started" and the request to Telegram loses that one expiry warning; `/rules` still
shows the last date. New lunar periods are published only while the bot is stopped, and every start projects first, so a warning cannot overtake a
continuation that is about to happen.
