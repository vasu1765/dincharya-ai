# FS-02 Conversation context, clarification and /abort

**Purpose:** how unfinished requests are remembered, answered, superseded or cancelled, so that stale context can never leak into a new request.

**Sources:** `dincharya/daily_live.py` (`LiveReview.message`, `natural_lunar_preview`, `model_candidate`), `dincharya/lunar_natural.py` (`parse`, `expected_field`, `missing`, `NotAnAnswer`), `dincharya/feedback_intent.py` (`pending_clock`, `lunar_followup`), `dincharya/local_intent.py`; `tests/test_m2_context_safe.py`, `tests/test_lunar_natural.py`; `docs/M2_COMPLETION_READINESS.md`.

**Highest evidence level reached: E3 Synthetic native.** NLP-03, NLP-09 and SEC-04 passed on disposable PostgreSQL 17 (targeted native attempt 1 at `1027820`, 10 Dec 2026, runs 5 and 6; native attempt 3 at `8cdd161`). Offline logic is E2 (`tests/test_m2_context_safe.py`). The context lives only in process memory, so it has no live acceptance (E5 not reached).

Related: [FS-01](FS-01-telegram-interface.md), [FS-03](FS-03-intent-recognition.md), [FS-06 lunar](FS-06-lunar-recurrence.md), [FS-16 approval](FS-16-owner-approval.md).

## Register mapping

| Register ID | Class | Handled in |
| --- | --- | --- |
| NLP-03, SCH-06 | R (E3) | FS-02.2 a new request supersedes a pending clarification |
| NLP-09, UX-10 | R (E3) | FS-02.3 `/abort` |
| SEC-04 | R (E3) | FS-02.2 context isolation |
| NLP-06 | R (E2) | FS-02.1 this-Tithi context retained (historical event basis) |
| NLP-07 | D | answered fields are retained only inside the lunar flow; general retention deferred (DW-NLP-01) |
| UX-04 | D | inline clarification buttons not implemented |

## State model

```mermaid
stateDiagram-v2
  [*] --> Idle
  Idle --> PanchangContext: Panchang answer with a verified Delhi basis (15 min)
  Idle --> LunarQuestion: lunar request missing a field (15 min)
  PanchangContext --> ClockQuestion: "Remind me every year" without a time (15 min)
  PanchangContext --> Preview: complete follow-up
  LunarQuestion --> LunarQuestion: valid answer, next field asked
  LunarQuestion --> Preview: all fields present
  LunarQuestion --> Idle: unrelated or fresh request, error, expiry, /abort
  ClockQuestion --> Preview: valid clock reply
  ClockQuestion --> Idle: anything else, expiry, /abort
  Preview --> Idle: Confirm or Cancel (database owned)
```

## FS-02.1 Short-lived context

- **Requirement identifier:** FS-02.1
- **Purpose:** keep only what a follow-up needs, for a bounded time.
- **Supported commands and natural-language inputs:** a Panchang answer (for example `/panchang 2027-03-20` or "What was the tithi in Delhi on 6 December 2023 at 7:30 AM?") then "Remind me this tithi every year at 7 AM"; a bare clock such as `at 7 AM` after "Remind me every year"; a lunar request that omits a field.
- **Preconditions:** the daily profile; the context exists and has not expired.
- **Business rules:** four in-memory stores, all single owner and process-local: `context` (Panchang basis, 15 minutes), `pending_intent` (clock or approval question, 15 minutes), `pending_lunar_natural` (partial `LunarIntent`, 15 minutes), `rule_edit` (5 minutes). Only the calendar fields month, Paksha, Tithi, intercalation and basis are kept; no Telegram ids or history reach any model (`model_input`).
- **Step-by-step process flow:** `LiveReview.message` expires stale stores, then tries the pending-lunar parser, then read and Panchang routes, then the civil recogniser.
- **Relevant state transitions:** see the diagram above.
- **Approval requirements:** none for context; the final preview still needs Confirm.
- **Expected outcomes:** a complete follow-up produces a preview; an incomplete one asks exactly one question (for example "What activity should I schedule?", "Which Tithi should I use?", "What time should I use?", "Which lunar month should I use?", "Approve the first occurrence only, or automatic future occurrences?").
- **Error handling:** "First ask for the lunar date of the event, then request this recurrence."; "What time in IST should I use? For example, at 7 AM."
- **Edge cases:** an annual rule needs a month; both-Paksha rules ask the approval question in its both-Paksha wording; an event basis is retained for "this tithi" requests (NLP-06).
- **Database impact:** none. Nothing is persisted until a preview is reserved (FS-04, FS-06).
- **Implementation paths and relevant functions:** `LiveReview.message`, `natural_lunar_preview`, `model_context`; `lunar_natural.parse/missing/expected_field`; `feedback_intent.pending_clock/lunar_followup/parse_followup`.
- **Associated automated tests:** `tests/test_m2_context_safe.py` (ExpectedFieldAnswerTests, LunarClarificationTests, ClockClarificationTests), `tests/test_lunar_natural.py`, `tests/test_m2_feedback_regressions.py`.
- **Manual acceptance examples:** `Schedule yoga every Krishna Dashami` then `7 AM` then answer the approval question with `first only`.
- **Known limitations:** context is lost on restart or after the TTL. Only one pending question at a time.
- **Evidence level:** E2 for parsing; E3 for the persistence-free guarantee (no saved row changed) in native runs 5 and 6.

## FS-02.2 Fencing of stale and unrelated input

- **Requirement identifier:** FS-02.2
- **Purpose:** a new, unrelated request is never merged into an old question; an old answer never rewrites a new request.
- **Supported commands and natural-language inputs:** any message sent while a question is open.
- **Preconditions:** a pending clock or lunar question.
- **Business rules:** only an explicit answer to the expected field continues the conversation (`ANSWER_FIELDS`; anything extra raises `NotAnAnswer`). A fresh affirmative request clears the pending state and inherits nothing. A bare title is accepted only when no other lunar field is present. The approval question accepts only one supported mode (`auto`, `automatic`, `automatically`, `automatic future occurrences`, or `first`, `first only`, `this year only`, `first occurrence only`) plus optional repeat clauses (`review`, `repeat first|last|review`); anything else replies "Reply first only or automatic." and clears the question. A message with an unsupported slash command clears pending state. An open clock question or lunar question is never sent to the model (`model_candidate` returns nothing). A non-clock reply to a clock question is never merged: it is routed fresh if it is an affirmative request, a read or a Panchang question, otherwise the reply is "Nothing was drafted. Send one complete request to start again, or /abort."
- **Step-by-step process flow:** pending check -> `parse(text, prior)` -> `NotAnAnswer` (fresh flag) -> clear -> fresh parse or restart message.
- **Relevant state transitions:** `LunarQuestion -> Idle`, `ClockQuestion -> Idle`.
- **Approval requirements:** mode answers are the owner's approval choice for lunar recurrences (FS-06.4).
- **Expected outcomes:** no draft, no database write and no change to saved rows from a stale answer.
- **Error handling:** location or timezone: "This location or timezone needs a separately qualified profile."; festival words: "Festival or fasting observance needs a separately reviewed tradition."; "Give one answer." for `or`, `either`, `/`, negations; "Give one time."; "Choose one Tithi."
- **Edge cases and accepted debt:** the guard rejects any `or`, so a title such as "Truth or Dare" needs rewording; declined words (`stop`, `off`, `skip`) in any clause after a mode is chosen fail closed, so a title containing them needs rewording.
- **Database impact:** none.
- **Implementation paths and relevant functions:** `lunar_natural.parse, NotAnAnswer, ANSWER_FIELDS, APPROVAL_ANSWERS`; `daily_live.py: LiveReview.message` (pending-clock block, pending-lunar block), `model_candidate`.
- **Associated automated tests:** `tests/test_m2_context_safe.py` (`test_fresh_civil_request_is_fresh_and_inherits_nothing`, `test_explicit_time_never_merged_with_stale_context`, `test_open_clock_question_is_never_sent_to_the_model`), `tests/test_lunar_approval_contract.py`, `tests/test_local_intent_adversarial.py`.
- **Manual acceptance examples:** after `Schedule yoga every Krishna Dashami`, send `Schedule Dentist tomorrow at 5 PM`: a Dentist preview, no yoga fields.
- **Known limitations:** the `or` and declined-word guards above; Hinglish and Hindi clarification answers only for listed phrases.
- **Evidence level:** E3 (SEC-04: a stale lunar clarification never merged into a civil request, native attempt 3 runs 5 and 6; NLP-03 approval grammar, native attempt 1 at `1027820`).

## FS-02.3 /abort

- **Requirement identifier:** FS-02.3
- **Purpose:** drop an unfinished request without touching any saved data.
- **Supported commands and natural-language inputs:** `/abort` (exact, case-insensitive).
- **Preconditions:** none; safe when nothing is pending.
- **Business rules:** clears `pending_lunar_natural`, `pending_intent`, `rule_edit` and `context`. It does not cancel a schedule, approval, reminder, replay record or a confirmation preview already shown (that preview stays approvable).
- **Step-by-step process flow:** exact match in `LiveReview.message` before any other routing; reply.
- **Relevant state transitions:** any pending state -> Idle.
- **Approval requirements:** none.
- **Expected outcomes:** "Cancelled the unfinished request. Nothing was changed or drafted. Saved schedules and any confirmation already shown are unchanged."
- **Error handling:** none; there is no failure path.
- **Edge cases:** `/abort` with nothing pending gives the same reply.
- **Database impact:** none apart from the reply ticket (`beta.ui_reply`).
- **Implementation paths and relevant functions:** `LiveReview.message` (abort block).
- **Associated automated tests:** `tests/test_m2_context_safe.py` (AbortTests), `tests/test_help_surface.py`.
- **Manual acceptance examples:** `Schedule yoga every Krishna Dashami`, then `/abort`, then `7 AM`: the bare time is not merged.
- **Known limitations:** rule edit step is also dropped; there is no undo.
- **Evidence level:** E3 (NLP-09 and UX-10: reply sent, no saved row changed, shown preview remained approvable, native attempt 3 runs 5 and 6).

## Open inconsistencies

- `docs/M2_BETA_FEEDBACK.md` (parked branch) says NLP-07 (retain answered fields) is high priority; the readiness record defers it to DW-NLP-01. Only the lunar flow retains answered fields.
- `docs/M2_COMPLETION_READINESS.md` calls the native results "native"; context state itself is process memory, so those runs verify only that no database row changed.
