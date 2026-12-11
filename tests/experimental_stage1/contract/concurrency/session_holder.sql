-- The observer cancels this holder's sleep after observing lock order. ON_ERROR_STOP then disconnects
-- the holder, rolls it back and releases the lock. The driver requires SQLSTATE 57014.
\set ON_ERROR_STOP on
\pset tuples_only on
\pset format unaligned
BEGIN;
SELECT pg_advisory_xact_lock(18890421);
\o :pidfile
SELECT pg_backend_pid();
\o
SELECT pg_sleep(90);
ROLLBACK;
