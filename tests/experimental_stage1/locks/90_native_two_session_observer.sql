-- EXPERIMENTAL STAGE 1 -- NOT EXECUTED. NATIVE-ONLY. Third-session observer for the two-session
-- scenarios in database/experimental/stage1/locks/README.md (S1-S6). It is NOT part of run_all.psql
-- because it needs two other live sessions and their backend pids.
--
--   psql -X -v ON_ERROR_STOP=1 -v holder_pid=<pid> -v waiter_pid=<pid> -d <database> -f 90_native_two_session_observer.sql
--   optional second pass, after the holder released the lock:
--   psql ... -v holder_pid=<pid> -v waiter_pid=<pid> -v deadlocks_before=<n> -v after_release=1 -f ...
--
-- Connect as a superuser or a pg_monitor member so that pg_locks and pg_stat_activity are complete.
-- pg_locks cannot show whether an advisory lock is session-level or transaction-level.
-- The key 18890421 is a single bigint: pg_locks shows classid=0, objid=18890421, objsubid=1,
-- mode ExclusiveLock. The session-ownership keys (943821,1) and (943821,2) use the two-int form:
-- classid=943821, objid=1 or 2, objsubid=2. Do not confuse them.

\set ON_ERROR_STOP on
\if :{?holder_pid}
\if :{?waiter_pid}
\else
DO $d$ BEGIN RAISE EXCEPTION 'FAIL LK-NAT-00: pass -v holder_pid=<pid> -v waiter_pid=<pid>'; END $d$;
\endif
\else
DO $d$ BEGIN RAISE EXCEPTION 'FAIL LK-NAT-00: pass -v holder_pid=<pid> -v waiter_pid=<pid>'; END $d$;
\endif
\ir ../../../database/experimental/stage1/locks/helpers.sql

-- The exact lock-wait query (display). One row per advisory lock request or grant in this database.
SELECT a.pid, a.usename, a.state, a.wait_event_type, a.wait_event,
       l.locktype, l.classid, l.objid, l.objsubid, l.mode, l.granted,
       pg_blocking_pids(a.pid) AS blocked_by, left(a.query, 70) AS query
FROM pg_stat_activity a JOIN pg_locks l ON l.pid = a.pid
WHERE a.datname = current_database() AND l.locktype = 'advisory'
ORDER BY l.granted DESC, a.pid;

\if :{?after_release}
-- Second pass: the waiter is no longer queued on the key, and no deadlock was recorded since the first pass.
SELECT pg_temp.lk_label('LK-NAT-05',
 NOT EXISTS (SELECT 1 FROM pg_locks l WHERE l.pid = :waiter_pid AND l.locktype = 'advisory' AND NOT l.granted),
 'waiter pid ' || :waiter_pid || ' is not queued on any advisory lock after the holder released');
SELECT deadlocks AS deadlocks_now FROM pg_stat_database WHERE datname = current_database() \gset
\if :{?deadlocks_before}
SELECT pg_temp.lk_label('LK-NAT-06', :deadlocks_now = :deadlocks_before,
 'pg_stat_database.deadlocks unchanged (' || :deadlocks_before || ' -> ' || :deadlocks_now || '); statistics can lag about one second, so re-run once before trusting a PASS');
\endif
\else
-- First pass: waiter queued behind holder.
SELECT pg_temp.lk_label('LK-NAT-01',
 EXISTS (SELECT 1 FROM pg_locks l JOIN pg_stat_activity a ON a.pid = l.pid
  WHERE l.pid = :waiter_pid AND l.locktype = 'advisory' AND NOT l.granted
  AND l.database = (SELECT oid FROM pg_database WHERE datname = current_database())
  AND l.classid = 0 AND l.objid = 18890421 AND l.objsubid = 1 AND l.mode = 'ExclusiveLock'
  AND a.state = 'active' AND a.wait_event_type = 'Lock' AND a.wait_event = 'advisory'),
 'waiter pid ' || :waiter_pid || ' has an ungranted advisory request on 18890421 and wait_event=Lock/advisory');
SELECT pg_temp.lk_label('LK-NAT-02', :holder_pid = ANY (pg_blocking_pids(:waiter_pid)),
 'holder pid ' || :holder_pid || ' appears in pg_blocking_pids(waiter ' || :waiter_pid || ')');
SELECT pg_temp.lk_label('LK-NAT-03',
 EXISTS (SELECT 1 FROM pg_locks l WHERE l.pid = :holder_pid AND l.locktype = 'advisory' AND l.granted
  AND l.classid = 0 AND l.objid = 18890421 AND l.objsubid = 1),
 'holder pid ' || :holder_pid || ' holds 18890421 granted');
-- The deadlock-avoidance observable: while queued, the waiter holds no row-level lock and has no assigned
-- transaction id (an xid is assigned by the first write or FOR UPDATE/SHARE). This is only meaningful if
-- the waiter's session ran NOTHING that writes before the writer call (see scenario scripts).
SELECT pg_temp.lk_label('LK-NAT-04',
 NOT EXISTS (SELECT 1 FROM pg_locks l WHERE l.pid = :waiter_pid AND l.granted
  AND (l.locktype IN ('transactionid', 'tuple')
       OR (l.locktype = 'relation' AND l.mode <> 'AccessShareLock'
           AND l.relation IN (SELECT c.oid FROM pg_class c WHERE c.relnamespace = 'beta'::regnamespace)))),
 'while queued, waiter pid ' || :waiter_pid || ' holds no transactionid, tuple or non-AccessShare beta relation lock');
SELECT deadlocks AS deadlocks_before FROM pg_stat_database WHERE datname = current_database() \gset
\echo 'Record this for the second pass: -v deadlocks_before=' :deadlocks_before
\endif
