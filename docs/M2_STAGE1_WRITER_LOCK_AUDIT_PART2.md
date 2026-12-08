# M2 Stage 1 writer-lock audit, part 2 (offline, read-only)

Base HEAD c5125cf. Method: grep/sed only; nothing executed. Resolves the five UNKNOWN writers from M2_STAGE1_WRITER_LOCK_AUDIT.md. Lock key 18890421 = `pg_advisory_xact_lock`. "Last definition" is by file order 0001..0033. Everything below is STATIC SOURCE EVIDENCE unless marked as a native check.

## 1. Per-writer table

Common facts: no `GRANT EXECUTE` and no named `REVOKE` for any of these names exists in database/personal (only `project_generic_lunar` and its renamed base, 0017:127,140, have a named REVOKE). Source-level grants that touch them: `ALTER DEFAULT PRIVILEGES REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC` (0001:18, run as personal_executor) and `REVOKE ALL ON ALL FUNCTIONS IN SCHEMA beta FROM PUBLIC` (0001:284, which only covers functions existing at that point). 0001:285-288 grants EXECUTE on other functions only (acquire, inspect_uncertain, reconcile, roll_forward, claim, finish). No python or shell caller found in the personal path invokes any of the five directly.

| Function | Last definition | Callers (file:line) | Advisory lock before call | Row lock order | Definer / search_path | EXECUTE grants (source) | Verdict | Reason |
|---|---|---|---|---|---|---|---|---|
| beta.decide | 0001:98 (only definition) | SQL: 0012:271, 0012:291 (inside ui_decide, last def 0012:248). Superseded callers 0002:97,113 and 0011:196,216. Python: `beta_dispatch.py:45` (see below). | Yes via ui_decide (0012:255). `decide` itself takes none. | In `decide`: authority FOR SHARE (:102), proposal FOR UPDATE (:103). ui_decide has already locked its own proposal rows. | DEFINER, `search_path=pg_catalog,pg_temp` (0001:99) | None found (no GRANT or REVOKE names it) | CONSISTENT for the personal path; STILL-UNKNOWN for the rehearsal path | Every personal caller is ui_decide, which holds the lock first. `beta_dispatch.py:45` calls `beta.decide` with no advisory lock, but it is gated to database `dincharya_beta_rehearsal` and role `beta_gateway` (:63-65), which is the separate personal_beta schema, whose deployment is unverified. |
| beta.project | 0012:238 (earlier: 0001:79, 0011:168) | SQL: 0001:109 (decide), 0012:244 (inside this function's generic branch calls project_*). Superseded: 0001:152,168, 0006:88. Also `scripts/daily-feedback-compat.sql:21` (see section 2). | Yes through decide/ui_decide. roll_forward (0012:316) does not call `project` itself; it calls project_* directly. | Caller's proposal FOR UPDATE; own none | INVOKER, `search_path=pg_catalog,pg_temp` (0012:239) | None found | CONSISTENT (source) | Sole live caller (decide) is under the advisory lock. Direct invocability by app roles depends on the native ACL. |
| beta.project_candidates | 0011:150 | 0012:244 (project), 0012:325 (roll_forward); superseded 0011:170, 0011:277 | Yes both (ui_decide chain; roll_forward 0012:316) | Caller's proposal rows FOR UPDATE (roll_forward ORDER BY id, 0012:321) | INVOKER, search_path set (0011:151) | None found | CONSISTENT (source) | Both callers lock first. |
| beta.materialize_candidate | 0011:130 | 0011:165 (project_candidates), 0011:262 (superseded roll_forward), 0012:210 (project_generic_lunar base), 0015:199 (project_lunar_members), 0015:241 (generic base) | Yes, transitively; all roots are decide, roll_forward or ui_decide | Inherits caller | INVOKER, search_path set (0011:131) | None found | CONSISTENT (source) | All callers are project_* helpers whose roots lock first. |
| beta.project_lunar | 0011:241 (earlier 0006:63, 0009:105) | 0012:326 (roll_forward, non-generic branch). 0011:278 is superseded. | Yes (0012:316) | Proposal FOR UPDATE ORDER BY id before call | INVOKER, search_path set (0011:242) | None found | CONSISTENT (source) | Single live caller, lock first. |
| beta.project_lunar_members | 0015:153 | 0015:222 (inside the 0015 generic base; line 217 is the 0015 definition, later renamed `project_generic_lunar_scope_base` at 0017:126) | Yes, transitively via roll_forward (0012:323) and project (0012:242) | Inherits | INVOKER, search_path set (0015:154) | None found | CONSISTENT (source) | Only caller is the generic base, reached through the locked chain. |
| beta.project_generic_lunar | 0017:128 (wrapper); base renamed `project_generic_lunar_scope_base` (0015:217 definition, rename 0017:126); earlier 0012:190 | 0012:242 (project), 0012:323 (roll_forward); base is called by the 0017 wrapper only (:136) | Yes | Inherits | INVOKER, search_path set (0017:129) | `REVOKE ALL ... FROM PUBLIC` on wrapper (0017:140) and on base (0017:127); no GRANT | CONSISTENT (source) | Same chain; the wrapper's own UPDATE of occurrence (0017:134-135) is under the caller's lock. |

Note: the previous audit listed project_lunar_members at 0015:153 as called at 0015:199 and :241. Those lines are `materialize_candidate` calls inside it and the generic base; the project_lunar_members call is at 0015:222.

Transaction boundaries (e). roll_forward (the lock holder for all but decide/ui_decide) is called on an autocommit connection (`personal_service.py:67,92`; `daily_live.py:1079`), so the function is one implicit transaction and `pg_advisory_xact_lock` lasts the call. ui_decide is called through daily_review.py:296 / journal_operations.py (see part 1). `beta_dispatch.py:62-66` uses `with self.connect() as conn` and a single execute, and commits on exit (psycopg default non-autocommit), with no advisory lock before it.

Summary: 6 of the 7 function names above (the five asked, with project_candidates, materialize_candidate and project counted separately) are CONSISTENT on source evidence alone: decide is CONSISTENT only for the personal path.

## 2. Maintenance and recovery paths

- `database/personal/0020:40`: `UPDATE beta.occurrence SET enabled=false` inside fence_restore, which takes the advisory lock first (0020:32). Consistent.
- `scripts/daily-feedback-compat.sql`: redefines `beta.roll_forward` (the 0006-era version with no advisory lock, calling `beta.project` then `project_lunar`). It is an "optional compatibility rollback", gated to database `dincharya_personal_candidate` with the gateway and worker roles stopped and no advisory lock (943821,2) held, executed `SET LOCAL ROLE personal_executor`. FINDING: if applied, it replaces the live roll_forward with a version lacking `pg_advisory_xact_lock(18890421)`, and it requires `beta.lunar_schedule`, which is not in the final schema. This invalidates the lock-first claim for roll_forward on any database where it was run. Whether it was ever run is a native check.
- `scripts/rem01_rollback_verify.py:31`: SELECT only.
- `session_replication_role` or `disable trigger`: no match in database/, scripts/ or dincharya/.
- No DML against beta.occurrence in dincharya/*.py or scripts/*.sh.
- Owner or superuser direct DML remains possible by design and is not stopped by a lock.

## 3. Native checks still required (NOT EXECUTED)

```
SELECT p.proname, p.prosecdef, p.proconfig, pg_get_userbyid(p.proowner), p.proacl
  FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
 WHERE n.nspname='beta' AND p.proname IN ('decide','project','project_candidates','materialize_candidate',
  'project_lunar','project_lunar_members','project_generic_lunar','project_generic_lunar_scope_base','roll_forward','ui_decide');
SELECT r, has_function_privilege(r,'beta.decide(bigint,uuid,boolean)','EXECUTE')
  FROM unnest(ARRAY['personal_gateway','personal_worker','personal_operator','personal_backup','public']) r;
-- repeat for project(beta.proposal), project_candidates(beta.proposal,boolean), materialize_candidate(beta.proposal,timestamptz,boolean),
-- project_lunar(beta.proposal), project_lunar_members(beta.proposal,boolean), project_generic_lunar(beta.proposal,boolean)
SELECT defaclrole::regrole, defaclobjtype, defaclacl FROM pg_default_acl;
SELECT relname, relowner::regrole, relacl FROM pg_class WHERE oid='beta.occurrence'::regclass;
SHOW default_transaction_isolation;  -- per role: SELECT * FROM pg_db_role_setting;
SELECT prosrc LIKE '%pg_advisory_xact_lock(18890421)%' FROM pg_proc WHERE proname='roll_forward' AND pronamespace='beta'::regnamespace;
SELECT to_regclass('beta.lunar_schedule');  -- non-null suggests the compat rollback state
```
Also check whether `dincharya_beta_rehearsal` and `database/personal_beta` exist in any environment.

## 4. Limits of this audit

Absence of a discovered inconsistency is not proof of correctness. CONSISTENT here means only that no static caller bypasses the lock in the final source files. It does not cover deployed state, effective EXECUTE privilege (default ACLs and grants applied outside these files are invisible), isolation level, or whether the compat rollback ran.
