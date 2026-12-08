-- Holder: takes advisory 18890421 and keeps it for :hold seconds so that BOTH contenders queue on it. Run with
--   psql -X -q -v hold=8 -v pidfile=... -v readyfile=... -f session_holder.sql
\set ON_ERROR_STOP on
\pset tuples_only on
\pset format unaligned
BEGIN;
SELECT pg_advisory_xact_lock(18890421);
\o :pidfile
SELECT pg_backend_pid();
\o
\! touch :readyfile
SELECT pg_sleep(:hold);
COMMIT;
