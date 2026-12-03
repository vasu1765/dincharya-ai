# CAL-003A controlled lunar profile admission

The offline projector produces a research candidate. A separate reviewer
checks direct evidence for the exact Delhi rule and civil window, reproduces
the candidate in the pinned environment, and independently retains the
candidate and inventory digests. The reviewer may then authorize publication
of the resulting profile. Publication makes it available for an ordinary
owner scheduling proposal, which still requires its own owner decision.

## Candidate and qualification checks

Use a fresh local Python process with the pinned distributions installed
without bytecode (for example, install pinned wheels with pip
`--no-compile` and run with `-B`). Candidate preparation checks the wheels,
the installed package payload and the import location before loading the
astronomy packages. Astronomy continues to verify the kernel inode,
dependency versions, Skyfield data and timezone data. These checks assume
a trusted interpreter, filesystem and native loader.

`dincharya.lunar_qualification.qualify` takes the canonical research
candidate and independent canonical inventory as byte strings plus separately
retained SHA-256 pins for both. It also takes the pinned coverage bytes and
digest, source manifest bytes, kernel and wheel paths, and explicit evaluation
date. SEC-002A requires it to verify those artifacts and the installed
environment, then reproduce the exact rule and window before comparing the
complete ordered forecast list. The inventory
contains exactly `version`, `evidence`, `scope` and `outcomes`. Version
is 1 and evidence must be `direct` in both the inventory and coverage
entry. Scope is the candidate profile header without `scope` and
`forecasts`, plus `coverage_sha256`. Outcomes are the exact ordered
forecast rows with the computed margin removed. They include each stable
lunation identity, date or withholding disposition, and reason, including
skipped, guarded, repeated and unresolved rows. The reviewer must establish
the completeness of the independent inventory before pinning it. Qualification
now rejects agreeing but incomplete candidate and inventory inputs when they
differ from verified reprojection. Matching digests and rows still cannot
independently establish scientific correctness.

The output is a canonical qualified profile and a canonical qualification
receipt. The receipt binds the candidate, inventory, derived profile,
source and engine digests. The derived profile includes the rule, window,
location, policy and shared kernel, dependency and coverage provenance.
The existing runtime row format stores integer margins. A selected outcome
must conservatively retain at least 301 whole seconds, so qualification
rejects a candidate if conversion would round a borderline margin up.
The 300-second sunrise guard and 90-second publisher diagnostic remain
pinned. At least one usable date must remain. Paired candidate preparation
checks both members and rejects missing or colliding usable coverage.

## Database authority and existing scheduling

Migration 0016 adds an immutable publication grant and a separate NOLOGIN
reviewer role. Neither the publisher nor the gateway may authorize grants.
Production identity provisioning and use of this role require separate
review. Migrations 0017 and 0018 add the SEC-002A hardening described below.

A reviewer session records the exact qualification bytes and their digest with
an explicit expiry of at most 24 hours. Authorization returns a positive
version. The publisher presents that version, the grant and profile digests,
and the exact profile bytes. Authorization and publication remain serialized
with withdrawal and projection. An expired unpublished grant can receive one
append-only successor after a fresh reviewer call for the identical receipt
bytes; an active grant cannot be superseded. All versions remain immutable.
Stale versions and published or withdrawn profile digests cannot be replayed.

Migration 0017 backfills a typed immutable scope for every profile and maintains
it with an insert trigger. Production lookup, drafting, approval, projection
and worker claiming allow qualified scope without test membership. Synthetic
scope additionally requires the `personal_lunar_test_authority` database role
membership. The migration seeds no membership; only disposable test harnesses
grant it to their publisher, gateway and worker. Removing that membership
fences existing synthetic proposals and pending deliveries without changing
artifact JSON or application flags.

Published profiles use the existing forecast store and match the existing
lookup and pair approval when their rule, shared provenance, usable dates
and common coverage agree. Typed scope and provenance prevent mixing a
synthetic-only and a qualified member. The existing publisher withdrawal
function still fences profiles and paired rules and needs no test membership.
The migration seeds no profiles, grants or database logins.

## Scoped acceptance

From the clean committed checkout, after separate native authorization:

    REV="$(git rev-parse HEAD)" bash tests/daily_feedback_delta.sh lunar-qualification

The isolated PG17 mode installs migrations 0001–0018, starts from a legacy
synthetic profile, and uses invented inputs to exercise role separation,
exact grants, altered forecasts, grant expiry and versioned reauthorization,
cross-grant and stale-version rejection, replay, owner pair approval, scope
isolation, mixed-pair fencing, synthetic delivery fencing, withholding and
withdrawal. The disposable runner grants test membership only for its legacy
synthetic paths; the hardening assertions then revoke it. Separate two-session
authorization and publication race scripts are prepared for CAL-003B. The
scoped native run and restore rehearsal remain pending. There is no scientific
qualification or real publication in the fixture.

Real review still needs complete direct evidence for the selected rule and
window, particularly for the incomplete Amanta naming and annual
month/ordinal coverage, intercalation and exceptional dates. OC-001
calculation evidence alone supplies no publication authority.
