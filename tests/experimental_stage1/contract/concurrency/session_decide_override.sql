-- Override decision: the real override entry point (offer consume, guard, stamp). Same protocol as the ordinary script.
\set ON_ERROR_STOP on
\pset tuples_only on
\pset format unaligned
SELECT v AS op FROM t_c.fx WHERE k='ovr_op' \gset
SELECT v AS offer FROM t_c.fx WHERE k='ovr_offer' \gset
SELECT v AS msg FROM t_c.fx WHERE k='ovr_msg' \gset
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
SELECT status FROM beta.journal_decide_override(:'op',101,102,:'offer',:msg);
\o
