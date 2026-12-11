# FS-15 Lifecycle changes: pause, resume, modify, replace, cancel

Purpose: specify how an approved rule changes after creation and what happens to its occurrences and reminder slots.

Sources: `database/personal/0001_civil.sql` (`review_change`, `apply_change`, `change_review`), `0002_daily.sql`, `0006_feedback.sql`, `0011_duration.sql`, `0012_generic_lunar.sql`, `0017_lunar_scope_hardening.sql`, `0020_authority_restore_fence.sql`; `database/experimental/unified/e0035_06_pause_resume_modify.sql`; `docs/M2_COMPLETION_READINESS.md`, `docs/M2_UNIFIED_CONFLICT_OVERRIDE.md`, `docs/M2_REMAINING_GATES.md`; code `dincharya/daily_live.py`, `dincharya/conflict_rule_transition.py`.

Highest evidence level: **E3 Synthetic native.** Create, cancel, silent and two-offset flows are accepted (P2/2D, `docs/M2_REMAINING_GATES.md`); modify, pause, resume and the conflict lifecycle are covered by the unified native suite 972/972 (SCH-05, `docs/M2_COMPLETION_READINESS.md`; `docs/M2_UNIFIED_ACCEPTANCE.md`, `ae68c7f12a45adb8ab131d7134556c89eabd4ad4`). Cancel and replacement through `/rules` have supervised-daily evidence on an earlier revision (`docs/SUPERVISED_DAILY.md`, `2f9502fdf075aee71e4ab4de2f392a258bb61e96`). No actual-data or live evidence for pause and resume, which require the unified SQL that is not on the personal database at the base commit.

Related: conflict handling on resume and modify is [FS-11](FS-11-conflict-override.md#fs-113-pause-and-resume-of-a-rule); civil rules [FS-05](FS-05-civil-recurrence.md); lunar [FS-06](FS-06-lunar-recurrence.md); approvals [FS-16](FS-16-owner-approval.md); reminders [FS-13](FS-13-reminders.md).

Register mapping: SCH-05 (R), SCH-06/NLP-03 (R), SEC-03 (R, stale and replay), REM-06 (D, conversational reminder modification), UX-10 (R).

## Capability matrix at the base commit

| Operation | Civil rule | Lunar rule (generic, paired, legacy) | Route |
| --- | --- | --- | --- |
| Cancel | Yes, `/rules` then Cancel, confirm | Yes (cancel is terminal) | `change_draft(... "cancel")`, `beta.review_change`/`apply_change`; works on the base release. |
| Modify (replace) | Yes: Modify, then `Replace with Schedule ...` within 5 minutes; new preview; confirming cancels the old rule in the same transaction | No: "cancel the existing rule and request a separate reviewed lunar schedule"; no Modify button | `rule_edit` state in `LiveReview.message`; `ui_decide` replace path (`0012`). |
| Pause | Only when the unified router is attached (Pause button) | Not supported | `rtp` action, `apply_rule_transition` (e0035_06). |
| Resume | Only when the router is attached (`/paused`, Resume button) | Fenced: generic and paired rows are never re-enabled | `rtr` action. |

## FS-15.1 Cancel and pause (disable future occurrences)

| Field | Content |
| --- | --- |
| Requirement identifier | FS-15.1 |
| Purpose | Stop future reminders for a rule, permanently (cancel) or reversibly (pause). |
| Supported commands and natural-language inputs | `/rules [page 1..17]`, buttons "Cancel n", "Pause n" (router only), confirm text "Cancel future occurrences of <title>?" with Confirm and Keep rule. |
| Preconditions | Rule `active` (cancel, pause); owner, current epoch; rule revision unchanged since the list was drawn; list tokens expire in 15 minutes. |
| Business rules | Occurrences with a start in the future are disabled; pending slots become `cancelled`; past occurrences and history are untouched. A rule with a slot in `sending` refuses the change ("delivery in progress"). `cancelled` is terminal. Each change increments the rule revision; a stale revision is refused. |
| Step-by-step process flow | List page issues tokens bound to `(message id, action, rule, revision)`; callback checks owner, private chat, bot-authored origin message and expiry; `change_draft` creates a `beta.change_review` (15-minute expiry); confirm calls `apply_change` under advisory lock `18890421`; result stored on the review for replay. |
| Relevant state transitions | `active` to `paused` or `cancelled`; `paused` to `cancelled`. |
| Approval requirements | Owner button confirmation. Under the journal runtime civil decisions go through the journal (see FS-16); pause and resume use the unified transition receipt. |
| Expected outcomes | Replies "Future schedule cancelled" or the pause confirmation; the agenda no longer lists the rule's future occurrences. |
| Error handling | "That rule changed. Open /rules for the current list." on stale revision; "That change is unavailable" when the router refuses; repeated tap returns the stored result. |
| Edge cases | Cancelling a rule with a pending override offer leaves the offer stale; paused rules are excluded from rolling projection. |
| Database impact | `beta.proposal.state/revision`, `beta.occurrence.enabled`, `beta.slot.state`, `beta.change_review`. |
| Implementation paths | `dincharya/daily_live.py` (`rule_page`, `callback_update`, `change_draft`), `dincharya/daily_review.py`. |
| Associated automated tests | `tests/test_daily_review.py`, `tests/test_daily_feedback.py`, `tests/test_daily_live_release.py`; native `daily_feedback.sql`, `tests/experimental_unified/run_rule_transitions.sql`. |
| Manual acceptance examples | `/rules`, tap "Cancel 1", Confirm; `/today` no longer shows the future items. |
| Known limitations | No conversational "pause my rule" wording; pause needs the unified SQL. |
| Evidence level | E3 (cancel also E3 on the earlier supervised revision). |

## FS-15.2 Resume

| Field | Content |
| --- | --- |
| Requirement identifier | FS-15.2 |
| Purpose | Re-enable a paused civil rule only if nothing has changed and nothing collides. |
| Supported commands and natural-language inputs | `/paused [page]`, Resume button. |
| Preconditions | Router attached; rule `paused`; civil only. |
| Business rules | The preview binds rule revision, a digest of future occurrence rows with enabling generations, and the conflict set the rows would meet. Any difference at apply time gives `fresh_review` and writes nothing. A collision refuses with no override route. Slots `cancelled` by the pause with a future due time return to `pending`; past-due slots are not revived. |
| Step-by-step process flow | `present_transition` sends the preview; button press routes through `ActionRouter._transition` to `RuleTransitionGateway.apply`. |
| Relevant state transitions | `paused` to `active`. |
| Approval requirements | Owner button on the origin message. |
| Expected outcomes | Future occurrences return; reminders resume. |
| Error handling | `TransitionRefused(reason, fresh_review)`. |
| Edge cases | Resume of a rule whose future time is now occupied remains refused until the occupant is removed. |
| Database impact | `beta.apply_rule_transition`, `rule_transition_snapshot`, `rule_transition_replay` (e0035_06). |
| Implementation paths | `dincharya/conflict_rule_transition.py`, `dincharya/conflict_action_routing.py`. |
| Associated automated tests | `tests/experimental_unified/test_rule_transition.py` (14); native `run_rule_transitions.sql` (40). |
| Manual acceptance examples | See FS-11.3. |
| Known limitations | Lunar resume stays fenced; live journey pending. |
| Evidence level | E3. |

## FS-15.3 Modification and replacement

| Field | Content |
| --- | --- |
| Requirement identifier | FS-15.3 |
| Purpose | Change a civil rule's title, cadence, time, duration or offsets by replacing it, never editing in place. |
| Supported commands and natural-language inputs | `/rules`, Modify n, then `Replace with Schedule <complete new request>` within 5 minutes. A lunar replacement request is refused with guidance. |
| Preconditions | Civil, supported rule; unchanged revision. |
| Business rules | Replacement is a new proposal with a new rule uuid and new rows; the old rule is cancelled in the same decision transaction. Old override grants name old row ids and give nothing to the new rule; an unsupported source is refused (`modification_unsupported`). Overlap lookup excludes only the source rule's future rows by real row id. The preview may list the replaced rule as a clash and says so (advisory). |
| Step-by-step process flow | Modify stores `rule_edit=(expiry, rule, revision)`; the replacement text is recognized (`recognize`) and drafted with the target; preview and confirm per FS-16. |
| Relevant state transitions | old rule `active` to `cancelled`; new proposal `pending` to `active`. |
| Approval requirements | Replacement preview confirm; where conflicts exist, the FS-11.1 offer. |
| Expected outcomes | One active replacement and a cancelled original; confirmation text "Replacement confirmed". |
| Error handling | "Open /rules and choose Modify again before sending a replacement." after 5 minutes; "Use Replace with Schedule followed by the complete replacement." on malformed input. |
| Edge cases | Replacement with a different cadence is allowed; there is no in-place edit of time or identity. |
| Database impact | `beta.ui_change_revision(_v2)`, replace handling in `ui_decide` (0012), `source_occurrence_ids` (e0035_06). |
| Implementation paths | `dincharya/daily_live.py` (`message`, `change_draft`). |
| Associated automated tests | `tests/test_daily_feedback.py`, `tests/test_duration.py`, native `run_modification_journey.sql`. |
| Manual acceptance examples | Modify "Weekly review", send `Replace with Schedule Weekly review every Friday at 17:00; 15 minutes before`, confirm. |
| Known limitations | Conversational modification (REM-06) deferred; lunar modification unsupported. |
| Evidence level | E3. |

```mermaid
stateDiagram-v2
    [*] --> pending: draft preview
    pending --> active: confirm
    pending --> expired: 15 min lapse
    pending --> cancelled: owner cancels preview
    active --> paused: pause (router)
    paused --> active: resume (no conflict, same revision)
    active --> cancelled: cancel
    paused --> cancelled: cancel
    active --> cancelled: replaced by new rule
    cancelled --> [*]
```

## Open inconsistencies

1. `docs/M2_CONFLICT_OVERRIDE_ARCHITECTURE.md` (design) says "the UI has no pause/resume"; the unified code adds Pause and Resume behind the router. The design text is superseded.
2. The `0001` route exposes `pause` and `resume` actions in SQL (`beta.review_change`), but the daily UI offers them only with the router; I did not find a UI path that uses the legacy actions without the router.
3. Real-data behaviour of pause, resume and replace is not documented; Phase A is prepared but described as not yet authorized in `docs/M2_OPERATIONAL_RELEASE.md`.
