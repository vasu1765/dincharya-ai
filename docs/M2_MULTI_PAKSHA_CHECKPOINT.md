# LUN-002B atomic multi-member lunar recurrence

Migration 0015 extends the existing single-proposal contract with immutable
ordered member bindings. It backfills one binding for each existing generic
rule and redirects the occurrence foreign key to the member table. The same
proposal, canonical logical occurrence identities and reminder slots serve
single and compound rules. No dates or deliveries are moved. The storage
contract has up to four member positions. The only new admission path accepts
exactly two complementary ordinals of one Tithi.

An authenticated owner request resolves both profiles with migration 0014
inside the lock shared with approval, the worker and profile publication.
Each ordinal must have one unique matching, unwithdrawn profile. The profiles
must agree on the schedule policy and provenance, including the source and
engine digests, and each must have a future selected date inside the exact
intersection of the admitted windows and the 400-day projection horizon.
Incompatible, ambiguous, unavailable, exhausted or same-date members yield no
draft. Guarded, skipped and unresolved forecasts remain withheld. The preview
shows both first dates, the common coverage with its last included date,
duration, reminders and the withheld count.

First-only approval schedules the first date of **each** Paksha. Automatic
approval projects both members within the common window and the existing
rolling horizon. Initial projection rolls back all members and slots on a
conflict or stale approval. The rolling worker projects no new batch when a
member has no remaining eligible date within the common coverage and rolling horizon. Previously
approved dates survive ordinary exhaustion. A rolling duration or start
conflict rolls back all new work from that pass and records a sticky conflict
for owner review. Cancel and create a new reviewed rule to replace the pair.

Cancellation uses the shared proposal and fences both members. Withdrawing
either profile fences all paired projection and cancels pending slots across
the whole rule. Withdrawal and cancellation refuse while a member is sending.
Sent and uncertain records remain in the ledger. Replays must match the
original bound rule and preferences and cannot produce another preview ticket.

The initial natural-language scope is bounded English, Hindi and Hinglish
requests already handled by the lunar parser. An ordinary request for every
Ekadashi means both Pakshas. Names intrinsic to one Paksha, such as Purnima
and Amavasya, retain their specific meanings. Explicit duration, point and
reminder choices take precedence over approved preferences. Festival
observance, real profiles and arbitrary combinations remain outside this scope.

Fifty focused offline tests passed across lunar parsing, the dispatcher, local
intent, lunar bundle validation and typed preferences. Migration 0014, 0015
and the SQL fixtures passed offline PostgreSQL and PL/pgSQL syntax parsing.
These checks do not establish PostgreSQL runtime behavior.

Run the following only with separate scoped authorization from the clean
committed checkout. The runner uses the existing pinned daemon and PG17
image, network isolation, locally generated synthetic artifacts and Docker
inventory checks.

    REV="$(git rev-parse HEAD)" bash tests/daily_feedback_delta.sh lunar-members

The runner covers migrations 0001–0015, lookup role and owner checks,
historical single-profile upgrade, ambiguity, disjoint coverage, same-date
collisions, exhaustion, first-only approval, automatic approval and worker
concurrency, replay and civil bypass, duration conflicts, cancellation,
withdrawal with in-flight protection, sent and uncertain history, and
reminder deduplication. Native execution, encrypted restore and release
qualification are outstanding.
