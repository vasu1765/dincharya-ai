\set ON_ERROR_STOP on
\pset tuples_only on
\pset format unaligned
\o :pidfile
SELECT pg_backend_pid();
\o
SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.acquire() AS poller_acquired \gset
\if :poller_acquired
\else
DO $$ BEGIN RAISE EXCEPTION 'claim fixture could not acquire the poller session'; END $$;
\endif
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION personal_worker;
SELECT beta.acquire() AS acquired \gset
\if :acquired
\else
DO $$ BEGIN RAISE EXCEPTION 'worker could not acquire its owned session'; END $$;
\endif
-- Prove the denied helper call under the actual worker identity. The journal
-- wrapper retains its normal grants and checks both owned sessions.
\set ON_ERROR_STOP off
SELECT count(*) FROM beta.claim();
\set direct_state :SQLSTATE
\set ON_ERROR_STOP on
SELECT :'direct_state'='42501' AS direct_denied \gset
\if :direct_denied
\echo claim direct helper SQLSTATE :direct_state
\else
DO $$ BEGIN RAISE EXCEPTION 'direct claim did not reject the worker'; END $$;
\endif
SET lock_timeout='60s';
\o :outfile
SELECT count(*) FROM beta.journal_test_claim();
\o
