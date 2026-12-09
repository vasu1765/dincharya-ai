# Unified M2 conflict override

The PM accepted Stage 1 at `50107669df58f705823d3c666eef80bf37734afd`.
Keep that revision and its evidence under draft PR #38. Develop the unified
candidate as a descendant on `development/m2-conflict-override-unified`,
against `development/m2-integration-01`. Keep new migrations experimental.
Acer stays under STOP. Native execution needs a separate bounded authorization.

## Implementation order

1. Share lunar candidate enumeration with the existing materializers. Keep
   qualification, common member windows, preview identity and sunrise fences
   in the installed paths. Use the civil conflict, pair and reminder contract.
2. Persist review identities for withheld future occurrences, with a paired
   batch as one atomic review when required. Track skip and supersession so a
   later projection cannot silently reverse an owner decision. Close expired
   reviews without burning valid future recurrence.
3. Reuse the offer/pair guard and introduce a dedicated occurrence journal
   event and preview receipt. Recompute the complete candidate and partner
   set under the writer lock before applying any decision. Add read-only
   replay, orphan recovery and archive validation for the new event before
   enabling an offer producer.
4. Wire gateway disclosure, reserve-before-send notifications, receipt-bound
   approval/skip and supported civil replacement into the existing entry
   points. Keep lunar editing and unsafe re-enable fenced. Validate pause and
   resume against the current rule and enabling generation.
5. Assemble one native packet for all three groups and the seven REM-01
   checks. Preserve the exact 620 Stage 1 checks and LU-10, the isolated
   Stage 1 archive gate, and separate civil recurrence and lunar regression
   groups. Record source pins, authorization boundaries and actual results.

## Resumption

The original development checkout contains unpublished work. Keep it intact.
Changes and checks for this workstream belong in the isolated unified checkout.
Use simulated transport for gateway regressions. Keep the accepted Stage 1
review and evidence separate from any unified native result.

## First integrated source checkpoint

The three separately pinned migrations under
`database/experimental/unified/` follow the accepted ten Stage 1 migrations
in disposable development only:

- `e0035_00` shares plan tuples, offset arithmetic and overlap predicates
  with the civil planner. Generic monthly and annual, paired and legacy
  projectors use the extracted candidate selection. The paired writer still
  uses one atomic materialization block and the installed lunar qualification
  and re-enable guards still apply.
- `e0035_01` captures withheld active-rule conflicts from the existing
  projection result. A paired failure retains the visible candidate batch
  after rollback. Observations carry epoch, rule revision, stable identity
  and candidate start. Existing projection continues to own materialization.
- `e0035_02` reserves at most one notification for each rule and conflict
  start across retries and revisions. Acknowledgement binds the received
  message to the exact reservation and current owner authority. An uncertain
  send stays reserved. The Python boundary accepts simulated transport.
  A live gateway tick and review action routes have yet to be wired.

`tests/experimental_unified/run_native.sh` checks the exact inventory for the
new candidate-equivalence and review-inbox groups on a fresh disposable schema
that already has the unified migration chain. The Python notice tests run
through `tests/run_offline_gates.py tests/experimental_unified`. The consolidated
runner's `--unified` mode gates the 957 original and three focused offline
tests, runs the accepted Stage 1 groups, then applies the unified migrations
on fresh candidates. It repeats the Stage 1 planner and lunar groups against
the overlay, verifies 15 new SQL labels, and runs all seven REM-01 assertions.
These groups are prepared for development evidence. Native execution and acceptance are still pending.

The next implementation tranche is the receipt-bound occurrence journal event
and terminal approve/skip decisions. Until those exist, the inbox records
observations and the notice boundary reports withheld work. Approval-bound
materialization, skip enforcement, fresh review after pause/resume, initial
lunar overrides and integrated recovery remain pending.

## Proposed complete native acceptance inventory

Retain the pinned Stage 1 runner, all 620 labels, LU-10 and mandatory
installed-definition, privilege, contention and genuine archive gates.
Before unified acceptance, run the reviewed integrated migration chain
with changed-path Stage 1 regressions and the separate civil/lunar groups,
including approval, skip, stale/expired/replayed callbacks, crash recovery,
notification duplicates, pause/resume, paired atomicity, and recovery archive
with new review evidence. Include all seven named assertions in
`tests/integration/rem01_confirmation_native.py` as a mandatory group with
exact nonzero discovery and zero skips. The unified `tests/experimental_unified/rem01_on_runner_socket.py` group uses
those same assertions, checks the installed reminder API on a fresh unified
socket, and fails on any skip. Its scope is the original reminder-enabled
0033 contract carried forward through the experimental lineage. The existing
standalone harness still runs its historical image topology. Old standalone
results cannot satisfy this integrated gate.

## Implementation status

All work below is offline only. The SQL migrations (`database/experimental/unified/e0035_03` to `e0035_07`) were
never parsed or executed by PostgreSQL; they are checked only by static Python tests. Nothing here is native-accepted.

| Priority | Scope | Commit | State |
| --- | --- | --- | --- |
| P1 | Receipt-bound journaled occurrence approve/skip (e0035_03) | 3b1320d | implemented offline |
| P2 | Fresh revalidation under the writer lock, exact read-only replay | 33ced35 | implemented offline |
| P3 | Skip enforcement, read-only status, orphan recovery, archive validation (e0035_04) | b96ea65 | implemented offline |
| P4 | Approval-bound lunar materialization with batch atomicity (e0035_05) | 0a7b75a | implemented offline |
| P5 | Revision/generation-bound pause and resume, identity-exact civil modification (e0035_06) | d4c2b45 | implemented offline |
| P6 | Gateway action routing, simulated transport only (e0035_07) | 5780b33 | implemented offline |
| P7 | Regression inventory (`tests/experimental_unified/REGRESSION_INVENTORY.txt`); REM-01 group listed NATIVE-PENDING | c2038f2 | implemented offline; native pending |

Still open: native execution of every migration and the native label set (`EXPECTED_LABELS.txt` is unchanged and
does not yet include the new labels), the REM-01 group on a fresh unified socket, and live Telegram. Lunar editing,
unsafe lunar re-enable and the Stage 3 lunar grant model remain fenced and unimplemented.
