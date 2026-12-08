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
DO $$ DECLARE i int:=0; BEGIN   -- hold the scheduling lock until B is queued on it
 WHILE NOT EXISTS(SELECT 1 FROM pg_locks WHERE locktype='advisory' AND objid=18890421 AND NOT granted) LOOP
  PERFORM pg_sleep(0.1); i:=i+1; IF i>600 THEN RAISE EXCEPTION 'no queued waiter'; END IF; END LOOP; END $$;
COMMIT;
SELECT pg_advisory_unlock(777);
SELECT t_assert('T04d-session-a-override-committed',:'outcome'='accepted');
