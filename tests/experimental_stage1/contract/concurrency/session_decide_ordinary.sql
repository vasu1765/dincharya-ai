-- Ordinary decision: the real journal entry point for an attested REPLACE approval (locks the active target FOR UPDATE).
--   psql -X -q -v pidfile=... -v outfile=... -f session_decide_ordinary.sql
\set ON_ERROR_STOP on
\pset tuples_only on
\pset format unaligned
SELECT v AS op FROM t_c.fx WHERE k='ord_op' \gset
SELECT v AS p FROM t_c.fx WHERE k='ord_p' \gset
SELECT v AS msg FROM t_c.fx WHERE k='ord_msg' \gset
\o :pidfile
SELECT pg_backend_pid();
\o
SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.acquire() AS acquired \gset
\if :acquired
\else
DO $$ BEGIN RAISE EXCEPTION 'test could not acquire its owned session'; END $$;
\endif
SET lock_timeout='60s';
\o :outfile
SELECT status FROM beta.journal_decide(:'op',101,102,:'p',:msg,true);
\o
