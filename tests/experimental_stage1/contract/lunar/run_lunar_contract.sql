-- EXPERIMENTAL STAGE 1 CONTRACT -- NOT EXECUTED. Native lunar tests for the generic-lunar re-enable mechanism. Same preconditions and same
-- single-transaction/ROLLBACK discipline as tests/experimental_stage1/lunar_regression/run_lunar_regression.sql (disposable PG17
-- candidate, migrations 0001..0033 and e0034_00..09 applied, superuser session, EMPTY candidate). Needs no other contract fixture.
--   psql -X -v ON_ERROR_STOP=1 -f run_lunar_contract.sql            (lines "PASS <label>" / "FAIL <label>")
\set ON_ERROR_STOP on
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'disposable personal PG17 candidate required' USING ERRCODE='T0002'; END IF;
 IF NOT (SELECT rolsuper FROM pg_roles WHERE rolname=session_user) THEN RAISE EXCEPTION 'superuser session required' USING ERRCODE='T0002'; END IF;
 IF to_regprocedure('beta.override_guard()') IS NULL THEN RAISE EXCEPTION 'e0034_05 is not applied' USING ERRCODE='T0002'; END IF;
 IF EXISTS(SELECT 1 FROM beta.proposal) OR EXISTS(SELECT 1 FROM beta.occurrence) OR EXISTS(SELECT 1 FROM beta.authority)
    OR EXISTS(SELECT 1 FROM beta.recovery_epoch_fence)
 THEN RAISE EXCEPTION 'candidate must be empty' USING ERRCODE='T0002'; END IF;
END $$;
\ir ../../lunar_regression/sql/00_helpers.sql
\ir 10_generic_reenable_guard.sql
DO $$ BEGIN PERFORM t_lr.chk('LU-99-all-scenarios-completed',true); END $$;
ROLLBACK;
