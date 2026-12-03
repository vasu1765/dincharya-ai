# PREF-001B implementation and acceptance

Migration 0013 persists immutable version-one preference revisions and a
head per authenticated personal authority epoch. Revision zero is empty.
The gateway reserves a settings preview through the existing UI receipt
ledger. A decision requires the same authority epoch, private owner,
recorded bot preview origin and expected head revision. Approval appends
one revision. Rejection and expiry persist an outcome. Concurrent previews
against the same head can apply only one change. Replays return the original
outcome. Restore epoch rotation fences previous settings actions. Restoring
preferences into a new epoch requires a reviewed ownership migration.

Use `/settings` to inspect settings and `/settings set FIELD VALUE` to
request a change. The value `unset` removes a stored override. For duration,
`point` represents an explicit null. For reminders, `none` represents an
explicit empty offset list. Settings screens and civil approval buttons
support English, Hindi and Hinglish. Other scheduling text uses the current
English templates.

New scheduling drafts bind the approved preference revision in the same
transaction that reserves their preview. The existing proposal and lunar
rule rows hold the effective timing, offsets and calendar choices. Settings
changes do not rewrite those rows. Explicit duration, point mode and
notification choices take precedence. Default duration applies to civil
and exact generic lunar requests. The older finite lunar APIs still create
point occurrences. Those APIs can use approved convention, intercalation,
repeat policy and reminder defaults within their existing coverage. The
historical event workflow can select instant or sunrise, and the workflow
checks the returned basis. An already qualified generic profile fixes its
own rule fields. Only duration and offsets can be defaulted for that request.

SQL validates the bounded settings document independently. The wire form
contains schema version, revision and settings. The caller injects owner
scope while loading it. Canonical Python bytes also bind owner scope to the
digest. SQL stores typed JSONB and keeps a separate digest of the desired
settings attached to the stored preview. SQL serialization and the Python
snapshot digest serve distinct contracts. Delhi and Asia/Kolkata are the
only admitted scheduling location. Observance selections require reviewed
profile identities and have no active settings path. Unrelated observance
values are ignored for civil scheduling. Birth basis is required by the
pure resolver only for event-derived lunar rules.

50 focused offline tests passed across preferences, the dispatcher, daily
review, duration, lunar persistence and recurring intent. PostgreSQL grammar
parsing accepted all 17 migration statements and six procedural bodies.
The disposable PG17 run awaits separate scoped authorization.

```bash
REV="$(git rev-parse HEAD)" bash tests/daily_feedback_delta.sh preferences
```

The runner applies 0001–0013 in a pinned network-isolated fixture. It covers
privileges, foreign owner and origin rejection, expiry, replay, two racing
reviews, frozen proposal values and a seeded schedule with a delivery
receipt. Broader encrypted restore, backwards compatibility, complete
translation and qualified real profile publication remain release gates.
