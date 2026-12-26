-- T04 session A (see 04_concurrent_b.sql and README): commits an override while session B is queued. PROTOTYPE / UNEXECUTED.
\set ON_ERROR_STOP on
\o /dev/null
SET search_path=cd_proto,pg_catalog;
SELECT t_reset();
SELECT t_rule('cx',60); SELECT t_rule('cs',60);
INSERT INTO occurrence(rule,starts) VALUES(t_rid('cx'),t_ts(10));
SELECT make_offer(1,t_rid('cs'),ARRAY[t_ts(10,30)]) AS off \gset
SELECT t_serve(:'off'::uuid);
BEGIN;
SELECT consume('op-t04-a',1,:'off','accept_override','rcpt-t04-a') AS outcome \gset
SELECT pg_advisory_lock(777);   -- readiness flag for the runner (session level, distinct key)
DO $$ DECLARE i int:=0; w int; BEGIN   -- hold the scheduling lock until B is seen queued on it (SQL-side readiness), bounded 60 s
 LOOP
  SELECT l.pid INTO w FROM pg_locks l JOIN pg_stat_activity a ON a.pid=l.pid
   WHERE l.locktype='advisory' AND l.objid=18890421 AND NOT l.granted AND a.wait_event_type='Lock' AND l.pid<>pg_backend_pid() LIMIT 1;
  EXIT WHEN w IS NOT NULL;
  PERFORM pg_sleep(0.1); i:=i+1; IF i>600 THEN RAISE EXCEPTION 'READINESS NOT REACHED: no queued waiter within bound'; END IF;
 END LOOP;
 INSERT INTO t_barrier VALUES('b_queued_before_commit',w);
END $$;
COMMIT;
SELECT pg_advisory_unlock(777);
SELECT t_assert('T04d-session-a-override-committed',:'outcome'='accepted');
SELECT t_assert('T04h-writer-b-queued-on-lock-before-a-commit',EXISTS(SELECT 1 FROM t_barrier WHERE k='b_queued_before_commit'));
