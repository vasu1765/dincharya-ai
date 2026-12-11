-- Observer (third session, superuser or pg_monitor). Run while the holder owns 18890421 and both contenders are queued:
--   psql -X -q -v holder=<pid> -v d=<pid> -v r=<pid> -f observe.sql
-- THE LOCK-WAIT QUERY that proves ordering is the first SELECT below. For each contender it shows, at the instant it is queued:
--   wait_event_type/wait_event = Lock/advisory      -> it is blocked on an advisory lock;
--   queued_on_18890421 = 1                          -> and that lock is 18890421 (classid 0, objid 18890421, objsubid 1);
--   backend_xid IS NULL and row_locks_held = 0      -> it holds NO row lock and has NO transaction id yet: a row lock (FOR UPDATE/SHARE
--                                                      or a write) assigns an xid, so a queued contender with none has not locked
--                                                      any proposal, change_review, occurrence or slot row before the advisory lock;
--   holder_in_blockers                              -> pg_blocking_pids names the holder.
-- Both contenders blocked on the advisory lock with no row lock is exactly the lock-first order; a row-lock-first writer would
-- show a non-NULL backend_xid here (and could deadlock with the guard's advisory request).
\set ON_ERROR_STOP on
\pset format aligned
\pset tuples_only off
SELECT a.pid, a.usename, a.state, a.wait_event_type, a.wait_event, a.backend_xid,
 (SELECT count(*) FROM pg_locks l WHERE l.pid=a.pid AND l.locktype IN ('transactionid','tuple') AND l.granted
    AND l.locktype<>'virtualxid') AS row_locks_held,
 (SELECT count(*) FROM pg_locks l WHERE l.pid=a.pid AND l.locktype='advisory' AND NOT l.granted AND l.classid=0
    AND l.objid=18890421 AND l.objsubid=1 AND l.mode='ExclusiveLock') AS queued_on_18890421,
 :holder = ANY(pg_blocking_pids(a.pid)) AS holder_in_blockers,
 left(a.query,60) AS query
FROM pg_stat_activity a WHERE a.pid IN (:d,:r) ORDER BY a.pid;
\pset tuples_only on
\pset format unaligned
CREATE TEMP TABLE obs AS
 SELECT a.pid,a.wait_event_type,a.wait_event,a.backend_xid,
  (SELECT count(*) FROM pg_locks l WHERE l.pid=a.pid AND l.locktype IN ('transactionid','tuple') AND l.granted) AS row_locks,
  (SELECT count(*) FROM pg_locks l WHERE l.pid=a.pid AND l.locktype='advisory' AND NOT l.granted AND l.classid=0
     AND l.objid=18890421 AND l.objsubid=1) AS queued,
  :holder = ANY(pg_blocking_pids(a.pid)) AS blocked_by_holder
 FROM pg_stat_activity a WHERE a.pid IN (:d,:r);
DO $o$
DECLARE x record; n integer:=0;
BEGIN
 FOR x IN SELECT * FROM obs LOOP
  n:=n+1;
  IF x.wait_event_type IS DISTINCT FROM 'Lock' OR x.wait_event IS DISTINCT FROM 'advisory' OR x.queued<>1
     OR x.backend_xid IS NOT NULL OR x.row_locks<>0 OR x.blocked_by_holder IS NOT TRUE THEN
   RAISE EXCEPTION 'FAIL LC-CONC-OBS pid %: wait=%/% queued=% xid=% row_locks=% blocked_by_holder=%',
     x.pid,x.wait_event_type,x.wait_event,x.queued,x.backend_xid,x.row_locks,x.blocked_by_holder;
  END IF;
 END LOOP;
 IF n<>2 THEN RAISE EXCEPTION 'FAIL LC-CONC-OBS expected two contenders, saw %',n; END IF;
 RAISE NOTICE 'PASS LC-CONC-OBS both contenders are queued on advisory 18890421 holding no row lock and no xid';
END $o$;
