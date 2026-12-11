-- EXPERIMENTAL / NOT EXECUTED. Run only with explicit authorization, on a disposable fresh PG17 candidate that has
-- migrations 0001..0033 and database/experimental/stage1/planner/e0034_shared_enumerator.sql applied.
--   psql -X -v ON_ERROR_STOP=1 -f 00_run_all.sql        (from this directory; output lines "PASS <label>" / "FAIL <label>")
-- The whole run is one transaction that always ends in ROLLBACK; a failed check raises T0001 and stops it.
\set ON_ERROR_STOP on
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'disposable personal PG17 candidate required' USING ERRCODE='T0002'; END IF;
 IF to_regprocedure('beta.civil_enumerate(beta.proposal,uuid,timestamp with time zone)') IS NULL
 THEN RAISE EXCEPTION 'e0034_shared_enumerator.sql is not applied' USING ERRCODE='T0002'; END IF;
 IF EXISTS(SELECT 1 FROM beta.proposal) OR EXISTS(SELECT 1 FROM beta.occurrence) OR EXISTS(SELECT 1 FROM beta.authority)
 THEN RAISE EXCEPTION 'candidate must be empty (no proposals, occurrences or authority)' USING ERRCODE='T0002'; END IF;
END $$;
\ir 01_helpers.sql
\ir 10_recurrence_equivalence.sql
\ir 20_conflicts_strict_rolling.sql
\ir 30_self_exclusion.sql
\ir 40_atomic_rollback.sql
\ir 50_slots_offsets_overlap.sql
DO $$ BEGIN RAISE NOTICE 'PASS S99-all-scenarios-completed'; END $$;
ROLLBACK;
