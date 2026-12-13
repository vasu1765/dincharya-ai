# FS-01 Telegram authentication and interface

**Purpose:** what the Telegram surface accepts, who it accepts it from, which commands and buttons exist, and how it replies.

**Sources:** `dincharya/daily_live.py` (dispatcher, `LiveReview`, `Approval`), `dincharya/daily_review.py` (`Review`), `dincharya/daily_queries.py` (`EXAMPLES`, aliases), `dincharya/preference_review.py`, `dincharya/attended_gateway.py`; `tests/test_help_surface.py`, `tests/test_daily_live_release.py`, `tests/test_daily_review.py`; `docs/M2_COMPLETION_READINESS.md`; `docs/M2_OPERATIONAL_RELEASE.md`; `docs/M2_REMAINING_GATES.md`.

**Highest evidence level reached: E3 Synthetic native** for owner/origin negatives and stale or replayed callbacks (SEC-01 to SEC-03: foreign-owner P0002 and origin 42501 negatives, unified native run 972/972 at `ae68c7f`, native attempt 3 at `8cdd161`, 10 Dec 2026; see `docs/M2_UNIFIED_ACCEPTANCE.md`, `docs/M2_COMPLETION_READINESS.md`). Help text and routed-command coverage are **E2 Deterministic** (`tests/test_help_surface.py`). Real Telegram delivery against the live bot is **not** accepted: no E4 or E5 evidence exists for this area at the base commit. The earlier personal beta (pin `101a861`, schema 0032) expired on 11 December 2026 00:35 IST and is not extended.

Related areas: [FS-02 context](FS-02-conversation-context.md), [FS-03 intent](FS-03-intent-recognition.md), [FS-16 owner approval](FS-16-owner-approval.md), [FS-17 authority](FS-17-authority-lifecycle.md), [FS-20 runtime](FS-20-runtime-lifecycle.md). Command reference for end users: [USER_GUIDE](../USER_GUIDE.md).

## Register mapping

| Register ID | Class | Where handled here |
| --- | --- | --- |
| UX-01, UX-02 | R (E2) | FS-01.2 help lists every routed command; examples round-trip |
| UX-05 | R (E2) | FS-01.2 curated error replies |
| UX-03, UX-04, UX-06 to UX-09 | D | not implemented (presentation enhancements) |
| SEC-01, SEC-02, SEC-03 | R (E3) | FS-01.1 and FS-01.3 owner binding, replay and stale protection |
| PREF-01, PREF-03, PREF-06, PREF-07 | R (E3) | FS-01.4 settings review |
| PREF-02, PREF-04, PREF-05 | D | natural preference language, onboarding, explanations are not implemented |
| NLP-04, NLP-05 | D (bounded) | Hindi and Hinglish only in settings labels, buttons and listed phrases |
| REM-08, OPS-01, OPS-02 | M (operational) | live delivery and receipt acceptance pending |

## Admission flow

```mermaid
flowchart TD
  U[Telegram update] --> K{Exact keys: update_id plus message or callback_query?}
  K -- no --> X[Dropped silently]
  K -- yes --> S{Sender is the approved owner, private chat?}
  S -- no --> X
  S -- yes --> A{Message newer than 60 s and after approval start?}
  A -- no --> X
  A -- yes --> E[Signed envelope, nonce equals update_id]
  E --> H[Review.handle verifies signature and shape]
  H --> R[Message routing FS-02 and FS-03, or callback routing]
  R --> T[Reply sent through a ticketed receipt]
```

## FS-01.1 Owner authentication and message admission

- **Requirement identifier:** FS-01.1
- **Purpose:** only the single approved owner, in a private chat with the approved bot, can drive the system.
- **Supported commands and natural-language inputs:** any text message or button callback from the owner. Everything else is dropped.
- **Preconditions:** a valid `approval.json` bound to the exact revision and host (`Approval.read`): owner id, bot id, bot username, revision, host, profile (`bounded` or `daily`), start and end times; no `STOP` file; the bot token's numeric prefix equals the approved bot id; `getMe` confirms the bot identity.
- **Business rules:** the daily profile has no command allowlist; the bounded profile allows exactly three exact commands, one use each. The window must be open (`start <= now < end`). Update shape must be exactly `{update_id, message}` or `{update_id, callback_query}`. The sender must be the owner and not a bot; the chat must be private. A message older than 60 seconds or older than the approval start is dropped (`dispatch`). Text is a single line of at most 1000 characters. Media (voice, photo, video, document, audio) gets a fixed "I can't process ..." reply.
- **Step-by-step process flow:** poll with limit 1 and `allowed_updates` of message and callback_query; `dispatch` checks identity; wraps the update in an HMAC-signed envelope (nonce equals update id, 60-second skew) and relays it; `Review.handle` re-verifies signature, operation `daily_review`, owner and bot ids; routes to `message` or `callback_update`; acknowledges the update offset through the database live gate.
- **Relevant state transitions:** none persistent for rejected input. Accepted updates advance the durable update cursor (`gate("ack", id+1)`).
- **Approval requirements:** none for reads. Writes need a later Confirm button (see FS-16).
- **Expected outcomes:** owner requests get a reply or a preview; all others get no reply at all.
- **Error handling:** an expired message that reaches `Review.handle` replies "That message expired. Please send a fresh request." A callback with wrong sender, chat, bot, message id or an unknown token returns `denied` and changes nothing. A failed Telegram acknowledgement or unsettled UI ticket raises and stops the loop (inspection required).
- **Edge cases:** update ids below the cursor abort the run; a batch larger than one aborts; an expired callback id is settled with `beta.expire_callback`; replayed callbacks are acknowledged from the journal without a database ticket.
- **Database impact:** `beta.live_gate` / `beta.journal_live_gate`, `beta.ui_reply`, `beta.ui_finish`, `beta.expire_callback`, `beta.authority`, `beta.ui_call`; roles `personal_gateway` and `personal_worker` (migrations 0001, 0002, 0005, 0025).
- **Implementation paths and relevant functions:** `dincharya/daily_live.py: Approval.read, DailyTelegram.verify/outbound/_request, dispatch, run`; `dincharya/daily_review.py: Review.handle, emit, reply`; `dincharya/attended_gateway.py: identity, private, positive`.
- **Associated automated tests:** `tests/test_daily_live_release.py`, `tests/test_daily_review.py`, `tests/test_attended_gateway.py`, `tests/test_personal_recorded.py`, `tests/test_m2_context_safe.py` (StaleCallbackTests).
- **Manual acceptance examples (placeholder data):** send `/help` from a second Telegram account: no reply. Send `/help` from the owner account: help text. Forward an old message (over 60 s): no reply.
- **Known limitations:** single owner and single bot only. Verified only with fakes and disposable databases; no live Telegram run for the M2 candidate.
- **Evidence level:** E3 for SEC-01 to SEC-03 negatives; E2 for dispatcher shape checks; E1 for the transport (fake Telegram client).

## FS-01.2 Command, help and read surface

- **Requirement identifier:** FS-01.2
- **Purpose:** a fixed set of read commands plus a help text that names every routed command and whose examples work.
- **Supported commands and natural-language inputs:** `/help`, `/date`, `/status`, `/today`, `/tomorrow`, `/upcoming`, `/rules [1-17]`, `/panchang [date]`, `/details <question>`, `/observance janmashtami 2025|2026`, `/settings`, `/abort`; with the conflict router attached also `/held` and `/paused [1-17]`. Internal forms: `/modify <rule-id> <schedule text>` and `/lunar-rule`. Full details in [USER_GUIDE](../USER_GUIDE.md#command-reference). Exact full-phrase aliases (for example "What is my schedule today", "आज की तिथि क्या है", "aaj mera schedule kya hai") map to the same commands (`daily_queries.ALIASES`).
- **Preconditions:** FS-01.1 admission. The daily profile for everything except the bounded gate.
- **Business rules:** `/help` returns `EXAMPLES` verbatim. `READ_ONLY_COMMANDS` plus `/abort` must all appear in `EXAMPLES` (`test_help_names_every_routed_command`). Every `Once/Daily/Weekly/Yearly/Multiple` example in the help must parse offline to a preview without calling the lunar path. Reads never write. Any other slash command starts a fresh context (pending lunar and clock questions are cleared).
- **Step-by-step process flow:** `LiveReview.message` -> alias lookup (`read_command`) -> `/help`, `/date`, `/status`, agenda or rules handlers -> reply through `Review.reply`.
- **Relevant state transitions:** none for reads; `/rules` stores short-lived button tokens (see FS-01.3).
- **Approval requirements:** none for reads.
- **Expected outcomes:** `/today`, `/tomorrow`, `/upcoming` list up to 15 appointments with start, end, duration and an "Ongoing" or "Time elapsed" tag; `/status` prints reminders due, delivery uncertain, replies needing review and occurrences withheld by conflict; `/date` prints the IST date.
- **Error handling:** targeted curated replies for parse failures (`curated`: only `Clarify` and a whitelist of historical reasons are shown, everything else gets a generic fallback; `tests/test_unsupported_replies.py`). Unknown commands fall through to the generic "give an activity, date and time" reply. `/held` without the router replies "Conflict review is not enabled." `/cancel` is mentioned in a routing regex but has no handler.
- **Edge cases:** agenda is capped (SQL returns at most 16 rows, display 15, then "More appointments exist."). `/rules` shows six rules per page, pages 1-17. Modify is hidden for lunar rules.
- **Database impact:** read-only: `beta.ui_agenda_v2`, `beta.ui_rule_page_v2`, `beta.ui_status`, `beta.ui_projection_conflicts`, `beta.ui_paused_conflict_rules` (migrations 0008, 0011, 0027, e0035_*).
- **Implementation paths and relevant functions:** `dincharya/daily_queries.py: EXAMPLES, ALIASES, read_command, agenda, reminder_text`; `dincharya/daily_live.py: LiveReview.message, rule_page, paused_rule_page`.
- **Associated automated tests:** `tests/test_help_surface.py`, `tests/test_m2_feedback_regressions.py` (SuggestedSyntaxRoundTrip), `tests/test_unsupported_replies.py`, `tests/test_daily_feedback.py`.
- **Manual acceptance examples:** `/help` shows the command line and five schedule examples; `/rules 2` shows page 2 or "No active rules on this page."
- **Known limitations:** UX-03, UX-04 (inline clarification options), UX-06 (concise agenda), UX-07, UX-08, UX-09 (rule filtering) deferred. Hinglish keeps Settings, Confirm and Reject labels in English (accepted debt).
- **Evidence level:** E2 (UX-01, UX-02, UX-05); agenda and rules pages through SQL are E3 in the unified suite.

## FS-01.3 Buttons and callbacks

- **Requirement identifier:** FS-01.3
- **Purpose:** state-changing choices happen only through single-use inline buttons attached to a bot message.
- **Supported commands and natural-language inputs:** `Confirm`/`Cancel` on every preview (`confirm/<proposal>`, `cancel/<proposal>`); per-rule `Modify n`, `Cancel n`, `Pause n` (Pause only with the conflict router), `Resume <title>` on `/paused`; `Confirm`/`Keep rule` when cancelling a rule; settings `Confirm`/`Reject` (`pref/yes|no/<token>`); conflict-review buttons (see [FS-11](FS-11-conflict-override.md)).
- **Preconditions:** the button message was sent by the bot to the owner's private chat and the callback is from the owner.
- **Business rules:** rule buttons live in process memory for 15 minutes and are single-use; only the latest delivered rules page keeps live buttons; a Modify click starts a 5-minute "Replace with Schedule ..." step. Callback data must be `action/UUID` with action `confirm` or `cancel`.
- **Step-by-step process flow:** `callback_update` -> settings, conflict router, series-conflict or `rule/` handlers -> otherwise `Review.callback` -> `beta.ui_decide_v2` (or the journal `decide`) -> edit the preview message with the outcome.
- **Relevant state transitions:** proposal `draft -> active | cancelled | expired`; outcomes shown as Confirmed, Cancelled, Preview expired, Paused, "Time already occupied" (`STATUS`/`NOTICE` in `daily_review.py`).
- **Approval requirements:** the button press is the owner's approval for ordinary schedules (FS-16).
- **Expected outcomes:** the preview message is edited to the final status and the buttons are removed; repeat presses answer "Already confirmed" or similar without a second write.
- **Error handling:** wrong sender, wrong message id, expired token or malformed data return `denied`; a stale rule revision replies "That rule changed. Open /rules for the current list."
- **Edge cases:** Telegram "query is too old" is treated as an expired callback and settled; duplicate callbacks are acknowledged from the journal.
- **Database impact:** `beta.proposal`, `beta.ui_call`, `beta.ui_change`, `beta.proposal_preference`; `beta.ui_decide_v2`, `beta.ui_change_revision_v2`, journal decision rows (migrations 0002, 0011, 0013, 0019, 0025).
- **Implementation paths and relevant functions:** `Review.callback`, `LiveReview.callback_update`, `rule_page`, `series_conflict_callback`, `conflict_callback`.
- **Associated automated tests:** `tests/test_m2_context_safe.py` (StaleCallbackTests, NoMutationBeforeApprovalTests), `tests/test_daily_review.py`, `tests/test_conflict_disclosure.py`.
- **Manual acceptance examples:** open `/rules`, press `Cancel 1`, then `Keep rule`: the rule stays active.
- **Known limitations:** in-memory button tokens vanish on restart; the user must reopen `/rules`.
- **Evidence level:** E3 (stale, replay and origin checks in unified native suite); live press behaviour unverified (E5 not reached).

## FS-01.4 Settings surface

- **Requirement identifier:** FS-01.4
- **Purpose:** show and change the owner's saved defaults with a review step.
- **Supported commands and natural-language inputs:** `/settings` and `/settings set FIELD VALUE` (`unset` resets). Fields: `language` (en, hi, hinglish), `location` (delhi), `timezone` (Asia/Kolkata), `lunar_convention` (amanta, purnimanta), `intercalation` (ordinary, adhika, both), `repeat_policy` (review, first, last), `birth_basis` (instant, sunrise), `observance_preferences`, `default_duration` (1-1440 or `point`), `reminder_offsets` (same grammar as reminders).
- **Preconditions:** FS-01.1 admission.
- **Business rules:** a change is a proposal with a revision (snapshot); it applies only to new proposals; it needs the Confirm button; precedence is explicit request, then approved preference, then safe default, then clarify (PREF-07). Only Delhi, Asia/Kolkata is accepted.
- **Step-by-step process flow:** `settings_message` loads the snapshot, builds the new document, calls `beta.ui_draft_preference`, sends a before-and-after preview with `Confirm`/`Reject`; `settings_callback` calls `beta.ui_decide_preference` (or the journal).
- **Relevant state transitions:** `preference_change` pending -> applied | rejected | expired | stale.
- **Approval requirements:** owner Confirm press; journal-bound when the journal is attached.
- **Expected outcomes:** "Settings approved for new proposals." and revision increment; rejected, expired or stale replies otherwise.
- **Error handling:** "Choose a field shown in /settings.", "That value is unsupported. Reviewed scheduling location is Delhi, Asia/Kolkata.", "No change to review."
- **Edge cases:** an invalid reminder offset surfaces the reminder grammar error; setting `default_duration point` stores no default duration.
- **Database impact:** `beta.preference_head`, `beta.preference_revision`, `beta.preference_change`, `beta.proposal_preference` (migration 0013); functions `ui_preferences`, `ui_draft_preference`, `ui_decide_preference`, `ui_bind_preferences`.
- **Implementation paths and relevant functions:** `dincharya/preference_review.py`, `dincharya/preferences.py` (`FIELDS`, `ENUMS`, `resolve`).
- **Associated automated tests:** `tests/test_preferences.py`, `tests/test_preferences_settings_surface.py`, `tests/preference_acceptance.sql` (native).
- **Manual acceptance examples:** `/settings set default_duration 30`, press Confirm, then `Schedule Dentist tomorrow at 5 PM` shows a 30-minute block.
- **Known limitations:** no natural-language preference changes, onboarding or explanations (PREF-02, PREF-04, PREF-05 deferred).
- **Evidence level:** E3 (native attempt 3 run 2 preferences acceptance and runs 5 and 6).

## Open inconsistencies

- `docs/M2_OPERATIONAL_RELEASE.md` describes a Phase A rehearsal on a copy of real data as "prepared, awaiting owner authorization"; no E4 evidence exists in the repository at the base commit.
- `CALENDAR_CHANGE` in `feedback_intent.py` lists `/cancel` and `/modify` as change commands, but only `/modify <uuid> ...` has a handler. `/cancel` is not routed and is not documented as a command.
- `tests/test_help_surface.py` describes `/modify` and `/lunar-rule` as generated internally, yet both are accepted if typed.
