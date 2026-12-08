-- Shared psql prelude for the contract tests (include with \ir; not a test). Role switches are plain variables:
--   :gw -> gateway (owns the gateway session lock after beta.acquire())   :wk -> worker   :at -> journal attestor
--   :su -> back to the connecting superuser of the DISPOSABLE candidate database
\set ON_ERROR_STOP on
\set QUIET on
\pset tuples_only on
\pset format unaligned
\pset footer off
\set gw 'SET SESSION AUTHORIZATION personal_gateway;'
\set wk 'SET SESSION AUTHORIZATION personal_worker;'
\set at 'SET SESSION AUTHORIZATION personal_journal_attestor;'
\set su 'RESET SESSION AUTHORIZATION;'
