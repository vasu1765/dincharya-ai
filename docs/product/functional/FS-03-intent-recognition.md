# FS-03 Intent recognition (local first, typed model fallback)

**Purpose:** how free text becomes one of a small set of known, deterministic requests, and what the optional language model may and may not do.

**Sources:** `dincharya/local_intent.py`, `dincharya/recurring_intent.py`, `dincharya/feedback_intent.py`, `dincharya/lunar_natural.py`, `dincharya/lunar_intent.py`, `dincharya/daily_queries.py`, `dincharya/intent_model.py`, `dincharya/intent_cloud.py`, `dincharya/model_mode.py`, `dincharya/daily_live.py` (`Interpretation`, `model_candidate`, `model_result`); `docs/CX001_LOCAL_INTENT.md`; `docs/M2_COMPLETION_READINESS.md`; `docs/M2_REMAINING_GATES.md`.

**Highest evidence level reached: E2 Deterministic** for local parsing and for the typed model contract (`tests/test_local_intent.py`, `tests/test_local_intent_adversarial.py`, `tests/test_intent_model.py`, `tests/test_cloud_intent.py`, `tests/test_m2_feedback_regressions.py`). The model path is **E1 Mocked**: providers are exercised only with `httpx.MockTransport`; no real cloud or local model qualification exists (deferred, DW-NLP-01). Preview creation from recognised text reached E3 through the scheduling paths (see FS-04). No live acceptance (E5 not reached).

Related: [FS-02](FS-02-conversation-context.md), [FS-04](FS-04-schedule-management.md), [FS-06](FS-06-lunar-recurrence.md), [FS-07](FS-07-historical-panchang.md).

## Register mapping

| Register ID | Class | Handled in |
| --- | --- | --- |
| NLP-08 | R (E2) | FS-03.1 every bot-generated syntax round-trips |
| NLP-10 | R (E2) | FS-03.1 curated field and reason replies; wider field validation deferred |
| REM-02, REM-03, REM-05 | R (E2, E3 for REM-05 persistence) | FS-03.1 offset wording |
| NLP-01, NLP-02, NLP-07 | D | conversational phrasing, unified typed routing, retained fields (DW-NLP-01) |
| NLP-04, NLP-05 | D | Hindi and Hinglish bounded to listed phrases; scheduling text is English |
| PREF-02 | D | natural preference language |

## Routing order

```mermaid
flowchart TD
  T[Owner text] --> C{Starts with a slash command?}
  C -- yes --> CMD[Command handler FS-01.2]
  C -- no --> L{Pending lunar or clock question?}
  L -- yes --> P[FS-02 answer rules]
  L -- no --> LN{Lunar natural form?}
  LN -- yes --> LP[Lunar preview FS-06]
  LN -- no --> R[local_intent.recognize]
  R -- resolved --> V[Civil preview FS-04]
  R -- clarify --> Q[Fixed clarification text]
  R -- unresolved --> M{Daily profile, provider configured, budget left?}
  M -- no --> F[Fixed fallback: could not resolve safely]
  M -- yes --> MD[Typed model classification]
  MD --> AR[as_request: known deterministic form only]
  AR --> RE[Same signed review path as typed text]
```

## FS-03.1 Local deterministic recognition

- **Requirement identifier:** FS-03.1
- **Purpose:** resolve the common, unambiguous requests with fixed grammar and no model.
- **Supported commands and natural-language inputs:** full-phrase read aliases (for example "What is my schedule today?", "What are my upcoming appointments", "What is the date today", "आज की तिथि क्या है", "aaj mera schedule kya hai"); civil schedule forms `Schedule TITLE (today|tomorrow|on YYYY-MM-DD|every day|daily|every WEEKDAY) at TIME[; reminders]`; `please`/`book`/`create`/`add` verbs; `in N minutes|hours`; durations (`for 1 hour`, `for 45 minutes`, `from 6 PM to 7 PM`); Hinglish `aaj subah 7 baje Walk schedule karo`; Hindi/Hinglish weekday names and offsets in the recurring grammar; lunar phrases (FS-06). Details in [USER_GUIDE](../USER_GUIDE.md#natural-language-forms).
- **Preconditions:** text is a single line of at most 1000 characters; digits may be Devanagari.
- **Business rules:** the result is never authority to write: it only yields a normalised request that still gets a preview and a Confirm. Intent-bearing phrases match in full, never by substring. Non-affirmative wording (`don't`, `can you`, `what if`, `?`, quoted commands, `नहीं`, `मत`) never schedules; it asks "Please state explicitly if you want to create or change a schedule." Two actions in one message ask for one at a time. A start time is mandatory ("What time should it start in IST?"). Location other than Delhi or a timezone gives "This location or timezone needs review. The current supported profile is Delhi, Asia/Kolkata." Duration is 1 to 1440 minutes. Reminder offsets: `none`, `at start` (also `on time`, `when it starts`, `at the start`), or `N minutes|hours|days before` (also `in advance`, `ahead`, `early`); 1 minute to 7 days, at most nine distinct values, no duplicates; `after` and unbounded wording are rejected (REM-05). `kal` is ambiguous and asks for a date. Modify and cancel requests ask the owner to open `/rules`.
- **Step-by-step process flow:** `read_command` -> `identify_action` -> `extract_parameters` -> `validate_parameters` -> `Handler.route` -> `_legacy_recognize` -> `civil_relative` (turns today, tomorrow, `in N minutes` and `5 PM` into explicit date and `HH:MM`) -> `parse_recurring` for duration forms.
- **Relevant state transitions:** none (pure functions). Results: `resolved`, `clarify`, `unresolved`.
- **Approval requirements:** all writes need the Confirm button (FS-16).
- **Expected outcomes:** `resolved` text feeds the civil preview; `clarify` returns one fixed sentence from `CLARIFICATIONS`; `unresolved` may go to the model.
- **Error handling:** targeted messages such as "Give a duration from one minute to 24 hours.", "Specify reminder offsets, at start, or none.", "Advance reminders must be 1 minute to 7 days before the activity.", "Each reminder time can be given only once.", "Use at most nine distinct reminders." Unrecognised input in a preview path falls back to "Please give an activity, date and time, or ask a Delhi tithi question."
- **Edge cases:** festival words (ekadashi, janmashtami, diwali, ...) in a civil request are withheld, never turned into an ordinary tithi; the point marker `; point` forces a zero-length appointment and cannot be combined with a duration.
- **Database impact:** none at recognition time.
- **Implementation paths and relevant functions:** `local_intent.recognize, identify_action, extract_parameters, clarification`; `recurring_intent.notification, clock_text, civil_duration, parse_recurring`; `feedback_intent.civil_relative`; `daily_queries.read_command`.
- **Associated automated tests:** `tests/test_local_intent.py`, `tests/test_local_intent_adversarial.py`, `tests/test_help_surface.py`, `tests/test_m2_feedback_regressions.py` (ReminderWording, StrictTimeAndDuration, SuggestedSyntaxRoundTrip), `tests/test_duration.py`, `tests/test_recurring.py`, `tests/benchmark_daily_intents.py` (benchmark, not a gate).
- **Manual acceptance examples (placeholder data):** `Schedule Dentist tomorrow at 5 PM; 1 hour before`; `Schedule Study every Friday at 4:30 PM; 15 minutes before`; `Can you schedule Dentist tomorrow at 5 PM?` (clarification, nothing drafted).
- **Known limitations:** rigid syntax (NLP-01 deferred); Hindi and Hinglish scheduling beyond listed phrases is not supported; Hinglish labels in settings remain English for Settings, Confirm, Reject.
- **Evidence level:** E2.

## FS-03.2 Typed model fallback (mocked vs real provider)

- **Requirement identifier:** FS-03.2
- **Purpose:** classify unrecognised free text into a closed set of kinds without giving any model authority.
- **Supported commands and natural-language inputs:** any single-line text of 1 to 1000 characters that local recognition did not resolve, in English, Hindi or Hinglish.
- **Preconditions:** daily profile; `DINCHARYA_MODEL_MODE=live` and not in CI (`model_mode.network_enabled`); a private `llm.json` profile (owner-only 0600) found by `intent_model.configured`; for cloud providers a `cloud-live.json` consent bound to the release digest and profile digest, explicit token rates and a per-call reserve; for a local Ollama profile a pinned model digest and loopback endpoint.
- **Business rules:** the provider returns exactly eight string fields (`kind, title, day, clock, notification, convention, repeated, intercalation`) validated against a JSON schema; unknown, duplicate or extra fields raise `Uninterpretable`. `kind` is one of `clarify, panchang, civil_once, civil_daily, civil_weekly, lunar_this_year, lunar_annual, lunar_monthly` or a read command. `as_request` turns the intent back into a known deterministic request string (for example `Schedule T every day at 06:30; none`) which re-enters the normal signed path, so a model can never approve, execute, read data or calculate Panchang. Civil drafts default to no reminder. The provider sees only the request and the last calendar basis fields (month, Paksha, Tithi, intercalation); no ids, history or tokens. Cloud use needs a budget: `beta.reserve_model_call` reserves before the call, `beta.record_model_usage` settles after; unknown usage keeps the reservation; any budget failure disables the model for the session. Non-affirmative actions, observance windows and a civil result for lunar text are discarded after the model returns. A result older than 60 seconds or after the 22-second deadline is dropped.
- **Step-by-step process flow:** `model_candidate` (all local filters first) -> `Interpretation.offer` (single worker, reservation) -> background `infer`/`infer_metered` -> `model_result` -> `as_request` -> `handle`.
- **Relevant state transitions:** reservation reserved -> settled (or retained when usage unknown).
- **Approval requirements:** none for classification; any write still needs Confirm.
- **Expected outcomes:** a preview, a read reply, or the fixed text "I couldn't resolve that request safely. Try /help or give an explicit date and time."
- **Error handling:** every provider, parse or budget error is logged by exception class only and produces the fixed reply.
- **Edge cases:** mock providers (`httpx.MockTransport`) work without network and are what every test uses; a real network client without live mode raises at construction.
- **Database impact:** `beta.llm_spend`, `beta.llm_usage` (migration 0010); functions `reserve_model_call`, `record_model_usage`.
- **Implementation paths and relevant functions:** `intent_model.py: Provider, Profile, TokenRates, parse, as_request, model_input, configured`; `intent_cloud.py: complete, ENDPOINTS`; `daily_live.py: Interpretation, LiveReview.model_candidate, model_result`.
- **Associated automated tests:** `tests/test_intent_model.py`, `tests/test_cloud_intent.py`, `tests/test_intent_benchmark_cases.py`, `tests/test_m2_context_safe.py` (open clock question never sent to the model), `tests/model_usage.sql` (native spend ledger).
- **Manual acceptance examples:** with no provider configured, send `fix my evening`: the fixed "couldn't resolve" reply and no draft.
- **Known limitations:** no real model has been qualified or accepted; the roadmap defers it (DW-NLP-01, `docs/M2_REMAINING_GATES.md`: "zero paid or automatic model requests"). Whether a live provider is configured on the host is operator state and unverified here.
- **Evidence level:** E1 for provider behaviour (mock transport); E3 only for the spend ledger SQL.

## FS-03.3 Language scope (English, Hindi, Hinglish)

- **Requirement identifier:** FS-03.3
- **Purpose:** state precisely what non-English input works.
- **Supported commands and natural-language inputs:** read aliases in Hindi and Hinglish for today's schedule and tithi; Devanagari digits; Hindi and Hinglish weekday names, `रोज़`/`roz`/`हर दिन`, `बजे`/`baje`, `को`/`ko` in recurring civil text; Hinglish `aaj subah|shaam N baje TITLE schedule karo` (today only); Hindi and Hinglish lunar words (Tithi, Paksha, month names, `हर साल`, `ke liye`, `subah`, `shaam`); Hindi reminder offsets (`पहले`, `pehle`, `मिनट`, `घंटे`); settings labels in `hi` and `hinglish`; a Devanagari Panchang reply when the question is in Devanagari.
- **Preconditions and business rules:** as FS-03.1. Wording outside the listed phrases is not recognised and is not guessed.
- **Process, state, approval:** as FS-03.1 and FS-02.
- **Expected outcomes and errors:** unlisted phrases give a clarification or the fixed fallback.
- **Edge cases:** `kal` (tomorrow or yesterday) always asks for a date; a `बजे` time without `subah` or `shaam` asks "Is the time in the morning or evening?".
- **Database impact:** none; `preference_head.language` only changes labels.
- **Implementation paths and relevant functions:** `local_intent.HINGLISH, ACTIONS`; `recurring_intent` (aliases); `lunar_natural.parse`; `daily_review.concise`; `preference_review.LABELS`.
- **Associated automated tests:** `tests/test_lunar_natural.py` (`test_english_and_hindi`), `tests/test_local_intent.py`, `tests/test_historical_panchang.py`, `tests/test_preferences_settings_surface.py`.
- **Manual acceptance examples:** `आज की तिथि क्या है`; `aaj shaam 6 baje Yoga schedule karo`.
- **Known limitations:** NLP-04 and NLP-05 are deferred beyond bounded phrases; Hinglish keeps three English labels.
- **Evidence level:** E2.

## Open inconsistencies

- `docs/M2_REMAINING_GATES.md` calls local intents "implemented and accepted in isolated acceptance" while the readiness record lists NLP-01, NLP-02, NLP-04, NLP-05 as deferred. The accepted scope is the bounded phrases above.
- `_legacy_recognize` still contains the branch `duration_not_supported_by_backend`, which is reached when `allow_duration` is false or when a duration accompanies a location, timezone, observance or lunar word; the live dispatcher passes `allow_duration=True`, so plain civil durations work. The message "Duration cannot yet be saved" is therefore stale wording for the remaining cases.
- Whether a model provider is enabled on the production host is not stated in any committed record.
