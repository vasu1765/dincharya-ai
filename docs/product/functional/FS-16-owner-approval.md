# FS-16 Owner approval of writes and publications

Purpose: specify which actions need an explicit owner decision, how a decision is bound to exactly what the owner saw, and which finite, exact authorizations gate real (non-synthetic) actions.

Sources: `docs/M2_ATTENDED_RELEASE.md` ("Sole-owner live rollout decision"), `docs/M2_PREFERENCES_ACCEPTANCE.md`, `docs/M2_OWNER_EXIT_DECISIONS.md`, `docs/REC001B_AUTHORITY_JOURNAL.md`, `docs/M2_OPERATIONAL_RELEASE.md` ("Owner approval package"), `docs/M2_COMPLETION_READINESS.md`, `docs/M2_UNIFIED_CONFLICT_OVERRIDE.md`; code `dincharya/daily_review.py`, `dincharya/journal_runtime.py`, `dincharya/journal_operations.py`, `dincharya/daily_live.py`, `dincharya/preference_review.py`; migrations `database/personal/0002_daily.sql`, `0013_preferences.sql`, `0019_journal_operations.sql`, `0025_journal_callback_replay.sql`.

Highest evidence level: **E3 Synthetic native** for confirmations, journal-bound approval, origin binding and negatives (SEC-01 to SEC-04 native; unified 972/972 and REM-01; native attempt 3 `8cdd161` and targeted attempt 1 `1027820`, `docs/M2_COMPLETION_READINESS.md`). The exact-authorization gates for real operations (backup, restore, migration, publication, activation) are procedures with tooling tested offline and on synthetic data; none was executed against the personal database at the base commit (E2 for the tooling, E4 and E5 not reached).

Related: [FS-11](FS-11-conflict-override.md), [FS-13](FS-13-reminders.md), [FS-15](FS-15-lifecycle-changes.md), [FS-17](FS-17-authority-lifecycle.md), [FS-18](FS-18-journal-integrity.md), [FS-01](FS-01-telegram-interface.md), [FS-02](FS-02-conversation-context.md).

Register mapping: SEC-01 (durable approval audit), SEC-02 (unauthorized mutation negatives), SEC-03 (stale and replay safeguards), SEC-04 (context isolation), NLP-03 (closed approval grammar), NLP-09 and UX-10 (`/abort` leaves the preview approvable), PREF-06 and PREF-07 (preview, approval, persistence, revision), SCH-05. All R. OPS-06 (expiry) is M.

## FS-16.1 Preview, confirm and reject of schedule writes

| Field | Content |
| --- | --- |
| Requirement identifier | FS-16.1 |
| Purpose | No schedule or preference is created or changed without the owner pressing Confirm on a preview the system sent. |
| Supported commands and natural-language inputs | Scheduling text (see [FS-04](FS-04-schedule-management.md)), `/settings set ...`, lunar approval answers ("first only", "automatic", closed grammar, NLP-03), `/abort`. Buttons: Confirm and Cancel (callback `confirm/<uuid>`, `cancel/<uuid>`); settings buttons `pref/...`; rule buttons `rule/<uuid>`. |
| Preconditions | Update comes from the configured owner in a private chat with the dedicated bot; message at most 60 seconds old and not before the approval start (`dispatch`); callback's source message must be authored by the bot in the owner chat. |
| Business rules | A preview is a database row (`beta.proposal`, `beta.ui_call`) with a 15-minute expiry, bound to owner, bot, authority epoch and the origin message that carried the buttons. Confirm requires the same epoch, owner and origin; a start time already in the past is refused ("stale preview"). A repeated tap returns the stored outcome ("Already confirmed"). `/abort` replies, changes no saved row and leaves the shown preview approvable. A stale lunar clarification never merges into a civil request. Offsets, duration, preference revision are fixed in the preview; settings changes never alter an existing proposal (immutable proposal snapshot, PREF-07). |
| Step-by-step process flow | 1. Message handled (`LiveReview.message`) and drafted (`beta.ui_draft(_v2)`). 2. Preview sent reserve-before-send (`emit`, `beta.ui_reply`, `ui_call`). 3. Callback validated (`DailyReview.callback`). 4. With a journal application the decision runs `JournalGateway.decide`: database binding `journal_approval_binding`, authenticated intent, `journal_decide`, commit marker. Without it, `ui_decide(_v2)`. 5. Result edited into the preview message. |
| Relevant state transitions | proposal `pending` to `active`, `cancelled`, `expired`; preference revision n to n+1. |
| Approval requirements | Exactly one owner decision per preview. Binding `{proposal_id, revision, decision}` plus request id and receipt digest in the journal event `approval_consumption`. Preference changes use event `preference_change`. |
| Expected outcomes | Confirmed rule with its occurrences and slots; or a recorded rejection or expiry. |
| Error handling | Malformed, foreign-owner, foreign-bot, stale or replayed callbacks return `denied` with no state change; SQL negatives `P0002` (foreign owner) and `42501` (origin). Expired preview: "This preview expired. Request a fresh one." |
| Edge cases | Direct `ui_decide*` is revoked from the gateway once the journal runtime is active (0019). `journal_replay_decision` returns the original outcome for a duplicate. Two concurrent previews against one preference head can apply only one. |
| Database impact | `beta.proposal`, `beta.ui_call` (`UNIQUE(proposal, method)`), `beta.ui_change`, `beta.preference_*`, `beta.journal_intent`, `beta.journal_operation`. |
| Implementation paths | `dincharya/daily_review.py` (`callback`, `LABELS`, `STATUS`, `NOTICE`), `dincharya/journal_runtime.py` (`JournalGateway`), `dincharya/journal_operations.py` (`JournalOperations.execute`), `dincharya/preference_review.py` (`settings_callback`), `dincharya/lunar_natural.py`, `dincharya/daily_live.py` (`dispatch`). |
| Associated automated tests | `tests/test_daily_review.py`, `tests/test_journal_runtime.py` (5), `tests/test_journal_operations.py` (8), `tests/test_preferences_settings_surface.py`, `tests/test_m2_feedback_regressions.py`, `tests/test_lunar_approval_contract.py`, `tests/test_attended_review.py`, `tests/test_attended_gateway.py`, `tests/test_daily_live_release.py`; native `tests/preference_acceptance.sql`. |
| Manual acceptance examples | Request a schedule, send `/abort`, confirm the original preview still approves; tap Confirm from a different chat (should be ignored). Placeholder data only. |
| Known limitations | Lunar approval answers fail closed on declined wording (`stop`, `off`, `skip`) in any clause once a mode is chosen; the lunar answer guard rejects any `or`, so a literal title such as "Truth or Dare" needs rewording (accepted debt). |
| Evidence level | E3. |

## FS-16.2 Origin and revision binding for conflict decisions

| Field | Content |
| --- | --- |
| Requirement identifier | FS-16.2 |
| Purpose | An override, skip, dismissal, pause or resume is bound to the exact disclosure and message the owner saw. |
| Supported commands and natural-language inputs | Buttons only (`ova`, `ovs`, `ovi`, `ovr`, `ovd`, `rtp`, `rtr`). |
| Preconditions | Router attached ([FS-11](FS-11-conflict-override.md)). |
| Business rules | Receipt digest covers candidate, partner set, conflict-set digest, owner chat, bot, origin message id, authority epoch and rule revision (`conflict_occurrence_decision.receipt_sha256`, `conflict_sql_digest.override_receipt`). Callback data carries no secret, only a lookup id. Owner, bot, origin and update id are re-checked against the update before any collaborator is touched. Changing the conflict set or rule revision gives a stale, no-write result and a fresh review. Journal events: `approval_consumption` (`accept_override`), `occurrence_review`, `occurrence_dismissal`. |
| Step-by-step process flow | `ActionRouter.route` then `OccurrenceGateway.decide` or `.dismiss` then the journal operation, then the database re-verifies under the writer lock. |
| Relevant state transitions | offers and reviews per FS-11. |
| Approval requirements | One decision per receipt. |
| Expected outcomes | Exact once-only application, or a refusal with the fresh-review path. |
| Error handling | `ActionResult(False, ..., "mismatch: origin")`, `"inspection required"`, `"unknown offer"`, `OccurrenceRefused`. |
| Edge cases | Replays and archive validation: restored databases are checked by `override_invariant_violations` and `occurrence_review` archive checks before activation. |
| Database impact | See FS-11. |
| Implementation paths | `dincharya/conflict_action_routing.py`, `dincharya/conflict_occurrence_decision.py`, `dincharya/conflict_sql_digest.py`. |
| Associated automated tests | `tests/experimental_unified/test_occurrence_decision.py` (19), `test_action_routing.py` (18), `test_occurrence_revalidation.py` (12). |
| Manual acceptance examples | Press Approve on a stale offer after changing the conflicting activity: expect a stale reply and no schedule change. |
| Known limitations | Simulated transport only. |
| Evidence level | E3. |

## FS-16.3 Exact-authorization gates for real operations

| Field | Content |
| --- | --- |
| Requirement identifier | FS-16.3 |
| Purpose | Real backup, restore, migration, publication, activation and recovery act only under a fresh, exact, finite owner authorization; engineering review never authorizes. |
| Supported commands and natural-language inputs | Not Telegram. Operator procedures: `scripts/m2-personal-preflight.sh`, `scripts/rehearse-release-migration.py` (`capture`, `rehearse`, `custody`, `migrate`, `verify-restore`, `scrub`), `scripts/daily-cutover.py`, `scripts/publish-lunar-inventory.py`, `scripts/restore-rem01-rollback.py`, `scripts/daily-host.sh`. |
| Preconditions | STOP present until the owner releases it; attended session. |
| Business rules | The single owner is the only human whose sign-off authorizes live rollout; AI and automated reviews are engineering evidence only. Each plan is canonical, owner-only, finite (at most 120 minutes in Phase A) and bound to its exact SHA-256, the exact source revision, container ID and recipient certificate pin. Missing, mismatched or expired binding means remain at STOP. Applying emergency STOP never waits for authorization. Daily operation needs `approval.json` (fields: owner, bot, bot username, revision, host, profile, start, end, commands; profile `daily` has no command list, profile `bounded` has exactly three and at most one hour) and a `launch.json` custody digest. Lunar publication needs an exact per-profile reviewed grant (journal-backed) before publication. |
| Step-by-step process flow | See `docs/M2_OPERATIONAL_RELEASE.md` phases A and B and `docs/M2_ATTENDED_RELEASE.md`. |
| Relevant state transitions | STOP present, then released at the approval checkpoint, then daily window open to expired; plan unapproved to approved to consumed. |
| Approval requirements | Owner approves each plan digest in-session; the owner signs the rollback payload with an independent Ed25519 key (see [FS-19](FS-19-backup-recovery.md)). |
| Expected outcomes | No real action without a matching approval. |
| Error handling | Tools refuse on any digest, window, revision or mode mismatch (`dincharya/daily_live.py: Approval.read`, `dincharya/daily_launcher.py: provision`). |
| Edge cases | The earlier live beta activation (pin `101a861`, schema 0032) expired 11 December 2026 00:35 IST and is not extended. |
| Database impact | `beta.cutover_release`, `cutover_progress`, `journal_live_gate` (0030). |
| Implementation paths | `dincharya/daily_live.py` (`Approval`), `dincharya/daily_launcher.py`, `dincharya/planned_cutover.py`, `dincharya/recovery_activation.py` (owner tag over review). |
| Associated automated tests | `tests/test_sole_owner_rollout.py`, `tests/test_daily_live_release.py`, `tests/test_planned_cutover.py`, `tests/test_recovery_activation.py`, `tests/test_release_rehearsal.py` (49), `tests/test_release_readoption.py`. |
| Manual acceptance examples | Attended only: with a mismatched revision, `scripts/daily-host.sh` must refuse before any service starts. |
| Known limitations | No tool here has operated on the personal database; real-run behaviour is unverified. |
| Evidence level | E2 (tooling), E3 for synthetic rehearsal (`rehearse` only, `docs/M2_OPERATIONAL_RELEASE.md`). |

## Verification classes

Mocked: gateway and journal fakes. Deterministic: grammar, binding, digest and approval-parsing tests. Synthetic native: unified 972, REM-01, preferences. Actual-data rehearsal: none documented. Live: none.

## Open inconsistencies

1. Source naming: the sole-owner decision in `docs/M2_ATTENDED_RELEASE.md` names the owner personally; this file says "the owner" per documentation rules.
2. `docs/M2_OPERATIONAL_RELEASE.md` says the Phase A and B approvals are "prepared"; the brief says an E4 Phase A rehearsal exists. No such result is recorded in the base documents.
3. Plan text in `docs/M2_CONFLICT_OVERRIDE_ARCHITECTURE.md` lists callback prefixes `ovr/<uuid>` with slash separators; the code uses `|`.
