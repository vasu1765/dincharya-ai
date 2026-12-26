# Adhyayan implementation assignments

**WP0 passed on 26 December 2026 (D28).** All six defaults are approved; A-2 values are settings. Original gate text: start from the accepted M2 revision after the owner accepts the integrated
release under OD-22, assigns M3 and answers A-1 through A-6. The [M3 specification](../M3_ADHYAYAN_SPEC.md)
defines scope. The [commercial roadmap](../COMMERCIAL_MVP_ROADMAP.md) requires the same learning engine
for all three journeys. This handoff proposes changes and fixtures. It provides no native or release authority.

## Status

WP1 to WP9 are complete on `development/m3-adhyayan-01`. The branch is the next release candidate: it also holds background operation, the shared Telegram
wording and buttons, the lunar coverage check and the M4 corpus. It is not installed, and learning is off by default.

| Work | State |
| --- | --- |
| WP1 schema, preferences v2 | `e0038_00_learning.sql`, `e0038_01_preferences.sql`. The review and session tables are in the first file, so `e0038_02` and `e0038_03` are not needed. |
| WP2 allocator, revision | `plan.py`, `revision.py`. Intervals, pass and reset marks, quiz length and session limits are settings. |
| WP3, WP5 text and mock content | `intent.py`, `contracts.py`, `fixtures.json`, written by Codex |
| WP4, WP6, WP7 calendar, progress, Telegram | `gateway.py` and small hooks in the existing gateway and worker |
| WP8, WP9 journeys | `scripts/l2test.py --suite study`: real PostgreSQL 17, real worker, local Bot API, invented data |
| WP10 | Release upgrade ready: `scripts/upgrade-session.py upgrade`, tested by `L3-LEARNING-UPGRADE`. The owner's run is open: [M3 release](M3-RELEASE.md). |

**Simpler than the draft, on purpose:**

- Goals, topics, references and reports are ordinary rows with a preview, a version check and one confirmation. They have no authority-journal event;
  plans and settings do ([D29](../DECISIONS.md)).
- A plan is an ordinary weekly calendar rule linked to its goal. Whether it is active is read from the calendar, so changes made in `/rules` count.
- Study windows and the daily session limit are shown in the preview. They do not block a plan.
- A paused plan must be resumed before it can be moved or cancelled. This is the existing calendar behaviour.
- A goal with an active or paused plan cannot be finished or archived until its plan is cancelled, so the calendar changes only by its own confirmation.

| Journey | Cases |
| --- | --- |
| Opt-in, settings, v1 to v2 | `L2-AD-OPT-IN` |
| Goal, topics, references | `L2-AD-GOAL`, `L2-AD-TOPICS-RESOURCES` |
| Plan: approve, move, pause, resume, cancel, reject, conflict | `L2-AD-PLAN-APPROVE`, `L2-AD-PLAN-REJECT`, `L2-AD-PLAN-CONFLICT` |
| Reminder with its topic, Done, Partly, Skip | `L2-AD-SESSION-REMINDER`, `L2-AD-DONE-BUTTON`, `L2-AD-TWO-REMINDERS` |
| Report, revision, quiz, explanation | `L2-AD-REPORT`, `L2-AD-REVIEW-DUE`, `L2-AD-QUIZ` |
| Finish, archive, reopen, rename, change, topic corrections, history | `L2-AD-LIFECYCLE` |
| Repeated and old buttons, restart, foreign user, unusual text | `L2-AD-GOAL`, `L2-AD-REPORT`, `L2-AD-RESTART`, `L2-AD-FOREIGN-ACTOR`, `L2-AD-EDGES` |
| Student, professional and spiritual learners; backup and restore | `L2-AD-PERSONAS`, `L2-AD-BACKUP` |
| Milestone 2 unchanged with the schema installed and learning off | `scripts/l2test.py --learning`: the 23 Milestone 2 cases and `L2-LUNAR-PAN15` |

Level 1 and Level 2 share this suite, because it already uses the real database and worker. The Level 1 names in
[the specification](../M3_ADHYAYAN_SPEC.md#9-acceptance-levels-analogous-to-od-22) map as follows:

| Level 1 case | Evidence |
| --- | --- |
| AD-BIND, AD-FOREIGN-SCOPE | `L2-AD-DATA-RULES`, `L2-AD-FOREIGN-ACTOR` |
| AD-GOAL-CREATE, AD-TOPICS-RESOURCES | `L2-AD-GOAL`, `L2-AD-TOPICS-RESOURCES`, `L2-AD-LIFECYCLE` |
| AD-PLAN-CONFIRM, -REJECT, -CONFLICT, -MODIFY-PAUSE-CANCEL | `L2-AD-PLAN-APPROVE`, `L2-AD-PLAN-REJECT`, `L2-AD-PLAN-CONFLICT` |
| AD-PROGRESS, AD-QUIZ-MOCK, AD-EXPLAIN-MOCK, AD-STALE-REPLAY | `L2-AD-REPORT`, `L2-AD-QUIZ`, `L2-AD-EDGES` |
| AD-REVISION (fixed clock), AD-NO-NETWORK | `tests/test_adhyayan_core.py`, `tests/test_adhyayan_contracts.py` |
| AD-PREF-V2-UPGRADE | `L2-AD-OPT-IN`, `L3-LEARNING-UPGRADE` |

## Decision card for the M2 exit session

The owner can select the six defaults together and name exceptions.

| Decision | Proposed default | Consequence to test |
| --- | --- | --- |
| A-1 | One civil Gregorian rule per active plan | One start time and duration shared by the selected weekdays. Offer an alternative if windows need different times. |
| A-2 | `leitner.v1`, local calendar days | Show the next due date before progress confirmation. No extra revision reminders. |
| A-3 | Separate `adhyayan` schema | Scope every row and lookup. The existing scheduler owns timing, approval and delivery. |
| A-4 | Optional learning fields and enabled domains in preference v2 | Existing users retain v1 behaviour. Explicit study opt-in precedes the first goal. |
| A-5 | Three invented fixtures below | Spiritual study is an optional user path tested alongside student and professional examples. |
| A-6 | Civil-only plans | A lunar anchor prompts a civil-date choice. Neither the title nor the topic selects a lunar rule. |

Recommended defaults for gaps in the draft: use an explicit school year or clarify ambiguous dates,
ask for a missing bound once and offer **No deadline** or **No weekly limit**, require a duration
for a session, and ask for a finite end or count when the goal has no target. Cap the calendar label
at 80 characters including the `Study: ` prefix. Show any shortened label before confirmation.
Identify records by ID even when two rendered titles are identical.

### Readiness check at `902282c` (26 December 2026)

Read-only. No M3 code exists.

- The `e0038_*` names and the ten proposed commands are free. `/settings study` extends the existing `/settings` route.
- Preferences still accept version 1 only, in Python and SQL. The worker still sends a text-only reminder. Both gaps below are current.
- The existing Gregorian code already produces the three persona calendars. Use these as WP2 fixtures:

| Persona | Rule | Expected |
| --- | --- | --- |
| Student | Mon, Wed, Fri from 7 June 2027 through 30 June | 11 sessions, 495 min, 135 min in the first week |
| Professional | Sat, Sun from 12 June 2027, 12 sessions | Last session 18 July |
| Spiritual | Sun from 13 June 2027, 10 sessions | Last session 15 August |

- Two revision rules were missing from the draft. Proposed as part of A-2: a score from 50% to below 80% keeps the box, and the
  first report on a topic always creates box 1. Compare scores with integers: `5 × score ≥ 4 × out_of` moves up and
  `2 × score < out_of` resets.

**Start order after WP0:** WP2 first, because it is pure Python with no database. WP1 can run beside it.

## Who does what, in order

The owner chooses acceptance and release scope. Codex owns integration and serializes covered native
work on the Acer. Use the available Codex subscription for code, ChatGPT Work for the evidence map
and Claude subscription for the one focused independent review of persistence, journal and delivery
changes. Verify the actual model label and allowance at dispatch. Record them with the checkpoint.
Use the least expensive qualified subscription model at normal reasoning for fixtures and docs.
Reserve higher reasoning for SQL, replay and recovery. When a provider is unavailable, use an available
subscription reviewer independent of the author, or park that review. Application inference remains mock-only.

All paths below are proposed ownership boundaries. Create worktrees after WP0. Merge the three
shared integration surfaces serially through WP7, with one coordinator owning the final diff.
Each handoff names the commit, changed paths, commands, outcomes, skips and next dependency.

| Step | Agent and demand | Write scope and dependency | Checkpoint and escalation trigger |
| --- | --- | --- | --- |
| WP0, WP11 | Owner, Work · low | Record the M2 decision, agreed defaults and accepted revision. Maintain one journey-to-test table alongside implementation. | Record the gate first. Escalate scope changes to the owner. |
| WP1 | Codex · medium | After WP0, own the proposed SQL package, `preferences.py`, SQL upgrade and preference tests. Agree on proposal bindings with WP4 before freezing the API. | Fresh and upgraded PG17 yield identical contracts. Stop for any v1 digest, role or restore drift. |
| WP2 | Codex · low | Parallel with WP1, own pure `dincharya/adhyayan/` domain types, allocator and revision functions and unit tests. Inject clock, settings and busy intervals. | Stable outputs from fixed inputs. Resolve representation gaps before adapters. |
| WP3, WP5 | Codex · medium, low | Parallel after WP2. Own separate modules for typed learning requests and for mock-only explanation, quiz and usage. | Parser fixtures include ambiguity and negation. Model fixtures verify zero network or credential access. Escalate an ambiguous collision with a calendar command. |
| WP4 | Codex · medium | After WP1 and WP2, own civil adapter, plan linkage and reminder origin queries. Reconcile with WP6 for the report token. | One rule with exact projected slots, atomic rollback and no resend. Escalate if a user request needs several calendar rules. |
| WP6 | Codex · medium | After WP1, WP3, WP5, own progress reporting, quiz settlement, revision projection and read models. | Replay, concurrent reports and cross-scope tests prove one effect. Stop if occurrence identity is ambiguous. |
| WP7 | Codex + Claude review · medium | Integrate WP3–WP6 in the gateway, settings, civil decision, journal, reminder and agenda paths. Refresh shared interfaces here once. | Test every journey and failure path below. Claude reviews the changed SQL and runtime paths with fixtures before native qualification. |
| WP8, WP9 | Codex · medium | WP8 adds a distinct disposable profile after WP7. After L1, WP9 extends the dedicated local Telegram journeys. | Compare real SQL, journal, reminder and visible outcomes. Stop on case failure or cleanup uncertainty. |
| WP10 | Work procedure, owner attended · low | After WP9, verify recovery scope and render exact L3 plan. | Require restore evidence and owner disposition. Hold if scope, expiry or delivered count differs. |

## PostgreSQL handoff for WP1 and WP4

Use the future M2 exit tree as the parent. Today the isolated environment's
[`migration_phases`](../../tools/uat/isolated/environment.py) verifies a 56-file chain ending in
`e0037_00_lunar_profile_windows.sql`. Keep that profile and every existing migration byte intact.
Reserve the following experimental names only if still free. The M3 profile appends them after the
verified prefix. Test both a new database and an upgrade with existing schedules and preferences.

| Proposed file in `database/experimental/adhyayan/` | Required change |
| --- | --- |
| `e0038_00_learning.sql` | Create the eight objects in spec §5 with UUID keys, owner-scoped parent references and the constraints below. Scope access through narrowly granted gateway functions and include backup reads. |
| `e0038_01_preferences.sql` | Preserve the virtual empty v1 and stored v1 revisions. Extend validation, change previews, snapshots, reads and writes for v2 together. Test legacy serialization and SQL agreement. |
| `e0038_02_review.sql` | Add typed previews for domain actions, expiry, receipt binding, consumption and replay. Coordinate the new journal event with WP7. Bind study previews to existing civil proposals. |
| `e0038_03_sessions.sql` | Link accepted rules, expose agenda and reminder context, and append explicit reports with revision updates. Fence prior-epoch callbacks and stale drafts on restore. |

- **Scope and consistency.** Derive scope in the authenticated gateway. The existing
  [loader](../../dincharya/preference_review.py) uses the authority epoch as snapshot scope.
  Keep the current epoch as a write fence. Define how restored learning history remains readable
  by the same owner before accepting the schema. Do not trust scope from callback text.
  Add composite unique keys and matching references so a resource cannot point to another goal's topic.
  Enforce positive topic order, unique per goal, and one active plan per scoped goal.
- **Immutable preview.** Store action, request ID, origin ticket, expiry, epoch, expected revision, body
  and terminal result. Reuse the plan preview shape for other typed learning writes where appropriate.
  Freeze the ordered topic list, plan inputs and preference revision before sending. A new request must
  create a new preview after expiry. Keep accepted journal events replayable by preserving their shape.
  Follow [journal runtime](../../dincharya/journal_runtime.py), [operation bindings](../../dincharya/journal_operations.py)
  and [event validation](../../dincharya/authority_journal.py) for any new action. Extend SQL event
  validation and replay in the same change. Keep raw notes and quiz content out of journal evidence.
- **Preference compatibility.** [Migration 0013](../../database/personal/0013_preferences.sql)
  stores `schema_version=1` and `ui_preferences` returns epoch, revision and settings. The
  [Python snapshot](../../dincharya/preferences.py) validates the version and rejects unknown keys.
  Add an explicit version-aware read and update the consumers together. Preserve v1 bytes, digest and
  defaults. A confirmed learning edit creates a new v2 revision. A later calendar settings edit must
  retain the learning fields and their version. Test a v1 preview awaiting approval during upgrade.
- **Calendar commit.** A plan preview has a foreign key to the pending `beta.proposal.id`. The confirmed
  rule uses that ID. Use [Gregorian draft and replacement](../../database/experimental/gregorian/e0036_00_gregorian_recurrence.sql)
  and existing conflict disclosure. While deciding under the current calendar lock, validate the
  learning revision and preferences before any rule mutation. Commit the plan link only with an
  accepted rule in the same SQL transaction. Cover ordinary acceptance, explicit override and
  replacements in [the decision path](../../database/experimental/gregorian/e0036_01_occurrence_exceptions.sql).
  A replay returns the first outcome. A rejected, stale or withheld proposal has zero active links,
  occurrences and slots for the draft. Generic `/rules` actions must update the link too. Preserve old
  rule IDs for historic events. Pause and resume use [the existing transition path](../../dincharya/conflict_rule_transition.py),
  which refuses resume into a conflict.
- **Progress and revision.** Append one event per confirmed report with a unique operation reference.
  Bind a session to the rule and original start so moved events and multiple offsets cannot report
  the wrong topic. Validate minutes and enforce `0 ≤ score ≤ out_of`, with a positive denominator.
  Keep topic state, revision and event update atomic. Guarantee one revision row per topic.
  Make the settled report unique for a session and the accepted result unique for an attempt.
  For manual reports without a slot, rely on the consumed action ID. A new intentional report
  on the same topic is legitimate. Retain delivery and learner report as distinct facts.
  Runtime roles get only needed SQL entry points. Test that the backup role can read the new schema,
  the [backup](../../scripts/daily-backup.sh) includes it and the [restore](../../scripts/daily-restore.sh)
  candidate checks it before readmission.

## Telegram handoff for WP3, WP6 and WP7

Design a typed study route ahead of `LiveReview.model_candidate` fallback in
[`daily_live.py`](../../dincharya/daily_live.py). Dispatch already authenticates private owner
traffic. An explicit learning command or pending learning answer, including invalid input, remains
local. Keep `/abort`, clock clarifications and calendar commands unambiguous. Preserve existing
behaviour when learning is disabled. Return one missing-field prompt at a time. A plain “yes” never
selects a draft out of context. Each confirmation validates the requesting owner, bot, delivered
origin, epoch, action, expiry and expected revision. Keep callback data within 64 bytes using
a short action and an opaque identifier. Store the actual arguments in the database.

| Journey | Bot response and acceptance condition |
| --- | --- |
| J10 `/settings study` | Preview enablement, session length, allowed windows, daily limit, revision and quiz size. Confirm or reject. Turning off learning must disclose any active calendar reminders and offer their own pause preview. |
| J1 `/learn` | “Linear algebra · beginner · by 30 June 2028 · 240 min/week. Save goal?” Confirm, Edit or Reject. Only the goal is saved. |
| J2 `/topics`, `/resource` | Resolve the goal, show ordered topics or an inert reference with its destination, then confirm. Disambiguate equal topic names across goals. Prevent resource text from creating a route. |
| J3 `/plan` | Show start, weekdays, clock, zone, duration, inclusive end or count, first dates, minutes versus budget, topic order, reminder offsets and conflicts. Example: Mon/Wed/Fri 19:00–19:45 uses 135 of 240 min. Ask for a new common time if needed. A collision requires the existing disclosure or a revised preview. |
| J8 `/plan pause`, `resume`, `move Fri to Sat`, `cancel` | Select the plan when ambiguous. Show the original and proposed schedule with consequences. Confirm once, refresh stale controls, retain all progress. |
| J4 `/done`, Done, Partial, Skip | A reminder offers a report. Ask for minutes if missing. Preview topic, result, minutes and next due date. Confirm once. A partial keeps the topic open. No progress from receipt, silence or an abandoned preview. |
| J5 `/quiz`, J9 `/explain` | Label generated material. Accept only matching, validated mock fixtures. A quiz answer is explicit, with one choice per item. Display a score and request confirmation before a single reported result affects progress. Show only user-supplied references as related reading. |
| J6 `/review`, J7 `/progress` | List due items by due date, topic position and stable ID. Show learner-reported minutes, next eligible topic, next session and due count. Reading or paging never advances a topic. |

WP3 should reuse [local command recognition](../../dincharya/local_intent.py) for exact requests
and pending context. Suggested clarification: “Which goal is this for? Linear algebra · Exam
or Linear algebra · Reading?” Use the choice to complete a draft. Reject “Don't schedule a lesson”
and “What if I study weekly?” as writes. Validate equivalent English, Hindi and Hinglish examples.
After a report, route `/today` through the existing [agenda formatter](../../dincharya/daily_queries.py)
with a read-only next-topic and due-count lookup. Never infer a new progress event from that read.

**Two seams need explicit work.** First, [Gregorian recurrence](../../dincharya/gregorian.py)
supports multiple weekdays but the SQL proposal stores just one time. Keep one wall time per
rule, Monday at index zero, and use the existing bounded projection. Second, the actual
`RuntimeCustody.worker` in [journal runtime](../../dincharya/journal_runtime.py) currently builds
a text-only message. Bind button context to the exact delivered chat and message via
[the delivery store](../../dincharya/journal_delivery_pg.py). The session must still identify
the topic shown when the worker sent it if progress changes before the press. A stale action
must never silently use the newly selected topic. Keep a single slot transport and preserve
uncertain-outcome quarantine. Keep ordinary M2 reminder bodies unchanged.

## Executable acceptance design after the gate

WP2 and WP5 should start with these offline oracles. Defaults below resolve draft gaps for
test design, subject to agreement at WP0.

1. At 18:55 IST on 7 June 2027, ask for Monday, Wednesday and Friday at 19:00 for 45 min.
   With a reminder 15 minutes before, disclose that today's reminder is already past.
   Exercise the existing civil lead-time policy. Keep the first full week below budget.
   An existing Wednesday block 19:15–19:45 forces disclosure. Reject, then move the common
   start to 20:00 and confirm. Check each slot against its occurrence and offsets.
2. At 23:58 IST on 10 June 2027, a first Done creates box 1 due on 11 June. A subsequent
   4/5 report on 11 June gives box 2 due 14 June. A 3/5 report on 14 June retains box 2
   due 17 June. A 2/5 score on 17 June resets to box 1 due 18 June. Test exact 50%, box 6
   saturation, skipped, partial, disabled revision and duplicate update IDs separately.
   Use local date addition with an injected clock. Never infer study time from delivery.
3. Feed malformed, duplicate-key, unknown-field, oversized and invalid-answer-index outputs
   into both mock contracts. A missing fixture produces “not available”. Reject provider
   traffic and credential reads even under a live-mode environment. Use a standalone mock
   fixture port and the accounting pattern from [the typed intent client](../../dincharya/intent_model.py).
   Its real provider factory stays out of the learning path. Count one zero-cost mock call
   per resolved invocation. A resource link or user note never appears in input.

| Acceptance group | Required IDs from [the draft](../M3_ADHYAYAN_SPEC.md#9-acceptance-levels-analogous-to-od-22) | Observable proof |
| --- | --- | --- |
| WP8 data | AD-BIND, AD-GOAL-CREATE, AD-TOPICS-RESOURCES, AD-PREF-V2-UPGRADE, AD-FOREIGN-SCOPE | Disposable PG17, exact schema chain and synthetic owner. Fresh and upgraded reads match. Foreign and stale origins leave zero mutations. |
| WP8 calendar | AD-PLAN-CONFIRM, AD-PLAN-REJECT, AD-PLAN-CONFLICT, AD-PLAN-MODIFY-PAUSE-CANCEL, AD-STALE-REPLAY | Independent SQL before and after plus journal and gateway evidence. Race two callbacks and restart after SQL commit before acknowledgement. Exactly one rule effect. |
| WP8 learning | AD-PROGRESS, AD-REVISION, AD-QUIZ-MOCK, AD-EXPLAIN-MOCK, AD-NO-NETWORK | Validate event counts, due order, mock-only cost, failure isolation and unchanged calendar on reporting. |
| WP9 local Telegram | L2-AD-GOAL, L2-AD-PLAN-APPROVE, L2-AD-PLAN-REJECT, L2-AD-SESSION-REMINDER, L2-AD-DONE-BUTTON, L2-AD-QUIZ, L2-AD-REVIEW-DUE, L2-AD-DUPLICATE, L2-AD-STALE | Real worker, dedicated local endpoint, one delivery, one progress event, zero resend after duplicate and stale controls. Verify clean teardown. |

Use [`CivilFunctional.exchange`](../../tools/uat/isolated/native_functional.py), the SQL oracle and
the existing manifests as patterns. Keep the phase boundary and assumptions in M2 fixtures intact.
Record impacted calendar regressions only where the eventual M3 change touches shared interfaces.
Register new journeys in [`tools/l2test/cases.py`](../../tools/l2test/cases.py). Example future
focused invocation: `python3 -B scripts/l2test.py --case L2-AD-SESSION-REMINDER --case L2-AD-DONE-BUTTON`.
That command requires the future cases and an authorized disposable run. Offline tests use
`python3 -B scripts/run-tests.py --timeout 480 -q`. Any live bot, native or attended step requires
its own authority. All previous M2 grants stay consumed.

Run the AD journeys on invented adult-student data (Linears, vectors and matrices with an exam
deadline and conflict), professional data (weekend certification plan, pause, resume and restore)
and optional spiritual data (chapter sequence, identical allocator and calendar semantics).
At WP10 compare the restored scoped counts, ordered topics, active civil link, event history,
revision due date and disabled restore state. Verify the owner saw one delivery and confirmed a
report and revision cycle. Close only on the recorded owner disposition.
