-- Session B: the worker session runs the REAL rolling projection beta.roll_forward() over the same paired rule while session A
-- holds the writer locks. It must queue on advisory 18890421 and complete once A commits.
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
DO $$ BEGIN RAISE EXCEPTION 'race worker could not acquire its owned session'; END $$;
\endif
SET lock_timeout='100s';
SELECT beta.roll_forward();
\o :outfile
SELECT 'rolled-forward';
\o
