# M2 Stage 1 writer and advisory-lock audit (offline, read-only)

Base: HEAD e645f85. Method: grep and sed only. Nothing was executed. Lock key is `pg_advisory_xact_lock(18890421)` (transaction-scoped). "Last definition" means the last file in 0001..0033 order that defines the function, and was confirmed by grep of `create [or replace] function`. Files 0030 to 0033 define no occurrence writer.

## 1. Writer inventory

| Writer | file:line | DML on beta.occurrence | Lock first | Lock order | Isolation assumed | SECURITY DEFINER | Last-definition file |
|---|---|---|---|---|---|---|---|
| beta.apply_change | 0001_civil.sql:134, UPDATE at :148 | UPDATE enabled | advisory (:138) | advisory, authority FOR SHARE, change_review FOR UPDATE, proposal FOR UPDATE | none stated (default) | yes | 0001 |
| beta.decide | 0001:98 (project call :109) | INSERT via project | none own | authority FOR SHARE, proposal FOR UPDATE | none stated | yes | 0001 |
| beta.project, project_candidates, materialize_candidate | 0012:238, 0011:150, 0011:130 (INSERT :134) | INSERT ... ON CONFLICT DO NOTHING | none own (inherits caller) | none own | none stated | no (invoker) | 0012, 0011, 0011 |
| beta.project_lunar | 0011:241 (plpgsql) | INSERT via materialize | none own | none own | none | no | 0011 |
| beta.project_lunar_members | 0015:153 (calls at :199, :241) | INSERT via materialize | none own | none own | none | no | 0015 |
| beta.project_generic_lunar | wrapper 0017:128 (UPDATE :135); base 0015:217 | UPDATE enabled=false; INSERT via materialize | none own | none own | none | no | 0017 (wraps 0015 base) |
| beta.roll_forward | 0012:311 | INSERT via project_* | advisory (:316) | advisory, authority FOR SHARE, proposal FOR UPDATE ORDER BY id | none stated | yes | 0012 |
| beta.ui_decide (and ui_decide_v2 0011:233, journal_decide 0019:132, journal_replay_decision 0025) | 0012:248 | INSERT via project; UPDATE via apply_change | advisory (0012:255) | advisory, ui_owner, proposal FOR UPDATE, target proposal FOR UPDATE, then apply_change/decide | none stated | yes | 0012 (wrappers 0011, 0019, 0025) |
| beta.withdraw_lunar_unbound (was withdraw_synthetic_lunar; journal_withdraw_lunar 0019:103 wraps it) | 0015:251, UPDATE :264; renamed 0019:70 | UPDATE enabled=false | advisory (0015:255) | advisory, slot/occurrence read, withdrawal INSERT, slot UPDATE, occurrence UPDATE | none | yes | 0015 (rename 0019) |
| beta.fence_restore | 0020:28, UPDATE :40 | UPDATE enabled=false | advisory (:32) | advisory, authority FOR UPDATE, proposal/slot/occurrence/ui_call UPDATEs | none | no (invoker; REVOKE ALL FROM PUBLIC at :43) | 0020 |

Other occurrence triggers, which write only NEW and are not independent writers: `snapshot_duration` (0011:18, BEFORE INSERT OR UPDATE) and `fence_generic_enable` (0012:421, BEFORE UPDATE OF enabled, which rejects re-enabling a generic lunar occurrence).

Superseded definitions that no longer apply: project 0001:79, project_lunar 0006:63 and 0009:105, roll_forward 0001/0006/0011, ui_decide 0002/0011, fence_restore 0001:210 and 0003:32. `database/personal_beta/0001_civil.sql` (lines 74 and 131) is a separate older copy. Whether it is deployed was not verified.

Python call sites (no direct occurrence SQL was found in dincharya/*.py or scripts/*.sh):
- `personal_service.py:92` and `daily_live.py:1079` call `SELECT beta.roll_forward()` on the worker connection. The connection is `autocommit=True` (`personal_service.py:67`), so each call is its own implicit transaction.
- `daily_review.py:296` calls `ui_decide_v2`/`ui_decide`.
- `journal_operations.py:10-11,57` calls `journal_decide` inside `operation_connection.transaction()`. The connection must be idle autocommit (:17).
- `scripts/daily-restore.sh:35` and `personal-archive.sh:40` call `beta.fence_restore()` inside `BEGIN; ... COMMIT`.
- No Python call to `claim` writes occurrence. `beta.claim` (0017:144) writes slot only, and its EXECUTE is revoked from personal_worker.

Worker transaction boundary: the worker loop (`daily_live.py:1074-1080`, `personal_service.py:87-93`) calls roll_forward hourly on an autocommit connection. The transaction therefore begins and ends inside the SQL function call, and the advisory lock is the first statement after the `owned()` check. No explicit BEGIN or isolation setting was found for the worker.

## 2. Lock-order verdict

- apply_change: CONSISTENT. The advisory lock is first, as the 0001:138 evidence shows. Its only caller, ui_decide, already holds the lock (re-entrant for the same session).
- roll_forward: CONSISTENT. Advisory first (0012:316), then proposal rows FOR UPDATE in id order.
- ui_decide chain (ui_decide_v2, journal_decide, journal_replay_decision): CONSISTENT. journal_decide takes the advisory lock (0019:138) before calling `require_journal_intent`, which locks again (:38), and every wrapper takes it before ui_decide_v2. ui_decide locks proposal then target proposal. roll_forward locks proposals in id order. A pair-wise deadlock between two proposal rows is possible in theory but is not proven. The advisory lock serializes both paths, so it is not reachable while both hold the lock.
- withdraw_lunar_unbound and journal_withdraw_lunar: CONSISTENT. `require_journal_intent` takes the advisory lock first (0019:38), then the unbound function takes it again.
- fence_restore: CONSISTENT. Advisory first (0020:32), then authority FOR UPDATE. Other paths take authority only FOR SHARE after the advisory lock.
- decide: UNKNOWN. It takes authority FOR SHARE and proposal FOR UPDATE with no advisory lock of its own. It is safe only when called from ui_decide. Missing evidence: its EXECUTE grants (0002:143-146 handles ui_decide, and decide was not checked) and a pg_proc ACL dump.
- project, project_candidates, materialize_candidate: UNKNOWN. These are not SECURITY DEFINER and have no lock of their own. Missing evidence: EXECUTE ACLs for these helpers. PostgreSQL grants EXECUTE to PUBLIC by default, and no explicit REVOKE was found for them in my greps. Table DML privileges would still stop a non-owner.
- project_lunar, project_lunar_members and project_generic_lunar: UNKNOWN, for the same reasons. Callers are verified (roll_forward and ui_decide only), but direct invocability is not.

## 3. Direct-DML risk

- No `GRANT INSERT/UPDATE/DELETE ON beta.occurrence` was found anywhere in 0001..0033. The only table-wide grant seen is `GRANT SELECT ON ALL TABLES IN SCHEMA beta TO personal_backup` (0005:61). Application roles get only EXECUTE on functions (0001:285-288) and schema USAGE, so non-owner writes go through SECURITY DEFINER functions.
- Maintenance path without advisory lock: the table owner or a superuser can run DML directly, and a trigger-level guard is absent. The only guards are `fence_generic_enable`, `snapshot_duration`, and the constraints `beta_active_start` and `beta_active_duration`. These are not locks.
- fence_restore is not SECURITY DEFINER. It is limited by `REVOKE ALL ... FROM PUBLIC` (0020:43), but it does take the advisory lock.
- `checkpoint_pg.py:20` holds advisory keys (943821,1), (943821,2) and 18890421 as session locks for its read-only checkpoint. Writers block on it. This was not tested.
- The unused older schema `database/personal_beta/0001_civil.sql` contains occurrence writers; its status is unverified.

## 4. Isolation assumption risk

- No writer sets an isolation level. The only explicit levels in the tree are `REPEATABLE READ READ ONLY` in `checkpoint_pg.py:76` and `scripts/rem01_rollback_verify.py:72` (read-only), and `READ ONLY` in `checkpoint_pg.py:178`, `reconciliation.py:56` and `reminder_adapters.py:100`.
- All writers therefore run at the connection's default. PostgreSQL 17's default is READ COMMITTED (`default_transaction_isolation`), unless the role, database or connection overrides it. No `default_transaction_isolation` or `ALTER ROLE ... SET` was found in database/, dincharya/ or scripts/. The live connection setting is not verified offline.
- Under READ COMMITTED, each statement sees a new snapshot. The correctness arguments rely on the advisory lock plus row locks, and `ON CONFLICT DO NOTHING` plus the exclusion constraints handle duplicates. The projection functions' NOT EXISTS prechecks are only an optimization.
- Under REPEATABLE READ or SERIALIZABLE, serialization failures (40001) would be new outcomes. The worker's autocommit loop has no retry handling. `materialize_candidate`'s EXCEPTION block catches only unique and exclusion violations.

## 5. Open questions needing native PostgreSQL evidence

1. What is `SHOW default_transaction_isolation` for personal_worker, personal_gateway, personal_journal and the operator connection in the deployed database (role and database overrides via pg_db_role_setting)?
2. What does pg_proc ACL show for decide, project, project_candidates, materialize_candidate, project_lunar, project_lunar_members and project_generic_lunar? Can any application role EXECUTE them directly?
3. What are the table ACLs and ownership on beta.occurrence (`\dp`), and which roles can run DML directly?
4. Under two concurrent sessions (worker roll_forward vs gateway ui_decide on the same rule), does lock acquisition behave as claimed, with no deadlock in pg_locks?
5. Is the re-entrant advisory acquisition in the apply_change/decide nesting benign across the SECURITY DEFINER boundary? Do row locks taken inside ui_decide (proposal, then target) conflict with roll_forward's ordered proposal locking?
6. Does checkpoint_pg's session-level hold of key 18890421 block the worker long enough to trip any timeout, and how is it released?
7. Is `database/personal_beta` loaded in any environment?
