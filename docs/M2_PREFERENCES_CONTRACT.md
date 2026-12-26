# PREF-001A typed preferences

`dincharya.preferences` provides an immutable version-one snapshot and a
pure resolver. A trusted caller supplies the owner scope when constructing
or loading a snapshot. JSON input accepts only schema version, revision and
settings, so a message cannot supply its own owner identity.

An absent setting is unset. An explicit null is retained and overrides a
preference, including a duration. An explicit empty reminder list means no
reminders. Offsets are canonicalized in ascending order. Canonical bytes bind
the schema, revision, injected owner and settings to a SHA-256 digest.

Resolution applies explicit fields, snapshot fields and safe defaults in
that order. The capability object is an independently supplied input. Delhi
and Asia/Kolkata are the only location capabilities this version accepts.
Unknown but well-formed explicit locations, timezones and observance profiles
are retained with field-specific clarification outcomes. Lunar rule callers
must supply convention, intercalation and birth basis when relevant. The
result provides no scheduling or calendar authorization.

This package has no persistence, transport, preference mutation workflow or
dispatcher integration. It does not decide whether a calendar date or
festival rule is qualified. Current capability matching uses named profile
identifiers, leaving location provenance and exact calendar coverage to the
future reviewed integration. Existing approved schedule snapshots and
reminder records are outside this resolver's inputs and outputs.

Focused check:

    PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -p test_preferences.py -v

Nine synthetic tests passed. Persistence, authenticated ownership binding,
concurrent preference changes and restore behavior remain future integration
acceptance work.
