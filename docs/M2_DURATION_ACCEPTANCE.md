# DUR-001 duration scheduling checkpoint

The development branch starts at `4f7d398` and includes the two reviewed
PR #19 parser commits, cherry-picked through `a51e023`.

Migration 0011 adds optional elapsed minutes to approval and occurrence
snapshots. Enabled duration blocks use half-open intervals. The existing
unique start constraint also covers point appointments with unspecified
duration. Points can coexist at other starts within a block. The agenda
labels their duration as unspecified, and the bounded availability read
returns them separately from occupied intervals. Adjacency is permitted.

The daily review supports explicit elapsed duration and same-day start/end
ranges. Explicit elapsed duration supports midnight crossing. The preview
and confirmation show both endpoints, and the agenda shows ongoing blocks
that began on a prior day. Existing reminder offsets are relative to the
start. Revision-bound replacement needs an explicit new duration when the
target has a duration. The legacy replacement API cannot discard duration.

Approval serializes with the worker on the existing advisory lock and binds
duration to request replay. The exclusion constraint is the final arbiter.
A conflict rolls back the initial materialization or replacement. A rolling
conflict is withheld per occurrence, appears as a count in status, and is
rechecked by later rolls. The existing qualified lunar projection uses the
same materializer and keeps its current calendar scope. The 400-day projection
horizon bounds what an approval can check.

## Verification

41 focused offline tests passed using the repository's pinned dependencies.

```bash
for pattern in 'test_local_intent*.py' test_release_2b_dispatch.py test_duration.py test_daily_review.py test_recurring.py; do
  PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. python -B -m unittest discover -s tests -p "$pattern" -q || exit
done
bash -n tests/daily_feedback_delta.sh
sha256sum --quiet -c docs/daily-release.sha256
```

After separate authorization, run from the clean reviewed commit on the
pinned daemon. The runner checks the revision, source checksums, image ID,
cleanup and final Docker inventory. The synthetic PG17 container uses
network isolation and a temporary data directory.

```bash
REV="$(git rev-parse HEAD)" bash tests/daily_feedback_delta.sh duration
```

The prepared native fixture covers migration over a seeded start-only
appointment, ownership and origin checks, isolated role permissions, replay,
overnight adjacency, atomic replacement rollback, reminder offsets, rolling
withholding and concurrent storage contention. Native results are pending.
The contention fixture exercises the database constraint directly. A full
gateway and worker race rehearsal, separate fresh-install and encrypted
restore verification, and binary rollback review remain release gates.

Pair the daily runtime with 0011. Legacy RPCs remain available for
compatibility, but an old binary cannot render duration or the new conflict
status. A rollback after live duration writes needs an approved compatibility
plan and verified snapshot. Live rollout requires owner acceptance of the
test policies and separate activation authorization.
