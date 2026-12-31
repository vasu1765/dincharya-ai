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

## Atomic creation trial

Run `scripts/l2test.py --suite study --case L2-AD-GROUP-ATOMIC` in the existing disposable PG17 harness.
The worker sends two ordinary weekly calendar previews for an invented goal through the local Telegram simulator.
After both arrive, the harness captures the goal version, complete proposal rows and received message IDs.
The case exercises initial creation on a goal with an earlier report and no previous plan.

The test administrator creates a temporary SQL function in a rollback-only transaction.
Under the calendar lock it rechecks the actor, bot, epoch, goal, exact receipts, full rules and expiry.
Each member goes through the ordinary calendar decision and reminder materializer.
A changed goal, expired second preview, duplicate member, mismatched message or replay must fail.
An ordinary appointment approved after preview overlaps only the second member.
The resulting range conflict must undo the first member, its dates, reminders and study link.
The case compares the prior report and goal version and rolls back even the successful trial.

The temporary function takes the harness snapshot as input. No application role receives access.
For chat approval, persist that exact member set and goal revision at review time, bind them to a single
received group preview and journal operation, and prevent individual approvals. Integrate replacement,
member selection, restore and export before enabling Confirm. The ordinary single-rule read currently
selects just the newest active or paused proposal. The trial deliberately keeps paired rules out of that view after rollback.

## Transaction trial on a disposable database

The last version of L2-AD-GROUP-ATOMIC passed in 11.4 seconds on WSL, including the duplicate-member
and crossed-message checks. PG17 and the worker produced two calendar previews. A temporary SQL function then checked
the exact proposal versions and receipts together. A late conflict left both proposals uncommitted. Earlier progress and calendar
slots matched the prior state. The enclosing test transaction rolled back every activation. Keep the chat preview read-only
until an owner-visible group control binds both proposals and replacement of an existing plan is atomic.

## Replacement on a populated week

The follow-up also tests replacing a pair after initial creation. Four real preview receipts come from the locally simulated conversation.
The session-local allocator locks the goal and active or paused plan members before comparing their whole revision,
coverage and individual dates. It retires the two outgoing rules with the existing calendar change function,
then rechecks and inserts both incoming rules inside the same statement. One goal version advances. The test fixture
supplies the group snapshot, so this trial grants no application role the ability to confirm either group.

The first replacement test reached a conflicting change-review id when the same member was supplied twice.
The function now refuses duplicate transport requests before retiring anything. The PG17 journey passed in 13.2 seconds with
a partial old member set, duplicate new member, wrong receipt on member two after retirement, a valid replacement, replay
and a conflicting external appointment. Failure left the original active times and every outstanding reminder in place.
The temporary successful path left exactly the requested two times active and the same earlier study report.
The outer rollback discarded the temporary function and all changes it made.

The owner-visible confirmation, crash recovery around an actual group send, editing individual dates across the linked rules and
reading the full group from the regular plan, export and restore views still require integration. The preview remains read-only.

## One date on each member

`scripts/l2test.py --suite study --case L2-AD-GROUP-DATES` passed on disposable PG17 in 15.0 seconds.
The fixture committed a two-member week inside the temporary database so the separate worker could see it.
Only the test administrator session could invoke the temporary group function. The worker used ordinary calendar
buttons on simulated Telegram to skip a Monday and move one Saturday. The other dates stayed at the original times.

A trial replacement used the current goal version but the membership snapshot from before both edits.
It failed with P1501. The complete calendar snapshot, reminder ids, states and due times, prior report
and goal version matched the edited week. The restore validator found zero violations.
The harness disposed of the database. Linking one chat approval to all members and reading them as one
editable study plan still require the group integration above.
