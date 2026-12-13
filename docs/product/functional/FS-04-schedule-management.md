# FS-04 Schedule creation and management

**Purpose:** how the owner creates, previews, confirms, reads, replaces and cancels ordinary Gregorian schedules, including one-off events, durations and agenda reads.

**Sources:** `dincharya/daily_review.py` (`Review.message`, `callback`, `overlaps`), `dincharya/daily_live.py` (`LiveReview`, `rule_page`, `apply_civil_preferences`), `dincharya/recurring_intent.py`, `dincharya/beta_preview.py`, `dincharya/daily_queries.py`; `database/personal/0001_civil.sql`, `0008_agenda_and_rules.sql`, `0011_duration.sql`, `0013_preferences.sql`, `0033_one_off_confirmation_reminders.sql`; `docs/M2_DURATION_DESIGN.md`, `docs/M2_DURATION_ACCEPTANCE.md`; `docs/M2_COMPLETION_READINESS.md`; `docs/M2_REMAINING_GATES.md`.

**Highest evidence level reached: E3 Synthetic native.** Create, cancel, silent and two-offset flows (SCH-05) and 1000-minute duration persistence (SCH-04, SCH-03) passed on disposable PostgreSQL 17 (native attempt 3 at `8cdd161`, runs 1, 5, 6, 10 Dec 2026; unified 972/972 at `ae68c7f`). `ui_availability_v2` was verified natively at `1027820` (SCH-08). Offline logic is E2 (`tests/test_duration.py`, `tests/test_daily_review.py`, `tests/test_m2_feedback_regressions.py`). No E4 or E5: the M2 candidate has not run against real data or live Telegram.

Related: [FS-05 civil recurrence](FS-05-civil-recurrence.md), [FS-10 conflicts](FS-10-schedule-conflicts.md), [FS-13 reminders](FS-13-reminders.md), [FS-15 lifecycle changes](FS-15-lifecycle-changes.md), [FS-16 owner approval](FS-16-owner-approval.md).

## Register mapping

| Register ID | Class | Handled in |
| --- | --- | --- |
| SCH-03, SCH-04 | R (E3) | FS-04.2 strict clocks, durations 1 to 1440 minutes, natural ranges |
| SCH-05 | R (E3) | FS-04.1 and FS-04.4 create, modify, cancel lifecycle |
| SCH-08 | R (E3) | FS-04.3 agenda labels and availability read |
| SCH-01 | R (E3) | FS-10.1 overlap disclosure |
| SCH-02, SCH-09 | D | duration display polish and complete confirmation summary |
| UX-06, UX-08, UX-09 | D | concise agenda, full saved-policy confirmation, rule filtering |
| REM-02, REM-04, REM-05, REM-07 | R | reminder wording, silent preview, defaults (see FS-13) |
| REM-06 | D | conversational reminder modification |

## Preview and confirm flow

```mermaid
flowchart LR
  A[Typed request] --> B[Local recognition FS-03]
  B --> C[Preferences resolve duration and offsets]
  C --> D[Overlap check FS-10]
  D --> E[beta.ui_draft_v2: proposal reserved, 15 min]
  E --> F[Preview with Confirm and Cancel]
  F -- Confirm --> G[beta.ui_decide_v2: active, occurrences projected]
  F -- Cancel or expiry --> H[Nothing saved]
  G -- exclusion violation --> I[Time already occupied]
```

## FS-04.1 Create a one-off or recurring civil schedule

- **Requirement identifier:** FS-04.1
- **Purpose:** turn one typed request into a reviewed, confirmed Gregorian schedule.
- **Supported commands and natural-language inputs:** `Schedule TITLE (today|tomorrow|on YYYY-MM-DD|every day|every WEEKDAY|every year on MM-DD) at TIME[; reminders]`, also `Schedule TITLE in 30 minutes`, `please schedule`, `book`, `create`, `add`. See [USER_GUIDE](../USER_GUIDE.md#schedule-an-appointment).
- **Preconditions:** admitted owner (FS-01.1); the date is in the future; the title is 1 to 80 printable characters; the first occurrence is within the 400-day horizon when a duration is given.
- **Business rules:** all times are IST (Asia/Kolkata). Recurrence must be exactly once, daily, weekly or yearly with interval one; anything else replies "This recurrence needs a separate review." A past one-off gives "Give a future appointment time." A start time earlier today for a daily or weekly rule moves the start to tomorrow. Reminders and default duration come from the request, otherwise from the saved settings (explicit request over approved preference over safe default; `explicit_offsets` is true only when the text contains a semicolon or "don't remind me"). A proposal expires after 15 minutes. Nothing is saved before Confirm.
- **Step-by-step process flow:** `LiveReview.message` -> `recognize`/`civil_relative` -> `Review.message` -> `beta_preview.preview` -> `apply_civil_preferences` -> `overlaps` -> `reserve_preview` (database `ui_draft_v2` plus `ui_bind_preferences`) -> preview message with buttons -> `Review.callback` -> `ui_decide_v2` (or the journal `decide`).
- **Relevant state transitions:** proposal `draft -> active | cancelled | expired`; on confirm the rule is projected into `beta.occurrence` rows for 400 days and slots for each reminder offset still in the future; hourly `beta.roll_forward()` extends the window.
- **Approval requirements:** owner presses Confirm on the preview (FS-16). With the journal attached the decision is journal-bound.
- **Expected outcomes:** preview text `TITLE`, `Once · 15 Dec 2026 · 05:00 PM IST` (or Daily, Every Friday, Every year on 15 Jul), `Reminders: 1 hour before`; after Confirm the message is edited to "Confirmed · TITLE" with committed reminder status for one-offs ("Reminders: ...", "Already passed, not sent: ...", or "Reminders not scheduled yet (outside the projection horizon): ...").
- **Error handling:** `Clarify` messages from the parser are shown verbatim (for example "Give a valid Gregorian date.", "Use a short activity title."); a database refusal on Confirm shows "Time already occupied" with "Please choose another time."; an expired proposal says "This preview expired. Request a fresh one."
- **Edge cases:** 29 February yearly rules skip common years; `; automatic` is accepted for civil rules but `; manual` is not ("Manual review is available for lunar annual rules."); a replayed request id is idempotent (`ON CONFLICT(request_id) DO NOTHING` plus mismatch check).
- **Database impact:** `beta.proposal`, `beta.ui_call`, `beta.occurrence`, `beta.slot`, `beta.proposal_preference`; functions `ui_draft_v2`, `ui_decide_v2`, `draft_v2`, `project_candidates`, `materialize_candidate`, `roll_forward`, `ui_decision_reminders` (migrations 0001, 0002, 0011, 0013, 0033).
- **Implementation paths and relevant functions:** `daily_review.py: Review.message/callback`, `daily_live.py: LiveReview.reserve_preview, apply_civil_preferences, bind_preferences`, `recurring_intent.py: parse_recurring`, `beta_preview.py: preview`.
- **Associated automated tests:** `tests/test_daily_review.py`, `tests/test_daily_feedback.py`, `tests/test_recurring.py`, `tests/test_m2_context_safe.py` (NoMutationBeforeApprovalTests), `tests/test_rem01_confirmation.py`, `tests/daily_completion.sql`, `tests/duration_acceptance.sql` (native), `tests/integration/rem01_confirmation_native.py`.
- **Manual acceptance examples (placeholder data):** `Schedule Dentist tomorrow at 5 PM; 1 hour before` then Confirm; `/tomorrow` lists "17:00 · Duration unspecified · Dentist".
- **Missed reminders:** reminder slots whose due time is older than the activation `lookback` are cancelled rather than sent late (`database/personal/0001_civil.sql`, `UPDATE beta.slot SET state='cancelled' WHERE state='pending' AND due<now()-a.lookback`); migrations 0030 and 0031 require `lookback = 5 minutes`. Slots already past at confirmation time are not created and are reported as "Already passed, not sent".
- **Known limitations:** no confirmation summary of the complete saved policy (UX-08); one-off offset failures collapse to a generic reason (accepted debt).
- **Evidence level:** E3.

## FS-04.2 Durations, point events and ranges

- **Requirement identifier:** FS-04.2
- **Purpose:** let an appointment occupy time, or explicitly be a point.
- **Supported commands and natural-language inputs:** `... for 1 hour`, `... for 45 minutes`, `... lasting 90 minutes`, `... from 6 PM to 7:30 PM`; Hindi/Hinglish `के लिए`, `ke liye`, `ghante`; `; point` suffix for a point appointment; `/settings set default_duration N|point`.
- **Preconditions:** as FS-04.1; start within 400 days of today.
- **Business rules:** duration is whole elapsed minutes, 1 to 1440 inclusive (the earlier three-digit cap was fixed, SCH-03). `from A to B` requires B after A on the same day; overnight ranges must be given as start plus duration ("For an overnight appointment, give a start time and elapsed duration."). A missing duration is a point event (never an implicit 30 or 60 minutes) unless a saved default applies. `; point` plus a duration is rejected: "Choose either a point appointment or an explicit duration." Zero, negative, fractional, boolean and over-range values fail closed.
- **Step-by-step process flow:** `local_intent.recognize(allow_duration=True)` -> `civil_duration` -> `desired.duration_minutes` -> `ui_draft_v2` with the duration -> occurrences carry `ends` and `duration_minutes`.
- **Relevant state transitions:** as FS-04.1.
- **Approval requirements:** Confirm; the preview states start, end and minutes ("to 15 Dec 2026, 18:00 IST · 60 min").
- **Expected outcomes:** occupied block stored as a half-open interval start to end.
- **Error handling:** "Give a duration from one minute to 24 hours." and "Give one elapsed duration or one start and end time."; "The first duration block must fall within the 400-day scheduling horizon."
- **Edge cases:** overnight blocks cross midnight and appear in the next day's agenda; adjacent blocks are allowed; a point event can sit inside a block at a different start (disclosed, see FS-10).
- **Database impact:** `beta.proposal.duration_minutes`, `beta.occurrence.ends`, exclusion constraint `beta_active_duration`, unique index `beta_active_start` (migration 0011).
- **Implementation paths and relevant functions:** `recurring_intent.civil_duration, parse_recurring`; `local_intent.recognize`; `LiveReview.apply_civil_preferences`.
- **Associated automated tests:** `tests/test_duration.py`, `tests/test_m2_feedback_regressions.py` (StrictTimeAndDuration), `tests/duration_acceptance.sql`, `tests/duration_concurrent.sql`, `tests/duration_availability.sql` (native).
- **Manual acceptance examples:** `Schedule Review tomorrow at 9 AM for 1000 minutes` previews a block ending the following day.
- **Known limitations:** no end-of-block reminders; no durations beyond 24 hours; timezone is fixed to IST.
- **Evidence level:** E3 (runs 1, 5, 6 at `8cdd161`).

## FS-04.3 Agenda, rules and civil date reads

- **Requirement identifier:** FS-04.3
- **Purpose:** show what is planned, and today's civil date.
- **Supported commands and natural-language inputs:** `/today`, `/tomorrow`, `/upcoming` (next seven days), `/rules [page]`, `/date`, `/status`, and the full-phrase aliases listed in [USER_GUIDE](../USER_GUIDE.md#read-commands).
- **Preconditions:** admitted owner.
- **Business rules:** `/today` includes elapsed items; the others show only items not yet finished. An agenda window is at most seven days. Items are tagged "Time elapsed" or "Ongoing"; a point shows "Duration unspecified"; blocks show `HH:MM–HH:MM · N min` (with a date for overnight ends). The SQL returns at most 16 rows and the reply shows 15. `/rules` lists six rules per page with cadence, time, duration, next occurrence and reminders, pages 1 to 17; lunar rules with no materialised occurrence say "No upcoming materialized occurrence". `ui_availability_v2` (read-only, window of at most seven days) reports each block with its end and each point as unknown duration; it is not yet reachable from a Telegram command.
- **Step-by-step process flow:** command -> `beta.ui_agenda_v2` / `ui_rule_page_v2` -> `agenda()` / `rule_page()` text.
- **Relevant state transitions:** none.
- **Approval requirements:** none.
- **Expected outcomes:** a dated list, "No appointments in this window." when empty.
- **Error handling:** `/rules 18` is not matched as a page; an empty page replies "No active rules on this page."
- **Edge cases:** the civil date uses IST, not UTC; an overnight block started yesterday appears today as ongoing.
- **Database impact:** read-only `ui_agenda_v2`, `ui_rule_page_v2`, `ui_availability_v2`, `ui_status`, `ui_projection_conflicts` (migrations 0008, 0011, 0027).
- **Implementation paths and relevant functions:** `daily_queries.agenda, reminder_text`; `daily_live.py: LiveReview.message, rule_page`.
- **Associated automated tests:** `tests/test_daily_feedback.py`, `tests/test_agenda_fixture_matcher.py`, `tests/duration_availability.sql` (native), `tests/test_help_surface.py`.
- **Manual acceptance examples:** `/upcoming` after the previous example shows the Dentist line under its weekday.
- **Known limitations:** SCH-02 (hide unspecified duration) and UX-06 deferred; no free-slot command.
- **Evidence level:** E3 for SCH-08 (`1027820` run 1 `duration_availability.sql`); E2 for formatting.

## FS-04.4 Replace and cancel

- **Requirement identifier:** FS-04.4
- **Purpose:** change a civil rule only through a reviewed replacement or a reviewed cancellation.
- **Supported commands and natural-language inputs:** `/rules` buttons `Modify n`, `Cancel n` (and `Pause n` with the conflict router), then `Replace with Schedule ...`; internal `/modify <rule-id> Schedule ...`.
- **Preconditions:** a rule button from the latest `/rules` page (15 minutes); for replacement a Modify click within five minutes.
- **Business rules:** the target revision is bound at button time; a changed rule is refused. Lunar rules cannot be modified: cancel with confirmation and request a reviewed replacement. A replacement preview may list the rule being replaced as a clash and says so (accepted advisory debt). Cancelling asks "Cancel future occurrences of TITLE?" with `Confirm` and `Keep rule`. A rule edit step is cleared by any other message or `/abort`.
- **Step-by-step process flow:** button -> `rule_edit` or `change_draft` -> preview -> Confirm -> `ui_decide_v2` (replace or remove).
- **Relevant state transitions:** active -> replaced or cancelled; replacement failures leave the original active.
- **Approval requirements:** Confirm on the replacement or cancellation preview.
- **Expected outcomes:** "Replacement confirmed" or "Future schedule cancelled".
- **Error handling:** "Open /rules and choose Modify again before sending a replacement."; "That rule changed. Open /rules for the current list."; "Use Replace with Schedule followed by the complete replacement."
- **Edge cases:** replacing a duration-bearing rule without a duration is refused to avoid erasing the duration.
- **Database impact:** `beta.ui_change`, `ui_change_revision`, `ui_change_revision_v2`, `ui_change_draft_v2`, `apply_change` (migrations 0002, 0011).
- **Implementation paths and relevant functions:** `LiveReview.callback_update, change_draft`; `Review.message`.
- **Associated automated tests:** `tests/test_m2_context_safe.py` (AbortTests, StaleCallbackTests), `tests/test_daily_review.py`, native unified suite.
- **Manual acceptance examples:** `/rules`, `Modify 1`, `Replace with Schedule Dentist tomorrow at 6 PM; none`, Confirm.
- **Known limitations:** pause, resume and lifecycle details belong to [FS-15](FS-15-lifecycle-changes.md); conflict-held occurrences to [FS-12](FS-12-held-occurrences.md).
- **Evidence level:** E3 (SCH-05 modify, pause, resume and conflict lifecycle covered by the unified native suite 972/972).

## Open inconsistencies

- `docs/M2_DURATION_DESIGN.md` proposes a GiST exclusion for enabled duration-bearing occurrences and a free-slot API; the implementation has `beta_active_duration` and `ui_availability_v2` but no Telegram command that exposes availability.
- SCH-01 is described as "proposed point-event overlap warning" in the register; the implementation both warns and blocks (see FS-10).
- The register's "SCH-05 complete lifecycle" evidence cites the unified native suite; the repository does not contain the private evidence files (`SHA256SUMS` of 175 files), so only the summary in `docs/M2_UNIFIED_ACCEPTANCE.md` can be cited.
