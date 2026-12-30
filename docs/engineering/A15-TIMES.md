# A15 · Compare study times

Use an existing study goal and send `/plan preview Algebra | Mon Wed 7pm 45 min | Sat 10am 60 min`.
The reply lists the next local week in start order, sums all 150 minutes, shows the budget and flags meetings outside study windows.
Enter two to seven groups. Each group uses the existing weekday and clock grammar, with an explicit length in minutes.
Overlapping requests, including a session that would run into Monday from Sunday, need a new time. Touching intervals are allowed.
Each slot has its own first eligible date. A time already reached today rolls to its next week.

This branch compares times. Existing confirmed schedules, reminders, topics and learning reports stay in place.
`/plan` still saves one shared start time. A week preview has no Save or Confirm button.
The allocator can omit dates in a projection. Skipping a date from chat remains a calendar operation on a confirmed rule.

Six focused checks passed including duplicate clocks, midnight, a skipped week, and one clock already past.
`scripts/l2test.py --suite study --case L2-AD-WEEK-PREVIEW` passed using PG17, the worker and synthetic Telegram.
It recorded prior study progress, installed an active plan, asked for both a possible week and conflicting times, then compared
the full plan list, active rule and the earlier report. Neither query created a proposal.

## Remaining work before one approval can save both times

The current query `adhyayan.current_rule` follows a replacement chain and returns exactly one active rule per goal. The existing approval accepts
one rule. Calling it twice exposes a partially installed week if the second clock conflicts or fails.
Keep an owner-bound group revision with the exact proposed weekdays, time and duration of each member. Preview every conflict together.
A single confirmation must recheck the goal version, every old revision and calendar conflicts in one transaction.
An error on the second member must restore the original group, all existing sessions and every earlier report.
Move, skip and progress callbacks must resolve the member by its rule and session. Test a Sunday boundary and a stale preview across restart.
Exercise a filled upgrade, rollback and export before making the new option writable. No personal data or model access is needed for this work.
