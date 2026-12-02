BEGIN;
SELECT pg_advisory_xact_lock(18890421);
DO $$
BEGIN
 FOR attempt IN 1..100 LOOP
  IF EXISTS (SELECT FROM pg_locks WHERE locktype='advisory' AND classid=0
             AND objid=18890421 AND NOT granted) THEN
   PERFORM pg_sleep(2);
   RETURN;
  END IF;
  PERFORM pg_sleep(0.05);
 END LOOP;
 RAISE EXCEPTION 'qualification lock waiter never arrived';
END $$;
COMMIT;
