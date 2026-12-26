# M3 Adhyayan implementation specification

**Status: assigned (D28, 26 December 2026).** Defaults A-1 to A-6 are approved, with configurable revision intervals and thresholds.
What is built, and where it is simpler than this draft, is in the [assignments](engineering/M3-ADHYAYAN-ASSIGNMENTS.md#status). The rest of this
paragraph is the earlier hold. Under OD-22, M2 cannot close and M3 cannot begin until Levels 1, 2
and 3 meet their mandatory scope and the owner accepts the integrated release. OD-01 (D01) also requires M2 to finish
before any new domain. Current M2 state is in [FINAL-01](engineering/FINAL-01.md), which records HOLD. This document
authorizes no code, migration, native run, model call or data change. The
[commercial roadmap](COMMERCIAL_MVP_ROADMAP.md) asks for the detailed M3 plan after M2. This draft is prepared early so
that work can start promptly once the owner assigns M3.

## 1. Purpose

Adhyayan is a general-purpose personal learning domain. It is not spiritual-only. A learner sets goals, breaks them into
topics, keeps resource references and gets a study plan in the calendar after explicit confirmation. Progress comes
only from the learner's own reports, and revision follows a deterministic schedule. Academic, career, language and
spiritual topics all use the same learning objects. There are no separate hardcoded engines.

M3 exit gate from the roadmap: adult student, professional and optional spiritual journeys pass end-to-end fixtures.

## 2. Scope

In scope (MVP):

- Learning goals with a title, optional target date, optional weekly time budget and a skill level.
- Ordered topics per goal, and resource references (link, book, note, video, other) given by the user.
- Editable study plans, previewed and confirmed before any calendar change.
- Conflict-aware calendar integration through the existing civil scheduling and approval path, with reminders.
- Concept explanations and practice questions through typed model contracts, **mock provider only**.
- Explicit progress reports (done, partial, skipped) and user-reported quiz results.
- Deterministic spaced revision.
- Learning preferences as a versioned extension of the existing preference snapshot.

Non-goals for M3:

- Institutional LMS features, accredited credentials, official grading or guaranteed outcomes.
- A human tutor marketplace, collaboration or voice.
- Passive tracking of any kind. Progress is never inferred from behaviour.
- Reproducing copyrighted texts. Fetching or grounding on uploaded documents (planned for the next release).
- Flashcards, exam preparation, certification paths and language practice (next-release candidates).
- Real model calls of any kind. M4 qualifies providers.
- Multi-user activation, onboarding for users under 18, or migration of live personal data without authorization.
- Lunar-anchored study sessions, except through the existing qualified lunar path after a separate decision (A-6).

## 3. Principles carried from M2

- **Deterministic-first** (OD-03). Order of resolution: authenticated sender, exact commands and buttons, pending typed
  context, then local intent and slot extraction. A model fallback is allowed only where authorized, and M3 has none.
  Keyword matching alone never authorizes a write.
- **Mock-only models** (OD-02, `dincharya/model_mode.py`). Development and CI have no model network.
  `network_enabled()` stays false. A missing mock fixture produces an honest "not available" reply, never a fallback.
- **Preview, confirm.** Every write goes through a preview bound to a revision and an explicit confirmation. Calendar and settings changes
  then go into the journal; learning records do not ([D29](DECISIONS.md)). Stale, replayed and foreign presses fail closed (SEC-01 to SEC-04).
- **Personal now, tenant-aware by design** (D26, AGENTS.md roadmap). The application stays single-user. Interfaces
  still carry an explicit owner scope, so M5 can add an authenticated tenant boundary without redesign.
- **Privacy.** Model context is minimal. Shared reference data is kept apart from user-owned data. Telegram is not
  end-to-end encrypted, so prompts must not invite sensitive content.
- **Untrusted sources.** Resource titles and locators are data, never instructions. Generated text is labelled as
  generated. Citations are never fabricated.

## 4. User journeys (Telegram)

Proposed commands. None collides with the existing `/today`, `/upcoming`, `/tomorrow`, `/rules`, `/rule`, `/settings`,
`/abort`, `/help` and related commands. Natural-language equivalents go through local parsing.

| # | Journey | Example | Result |
| --- | --- | --- | --- |
| J1 | Create a goal | `/learn Linear algebra by 30 June, beginner, 4 hours a week` | Goal preview with missing fields asked one at a time (title, deadline, level, budget). Confirm creates the goal. |
| J2 | Topics and resources | `/topics Linear algebra: vectors; matrices; determinants` and `/resource matrices https://…` | Ordered topics. Resource stored as a reference only and not fetched. |
| J3 | Plan preview and confirm | `/plan Linear algebra Mon Wed Fri 7pm 45 min` | Deterministic plan preview: weekly windows, end date, first sessions, topic order, reminders from preferences, conflicts disclosed. Confirm creates one civil recurrence rule (see §6). Reject leaves nothing. |
| J4 | Report progress | `/done matrices 40 min` or the Done, Partial and Skip buttons on a session reminder | Progress event appended. Next topic advances. Revision item created or updated. |
| J5 | Practice quiz | `/quiz matrices` | Mock-generated questions labelled as generated, with answer buttons. The score is recorded as a user-reported quiz result. |
| J6 | Revision | `/review` | Due revision items listed for today, in deterministic order. Reporting a result reschedules the item. |
| J7 | Progress view | `/progress Linear algebra` | Topics done, minutes reported, next session, revision due. Read-only. |
| J8 | Change a plan | `/plan pause`, `/plan move Fri to Sat`, `/plan cancel` | Reuses civil modify, pause, resume and cancel previews. Goal and progress stay intact. |
| J9 | Explanation | `/explain eigenvalues` | Mock explanation labelled as generated, with no sources claimed. User resources may be listed as related reading. |
| J10 | Learning preferences | `/settings study 45 min, evenings, revision on` | Versioned preference change previewed and confirmed. |

Persona fixtures for the exit gate:

- **Adult student:** exam deadline, fixed weekday evening windows, a conflict with an existing rule, revision before the deadline.
- **Professional:** certification-style goal, weekend windows, a pause during a busy week, then resume.
- **Spiritual (optional):** weekly text-study goal with a chapter sequence. Same learning objects. No observance logic.

## 5. Data model (design only; no migration is authorized)

New schema `adhyayan` (decision A-3). Every user-owned table carries `owner_scope text NOT NULL`, using the identifier
rule from `PreferenceSnapshot`. Every SQL function takes `owner_scope` and checks it. There is one scope value today,
and no cross-scope read path exists. Row-level security and tenant authentication are M5 work.

| Table | Key columns | Notes |
| --- | --- | --- |
| `goal` | `id uuid`, `owner_scope`, `title` (1–80), `domain_tag` (`academic`, `career`, `language`, `spiritual`, `general`), `skill_level` (`beginner`, `intermediate`, `advanced`, `unspecified`), `target_date`, `weekly_minutes`, `state` (`active`, `paused`, `completed`, `archived`), `revision` | `domain_tag` is a label only. No behaviour branches on it. |
| `topic` | `id`, `goal_id`, `owner_scope`, `title`, `position`, `estimated_minutes`, `state` (`pending`, `in_progress`, `done`, `skipped`) | Unique `(goal_id, position)`. |
| `resource` | `id`, `owner_scope`, `goal_id`, `topic_id` (nullable), `kind`, `title`, `locator`, `user_note` | Reference only. Never fetched in M3. Shown as untrusted text. |
| `plan` | `id`, `owner_scope`, `goal_id`, `civil_rule uuid` (the confirmed civil proposal), `allocator_version`, `preference_digest`, `state` | One active plan per goal. The calendar rule remains the single source of time. |
| `plan_proposal` | `id`, `owner_scope`, `goal_id`, `revision`, `preference_digest`, `body jsonb` (immutable preview), `expires`, `state` | Mirrors the existing proposal and snapshot pattern (PREF-07). |
| `progress_event` | `id`, `owner_scope`, `topic_id`, `occurrence_start` (nullable), `kind` (`done`, `partial`, `skipped`, `quiz_result`), `minutes`, `score`, `out_of`, `reported_at`, `journal_ref` | Append-only. Created only from an explicit user action. |
| `revision_item` | `id`, `owner_scope`, `topic_id`, `algorithm_version`, `box`, `due date`, `last_result` | Deterministic schedule (§8). |
| `quiz_attempt` | `id`, `owner_scope`, `topic_id`, `contract_version`, `provider` (`mock`), `items jsonb`, `answers jsonb`, `score` | Generated items stored with `generated=true`. |

**Preferences v2.** Add an optional `learning` object to the snapshot: `session_minutes`, `study_windows` (weekday and
time ranges), `max_sessions_per_day`, `revision_enabled`, `quiz_length`. Add an `enabled_domains` list. Today the
snapshot `VERSION = 1` and the database check accepts only `schema_version=1`. The design therefore needs a v2 that keeps
every v1 snapshot valid and unchanged, with an upgrade test from the 56-migration chain.

**Model usage.** Mock calls are recorded through the existing usage accounting pattern with provider `mock` and zero
cost. No credentials exist in development.

## 6. Reuse of M2 components

| Need | M2 component reused | Change expected |
| --- | --- | --- |
| Telegram transport, dispatch, page fitting | `dincharya/daily_live.py` (`dispatch`, `LiveReview`, `fit_rule_page`) | Add typed routes for the new commands |
| Local parsing | `dincharya/local_intent.py` (`identify_action`, `extract_parameters`, `validate_parameters`), `recurring_intent.py`, `gregorian_intent.py` | New learning actions and slots. Same clarification style (NLP-10, UX-05) |
| Study windows in the calendar | Gregorian recurrence (OD-21, `gregorian.py`, e0036): multiple weekdays, duration, end date or count | None. A plan becomes one civil recurrence rule titled `Study: <goal>` within the 80-character limit |
| Conflicts | `conflict_*` modules and the overlap read model (SCH-01, SCH-08) | None. Previews show the disclosure |
| Approval and audit | Proposal preview, revision-bound callbacks, `authority_journal`, `journal_*` | New proposal kinds for goal, plan and preferences |
| Reminders and delivery | `reminders.process_batch`, journal delivery, worker | None. Session reminders are ordinary slots. Done, Partial and Skip buttons are added to the reminder |
| Agenda | `/today`, `/upcoming` read routes | Label study sessions with the next topic and the revision due count |
| Preferences | `preferences.PreferenceSnapshot`, `resolve`, `preference_review` | v2 learning fields |
| Model contracts | `intent_model` typed `Intent` and `Provider` pattern, `model_mode` | New explain and quiz contracts with a mock provider |
| Test harnesses | `tools/uat/isolated` native profiles, `scripts/l2test.py`, [QUALIFICATION](QUALIFICATION.md) | New Adhyayan manifest and journeys |

Topic allocation is computed, not stored per occurrence. The next topic for a session is the first topic in position
order that is not done or skipped. Calendar edits, pauses and the rolling projection therefore never desynchronize
the plan. The existing scheduling constraints `beta_active_start` and `beta_active_duration` must be respected. Migration 0001
created the first, 0011 created the second, and e0034 narrowed both for reviewed overrides. Together they limit
colliding enabled occurrences. The allocator proposes windows that avoid collisions. Overlaps go through the existing
conflict disclosure and override path.

## 7. Model contracts (mock-only)

| Contract | Input (minimal context) | Output (validated) |
| --- | --- | --- |
| `explain.v1` | Topic title, skill level, the user's question (capped length) | `text` (capped), `generated: true`, `sources: []`. Any source must be a user resource ID and is shown only as related reading. |
| `quiz.v1` | Topic title, skill level, item count | 1–10 items, each with a question, 2–5 choices, an answer index and a short rationale. `generated: true`. |

Rules: personal notes, other goals and progress history never go into the context. The validator rejects malformed or
oversized output, and that output is never shown. The mock provider returns deterministic fixtures keyed by a
normalized input digest. CI asserts no network access and no credential reads. A real provider needs M4 qualification
and separate exact owner authorization, with no automatic paid usage.

## 8. Deterministic revision

Version `leitner.v1` (decision A-2). Boxes 1 to 6 have intervals of 1, 3, 7, 14, 30 and 60 days. Done, or a quiz
result of at least 80%, moves the item up one box. Partial keeps the box. Skipped, or a result below 50%, returns it to
box 1. A result from 50% to below 80% keeps the box. The first report on a topic creates box 1. Due dates are calendar dates in the preference timezone. For a fixed clock and the same inputs the output is
identical. Revision items appear in `/review` and in the study session agenda. They do not create extra calendar rules
in the MVP.

## 9. Acceptance levels (analogous to OD-22)

| Level | Environment | Mandatory cases (proposed IDs) |
| --- | --- | --- |
| L1 | Disposable PostgreSQL 17, synthetic data, real application code, one exact authorization per native run | AD-BIND, AD-GOAL-CREATE, AD-TOPICS-RESOURCES, AD-PLAN-CONFIRM (rule, occurrences and slots), AD-PLAN-REJECT, AD-PLAN-CONFLICT, AD-PLAN-MODIFY-PAUSE-CANCEL, AD-PROGRESS, AD-REVISION (fixed clock), AD-QUIZ-MOCK, AD-EXPLAIN-MOCK, AD-STALE-REPLAY, AD-FOREIGN-SCOPE, AD-PREF-V2-UPGRADE, AD-NO-NETWORK, plus unchanged M2 civil 22 and lunar 13 regressions |
| L2 | `scripts/l2test.py` with the real worker, local endpoint and dedicated test identities | L2-AD-GOAL, L2-AD-PLAN-APPROVE, L2-AD-PLAN-REJECT, L2-AD-SESSION-REMINDER (one delivery), L2-AD-DONE-BUTTON, L2-AD-QUIZ, L2-AD-REVIEW-DUE, L2-AD-DUPLICATE and L2-AD-STALE, and the three persona journeys end to end |
| L3 | Owner-attended personal use for a bounded window after separate authorization | One real goal and confirmed plan, delivered session reminders, progress reports, one revision cycle, the `adhyayan` schema included in backup and verified restore, owner acceptance |

## 10. Test strategy

- Offline unit tests for the pure parts: validators, allocator, revision schedule, contract parsing, intent and slot
  extraction (negation, ambiguity, dates, durations, weekday lists), preference v2 resolution.
- SQL tests on disposable PostgreSQL 17: owner-scope negatives, append-only progress, plan to civil rule linkage, the
  upgrade from the current 56-migration chain.
- Regression: the full offline suite (`scripts/run-tests.py`) and the M2 L1 manifests stay green. M2 behaviour is
  unchanged when Adhyayan is disabled in preferences.
- Mock fixtures are checked into tests. A test fails if model networking is enabled or a credential path is read.
- Review follows D26: one focused independent review per risky change, with accepted packages recorded and not re-reviewed.

## 11. Work packages

| WP | Scope | Depends on | Suggested agents (implementation / review), relative quota |
| --- | --- | --- | --- |
| WP0 | Gate: owner accepts M2 (OD-22) and assigns M3. Owner answers A-1 to A-6. | M2 exit | Owner |
| WP1 | Schema and preference v2 design review, then a migration draft with upgrade tests | WP0 | Codex / Claude, medium |
| WP2 | Learning-object core library: validation, allocator, `leitner.v1` | WP0. Can run in parallel with WP1 | Codex / Claude, low |
| WP3 | Typed routes and local parsing for J1–J10 | WP2 | Codex / Claude, medium |
| WP4 | Calendar integration: plan to Gregorian civil rule, conflicts, reminders, agenda labels | WP1, WP2 | Codex / Claude, medium |
| WP5 | Mock contracts, validators, fixtures, context builder | WP2 | Codex / Claude, low |
| WP6 | Progress, quiz results and revision journeys | WP1, WP3, WP5 | Codex / Claude, medium |
| WP7 | Telegram UX: previews, buttons, journal binding | WP3, WP4, WP6 | Codex / Claude, medium |
| WP8 | L1 native profile and manifest | WP1–WP7 | Codex, then owner-authorized run, low |
| WP9 | L2 journeys and personas in `l2test` | WP7, WP8 | Codex / Claude, medium |
| WP10 | L3 owner procedure, backup and restore inclusion | WP9 and owner authorization | Claude docs, owner run, low |
| WP11 | M3 requirements matrix and acceptance ledger, kept current at each checkpoint | Runs alongside | ChatGPT Work or Claude, low |

Per AGENTS.md, each assignment also names the model, an economical alternative, the escalation trigger, test evidence
and a checkpoint.

## 12. Decisions needed before WP1

| ID | Question | Recommendation |
| --- | --- | --- |
| A-1 | Calendar form: one recurrence rule per plan, or a one-off item per session | One Gregorian recurrence rule per plan. It reuses accepted paths without a new batch proposal type. |
| A-2 | Revision algorithm | Fixed Leitner `leitner.v1` (§8). Simple and explainable. |
| A-3 | Schema location | New `adhyayan` schema with an `owner_scope` column. Do not extend `beta`. |
| A-4 | Preference v2 fields | As in §5. Keep v1 valid. |
| A-5 | Persona fixtures and sample topics | The three personas in §4 with invented content |
| A-6 | Lunar-anchored study sessions | Leave out of M3. Revisit through the qualified lunar path. |
