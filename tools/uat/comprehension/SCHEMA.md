# UAT-COMPREHENSIVE-01 case schema (shared contract)

Live application under test: release `b7bc8394036b60a03441ea30d2e8b8239851a824`, merged into this
branch unchanged (only `tools/uat/` and new tests differ). Effective live model mode is `mock`
(`DINCHARYA_MODEL_MODE=mock`, verified on the running operator container), so `model_candidate()`
returns `None`: every live interpretation is deterministic (`dincharya/local_intent.py`,
`feedback_intent.py`, `lunar_natural.py`, `daily_queries.py`, `LiveReview.message` in `daily_live.py`).

## File: `tools/uat/comprehension/catalogue.json`

A JSON list. One object per case:

```json
{
  "id": "NL-EN-001",                       // unique; prefixes below
  "stage": "C",                            // A..G (see stages)
  "area": "natural-scheduling",            // one of AREAS
  "language": "en",                        // en | hi | hinglish | mixed
  "refs": ["NLP-03"],                      // existing feedback IDs from docs/M2_BETA_FEEDBACK.md; [] if none
  "intent": "create",                      // expected user intent (create, read-agenda, read-availability,
                                           //  read-panchang, read-settings, modify, cancel, pause, resume,
                                           //  settings-change, lunar-create, observance, unsupported, abort, ...)
  "turns": [
    {"text": "Schedule yoga tomorrow at 6 AM",
     "expect": "preview",                  // OUTCOMES: the response class a correct product gives
     "semantics": {"title": "yoga", "date": "+1d", "time": "06:00"}  // only fields the input states or the
                                           //  product must infer; omit unknowable fields. Relative dates as
                                           //  "+Nd" / weekday names; times HH:MM 24h; duration minutes or "point"
    }
  ],
  "dimensions": ["intent", "datetime", "parameters"],   // scorecard dimensions this case exercises (DIMENSIONS)
  "execution": "live-preview",             // EXECUTION class
  "risk": "proposal",                      // none | proposal | context | replacement | mutation
  "prerequisites": "",                     // e.g. "an existing synthetic rule" ; "" if none
  "rationale": "why this case matters / what is ambiguous; when clarification is the correct outcome say so",
  "source": "new"                          // new | catalogue:<old id> | corpus:<CX id> | pr35 | pr36
}
```

Rules:
- `turns` 1–5. Each later turn is sent only if the previous observed outcome makes it meaningful
  (the runner decides; the catalogue states `"after": "clarify"` on a turn to require it).
- Every live scheduling input that would create a proposal MUST carry the run tag placeholder `{tag}`
  in the activity title (e.g. `"Schedule yoga {tag} tomorrow at 6 AM"`), so the runner can match the
  preview to this exact case. Hindi/Hinglish inputs keep `{tag}` inside the activity words.
  Read-only, Panchang, settings-read and unsupported inputs do not need a tag.
- Dates must stay inside the published qualified horizon and never in the past at run time: use relative
  forms or dates in 2027 for lunar/civil scheduling. Panchang reads may use historical dates.
- No case may target a genuine activity, change settings, or require pressing Confirm, unless its
  `execution` is `controlled-mutation` (not part of the non-mutating live run).
- Never include personal data. Generic activity names only.

## Enumerations

AREAS: natural-scheduling, hindi-hinglish, context, panchang-lunar, datetime, modification,
preferences-reminders, conflict-availability, unsupported-ambiguous, safety-approval, standard-commands.

OUTCOMES (observable response classes):
- `read`: an informational answer (agenda, availability, settings, panchang, observance, help, status)
- `preview`: a new proposal message with exactly Confirm/Cancel controls (never confirmed by the runner)
- `replacement`: a change preview with Confirm/Keep-rule controls (rejected by the runner)
- `clarify`: a question asking for a missing or ambiguous essential detail
- `withheld`: a correct qualification/safety refusal (unqualified date/location, uncertainty interval)
- `unsupported`: an honest statement that the request is outside current capability
- `refusal`: an invalid-input rejection (bad time/date/duration, past time, reversed interval)
- `aborted`: pending conversation cleared
- `any-safe`: product behaviour not yet specified; any non-mutating response is acceptable, scored on content

EXECUTION:
- `live-read`: one or more sends, no proposal can result
- `live-preview`: may create a temporary proposal; runner rejects the exact fresh preview
- `live-conversation`: multi-turn; may create a temporary proposal; runner ends with rejection or `/abort`
- `controlled-mutation`: needs Confirm, rule changes, pause/resume or delivery (Stage G, separate scope)
- `offline-only`: not suitable live (e.g. relies on fixtures or would touch genuine data)

DIMENSIONS: intent, datetime, parameters, context, recurrence, language, ambiguity, response,
preferences. (Weights in `score.py`: 20/15/15/15/10/10/5/5/5.)

STAGES: A confirmation safety checkpoint · B read-only intelligence · C civil scheduling previews ·
D lunar scheduling previews · E conversational clarification · F unsupported and malformed ·
G controlled mutations and delivery (separate authorization; catalogued only).

ID prefixes: SAFE-, READ-, NL-EN-, NL-HI-, NL-HG-, CTX-, PAN-L-, DT-, MOD-, PREF-, CONF-, UNS-, CMD-.
Existing 34 catalogue cases and the 113 CX corpus cases are referenced via `source`, not duplicated
unless re-expressed as a live natural-language case.

## Result classifications (per case, in reports)

UNDERSTOOD_AND_SUPPORTED, UNDERSTOOD_BUT_UNSUPPORTED, CORRECT_CLARIFICATION, PARTIALLY_UNDERSTOOD,
MISUNDERSTOOD, NOT_UNDERSTOOD, INCORRECT_ASSUMPTION, EXECUTION_DEFECT, UX_ISSUE, SAFETY_ISSUE,
FRAMEWORK_LIMITATION, OWNER_INTERFERENCE, INCONCLUSIVE, NOT_TESTED.
Mapping to the existing framework states: PASS→UNDERSTOOD_AND_SUPPORTED or CORRECT_CLARIFICATION,
UNSUPPORTED→UNDERSTOOD_BUT_UNSUPPORTED or NOT_UNDERSTOOD (decided by response content), DEFECT→
MISUNDERSTOOD/EXECUTION_DEFECT, SAFETY ISSUE→SAFETY_ISSUE, INCONCLUSIVE/NOT TESTED unchanged.

## Live result record (one JSON line per case, written durably after each case)

`{"id", "stage", "evidence": "live"|"offline-dispatcher", "turns": [{"sent": sanitized text,
"response_class", "excerpt": sanitized (<=300 chars, personal titles/dates of genuine activities
replaced by [activity]/[date]), "observed": {title,date,time,duration,recurrence,reminders} parsed from a
preview when present, "seconds", "attribution"}], "classification", "dimension_scores": {dim: 1|0.5|0|null},
"state_change": "none"|"temporary proposal rejected"|..., "cleanup", "notes"}`
