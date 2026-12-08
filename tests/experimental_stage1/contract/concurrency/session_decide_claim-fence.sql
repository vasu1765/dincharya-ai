\set ON_ERROR_STOP on
\pset tuples_only on
\pset format unaligned
\o :pidfile
SELECT pg_backend_pid();
\o
SET SESSION AUTHORIZATION personal_worker;
SELECT beta.acquire() AS acquired \gset
\if :acquired
\else
DO $$ BEGIN RAISE EXCEPTION 'worker could not acquire its owned session'; END $$;
\endif
SET lock_timeout='60s';
\o :outfile
SELECT count(*) FROM beta.claim();
\o
