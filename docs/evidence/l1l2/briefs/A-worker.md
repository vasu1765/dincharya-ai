# Package A brief — worker authority, delivery and recovery (Level 1)

Implementer: Codex. Independent reviewer: Claude (will not have implemented A).
Worktree: /home/vasu1765/dincharya-l1l2-a (branch development/m2-l1l2-a-worker). Edit files only there.
Do NOT commit, push, run Docker, start PostgreSQL, use the network, read any credential or file under
$HOME/.local/state, or touch production paths. Offline engineering only.

## Read first
AGENTS.md; docs/M2_L1_L2_COMPLETION_01.md (section A is the requirement); tools/uat/isolated/NATIVE-FUNCTIONAL.md
("Separate worker profile"); tools/uat/isolated/native_functional.py (WorkerHarness, CivilWorker, WORKER_AUTHORITY_BLOCKER);
tools/uat/isolated/environment.py (WORKER_MODE, plan rendering/digests); tests/native_planned_cutover.py;
tests/native_recovery_receipt.py; dincharya/planned_cutover.py; dincharya/journal_runtime.py (RuntimeCustody, bind_runtime);
docs/M2_PLANNED_CUTOVER.md; tests/test_uat_civil_functional.py; tests/uat_isolated_fakes.py; tests/test_reminder_worker.py.

## Objective
Remove the `civil-worker` blocker by real engineering, not by bypass. The profile must, inside the disposable
cluster, restore the reviewed synthetic archive and finalize the daily cutover through the actual PlannedCutover /
beta.commit_cutover path with gateway and worker sessions CLOSED, and only then bind the runtime
(bind_runtime / assert_daily_binding). Independent restore and cutover evidence must come from a separate
administrator/attestor connection, not from the code under test. No direct authority inserts, fabricated receipts,
shortened guards, due-row rewrites, injected PostgreSQL clocks or production secrets.

## Mandatory worker cases (add a worker manifest JSON with exact IDs, like civil-functional-manifest.json)
1. Real due clock: early tick sends nothing; due tick claims, leases, reserves, sends via synthetic in-memory transport,
   commits journal, records exact receipt and finish; next future slot unchanged.
2. Duplicate suppression: repeated tick after delivery sends nothing; second concurrent worker session cannot hold the
   lease (single active worker).
3. Canceled and stale slot: canceled rule's due slot is not sent; superseded revision slot is not sent.
4. Missed reminder policy: verify the existing policy for a slot overdue beyond its window (read the source; do not
   invent policy) and assert it.
5. Pre-send failure: transport raises before any request leaves (reviewed bounded fault injection, labelled as
   fault-injected) -> reservation released/retryable per existing policy, no receipt.
6. Unknown delivery outcome: transport fails after send is attempted -> attempt quarantined as uncertain; restart of
   the worker does NOT resend; reconciliation follows the existing reviewed path only.
7. Interrupted/restarted worker between reservation and finish -> on restart, no unsafe resend; state reconciles.
Each case: independent SQL/journal/receipt oracle (reuse tools/uat/isolated/oracle.py delta machinery), exact identities,
and assertion that unrelated rows are unchanged. Reuse existing deadlines (900 s overall / 300 s child / 60 s cleanup);
if the 130 s due wait across all cases cannot fit, design the cases to share due windows or propose a separate
bounded profile with explicit justification in the runbook.

## Deliverables
- Source changes (prefer a new module tools/uat/isolated/native_worker.py plus minimal edits to native_functional.py /
  environment.py), worker manifest, offline unit tests with fakes covering ordering (cutover committed before runtime
  binding; sessions closed during commit), every case's oracle expectations, fault-injection labelling, and refusal paths.
- Update tools/uat/isolated/NATIVE-FUNCTIONAL.md worker section (or new NATIVE-WORKER.md) with the exact plan command.
- Do not change any database/migrations/*.sql file bytes. If an additive migration is truly required, stop and explain.
- Render the worker plan offline if the launcher supports it, record template/approval digests.
- Run: `~/venvs/m2-context-safe/bin/python -B -m unittest discover -s tests` (baseline 1,244 tests, OK, 10 skips) and focused tests.
- Write docs/evidence/l1l2/A-handoff.md: changed files, design, case list, test counts, plan digests, open risks,
  anything you could not do. Final message: the same summary.
