# FS-10 Schedule conflict detection and disclosure

**Purpose:** how overlapping appointments are detected, disclosed and prevented. Override, held occurrences and notices are in [FS-11](FS-11-conflict-override.md) and [FS-12](FS-12-held-occurrences.md).

**Sources:** `dincharya/daily_review.py: Review.overlaps`, `database/personal/0011_duration.sql` (`beta_active_start`, `beta_active_duration`, `projection_conflict`, `ui_availability_v2`), `docs/M2_DURATION_DESIGN.md`, `docs/M2_UNIFIED_CONFLICT_OVERRIDE.md`, `docs/M2_COMPLETION_READINESS.md`.

**Highest evidence level: E3 Synthetic native** (SCH-01, SCH-04, SCH-08: attempt 3 `8cdd161` run 1, and `1027820` run 1 availability). No E4/E5.

## Register mapping
SCH-01 R, SCH-04 R, SCH-08 R, SCH-09 D. Advisory debt: a civil replacement preview may list the rule being replaced.

## FS-10.1 Detection and disclosure
- **Requirement identifier:** FS-10.1
- **Purpose:** warn before confirmation and refuse unsafe overlap.
- **Inputs:** any schedule request (FS-04). **Preconditions:** daily profile.
- **Business rules:** intervals are half-open [start, end); touching ends are not clashes. A point (no duration) clashes only at an identical start or strictly inside another block. Only the first proposed occurrence is checked in the preview, using absolute times (overnight handled; if the agenda read is truncated at 16 rows before the proposed end the check fails closed). The preview shows up to three clashes ("Conflict: overlaps 'T' at HH:MM (N min)."), then "and N more", then "This appointment cannot be confirmed as drafted. Change the time or cancel. This check is advisory; confirmation is final." The database is the final arbiter: identical start and overlapping blocks violate `beta_active_start`/`beta_active_duration`, so Confirm returns "Time already occupied. Please choose another time." A point inside a block at a different start is allowed. Rolling projection of later occurrences withholds only the clashing occurrence into `beta.projection_conflict` (counted in `/status`).
- **Flow:** `overlaps` -> preview text -> Confirm -> constraint check; with the conflict router attached, an initial series with clashes presents the override offer (FS-11).
- **Transitions:** proposal active or conflict/expired; occurrence withheld.
- **Approval:** none to be disclosed; override approval in FS-11.
- **Errors:** "I could not check availability for that time, so I have not prepared a confirmation. Please try again."
- **Edge cases:** replacement lists its own predecessor; block longer than a day.
- **Database impact:** `occurrence`, `projection_conflict`; `ui_agenda_v2`, `ui_availability_v2`, `ui_projection_conflicts`.
- **Implementation:** `Review.overlaps`, `materialize_candidate`. **Tests:** `tests/test_duration.py`, `tests/test_daily_review.py`, `tests/test_conflict_disclosure.py`, `tests/duration_availability.sql`, `tests/duration_concurrent.sql`.
- **Manual (placeholders):** create a 1-hour block, then request another at an overlapping time: preview shows Conflict.
- **Limitations:** no availability command; one-occurrence disclosure for series.
- **Evidence:** E3.

## Open inconsistencies
- The preview says confirmation "cannot be confirmed as drafted" yet still shows a Confirm button; blocking is enforced in the database. Register describes SCH-01 as a warning only.
