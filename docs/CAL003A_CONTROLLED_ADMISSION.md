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
digest, source manifest bytes and explicit evaluation date. The inventory
contains exactly `version`, `evidence`, `scope` and `outcomes`. Version
is 1 and evidence must be `direct` in both the inventory and coverage
entry. Scope is the candidate profile header without `scope` and
`forecasts`, plus `coverage_sha256`. Outcomes are the exact ordered
forecast rows with the computed margin removed. They include each stable
lunation identity, date or withholding disposition, and reason, including
skipped, guarded, repeated and unresolved rows. The reviewer must establish
the completeness of the independent inventory before pinning it. Matching
digests and rows cannot independently establish scientific correctness.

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
review. A reviewer session records the exact qualification bytes and their
digest with an explicit expiry of at most 24 hours. The publisher session
must then present those grant and profile digests with the exact profile
bytes. Authorization and publication are serialized with withdrawal and
projection. One grant per profile and candidate is allowed. Expired grants
and published or withdrawn digests cannot be replayed. A missed grant
window requires a separate review of the reauthorization policy.

Published profiles use the existing forecast store and match the existing
lookup and pair approval when their rule, shared provenance, usable dates
and common coverage agree. Scope and provenance prevent mixing a
synthetic-only and a qualified member. The existing publisher withdrawal
function still fences profiles and paired rules. The original synthetic
admission path stays available under its existing contract. The migration
seeds no profiles, grants or database logins.

## Scoped acceptance

From the clean committed checkout, after separate native authorization:

    REV="$(git rev-parse HEAD)" bash tests/daily_feedback_delta.sh lunar-qualification

The isolated PG17 mode installs migrations 0001–0016, starts from a legacy
synthetic profile, and uses invented inputs to exercise role separation,
exact grants, altered forecasts, grant expiry, replay, owner pair approval,
withholding, withdrawal and legacy compatibility. The scoped native run
and restore rehearsal remain pending. There is no scientific qualification
or real publication in the fixture.

Real review still needs complete direct evidence for the selected rule and
window, particularly for the incomplete Amanta naming and annual
month/ordinal coverage, intercalation and exceptional dates. OC-001
calculation evidence alone supplies no publication authority.
