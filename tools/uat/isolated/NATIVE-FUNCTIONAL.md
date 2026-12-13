# UAT-FUNCTIONAL-01 civil acceptance

The owner closed the seven-day attended observation under OD-19 and directed
development and testing to continue. Draft PR #47's civil smoke at
`ec61172b534e54fd20dc9fc3c1ed42746a642cce` is accepted within its original scope.
It exited 0 in 13.883 seconds with 66 host checks, seven child assertions, 53
migrations and verified cleanup. The released application source is
`b7bc8394036b60a03441ea30d2e8b8239851a824`.

## First batch

The [mandatory manifest](civil-functional-manifest.json) maps this batch to the
existing comprehensive and legacy catalogue IDs and M2 feedback IDs. A mapping
indicates reusable syntax, a requirement or a controlled fixture. For example,
NL-EN-015 uses a natural-language month name and this batch exercises the
documented `MM-DD` spelling. MOD-007 and MOD-008 use prose and this batch
verifies their rule-list control equivalents. SAFE-012 supplies the
missing-clock requirement and this batch stops at the clarification. The
catalogue still spans 113 live and 12 fixed Stage-A cases.

The [Package C manifest v2](civil-functional-manifest-v2.json) appends
`CIV-GREGORIAN-SKIP-INVALID` and `CIV-GREGORIAN-ORDINAL-WEEKDAY` to the 20
accepted civil case definitions. The current `civil-functional` plan selects
v2. The two new cases assert exact recurrence selectors, occurrence dates and
reminder offsets through the existing SQL, journal and receipt oracle. Their
native acceptance remains pending. [Package C handoff](../../../docs/evidence/l1l2/C-handoff.md)

## Invocation #1 and targeted diagnosis

Invocation #1 used `96519b438822e294a0d6269388cf4cea95a9004b` and
returned exit 1 in 17.767 seconds. It applied all 53 pinned migrations.
Isolation, child-session close, owned-resource cleanup and host-root removal
passed. The authorization for this invocation was consumed.

| Observed result | Cases |
| --- | --- |
| Six passes | CIV-BIND, CIV-DAILY, CIV-WEEKLY, CIV-YEARLY, CIV-RANGE-OFFSETS, CIV-RELATIVE-POINT |
| Two expected outcomes | CIV-MONTHLY was unsupported and CIV-CLARIFY returned the targeted clarification |
| Boundary failure | CIV-MODIFY-CANCEL at the exact insert-count assertion in [the invocation source](https://github.com/vasu1765/dincharya-ai/blob/96519b438822e294a0d6269388cf4cea95a9004b/tools/uat/isolated/oracle.py#L128) |
| Five not run | CIV-PAUSE-RESUME, CIV-CALLBACKS, CIV-CONFLICT, CIV-CONFLICT-APPROVAL, CIV-STALE-APPROVAL |

The sanitized result file has SHA-256
`008cdd0d6a19ac2bf1826c1e7c08fd1ad9d76110b942ddea7a10fe99ea1a04d3`.
It identifies the failed count assertion but contains no table or substep.
The pinned source independently establishes an expectation error. A valid
`Replace with Schedule` turn calls `Review.message`, carrying the original
rule ID and revision. The revision-aware draft function
[`beta.ui_change_draft_v2`](../../../database/experimental/stage1/migration/e0034_06_lock_order.sql#L92)
creates the pending replacement, the UI send reservation and the change
binding. [`LiveReview.reserve_preview`](../../../dincharya/daily_live.py#L872)
then binds the resolved preference snapshot in the same transaction, and
[migration 0013](../../../database/personal/0013_preferences.sql#L129)
requires a new `proposal_preference` row for that proposal, request and
epoch. Invocation #1's oracle required zero preference rows for every change
preview. The corrected replacement expectation requires exactly one, tied
to the new proposal, the synthetic epoch and preference revision zero.
Direct `/cancel` calls the change-draft path without entering
`reserve_preview` and still requires zero preference-row inserts.
[Migration 0012](../../../database/personal/0012_generic_lunar.sql#L261)
locks the approval target and checks its reviewed revision before cancelling
it. An approved replacement materializes the new rule and records
`replaced`. An approved exact cancellation records `removed` and projects
no new occurrence or slot. The decision still requires its exact journal
binding and edit receipt. Those expectations are unchanged.

This explains the recorded kind of mismatch without relying on observed row
values. Invocation #1 itself does not establish which table or substep
failed. The next exact-authorized run would verify the corrected expectation
and, if a mismatch remains, report the mandatory case, named substep and
expected and observed insert, update and delete counts. Counts measure net
row changes between independent SQL snapshots. Full-record and identity
comparisons still apply when counts match. Unlisted tables are checked by
fingerprint, with no name or invented observed counts in the diagnostic.

## Invocation #2 and acknowledgement fix

The Project Director accepted the diagnostic at
`f7e74b4be5606d19160fc9bc0ea5f73243cc78ea`. It exited 1 in 18.147 seconds
after applying all 53 migrations and executing all 14 cases. Eleven passed
and two met their expected outcomes. The corrected CIV-MODIFY-CANCEL
replacement preference binding passed. There were no integrity, authority
or isolation violations. Sessions closed and both owned containers and the
host scratch roots were removed. The preserved native report has SHA-256
`8752e468333b03c1ca498e9efc49880af293fb44285577546007f7e22df7e6d9`.
The invocation consumed its exact authorization.

CIV-CONFLICT-APPROVAL verified the journal commit, active SQL decision,
58 occurrences and 58 reminder slots, and unchanged partner. The application
made zero response calls and left the reserved edit unsettled. Wrong-origin
and replay checks passed. CIV-STALE-APPROVAL ran afterward and passed.

M2-CONFLICT-ACK-01 reads the status, method and ticket from the committed
decision row. The dispatcher edits the received final disclosure, clears its
controls and settles the returned ticket through `Review.emit` and
`beta.ui_finish`. Invalid or missing transport evidence follows the existing
inspection path. Consumed-offer callbacks continue to read the stored journal
outcome without issuing another transport call or receipt write. The fresh
civil oracle requires the acknowledgement text, an exact received edit and
the original SQL delta, pair, journal and replay checks.

The proposed release register change updates only the `dincharya/daily_live.py`
entry in `docs/daily-release.sha256`. The historical source-disposition package
retains the hashes of its original source and register. The launcher, images,
53 migration pins and 14-case manifest retain their existing bindings. Generate
the candidate-bound civil plan below and require fresh exact owner authorization
before a native run. Acceptance requires 12 passes, the two expected outcomes,
a received conflict edit on the original disclosure, a read-only replay, and
complete cleanup.

## Mandatory native cases

| Mandatory case | Synthetic precondition and contract |
| --- | --- |
| CIV-BIND | Fresh pinned PG17 socket, matching database/cluster ID, scoped owner/bot and four existing role paths, empty case tables, bound journal and independent durable tip. |
| CIV-DAILY | A silent daily schedule starting the next IST day. Verify every occurrence through the inclusive 400-day projection horizon and zero slots. |
| CIV-WEEKLY | A silent Friday schedule. Resolve the first eligible Friday and verify seven-day cadence throughout the horizon. |
| CIV-YEARLY | The next civil month/day in canonical `MM-DD` syntax, with yearly materialization in the horizon. February 29 is outside this batch. |
| CIV-MONTHLY | The same catalogue Gregorian monthly phrasing now requires a received and committed schedule for the 5th of each month. Historical expected-unsupported evidence remains at its invocation SHA. |
| CIV-GREGORIAN-INTERVAL | Every three ISO weeks on two weekdays. Verify exact starts and two due offsets per occurrence. |
| CIV-GREGORIAN-POLICY | A 31st/last-day union with clamp and count. Verify four distinct starts with the original month anchor intact. |
| CIV-GREGORIAN-UPGRADE | Compare pinned fingerprints for legacy civil and lunar proposals, occurrences, slots and lunar bindings before and after e0036. Verify the gateway and backup role privileges. |
| CIV-GREGORIAN-EXCEPTIONS | Verify decline, collision refusal, callback identity, move and skip records, source and replacement slots, stale replay, pause/resume, and preservation of a synthetic claimed slot. |
| CIV-GREGORIAN-REPROJECTION | Check the inclusive end and a shifted horizon, positive rolling materialization, an idempotent second projection, and cancellation of a Gregorian series whose first start has elapsed. |
| CIV-GREGORIAN-CONFLICT | Confirm a disclosed Gregorian interval override. Verify exact partner and new occurrence identities, journal marker, received edit and read-only replay. |
| CIV-RANGE-OFFSETS | Tomorrow's one-hour interval, independent start/end checks, exact 0- and 15-minute slots, due times, zero attempts and no receipt. |
| CIV-RELATIVE-POINT | Tomorrow's explicit silent point and a separate 90-minute request crossing the application's IST midnight. Require null duration/end and zero slots for both. |
| CIV-CLARIFY | Missing clock yields a targeted question with one received reply and zero proposal, scheduling or journal mutations. |
| CIV-MODIFY-CANCEL | Isolated 30-minute interval with a slot. Select its exact revision-bound Modify control, preview a different 45-minute replacement and verify both rules and slots through approval. Confirm a separate UUID-bound cancellation of the replacement. |
| CIV-PAUSE-RESUME | Isolated future point and pending slot. Match prompt origin, exact rule revision and database change-review receipt. Pause disables the occurrence and cancels its slot. Resume re-enables the same occurrence with a new generation and returns its future slot to pending. This path uses the application transition receipt in `change_review`. |
| CIV-CALLBACKS | Isolated pending draft. Exercise wrong preview origin and foreign actor, approve via the correct origin, replay via a new update, then submit an expired rule-list token. A duplicate may receive a callback acknowledgement; the SQL and journal state must remain byte-equivalent on the negative turns. |
| CIV-CONFLICT | One synthetic partner interval at 20:00 and a weekly candidate at 20:15. Require the disclosed pair, real partner occurrence ID and generation, proposal and offer IDs, exact page digest, acknowledged page and preview origin, zero projection before explicit approval. |
| CIV-CONFLICT-APPROVAL | Requires a successful CIV-CONFLICT disclosure. Reject the wrong page origin and verify the journal head and independent tip are unchanged. With the correct origin, verify the committed decision, receipt, exact materialization and unchanged partner. A reserved UI edit makes the journey fail even when SQL and journal checks pass. An exact replay must leave SQL and journal state unchanged. |
| CIV-STALE-APPROVAL | Create two independently received cancellation previews for revision 1 of a synthetic rule. Approve the newer preview, which cancels the rule at revision 2. Submit the older confirmation at its original origin. Only that preview and change review outcome may expire, with an exact received edit and journal receipt. The cancelled rule, occurrence and slots must retain their verified state. |

The batch uses a fresh disposable cluster and independent synthetic schedules
with disjoint times except for the intentional conflict. A read-only
repeatable-read SQL session computes complete rows and fingerprints unlisted
beta tables. Every step declares exact inserts and field changes before
advancing. The PostgreSQL clock anchors the IST date; a date-boundary crossing
is blocked. The dispatcher receives an explicit application clock for
relative-date and expired-control cases. The in-memory recorder verifies
UI receipt correlations. Application model fallback is rejected in the
supported journeys. Monthly civil uses the deterministic-only route and
keeps its observed reply.

The manifest defines the exact mandatory case order and prerequisites.
Product failures can continue only after the case verifies its allowed SQL
and journal effects. An unsuccessful conflict disclosure leaves the dependent
approval as `not-run`. The independent stale-approval case can still run.
Unexpected SQL changes, failed journal or identity checks, missing authority
and other unclassified failures stop the batch. Subsequent cases record which
case stopped execution. Product failure evidence stays attached to its own
case even if a later case passes or cleanup fails. The host requires matching
profile, nonce, cluster ID and real-persistence evidence. Any failure, blocked
case, skipped mandatory case or failed cleanup gives a nonzero outcome.

### Historical product findings

Gregorian monthly recurrence is unsupported in the pinned release.
Invocation #1 confirmed that the synthetic civil request for the 5th of
every month produced no scheduling mutation and received the misleading
prompt “Ask for one clear Delhi Panchang date or event time before scheduling
this tithi.” The catalogue case remains an expected unsupported result. A
civil monthly request should receive a clear limitation rather than a prompt
for unrelated lunar context.

The released callback compared the entire SQL decision tuple returned by
`JournalOperations.execute` to status strings. Invocation #2 verified the
resulting silent approval with real persistence. The candidate fix requires
fresh native verification of the acknowledgement.

## Separate worker profile

`civil-worker` is **blocked on finalized daily cutover authority**. Its
fresh journal has no reviewed and restored archive, committed cutover or
finalized database binding. Migration 0030 also requires gateway and worker
sessions to be closed while the cutover executor commits. The current
worker harness binds those sessions before the case starts. The reviewed
[native cutover fixture](../../../tests/native_planned_cutover.py) uses a
separate parked cutover and restore workflow. Reusing it here would require
reviewed provisioning before runtime binding and an independently verified
restore. The profile stops before granting the synthetic delivery role,
opening the daily gate or claiming a reminder.

The retained worker scenario requires the actual committed cutover journal
record and verifies it through `assert_daily_binding` before calling the
existing daily gate. The actual `RuntimeCustody.worker` uses an in-memory
recipient and separate synthetic receipt verifier. It schedules a normal application appointment
with offsets 0 and 1, performs an early no-send tick, waits up to 130 seconds
for PostgreSQL to reach the first intact due time, and runs the actual claim,
reservation, receipt and finish path. A read-only SQL witness checks the lease,
journal and reservation before the recorded send, then the exact slot/receipt
pair, untouched future slot and no-repeat tick. The profile blocks if it
cannot leave the required time margin before the next slot. No due-time
writes or injected PostgreSQL clock are needed. A worker pass would establish
real persistence and a synthetic recorded delivery only. See the prior
[native recovery fixture](../../../tests/native_recovery_receipt.py).

## Plan and attended command

Read the [accepted smoke procedure](NATIVE-SMOKE.md) for the launcher pins.
The new profiles select separate child commands and validators under the same
source export, image, daemon, isolation and immutable-ID cleanup controls.
The total deadline is 900 seconds including a 60-second cleanup reserve.
The child is bounded to 300 seconds within that work window. The civil profile
requires independent review and fresh exact owner authorization. The separate
worker invocation stays blocked pending reviewed authority provisioning.

From the repository, set `rev` to the exact reviewed PR commit. Generate the
plan offline and compare the template, source and approval digests with the
PR evidence.

```bash
set -euo pipefail
umask 077
repo="$PWD"
rev='<exact reviewed candidate>'
bootstrap=$(mktemp -d /tmp/uat-launch.XXXXXXXX)
git --no-replace-objects -C "$repo" archive --format=tar "$rev" | tar -xf - -C "$bootstrap"
cd "$bootstrap"
launcher='import runpy, sys; sys.path.insert(0, "."); runpy.run_module("tools.uat.isolated", run_name="__main__")'
python3 -I -B -c "$launcher" plan --plan-mode civil-functional --candidate "$rev" --repo "$repo"
```

After PD acceptance and fresh exact owner authorization, use the returned
approved digest in the same launcher directory. Preserve stdout and the process
exit status at the approved attended evidence location. Compare the candidate,
source digest, mandatory cases, journal and SQL evidence, cluster binding,
positive removal of both owned container IDs and host cleanup. Generate the
`civil-worker` plan offline to record its separate binding. A digest does
not resolve the worker authority blocker.

```bash
UAT_ISOLATED_ALLOW=disposable-only UAT_ISOLATED_PLAN_SHA256='<approved functional digest>' \
  python3 -I -B -c "$launcher" native-civil-functional --candidate "$rev" --repo "$repo"
```

## Next calendar batch

Owner provisioning is needed before calendar success tests. Use a dedicated
0700 directory outside Git and personal data. Place public `de440s.bsp` and
the six public wheels listed in
[ephemeris.json](../../../prototypes/panchang/ephemeris.json) there, and
verify the exact seven SHA-256 pins. Historical local asset paths carry no
inspection authority. From the reviewed source, generate each set into an
absent directory under a second private fixture root.

```bash
PYTHONPATH=. python3 -B tests/calendar_publication_inventory.py \
  "$fixture_root/incident" "$asset_root/de440s.bsp" "$asset_root/wheels" 2026-12-04 2027-03-16
PYTHONPATH=. python3 -B tests/calendar_publication_inventory.py \
  "$fixture_root/forecast" "$asset_root/de440s.bsp" "$asset_root/wheels" 2027-03-16 2028-01-01
```

Compare all 120 forecast artifacts against the
[reviewed inventory](../../../docs/evidence/forecast-2027/inventory.json).
Recover an approved incident-window inventory by its exact digest or record
and independently qualify all 120 regenerated artifacts before approval.
Require both half-open windows and pin each generator output before
requesting authorization for the
[reviewed synthetic publication path](../../../tests/native_calendar_publication.py).
Preserve PAN-14 and PAN-15's inputs and exact error strings in the
[previous assignment](../UAT-ISOLATED-02.md#exact-owner-reported-uat-inputs).
CP6 production evidence and the parked Gate B remain separate.
