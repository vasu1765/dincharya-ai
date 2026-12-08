-- Shared psql prelude (included with \ir; not a test). Session role switches are plain variables:
--   :gw  -> gateway (owns the advisory gateway lock after beta.acquire())
--   :at  -> journal attestor
--   :su  -> back to the connecting superuser of the DISPOSABLE test database
\set ON_ERROR_STOP on
\set QUIET on
\pset tuples_only on
\pset format unaligned
\pset footer off
\set gw 'SET SESSION AUTHORIZATION personal_gateway;'
\set at 'SET SESSION AUTHORIZATION personal_journal_attestor;'
\set su 'RESET SESSION AUTHORIZATION;'
