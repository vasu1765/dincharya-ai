# LUN-002 implementation checkpoint

Status: incomplete. Both-Paksha requests remain withheld. No scheduling
permission or real profile has been added.

The existing `beta.lunar_generic_rule` has one profile per proposal and
`beta.lunar_generic_occurrence` enforces a foreign key to that single binding.
The current withdrawal procedure cancels occurrences only for rules directly
bound to the withdrawn profile. Creating two independent proposals would not
provide one approval, atomic cancellation or all-member withdrawal fencing.

A candidate additive design is a single proposal with an immutable member
binding for each ordinal, a shared approval snapshot, and a member-aware
occurrence mapping. Drafting must atomically verify the same owner, matching
profile attributes and coverage, exactly one qualified unwithdrawn profile per
member, and selected future coverage for both members. The preview must show
both members and the common coverage. Initial confirmation must validate both
members under the existing advisory lock and roll back both on conflict.

For rolling projection, a missing, exhausted or withdrawn member must fence
new projections for the entire pair; it must not silently allow the other
member to continue. Withdrawal must atomically cancel pending future slots for
both members, preserve sending, sent and uncertain history according to the
existing delivery safeguards, and prevent resurrection. The implementation
must define how a worker in flight is handled using the existing shared lock.
Logical identity and profile identity must both remain bound to each member;
a change of engine or selected date must not manufacture another occurrence.

Required offline and separately authorized disposable PG17 tests include
migration 0014 lookup permissions, unavailable and ambiguous profiles,
withdrawal and exhaustion, replay, concurrent confirmation and projection,
all-or-nothing initial conflicts, cancellation, deduplication, history
preservation and upgrades of historical single-profile rules. No native
acceptance has been run for this checkpoint.
