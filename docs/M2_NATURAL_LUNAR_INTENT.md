# INTENT-002 natural-language lunar requests

The authenticated daily dispatcher recognizes bounded English, Hindi and
Hinglish lunar scheduling phrases. It keeps the activity, lunar rule, time,
duration, reminders and explicit policies in a 15-minute in-memory
clarification record. The owner must choose first occurrence or automatic
projection. Recognized requests do not invoke the application model.

A read-only, owner-fenced SQL lookup matches one admitted, unwithdrawn
profile by exact frequency, ordinal, month, convention, month kind, repeat
and birth-basis policy. It returns at most two profile identifiers and the
dispatcher proceeds only when exactly one has an eligible selected date.
Migration 0014 provides this lookup. The existing profile-bound draft and
owner approval create and bind the proposal. The digest is omitted from the
natural-language preview.

Explicit request values override approved preferences. Point appointments
and silent reminders remain explicit choices. A request for both Pakshas,
including an unqualified every-Ekadashi rule, is withheld because the current
persistence contract binds one ordinal per proposal. Supporting it requires
a single owner review binding both rules and atomic materialization and
cancellation. Festival, fasting and tradition-specific observances remain
separate from ordinary Tithi recurrence.

The grammar is bounded. Unsupported locations and timezones need a separately
qualified profile. Lunar month selection is explicit for annual rules, and
ambiguous or unqualified profiles result in clarification or withholding.
Clarification state is process-local and expires after 15 minutes. The
existing authenticated Panchang follow-up path retains its separate review
contract. No real profile or broader calendar range is enabled by this change.

## Focused checks

Run the following with the accepted Python environment:

    for pattern in test_lunar_natural.py test_release_2b_dispatch.py test_local_intent.py test_lunar_persistence.py test_preferences.py; do
      PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. python -B -m unittest discover -s tests -p "$pattern" -q || exit
    done

46 focused tests passed. Migration 0014 also passed offline PostgreSQL
grammar and PL/pgSQL parsing. The native integrated PG17 runner requires
separate authorization and must cover profile-lookup permissions, no-match
and multiple-match withholding, withdrawn profiles, approval replay,
concurrent decisions and reminder deduplication. Real profile publication,
encrypted restore, historical upgrade and rollback remain release gates.
