# FS-12 Held occurrences and `/held`

Purpose: specify what "held" means for a recurring rule, how the owner recovers a rule that is stuck behind an obsolete paired lunar review with `/held`, and what is and is not redelivered.

Sources: `database/experimental/unified/e0035_05_lunar_approval.sql`, `e0035_09_held_batch_dismissal.sql` (header comments), `docs/M2_UNIFIED_NATIVE_COVERAGE.md` (remediation family B2), `docs/M2_COMPLETION_READINESS.md` (technical debt), `docs/M2_UNIFIED_CONFLICT_OVERRIDE.md`; code `dincharya/conflict_action_routing.py`, `dincharya/conflict_occurrence_decision.py`, `dincharya/daily_live.py`.

Highest evidence level: **E3 Synthetic native** (the dismissal families `UD-dismissal-*`, `UD-held-*`, `UD-owner-*`, `UV-remediation-*dismissal*` in `tests/experimental_unified/run_remediation.sql`, part of the 972/972 run documented in `docs/M2_UNIFIED_ACCEPTANCE.md`, revision `ae68c7f12a45adb8ab131d7134556c89eabd4ad4`). No real-data or live evidence. The `/held` command works only when the unified SQL is installed and the router is attached (not the case on the personal database at the base commit; see [FS-11](FS-11-conflict-override.md#important-status-installed-or-not)).

Related: [FS-11](FS-11-conflict-override.md) (review inbox), [FS-06](FS-06-lunar-recurrence.md) (paired lunar rules), [FS-10](FS-10-schedule-conflicts.md), [FS-16](FS-16-owner-approval.md).

Register mapping: SCH-07 and PAN-09 (I), SEC-01, SEC-02, SEC-03 (R: dismissal is journaled and owner-bound), NLP-10 (R), the accepted technical-debt item "duplicate `/held` prompt after redelivery" (T).

## Vocabulary

| Term | Meaning |
| --- | --- |
| Withheld | One occurrence (or one paired batch) is not scheduled because it collides; the rule stays active. Counted in `/status`. |
| Held | A paired lunar rule is halted because a conflict marker has no terminal paired decision (`beta.lunar_conflict_unresolved`). |
| Obsolete held review | The review can no longer be decided: the partner cleared (`no_conflict`) or a member date passed (`candidate_unavailable`), so no offer can be reserved. |
| Dismiss | Close that review only. It approves, skips and schedules nothing. |

## FS-12.1 `/held` recovery and dismissal

| Field | Content |
| --- | --- |
| Requirement identifier | FS-12.1 |
| Purpose | Give the owner a way to release a paired lunar rule that would otherwise never project again. |
| Supported commands and natural-language inputs | `/held` (exact command; no natural-language form). Reply when the router is absent: "Conflict review is not enabled." Reply when nothing qualifies: "No held schedule needs dismissal." Dismissal is a button (`ovd\|<review uuid>`), not typed. |
| Preconditions | Authenticated owner, bot and private chat; router attached; a paired review in a held state that is not decidable. |
| Business rules | Only a paired review; only while the live snapshot is `no_conflict` or `candidate_unavailable`; eligibility is rechecked at dismissal under the writer lock. The origin must be a message the owner received for that review: its delivered notice, an acknowledged offer or an acknowledged dismissal prompt. A fresh prompt can be requested at any time, independent of the original notice and of the withheld conflict row. Dismiss text discloses what it does and does not do (`dismissal_prompt_text`). |
| Step-by-step process flow | 1. `/held` handled in `LiveReview.message` calls `router.present_held_review()`. 2. `OccurrenceGateway.reserve_dismissal_prompt` reserves a prompt; the message with one Dismiss button is sent; `finish_dismissal_prompt` records the received message id (an unacknowledged send is never repeated automatically). 3. Owner taps Dismiss: `ActionRouter._dismiss` checks origin, then `OccurrenceGateway.dismiss` builds the binding (`journal_occurrence_dismissal_binding`) and runs the `occurrence_dismissal` journal operation. 4. Terminal dismissal row written, open offer cancelled, withheld start cleared, one journal marker. |
| Relevant state transitions | See diagram: `held` to `dismissed`; afterwards identities return to normal qualification. A renewed conflict at the same rule revision and start captures a new review (round = 1 + dismissed rounds) and a new notice. |
| Approval requirements | Journal event `occurrence_dismissal`, role gateway, object `{review_id, rule_id, rule_revision, decision "dismiss", candidates_sha256, digest_version}`, evidence `{request_id, receipt_sha256}`. Owner button press on a valid origin. See [FS-16](FS-16-owner-approval.md). |
| Expected outcomes | Rule resumes projecting; the dismissed identities are neither approved nor skipped; the immutable conflict marker stays as evidence but is "released" (`lunar_marker_released`). |
| Error handling | Origin not in the allowed set: `mismatch: origin`. Database refusal (still decidable, not paired, already terminal, foreign owner `P0002`, origin `42501`): `OccurrenceRefused("review unavailable")`. Orphaned dismissal intent: `recover_occurrence_dismissal` closes it with a marker and never dismisses. |
| Edge cases | Dismissal archive completeness: every dismissal intent with a `dismissed` marker needs its complete dismissal row, checked at pre-fence and activation (`UV-remediation-*dismissal-row*`). A missing dismissal table fails closed. |
| Database impact | `beta.occurrence_dismissal`, `beta.occurrence_dismissal_prompt`; functions `reserve_occurrence_dismissal_prompt`, `finish_occurrence_dismissal_prompt`, `journal_dismiss_occurrence`, `occurrence_dismissal_receipt`, `occurrence_dismissal_origins`, `occurrence_review_held`, `lunar_marker_released`, `recover_occurrence_dismissal` (`e0035_09`). |
| Implementation paths | `dincharya/daily_live.py` (`/held` branch); `dincharya/conflict_action_routing.py` (`present_held_review`, `_dismiss`, `dismissal_prompt_text`); `dincharya/conflict_occurrence_decision.py` (`dismiss`, `reserve_dismissal_prompt`, `finish_dismissal_prompt`, `recover_dismissal`). |
| Associated automated tests | `tests/experimental_unified/test_held_batch_dismissal.py` (26 tests), `test_action_routing_durable.py`; native `run_remediation.sql` families `UD-held-*`, `UD-owner-*`, `UD-prompted-*`, `UD-after-prompted-*`, `UD-renewed-*`. |
| Manual acceptance examples | With a paired lunar rule whose partner activity was cancelled: send `/held`, expect one prompt with a Dismiss button; tap it; send `/held` again and expect "No held schedule needs dismissal." |
| Known limitations | Technical debt: after a redelivery a second `/held` prompt can be produced for the same review (`docs/M2_COMPLETION_READINESS.md`, accepted T). In-memory prompt origins are lost on restart; durable mode re-reads origins from the database. |
| Evidence level | E3. |

## FS-12.2 Held versus redelivered

| Field | Content |
| --- | --- |
| Requirement identifier | FS-12.2 |
| Purpose | State clearly what is replayed after a restart or repeated tap. |
| Supported commands and natural-language inputs | None (behavioural). |
| Preconditions | Durable router (`durable=True`, the setting used by `configure_conflict_router`). |
| Business rules | Notices and offers use reserve-before-send. An acknowledged open offer is never sent again; an unacknowledged one is treated as an uncertain send and not repeated; callbacks for offers presented before a restart are checked against the stored receipt. A repeated callback replays the stored outcome and writes nothing. A held (withheld) occurrence is not "redelivered" as a reminder: it only becomes a reminder after an approval writes occurrence and slots. |
| Step-by-step process flow | `ActionRouter._receipt_for` consults `OccurrenceGateway.lookup` in durable mode; `OccurrenceGateway._replay` reads the stored result. |
| Relevant state transitions | offer `offered` to terminal; no re-entry. |
| Approval requirements | As FS-11.2. |
| Expected outcomes | Exactly one effect per owner decision across restarts. |
| Error handling | Uncertain send leaves the reservation ineligible for a new push; owner may ask again via `/held` (prompt) or the Review button. |
| Edge cases | A changed conflict set shows on pull (`/status`), not by re-push. |
| Database impact | Reservation rows in `occurrence_review_notice`, `occurrence_offer`, `occurrence_dismissal_prompt`. |
| Implementation paths | `dincharya/conflict_action_routing.py`; `dincharya/conflict_review_notice.py`. |
| Associated automated tests | `tests/experimental_unified/test_action_routing_durable.py` (27), `test_review_notice.py`. |
| Manual acceptance examples | Stop and restart the runtime between preview and decision; the decision still resolves once. |
| Known limitations | Actual Telegram redelivery behaviour (duplicate update after a lost acknowledgement) is not exercised against the real Bot API. |
| Evidence level | E3 (simulated transport). |

```mermaid
stateDiagram-v2
    [*] --> Held: paired conflict marker, no terminal decision
    Held --> Approved: Approve (batch all-or-nothing)
    Held --> Skipped: Skip (every identity permanent)
    Held --> NotDecidable: partner cleared or member date passed
    NotDecidable --> Prompted: owner sends /held (prompt reserved, sent, acknowledged)
    Prompted --> Dismissed: owner taps Dismiss (journal occurrence_dismissal)
    Dismissed --> Held: renewed conflict, new round and new notice
    Dismissed --> [*]: identities re-qualified normally
    Approved --> [*]
    Skipped --> [*]
```

## Verification classes

Mocked: simulated transport in unit tests. Deterministic: 26 offline dismissal tests. Synthetic native: remediation group (61 labels) in the unified run. Actual-data and live: none.

## Open inconsistencies

1. The original design (`docs/M2_CONFLICT_OVERRIDE_ARCHITECTURE.md`) says the paired sticky halt granularity versus the owner's per-occurrence wording was unresolved (H1); the implemented answer is the dismissal route plus all-or-nothing batch approval. The design doc has no record of that closure.
2. `docs/M2_COMPLETION_READINESS.md` says the duplicate `/held` prompt is "accepted technical debt"; the code comment in `present_held_review` says an uncertain prompt "may ask again", which is the same behaviour. No separate test names the redelivery duplicate.

## Later operational evidence (11 December)

Unified router installation reported complete at CP3; actual live held and paused journeys remain to be verified. See [operational evidence](../../governance/M2_OPERATIONAL_EVIDENCE.md).
