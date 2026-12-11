# FS-05 Civil (Gregorian) recurrence

**Purpose:** daily, weekly and yearly Gregorian rules, their projection into occurrences and reminder slots, and rolling extension.

**Sources:** `dincharya/recurring_intent.py: parse_recurring`, `database/personal/0001_civil.sql`, `0011_duration.sql` (`project_candidates`, `materialize_candidate`, `roll_forward`), `0033_one_off_confirmation_reminders.sql`; `dincharya/daily_live.py: run` (hourly `roll_forward`); `docs/M2_REMAINING_GATES.md` (P2/2D); `docs/M2_COMPLETION_READINESS.md`.

**Highest evidence level: E3 Synthetic native.** Native attempt 3 at `8cdd161` (10 Dec 2026): runs 5 and 6 every clear occurrence carries the requested offsets (daily 401 x [0, 15], weekly 57 x [60]); run 7 preserved 864 slots across e0034/e0035; unified 972/972 at `ae68c7f`. Parsing is E2. No E4/E5.

Related: [FS-04](FS-04-schedule-management.md), [FS-13 reminders](FS-13-reminders.md), [FS-15](FS-15-lifecycle-changes.md).

## Register mapping
| ID | Class | Note |
| --- | --- | --- |
| SCH-05 | R (E3) | lifecycle |
| REM-01 | R (E3) | multiple offsets across every occurrence |
| REM-04 | R (E3) | silent rule persists with empty slot sets |
| REM-05 | R (E3) | bounded wording persisted offsets |
| SCH-07, PAN-09 | I | recurrence confirmation on real lunar rules (FS-06), not civil |

## FS-05.1 Daily, weekly, yearly and one-off rules
- **Requirement identifier:** FS-05.1
- **Purpose:** repeat an appointment on a Gregorian cadence.
- **Supported commands and natural-language inputs:** `Schedule Walk every day at 6:30 AM; none`; `Schedule Study every Friday at 4:30 PM; 15 minutes before`; `Schedule Anniversary every year on 07-15 at 7 AM; at start`; Hindi/Hinglish `daily`, `roz`, `har din`, weekday names, `har saal`.
- **Preconditions:** admitted owner; interval is always 1.
- **Business rules:** daily and weekly start today, or tomorrow if the time has passed; weekly aligns to the named weekday; yearly picks the next eligible MM-DD (29 Feb skips common years, searched up to 9 years). Title 1 to 80 printable characters. Offsets 0 to 10080 minutes, at most nine, distinct; `none` means silent. Projection horizon is 400 days from today, extended hourly by `beta.roll_forward()`; only future slots are created. Slots older than the activation `lookback` (5 minutes by 0030/0031) are cancelled, not delivered late.
- **Step-by-step process flow:** as FS-04.1; on Confirm `project_candidates` iterates dates, `materialize_candidate` inserts the occurrence and one slot per offset.
- **Relevant state transitions:** rule `active -> cancelled|replaced|paused`; occurrence `enabled`; slot `pending -> sending -> sent|uncertain|cancelled`.
- **Approval requirements:** Confirm; civil rules accept `; automatic`, but `; manual` is rejected.
- **Expected outcomes:** rule page shows cadence, next occurrence, reminders.
- **Error handling:** "Use a daily or weekly rule, every year on MM-DD, on YYYY-MM-DD, or an explicit annual lunar rule."; "Give a valid Gregorian month and day."; "The request gives conflicting reminder preferences."
- **Edge cases:** rolling projection isolates a clashing occurrence into `beta.projection_conflict` and withholds it without stopping others (see FS-10, FS-12).
- **Database impact:** `beta.proposal`, `beta.occurrence`, `beta.slot`, `beta.projection_conflict`; `project_candidates`, `materialize_candidate`, `roll_forward` (0001, 0011).
- **Implementation paths and relevant functions:** `recurring_intent.parse_recurring, notification`; `daily_live.run` (projection every 3600 s).
- **Associated automated tests:** `tests/test_recurring.py`, `tests/test_duration.py`, `tests/test_reminder_worker.py`, `tests/duration_acceptance.sql`, `tests/integration/rem01_confirmation_native.py`.
- **Manual acceptance examples (placeholders):** create the Daily and Weekly examples above; `/rules` shows both with next occurrence.
- **Known limitations:** no intervals other than 1, no end date, no monthly civil rule, no time zones other than IST.
- **Evidence level:** E3.

## Open inconsistencies
- Register REM-01 text says "max nine distinct supported offsets"; code enforces 0 to 10080 minutes (7 days) in SQL and parser alike, consistent, but the user-facing help only shows minutes and hours.
