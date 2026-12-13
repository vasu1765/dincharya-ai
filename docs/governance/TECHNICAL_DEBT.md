# Accepted technical debt

Purpose: register of technical debt accepted for M2, with origin, impact, remedy and target milestone where an approved source gives one.

Sources: class T list in [M2_COMPLETION_READINESS.md](../M2_COMPLETION_READINESS.md); "Verification status and technical debt" in [M2_OPERATIONAL_RELEASE.md](../M2_OPERATIONAL_RELEASE.md); [M2_UNIFIED_ACCEPTANCE.md](../M2_UNIFIED_ACCEPTANCE.md); [M2_CURRENT_STATUS.md](../M2_CURRENT_STATUS.md); [M2_REMAINING_GATES.md](../M2_REMAINING_GATES.md). Base `b7bc8394036b60a03441ea30d2e8b8239851a824`.

Rules: debt here is accepted, not resolved. No source assigns a target milestone to any item below, so every target reads "none stated". Do not read "accepted" as "verified in live operation". Related: [M2_FEEDBACK_REGISTER.md](M2_FEEDBACK_REGISTER.md), [LIMITATIONS](../product/LIMITATIONS.md).

## A. Class T items (readiness record)

| ID | Debt | Origin | Impact | Proposed remedy | Target |
| --- | --- | --- | --- | --- | --- |
| TD-01 | Duplicate `/held` prompt after redelivery | Codex review cycle 3 of the unified conflict override (`1458cd8`); accepted by the PM ([M2_UNIFIED_ACCEPTANCE.md](../M2_UNIFIED_ACCEPTANCE.md), [M2_UNIFIED_REMEDIATION_CYCLE2.md](../M2_UNIFIED_REMEDIATION_CYCLE2.md)) | A redelivered `/held` can send a second prompt. Authentication, dismissal idempotency and journal protections are unchanged | Not specified in sources | None stated |
| TD-02 | One-off offset failures collapse to a generic reason | REM-02 fix (`796d8b3`, PR #37); [M2_CURRENT_STATUS.md](../M2_CURRENT_STATUS.md) "Accepted UX limitation; existing tests pin the reason" | User sees a generic reason for a failed one-off reminder offset | Not specified; existing tests pin the current reason | None stated |
| TD-03 | Lunar answer guard rejects any `or`, so a title like "Truth or Dare" needs rewording | Closed approval grammar work (`59448db`, `5d91881`); focused verification in readiness record | Literal titles containing `or` cannot be used unchanged in a lunar approval answer | Reword the title (workaround). No code remedy proposed | None stated |
| TD-04 | Lunar approval answers fail closed on declined wording (for example `stop`, `off`, `skip`) in any clause once a mode is chosen, so titles containing those words need rewording | `3ab3670`, `859b840`, `5d91881` | Fail-closed; titles with those words must be reworded | Reword the title (workaround) | None stated |
| TD-05 | A civil replacement preview may list the rule being replaced as a clash | SCH-01 conflict disclosure: no source id in the preview path ([M2_CURRENT_STATUS.md](../M2_CURRENT_STATUS.md)). Codex cycle 2: acceptable advisory debt for M2 | Preview says so and Confirm remains available; wording is advisory | Exact exclusion needs a new overlap SQL lookup | None stated |
| TD-06 | Hinglish keeps Settings, Confirm and Reject labels in English | NLP-05 bounded Hindi/Hinglish; `tests/test_preferences_settings_surface.py` | Partial localisation | Localise labels (not scheduled); wider NLP is DW-NLP-01 | None stated |
| TD-07 | Lunar SQL approval functions do not re-check calendar eligibility; the application layer enforces it | [M2_CURRENT_STATUS.md](../M2_CURRENT_STATUS.md) ("database-only gaps", `lunar_api.approve_annual_rule`, `approve_recurring`, `reviewed_recurring_change`, `propose_series`); readiness record | Not reachable through the application; defence-in-depth gap | SQL change needs owner approval; conditions recorded in [M2_NATIVE_ACCEPTANCE_PLAN.md](../M2_NATIVE_ACCEPTANCE_PLAN.md) | None stated |

## B. Debt recorded in the operational release record

| ID | Debt | Origin | Impact | Proposed remedy | Target |
| --- | --- | --- | --- | --- | --- |
| TD-08 | No automated recovery for a pending publication with no database marker, or for an unpublished grant that expired | `scripts/publish-lunar-inventory.py` (`ad3077c`, `bbc25de`); [M2_OPERATIONAL_RELEASE.md](../M2_OPERATIONAL_RELEASE.md) | Publication stops fail-closed; each case needs owner-reviewed recovery | Authorization version 2 would be needed; the command never aborts or re-versions a grant by itself (`scripts/reviewed-grant-abort.py` exists as a separate tool) | None stated |
| TD-09 | `migrate` session check and per-file dispatch use separate connections | `scripts/rehearse-release-migration.py` (`ed41967`) | A gap between check and dispatch; covered by STOP, absent application, check after the last file and post-migration fingerprint comparison | Accepted fail-closed | None stated |
| TD-10 | Capture's live reads are separate read-only snapshots | `scripts/rehearse-release-migration.py capture` (`c9fa8e3`, `68d9c5d`) | Snapshots could differ; compared before and after the backup | Accepted fail-closed | None stated |
| TD-11 | Release-tooling commands except `rehearse` have never met real PostgreSQL | Verification status in [M2_OPERATIONAL_RELEASE.md](../M2_OPERATIONAL_RELEASE.md) | `capture`, A4, `migrate`, `verify-restore`, `custody`, publication first run in attended sessions; a defect costs an attempt, not data. One Codex review returned REJECT with 7 findings; 1-5 and 7 fixed and re-verified by Claude, finding 6 partly fixed; Codex not re-run | A0 dry run then Phase A | None stated |

## C. Other debt recorded in engineering records

| ID | Debt | Origin | Impact | Proposed remedy | Target |
| --- | --- | --- | --- | --- | --- |
| TD-12 | Preservation tests in `tests/test_m2_context_safe.py` use a dict store no code mutates | [M2_CURRENT_STATUS.md](../M2_CURRENT_STATUS.md) lifecycle audit | `test_abort_clears_modify_replace_step_and_keeps_schedules` and `test_rejection_preserves_saved_schedules` prove only that no `ui_decide` call happens; they are not preservation evidence | Native PostgreSQL verification (N3 runs 5, 6 cover `/abort` preservation) | None stated |
| TD-13 | `tests/panchang/` has no `__init__.py` and is outside plain `-s tests` discovery | [M2_CURRENT_STATUS.md](../M2_CURRENT_STATUS.md) ("ENG-01 family") | Counts that ignore it understate the gate | Use `tests/run_offline_gates.py` (authoritative gate) | None stated |
| TD-14 | Replay of a used callback is acknowledged ("Already confirmed"), not rejected; stale callbacks are denied silently | [M2_CURRENT_STATUS.md](../M2_CURRENT_STATUS.md) | Fail-closed but little feedback | Not specified | None stated |
| TD-15 | Release manifest `docs/daily-release.sha256`: pre-existing `dincharya/daily_review.py` mismatch reconciled only by repeated regeneration (latest `b7bc839`) | [M2_CURRENT_STATUS.md](../M2_CURRENT_STATUS.md) | Manifest must be regenerated after every runtime change | `scripts/regenerate-release-manifest.py` | None stated |
| TD-16 | Release preflight pins an older source disposition (B1) | [M2_OPERATIONAL_RELEASE.md](../M2_OPERATIONAL_RELEASE.md) readiness item B1; re-adoption `05fbb93` | Preflight failed on every M2 revision until re-adoption record adopted | Adopted at `05fbb93`/`551035b`; confirm in attended preflight | None stated |
| TD-17 | e0034/e0035 migrations remain experimental bytes outside the personal sequence | [M2_UNIFIED_ACCEPTANCE.md](../M2_UNIFIED_ACCEPTANCE.md); [M2_RELEASE_INTEGRATION.md](../M2_RELEASE_INTEGRATION.md) | Conflict override attaches only if the complete unified SQL interface is installed (`LiveReview.configure_conflict_router`) | Owner-approved promotion in an attended release | None stated |

## D. Deferred (not debt)

Class D register items, owner deferrals (religious observance automation, Mahadvadashi, Parana/Hari Vasara, Kshaya) and DW-NLP-01 are listed in [LIMITATIONS](../product/LIMITATIONS.md) and the register, not here.

## Open inconsistencies

1. Readiness record: its "Totals" line names three T items (`/held` prompt, replacement clash wording, lunar `or` guard) but its debt list names seven (adds declined wording, Hinglish labels, SQL eligibility re-check, and one-off offset reason). Both are carried here (TD-01 to TD-07).
2. TD-12 to TD-17 are my reading of engineering records ("accepted", "pending", "deferred") rather than an owner or PM statement of acceptance; the readiness record's T list is the only formally accepted set. Confirm with the coordinator.
3. TD-16: the source disposition re-adoption is committed (`05fbb93`), but nothing at the base shows the attended preflight passing on the exact revision; unverified.
4. No approved source assigns target milestones to any debt item.
