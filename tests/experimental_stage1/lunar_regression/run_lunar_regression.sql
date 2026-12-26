-- EXPERIMENTAL / NOT EXECUTED. Run only with explicit authorization, as a superuser, on a disposable fresh PG17 candidate
-- that has migrations 0001..0033 and database/experimental/stage1/planner/e0034_shared_enumerator.sql applied.
--   psql -X -v ON_ERROR_STOP=1 -f run_lunar_regression.sql     (from this directory; lines "PASS <label>" / "FAIL <label>")
-- The whole run is ONE transaction that always ends in ROLLBACK (including the throwaway roles, the t_lr schema and the
-- publisher role membership granted by 20_sunrise_guard.sql). A failed check raises T0001 and stops the run.
-- Expected labels: sql/EXPECTED_LABELS.txt (the final label S99 is the last line). The Python half of the regression is
-- run separately (see MANIFEST.md); it needs no database.
\set ON_ERROR_STOP on
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'disposable personal PG17 candidate required' USING ERRCODE='T0002'; END IF;
 IF NOT (SELECT rolsuper FROM pg_roles WHERE rolname=session_user)
 THEN RAISE EXCEPTION 'superuser session required (SET SESSION AUTHORIZATION)' USING ERRCODE='T0002'; END IF;
 IF to_regprocedure('beta.civil_enumerate(beta.proposal,uuid,timestamp with time zone)') IS NULL
 THEN RAISE EXCEPTION 'e0034_shared_enumerator.sql is not applied' USING ERRCODE='T0002'; END IF;
 IF to_regprocedure('beta.lunar_rule_allowed(uuid)') IS NULL OR to_regprocedure('beta.project_lunar_members(beta.proposal,boolean)') IS NULL
 THEN RAISE EXCEPTION 'migrations through 0017 and 0015 are not applied' USING ERRCODE='T0002'; END IF;
 IF EXISTS(SELECT 1 FROM beta.proposal) OR EXISTS(SELECT 1 FROM beta.occurrence) OR EXISTS(SELECT 1 FROM beta.authority)
    OR EXISTS(SELECT 1 FROM beta.recovery_epoch_fence)
 THEN RAISE EXCEPTION 'candidate must be empty (no proposals, occurrences, authority or recovery fence)' USING ERRCODE='T0002'; END IF;
END $$;
\ir sql/00_helpers.sql
\ir sql/10_qualification_gate.sql
\ir sql/20_sunrise_guard.sql
\ir sql/30_generic_reenable_fence.sql
\ir sql/40_paired_atomicity.sql
\ir sql/50_legacy_recurrence.sql
\ir sql/60_duplicate_suppression.sql
DO $$ BEGIN PERFORM t_lr.chk('S99-all-scenarios-completed',true); END $$;
ROLLBACK;
