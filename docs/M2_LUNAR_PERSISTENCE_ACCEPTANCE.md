# LUN-001 synthetic persistence

Migration 0012 adds immutable profile, forecast, rule and occurrence binding
records to the personal PG17 schema. A profile covers one exact monthly or
annual rule and a date window of at most 730 days. The reviewed SHA-256 digest
binds the complete artifact, including forecast dispositions, the exact
engine and astronomical asset metadata, and source-manifest digest. A
separate NOLOGIN publisher role admits and withdraws profiles. Database
admission verifies the reviewed artifact hash, source digest, pinned engine,
scope, field shapes, dates, policy and margins. The Python validator also
checks canonical bytes against the source-manifest bytes. An operator
supplies the reviewed digests. A digest establishes integrity after review.

The admitted identity has the same fields as the recurrence engine version
two logical key, including lunation cycle, convention, named month, month
kind, Paksha and Tithi. SQL stores it structurally and keys each materialized
or conflict-withheld occurrence by rule and identity. Two identities in a
civil year can coexist. The selected date stays outside that key. A bundle
may include selected single dates, explicitly selected repeated dates,
skips, unresolved repeats, guarded dates and unsupported dates. Missing
coverage confers zero authority. The 90-second publisher diagnostic and
300-second sunrise guard remain separate.

In the daily gateway, the exact command format is:

    /lunar-rule PROFILE_DIGEST first|auto HH:MM TITLE; duration 60; at start

The optional semicolon clauses apply duration and existing reminder offsets.
The preview shows profile, rule, first date, duration, review policy and
withheld count. The owner can approve the first date only or explicitly
approve rolling projection within that exact immutable profile. Ordinary
civil projection is bypassed for bound rules at approval and during rolling
projection. The existing materializer owns duration, conflict checks and
reminder slots. A rolling collision produces a permanent conflict record for
the identity and requires a separate review. Rules can be cancelled through
the existing reviewed action. Changing a generic rule requires cancellation
and a new approval, with history retained.

Withdrawal shares the existing gateway and worker transaction lock. It fences
pending reminders and future occurrences, preserves sent and uncertain history,
and requires the publisher to retry if a delivery is in flight. A withdrawn
profile stays withdrawn. The rule list labels its state, and the agenda shows
enabled materialized dates only.

The migration accepts synthetic artifacts through a restricted provisioning
role and seeds zero profiles. OC-001 remains partial calculation evidence.
Incomplete Amanta naming, annual month and Tithi cross-product coverage,
Adhika exceptions, festival policies and unqualified future dates remain
withheld. The synthetic fixtures use invented dates and cycles and confer
zero astronomical qualification. Existing finite lunar rules retain their
original scope. Preference storage, production publication and reviewed
cross-profile identity reconciliation remain separate work.

## Focused verification

43 offline tests passed across lunar bundle validation, daily dispatcher,
duration, daily review and typed preferences. PostgreSQL grammar parsing
validated the migration's 37 statements and 16 function or anonymous block
bodies. The release checksum manifest, shell syntax, source scan and Git
diff checks also passed. The existing calculation artifacts and migrations
0001–0011 match the integrated baseline.

After separate authorization, run from the clean reviewed commit:

```bash
REV="$(git rev-parse HEAD)" bash tests/daily_feedback_delta.sh lunar
```

The runner checks the pinned daemon and image, uses one synthetic PG17
container with network disabled and compares Docker inventory after cleanup.
The fixture covers role boundaries, no projection before approval, idempotent
replay, two identities in one civil year, overlap rollback, reviewed
cancellation, gateway and worker contention, reminder deduplication, sticky
rolling conflicts, and profile withdrawal with receipt preservation.

Native PG17 acceptance is pending. Encrypted restore, original historical
upgrade comparison, native race results, binary rollback and real profile
publication remain release gates.
