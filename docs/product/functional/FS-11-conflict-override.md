# FS-11 Unified conflict override

Purpose: specify how the owner is shown a schedule conflict and can approve it, skip it, pause or resume a rule, and review withheld occurrences of a recurring rule, instead of the system silently choosing.

Sources: `docs/M2_UNIFIED_CONFLICT_OVERRIDE.md`, `docs/M2_UNIFIED_ACCEPTANCE.md`, `docs/M2_UNIFIED_NATIVE_COVERAGE.md`, `docs/M2_CONFLICT_OVERRIDE_ARCHITECTURE.md` (design, revision 3; partly superseded), `docs/M2_COMPLETION_READINESS.md`, `docs/M2_OPERATIONAL_RELEASE.md`; code in `dincharya/conflict_*.py`, `database/experimental/stage1/migration/e0034_*.sql`, `database/experimental/unified/e0035_*.sql`.

Highest evidence level: **E3 Synthetic native.** 972 of 972 inventoried assertions passed on disposable PostgreSQL 17.11 with synthetic data and a simulated Telegram transport (`docs/M2_UNIFIED_ACCEPTANCE.md`, executable revision `ae68c7f12a45adb8ab131d7134556c89eabd4ad4`, attempt 3, 10 Dec 2026; `docs/M2_COMPLETION_READINESS.md` cites the same run family at `8cdd161`). **Not E4 or E5:** the personal database is at schema 0032 and does not contain e0034 or e0035 at the base commit; the first real owner journey per path is a pending live gate.

Related areas: conflict detection and the overlap rules are [FS-10](FS-10-schedule-conflicts.md); held (stuck) paired reviews are [FS-12](FS-12-held-occurrences.md); pause, resume and replacement as lifecycle operations are [FS-15](FS-15-lifecycle-changes.md); the approval and journal binding is [FS-16](FS-16-owner-approval.md). Telegram surface: [FS-01](FS-01-telegram-interface.md).

Register mapping (67-item register, dispositions in `docs/M2_COMPLETION_READINESS.md`): SCH-01 (R), SCH-05 (R), SCH-07 and PAN-09 (I, repeat/skip review is native only for invented lunar profiles), SEC-01, SEC-02, SEC-03 (R, journal-bound approval, skip and dismissal audit; foreign-owner and origin negatives), NLP-03 and NLP-09 (R, closed approval grammar and `/abort`), UX-10 (R).

## Important status: installed or not

| Item | State at base commit |
| --- | --- |
| Python modules `dincharya/conflict_*.py` | In the package and imported by `dincharya/daily_live.py`. |
| SQL e0034 (ten files, Stage 1) and e0035 (ten files, unified) | Kept under `database/experimental/`. They are **not** in the ordinary `database/personal/0001..0033` route. They are applied only as part of the 21-file release migration chain (0033, `e0034_00..09`, `e0035_00..09`) by `scripts/rehearse-release-migration.py migrate` (`docs/M2_OPERATIONAL_RELEASE.md`, stage 4), which has not been run on the personal database. |
| Router attachment | `LiveReview.configure_conflict_router` (`dincharya/daily_live.py`) attaches `conflict_router` only if a journal application exists and five unified SQL functions are installed. Otherwise the router is absent and `/held` replies "Conflict review is not enabled." and `/paused` and the Pause button are hidden. |

## FS-11.1 Series override at creation (approve a new rule that collides)

| Field | Content |
| --- | --- |
| Requirement identifier | FS-11.1 |
| Purpose | When a new civil or supported lunar rule overlaps existing enabled activities, disclose every clash and let the owner approve despite the clash, or cancel. |
| Supported commands and natural-language inputs | Any scheduling request that produces a preview (see [FS-04](FS-04-schedule-management.md)); `/lunar-rule ...` for generic lunar. The clash disclosure arrives as a preview with buttons. |
| Preconditions | Authenticated owner chat and bot; journal application configured; unified SQL installed; preview reserved and delivered; offer not expired; authority epoch current. |
| Business rules | Only two SQL predicates define a conflict: identical start between two enabled rows, or two durations whose half-open ranges overlap. A point strictly inside a duration is not a conflict (design decision D3). Plain Confirm is not offered when conflicts exist. The offer is a database row (`beta.override_offer`, `override_pair`); the callback data carries only a lookup id (`<code>\|<uuid>`, 40 bytes); the server holds the digest. Frozen pair set is paged for inspection; with `require_inspection=True` Approve is refused until every disclosure page was delivered (Skip never gated). |
| Step-by-step process flow | 1. Preview reserved (`reserve_offer`, `PostgresConflictRepository`). 2. Disclosure pages built from the frozen pairs (`conflict_disclosure_receipt.py`, `paginate`, `render_pages`). 3. Offer sent reserve-before-send; message id acknowledged. 4. Owner taps Inspect (pages) then Approve. 5. `journal_decide_override` rechecks the plan and digest under the writer lock, consumes the offer once, calls the unchanged approval, stamps the new rows with the offer. 6. Journal marker written. |
| Relevant state transitions | offer: `offered` to `consumed`, `stale`, `expired`, `declined`. Proposal: `pending` to `active`, `expired`. Occurrence row gets an `override_offer` stamp only on enabling. |
| Approval requirements | One-use, receipt-bound approval journaled as `approval_consumption` decision `accept_override` (see [FS-16](FS-16-owner-approval.md)). Owner, bot, origin message and epoch must match the stored offer. |
| Expected outcomes | Rule is created; clashing rows are disclosed and authorized for those rows only; reminders come from the rule's offsets. Nothing later in the series is authorized. |
| Error handling | Mismatch of owner, bot, origin, update id: `ActionResult(False, ...)` with no side effect. Changed conflict set: `stale` (terminal, no mutation, fresh draft needed). Expired offer: `expired`. Callback for another bot or chat: ignored. SQL states `P0002` (foreign owner) and `42501` (origin) are tested negatives. |
| Edge cases | Stale initial lunar offer requires a fresh draft. A replacement preview may list the rule being replaced as a clash (advisory, confirmation remains available). More than 50 pairs: no offer is created (design cap, check `e0034` for the enforced value). |
| Database impact | Tables `beta.override_offer`, `beta.override_pair`, `beta.occurrence.override_offer` column and guard trigger (`e0034_01_objects.sql`, `e0034_05_guard_and_activation.sql`); functions in `e0034_07_offer_lifecycle.sql`, `e0034_08_ordinary_decision.sql`; journal event types in `e0034_04_journal.sql`; initial lunar in `e0035_08_initial_lunar_approval.sql`. Backup role needs SELECT (`e0034_09_privileges.sql`). |
| Implementation paths | `dincharya/conflict_disclosure_receipt.py` (`Gateway`, `Offer`, `receipt_sha256`, `approval_consumption_intent`); `dincharya/conflict_postgres.py` (`PostgresConflictRepository`); `dincharya/conflict_gateway_routing.py` (`route_callback`); `dincharya/conflict_sql_digest.py`; `dincharya/daily_live.py` (`present_series_conflicts`, `series_conflict_callback`). |
| Associated automated tests | `tests/test_conflict_disclosure.py`; `tests/experimental_stage1/**` (planner 287, contract 106, disclosure, gateway labels); `tests/experimental_unified/test_initial_lunar_approval.py`, `test_regression_inventory.py`, `test_native_coverage.py`. |
| Manual acceptance examples | "Schedule Review <title> on <date> at <time> for 60 minutes" overlapping an existing activity: expect a clash list, Inspect pages, then Approve; replay of the same Approve button must change nothing. Use placeholder data only. |
| Known limitations | Civil replacement preview may list the replaced rule as a clash. Lunar SQL approval functions do not re-check calendar eligibility (the application layer does). Not run against real data. |
| Evidence level | E3 for SQL and gateway logic with simulated transport; no E4/E5. |

## FS-11.2 Occurrence review inbox: approve, skip, dismiss a single withheld occurrence

| Field | Content |
| --- | --- |
| Requirement identifier | FS-11.2 |
| Purpose | When a later occurrence of an already approved recurring rule collides, withhold only that occurrence, notify the owner once, and let the owner approve it, skip it permanently, or (for a stuck paired batch) dismiss the review. |
| Supported commands and natural-language inputs | No typed command to create. A notice message with a Review button (`ovr\|<review uuid>`). Offer buttons Approve (`ova`), Skip (`ovs`), Inspect (`ovi`). Held reviews: `/held` (see [FS-12](FS-12-held-occurrences.md)). Status is shown in `/status` ("Occurrences withheld by conflict"). |
| Preconditions | Rule `active` and its revision unchanged; review in `withheld`; current authority epoch; journal and router installed. |
| Business rules | Withholding keeps the rule and all unaffected output. One notice per `(rule, candidate start)`. The notice is reserved in the database before it is sent; an uncertain send is never re-sent (`conflict_review_notice.py`). Never auto-approved. Skip is durable and permanent; a skipped start is excluded by `civil_enumerate` and `legacy_lunar_candidates` unless a `occurrence_supersession` row lifts it. If the conflict clears before a decision, the next projection inserts normally. A review lapses when its start passes. |
| Step-by-step process flow | 1. Worker `beta.roll_forward()` (hourly in the daily runtime) projects; collision becomes `capture_occurrence_review` (`e0035_01`). 2. `send_unified_notice` in the polling loop reserves and sends one notice. 3. Owner taps Review: `ActionRouter.present_offer` reserves a preview receipt (`reserve_occurrence_offer`), sends the scope text (`scope_text`) and Approve/Skip/Inspect buttons. 4. Approve or Skip runs `OccurrenceGateway.decide` through `journal_decide_occurrence`, bound to the receipt digest. 5. Result stored; replays read the stored outcome. |
| Relevant state transitions | See diagram. Offer: `offered` to `consumed`, `declined`, `stale`, `expired`. |
| Approval requirements | Journal event `occurrence_review` with decision `accept_override` or `skip`, object `{review_id, rule_id, rule_revision, decision, offer_id, digest_sha256, digest_version}`. Receipt binds candidate, partner set, conflict-set digest, owner chat, bot, origin message, epoch and rule revision. |
| Expected outcomes | Approve: the occurrence and its reminder slots are written, disclosed partner rows authorized. Skip: a permanent suppression marker. Both are terminal for that review. |
| Error handling | `OccurrenceRefused(reason, fresh_review=...)` for stale or expired outcomes carries the fresh-review path; rule not active or revision changed gives stale; unsupported shape gives a refusal. An orphaned journal intent is closed by `recover_occurrence_intent`, which records a marker and never applies the decision. |
| Edge cases | Paired lunar batches are all-or-nothing: approval materializes the whole batch in one exception block, skip suppresses every identity of the batch. Lunar candidates are re-qualified at decision time (`lunar_rule_allowed`, member profiles, forecast rows `selected`, sunrise-guarded rows excluded). Duplicate callbacks of the same update id are idempotent. |
| Database impact | `beta.occurrence_review`, `occurrence_review_notice` (`e0035_01`, `_02`); `occurrence_offer`, `occurrence_offer_pair`, `occurrence_decision`, `occurrence_decision_row`, `occurrence_refusal` (`e0035_03`); `occurrence_supersession`, skip enforcement, archive validation (`e0035_04`); lunar paths (`e0035_05`); frozen disclosure (`e0035_07`). |
| Implementation paths | `dincharya/conflict_action_routing.py` (`ActionRouter`, `parse_action_data`, `MAX_SCOPE_STARTS`); `dincharya/conflict_occurrence_decision.py` (`OccurrenceGateway`, `PreviewReceipt`); `dincharya/conflict_review_notice.py` (`send_next_review_notice`); `dincharya/daily_live.py` (`send_unified_notice`, polling loop). |
| Associated automated tests | `tests/experimental_unified/test_action_routing.py`, `test_action_routing_durable.py`, `test_occurrence_decision.py`, `test_occurrence_recovery.py`, `test_occurrence_revalidation.py`, `test_review_notice.py`, `test_lunar_approval.py`, `test_lunar_capability.py`; native groups `run_occurrence_decisions.sql` (45), `run_occurrence_recovery.sql` (43), `run_review_inbox.sql`, `run_paired_race.sh` (7). |
| Manual acceptance examples | Create a weekly rule, then add an activity colliding with its third occurrence; expect one notice, a Review button, a scope listing "This decision covers 1 occurrence", then Skip; the occurrence never appears and a second tap does nothing. |
| Known limitations | Real Telegram journey per path is a pending live gate (readiness "Conflict override (new)"). Transport in native tests is simulated. |
| Evidence level | E3 (972/972, simulated transport). |

## FS-11.3 Pause and resume of a rule

| Field | Content |
| --- | --- |
| Requirement identifier | FS-11.3 |
| Purpose | Pause a civil rule (future occurrences disabled) and resume it, safely bound to the rule revision and enabling generation. |
| Supported commands and natural-language inputs | `/rules` lists active rules with Modify, Cancel and (when the router is attached) Pause buttons; `/paused` lists paused civil rules with Resume buttons. Callback codes `rtp` (pause) and `rtr` (resume). |
| Preconditions | Router attached; rule `active` (pause) or `paused` (resume); civil rule only. |
| Business rules | Preview carries the rule revision, a digest of the future occurrence rows with enabling generations and, for resume, the conflict set the re-enabled rows would meet. Applying recomputes it under the writer lock; any difference returns `fresh_review` and writes nothing. Resume into a conflict is refused (`refused`/`conflict`): there is no override route for resume. Lunar resume stays fenced. Preview tokens last 15 minutes. |
| Step-by-step process flow | `ActionRouter.present_transition` previews and sends one button; `route` checks owner, bot, origin and update id; `RuleTransitionGateway.apply` calls `beta.apply_rule_transition` which calls the historical `review_change`/`apply_change` pair. |
| Relevant state transitions | rule `active` to `paused` to `active`; `cancelled` is terminal. |
| Approval requirements | Button press by the owner on the origin message with the matching update id; see [FS-15](FS-15-lifecycle-changes.md). |
| Expected outcomes | Pause disables future rows and slots; resume re-enables them when no conflict arises. Existing slots and reminders behave as before. |
| Error handling | `TransitionRefused(reason, fresh_review=...)`; exact replay of a committed transition reads the stored result through `rule_transition_replay` and never re-enters the mutating path. |
| Edge cases | Modification of a lunar or unsupported source is refused (`modification_unsupported`); modification excludes the source rule's future occurrences by real row id (`source_occurrence_ids`). |
| Database impact | `e0035_06_pause_resume_modify.sql`: `apply_rule_transition`, `preview_rule_transition`, `rule_transition_snapshot`, `rule_transition_replay`, `rule_is_lunar`; `e0035_07` `ui_paused_conflict_rules`. |
| Implementation paths | `dincharya/conflict_rule_transition.py` (`RuleTransitionGateway`, `TransitionPreview`); `dincharya/conflict_action_routing.py`; `dincharya/daily_live.py` (`rule_page`, `paused_rule_page`, `callback_update`). |
| Associated automated tests | `tests/experimental_unified/test_rule_transition.py`; native `run_rule_transitions.sql` (40), `run_modification_journey.sql` (21). |
| Manual acceptance examples | Pause "<rule title>", confirm, check `/paused`, resume; then pause, add a colliding activity, resume: expect a refusal, not an override. |
| Known limitations | Resume has no UI route for conflicts; lunar edit and re-enable refuse. |
| Evidence level | E3. |

## State diagram: occurrence review

```mermaid
stateDiagram-v2
    [*] --> withheld: projection finds conflict
    withheld --> offered: owner taps Review (receipt reserved)
    offered --> approved: Approve (journal occurrence_review accept_override)
    offered --> skipped: Skip (journal occurrence_review skip)
    offered --> stale: conflict set or rule revision changed
    offered --> expired: 15-minute offer lapsed
    stale --> withheld: fresh review required
    expired --> withheld
    withheld --> lapsed: conflict cleared or start passed
    withheld --> dismissed: paired review no longer decidable (FS-12)
    approved --> [*]
    skipped --> [*]
    dismissed --> [*]
    lapsed --> [*]
```

## Verification classes for this area

| Class | What exists |
| --- | --- |
| Mocked (E1) | Gateway and routing tests with simulated transport (`tests/experimental_unified/test_action_routing*.py`). |
| Deterministic (E2) | 172 offline unified tests; offline gate 1,129 at the accepted revision. |
| Synthetic native (E3) | 972/972 on disposable PG17.11 including a genuine dump/restore archive group and a two-session paired race. |
| Actual-data rehearsal (E4) | None documented at the base commit. The restored schema-0032 rehearsal (Phase A) is described as prepared and awaiting owner authorization in `docs/M2_OPERATIONAL_RELEASE.md`. |
| Live acceptance (E5) | None. |

## Open inconsistencies

1. Native run SHA: `docs/M2_COMPLETION_READINESS.md` cites native attempt 3 at `8cdd161`; `docs/M2_UNIFIED_ACCEPTANCE.md` cites attempt 3 at `ae68c7f`. Likely different runs (unified chain vs. seven-run inventory), not confirmed.
2. `docs/M2_CONFLICT_OVERRIDE_ARCHITECTURE.md` (design) describes an `ovr`/`ovd` callback scheme and a per-page `ovd` button; the code uses `ova|ovs|ovi|rtp|rtr|ovr|ovd` with `<code>|<uuid>`. The design is context only.
3. The design's pair cap (50) was marked "PM to confirm"; the enforced value was not verified here.
4. The brief refers to a Phase A actual-data rehearsal (E4); the repository docs at the base commit still call Phase A "prepared, awaiting owner authorization".

## Later operational evidence (11 December)

The 21-file release migration includes e0034/e0035 and the conflict router reportedly attaches. Earlier unpromoted status is historical. Live owner journeys remain pending; see [operational evidence](../../governance/M2_OPERATIONAL_EVIDENCE.md).
