# REM-01: one-off civil reminder confirmation

Scope: the ordinary Telegram confirmation callback for a one-off (`once`) civil
rule, through `LiveReview.callback_update` → `JournalGateway.decide` →
`beta.journal_decide` → `beta.ui_decide_v2` → `beta.project_candidates`.

Evidence: `tests/test_rem01_confirmation.py`. It runs a fresh networkless
`postgres:17` container (pinned image ID), all `database/personal` migrations
and invented identities 101/102. Its Python phase runs in the pinned
application image with an in-memory `Recorder` transport. PostgreSQL's
clock cannot be pinned, so each 07:00 scenario uses equivalent relative start
times on minute boundaries with offsets `[60, 0]`.

## Observed at `101a861`, before the change

| Scenario (07:00 equivalent) | Approval lead | Committed slots | Owner confirmation |
|---|---|---|---|
| Approved before 06:00 | ≈ 91 min | `60` and `0`, both `pending` | `Confirmed · Walk 23001` + date/time only |
| Approved at 06:30 | ≈ 31 min | `0` only | `Confirmed · Walk 23002` + date/time only |
| Preview 05:55, approval 06:05 | preview ≈ 60m49s, approval ≈ 59m59s | `0` only | `Confirmed · Walk 23003` + date/time only |

PostgreSQL behaved correctly. Elapsed offsets were neither saved nor sent.
Every preview listed `Reminders: at start, 60 min before`. The confirmation
then gave no reminder information, so the owner was not told that the
60-minute reminder had been dropped in the second and third scenarios.

## Change

* New read-only migration `0033_one_off_confirmation_reminders.sql`: function
  `beta.ui_decision_reminders(actor, bot, proposal)`. It is owner- and
  ownership-checked through `beta.ui_owner` and granted only to
  `personal_gateway`. For an active one-off rule it returns each stored
  offset and whether that offset has a committed slot row.
* `Review.callback`: after a fresh `active` decision, and only on the personal
  schema (`decision_reminders`), the edited confirmation appends
  `Reminders: <saved>` and, if any offsets were not saved,
  `Already passed, not sent: <elapsed>`. It uses the same wording as the
  preview.

The following are unchanged: the decision transaction, journal intent and
commit, callback replay (`answerCallbackQuery` notice) and owner authorization.
Recurring rules, change and replacement outcomes, slot projection, parsing and
the worker are also unchanged. No elapsed reminder is created or sent.
Historical migrations are untouched. `docs/daily-release.sha256` is
intentionally not advanced. Its entries for `dincharya/daily_review.py` and
`dincharya/personal_recorded.py` will not match until a reviewed release
advances it.

## After the change

The same three scenarios end with, respectively:
`Reminders: at start, 60 min before`;
`Reminders: at start` / `Already passed, not sent: 60 min before`;
`Reminders: at start` / `Already passed, not sent: 60 min before`.
