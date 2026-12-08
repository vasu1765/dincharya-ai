# PUBLIC access to advisory-lock functions (ANALYSIS ONLY)

Status: analysis. Not executed against any database. No authoritative file is changed by this note.

## Question
May PUBLIC execute `pg_advisory_xact_lock` and `pg_try_advisory_xact_lock` by default in PostgreSQL 17?

## Finding (from PostgreSQL documentation behaviour, not verified natively here)
Functions in `pg_catalog`, including the advisory-lock family, are created with the default ACL, which
for functions grants EXECUTE to PUBLIC (docs: "Privileges", default privileges: EXECUTE on functions is
granted to PUBLIC unless revoked). The advisory-lock functions are not special-cased. Hence any role that
can connect can call them with any key, including the `bigint` key 18890421 used as the writer lock.
Needs native confirmation: `SELECT proacl FROM pg_proc WHERE proname='pg_advisory_xact_lock'` (NULL
proacl means the built-in default, i.e. PUBLIC may execute).

## What an attacker with PUBLIC access could do
Any session that can connect (and any role) can take `pg_advisory_xact_lock(18890421)` inside an open
transaction and hold it. Every writer in this schema takes the same lock first, so all writers would
block (until lock_timeout/statement_timeout, if set). This is a denial of service on the writer lock.
It is NOT a data write and does not bypass any table privilege, but it can stall roll_forward,
ui_decide and the other lock-first writers. Session-level `pg_advisory_lock` has the same exposure and
can hold the key past a transaction. The key is a constant visible in the migrations, so it is guessable.
Mitigating fact: the DB-level `REVOKE ALL ON DATABASE ... FROM PUBLIC` leaves CONNECT only to
`personal_gateway`, `personal_worker`, `personal_operator`, so the exposed population is those roles
(plus superusers, who are unrestricted anyway), not arbitrary logins.

## What the authoritative migrations do and do not revoke (database/personal)
Revoked:
- 0001_civil.sql:13 `REVOKE ALL ON DATABASE dincharya_personal_candidate FROM PUBLIC;` (CONNECT only
  to gateway/worker/operator, line 14).
- 0001_civil.sql:15 `REVOKE CREATE ON SCHEMA public FROM PUBLIC;`
- 0001_civil.sql:18 `ALTER DEFAULT PRIVILEGES REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;` (run as
  personal_executor after `SET LOCAL ROLE`, so it affects only functions later created BY THAT ROLE).
- 0001_civil.sql:284 `REVOKE ALL ON ALL FUNCTIONS IN SCHEMA beta FROM PUBLIC;` and many per-function
  REVOKEs (e.g. 0003:40, 0005:47, 0008:62, 0017:46-81, 0028:48).
Not revoked:
- No migration touches `pg_catalog` functions. `grep -rn "REVOKE\|DEFAULT PRIVILEGES" database/personal`
  shows no REVOKE naming `pg_advisory_*`. The ALTER DEFAULT PRIVILEGES at 0001:18 is scoped to the
  executing role and to objects created afterwards; it cannot change the ACL of existing built-ins.
So PUBLIC (and therefore every connectable role) retains EXECUTE on the advisory functions.

## Call sites (who needs EXECUTE)
- `pg_advisory_xact_lock(18890421)` is called inside beta.* functions, e.g. 0001:138,177;
  0004:29; 0011:180,271,287; 0013:110; 0015:47,75,255; 0016:45,63; 0017:90,115,149; 0022:25;
  0023:54,72,87; 0024:101,121; 0026:34; 0031:86; 0032:33,47. `pg_try_advisory_xact_lock(943821,1|2)`
  and `(18890421)` at 0031:26-27 and 0032:31.
- `pg_try_advisory_lock(943821, 1|2)` (session ownership lease) in beta.acquire(), 0001:35.
- Application: `dincharya/lunar_service.py:126,151,209` and `dincharya/checkpoint_pg.py:71,87` call
  `pg_try_advisory_lock` / `pg_advisory_unlock` directly with keys such as (20261112,3|4) on their own
  connections.
- Privilege resolution: SECURITY DEFINER functions (the writers) run as their owner, so the call is
  authorized by the OWNER's privilege (personal_executor), not the caller's. SECURITY INVOKER
  functions (project_candidates, materialize_candidate, project_generic_lunar, fence_restore) call it
  with the caller's rights. beta.acquire() is SECURITY DEFINER. The direct application calls above run
  as the connecting role.

## Scope a fix would need
A fix must keep EXECUTE for: personal_executor (owner of SECURITY DEFINER writers); every role that
invokes a SECURITY INVOKER path that reaches the lock; every role the application connects as for the
direct `dincharya/` calls (lunar_service, checkpoint_pg); and superusers/maintenance paths (admin
maintenance is covered by tests/experimental_stage1/locks/50). It must also cover all overloads
(`bigint`, `(int,int)`, and the session/`_shared`/`try_` variants) or the DoS remains via another
overload.

## Recommendation
Do NOT revoke globally (no cluster-wide or template-level change; this would affect other databases,
extensions, pg_dump/monitoring tools and anything using advisory locks). Proposed narrow alternative,
scoped to this database only and applied by a superuser:

    REVOKE EXECUTE ON FUNCTION pg_catalog.pg_advisory_xact_lock(bigint) FROM PUBLIC;
    REVOKE EXECUTE ON FUNCTION pg_catalog.pg_try_advisory_xact_lock(bigint) FROM PUBLIC;
    GRANT  EXECUTE ON FUNCTION pg_catalog.pg_advisory_xact_lock(bigint),
                               pg_catalog.pg_try_advisory_xact_lock(bigint)
      TO personal_executor /* plus any runtime role that reaches it via SECURITY INVOKER */;

Caveats: function ACLs live in the shared `pg_catalog` of the CLUSTER, not per database, so a
"database-restricted" REVOKE is not actually possible; it would apply to every database in the cluster.
That makes it a cluster-level change and a strong reason to prefer alternatives: (1) a dedicated
cluster for this system; (2) setting `lock_timeout` on the runtime roles so a stalled writer fails
fast (`ALTER ROLE personal_worker SET lock_timeout`); (3) monitoring pg_locks for advisory key
18890421 held by a non-owner. Consequences if the REVOKE is adopted: roles that call advisory
functions directly (the dincharya/ connections using the (int,int) and session variants) would get
42501 unless granted; the (int,int) overloads and session-level functions need the same treatment.

## Gate before any adoption
Must be native-tested on a disposable PG17 cluster: confirm proacl, confirm the writers and the
dincharya/ service still work as each runtime role, confirm a non-granted role gets 42501, and confirm
no other database in the cluster is affected. Until then this is analysis only.
