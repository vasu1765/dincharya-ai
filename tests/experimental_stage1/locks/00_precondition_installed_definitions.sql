-- EXPERIMENTAL STAGE 1 -- NOT EXECUTED. Precondition: installed definitions.
-- Run first. Any FAIL raises; with ON_ERROR_STOP the run stops and the database must be
-- treated as NOT an authoritative target for any later lock check.
--
-- Read-only against the target: catalogue reads only, inside a transaction that is rolled back.
-- Requires a superuser connection to the database under test.
--   psql -X -v ON_ERROR_STOP=1 -d <database> -f 00_precondition_installed_definitions.sql

\set ON_ERROR_STOP on
\ir ../../../database/experimental/stage1/locks/helpers.sql

BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

-- LK-PRE-01..05: environment the detectors depend on.
SELECT pg_temp.lk_label('LK-PRE-01', current_setting('is_superuser') = 'on',
 'superuser session (needed for pg_file_settings and SET ROLE probes)');
SELECT pg_temp.lk_label('LK-PRE-02', current_setting('server_version_num')::integer >= 150000,
 'server_version_num=' || current_setting('server_version_num') || ' (regexp_instr needs >= 15)');
SELECT pg_temp.lk_label('LK-PRE-03', current_setting('standard_conforming_strings') = 'on',
 'standard_conforming_strings=on (the detectors rely on literal backslashes)');
SELECT pg_temp.lk_label('LK-PRE-04', to_regclass('beta.occurrence') IS NOT NULL AND to_regnamespace('beta') IS NOT NULL,
 'schema beta and beta.occurrence exist in database ' || current_database());
SELECT pg_temp.lk_label('LK-PRE-05', current_setting('session_replication_role') = 'origin',
 'session_replication_role=origin in the checking session');

-- LK-PRE-10..15: negative and positive controls for the detector itself. These run on literal
-- text, not on the database, and prove the check can tell a lock-first definition from the
-- compatibility-script definition. A detector that cannot FAIL proves nothing.
-- Control A: body of beta.roll_forward() exactly as scripts/daily-feedback-compat.sql installs it.
SELECT pg_temp.lk_label('LK-PRE-10',
 pg_temp.lk_lock_first($ctl$CREATE OR REPLACE FUNCTION beta.roll_forward() RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'pg_catalog', 'pg_temp' AS $function$
DECLARE p beta.proposal;
BEGIN
 IF NOT beta.owned('personal_worker') OR NOT EXISTS(SELECT FROM beta.authority WHERE enabled FOR SHARE) THEN RAISE EXCEPTION 'worker fenced'; END IF;
 FOR p IN SELECT r.* FROM beta.proposal r JOIN beta.authority a ON a.epoch=r.epoch
          WHERE r.state='active' ORDER BY r.id FOR UPDATE OF r LOOP
   PERFORM beta.project(p);
 END LOOP;
END $function$$ctl$) = 'pg_advisory_xact_lock(18890421) is absent',
 'negative control A (compat script roll_forward) is flagged: lock absent');
-- Control B: body of beta.roll_forward() as 0012_generic_lunar.sql installs it (must be OK).
SELECT pg_temp.lk_label('LK-PRE-11',
 pg_temp.lk_lock_first($ctl$CREATE OR REPLACE FUNCTION beta.roll_forward() RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'pg_catalog', 'pg_temp' AS $function$
DECLARE p beta.proposal;
BEGIN
 IF NOT beta.owned('personal_worker') THEN RAISE EXCEPTION 'worker fenced'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 IF NOT EXISTS(SELECT FROM beta.authority WHERE enabled FOR SHARE)
 THEN RAISE EXCEPTION 'worker fenced'; END IF;
 DELETE FROM beta.projection_conflict WHERE starts<=now();
 FOR p IN SELECT r.* FROM beta.proposal r JOIN beta.authority a ON a.epoch=r.epoch
          WHERE r.state='active' ORDER BY r.id FOR UPDATE OF r LOOP
   IF EXISTS(SELECT FROM beta.lunar_generic_rule WHERE rule=p.id) THEN
     PERFORM beta.project_generic_lunar(p,true);
   ELSE
     PERFORM beta.project_candidates(p,true);
     PERFORM beta.project_lunar(p);
   END IF;
 END LOOP;
END $function$$ctl$) = 'OK',
 'positive control B (0012 roll_forward) is accepted');
-- Control C: lock taken only after a row lock.
SELECT pg_temp.lk_label('LK-PRE-12',
 pg_temp.lk_lock_first($ctl$CREATE FUNCTION beta.x() RETURNS void LANGUAGE plpgsql AS $function$
BEGIN
 IF NOT EXISTS(SELECT FROM beta.authority WHERE enabled FOR SHARE) THEN RAISE EXCEPTION 'f'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
END $function$$ctl$) = 'a DML statement or row lock precedes the advisory lock',
 'negative control C (row lock before advisory lock) is flagged');
-- Control D: lock inside a conditional.
SELECT pg_temp.lk_label('LK-PRE-13',
 pg_temp.lk_lock_first($ctl$CREATE FUNCTION beta.x() RETURNS void LANGUAGE plpgsql AS $function$
BEGIN
 IF true THEN PERFORM pg_advisory_xact_lock(18890421); END IF;
END $function$$ctl$) = 'the advisory lock is inside a conditional or loop',
 'negative control D (conditional lock) is flagged');
-- Control E: lock mentioned only in a comment.
SELECT pg_temp.lk_label('LK-PRE-14',
 pg_temp.lk_lock_first($ctl$CREATE FUNCTION beta.x() RETURNS void LANGUAGE plpgsql AS $function$
BEGIN
 -- PERFORM pg_advisory_xact_lock(18890421);
 /* PERFORM pg_advisory_xact_lock(18890421); */
 NULL;
END $function$$ctl$) = 'pg_advisory_xact_lock(18890421) is absent',
 'negative control E (lock only in comments) is flagged');
-- Control F: another beta function is called before the lock.
SELECT pg_temp.lk_label('LK-PRE-15',
 pg_temp.lk_lock_first($ctl$CREATE FUNCTION beta.x() RETURNS void LANGUAGE plpgsql AS $function$
BEGIN
 PERFORM beta.ui_owner(1,2);
 PERFORM pg_advisory_xact_lock(18890421);
END $function$$ctl$) = 'a beta.* function other than beta.owned() is called before the advisory lock',
 'negative control F (foreign call before lock) is flagged');

-- LK-PRE-20..22: the writer inventory resolves to exactly the installed objects.
SELECT pg_temp.lk_label('LK-PRE-20',
 NOT EXISTS (SELECT 1 FROM pg_temp.lk_writer WHERE to_regprocedure(sig) IS NULL),
 'every inventoried writer signature resolves; missing: ' ||
 coalesce((SELECT string_agg(sig, ', ') FROM pg_temp.lk_writer WHERE to_regprocedure(sig) IS NULL), 'none'));
-- A second overload of a lock-bearing name could carry a lock-free body that a caller picks by argument types.
SELECT pg_temp.lk_label('LK-PRE-21',
 NOT EXISTS (
  SELECT 1 FROM pg_proc p WHERE p.pronamespace = 'beta'::regnamespace
  AND p.proname IN (SELECT split_part(split_part(sig, '(', 1), '.', 2) FROM pg_temp.lk_writer)
  GROUP BY p.proname HAVING count(*) <> 1),
 'each inventoried function name has exactly one installed overload');
SELECT pg_temp.lk_label('LK-PRE-22',
 NOT EXISTS (SELECT 1 FROM pg_proc p JOIN pg_language l ON l.oid = p.prolang
  WHERE p.pronamespace = 'beta'::regnamespace AND p.prokind IN ('f','p') AND l.lanname NOT IN ('sql','plpgsql')),
 'no beta function uses a language the text detectors cannot read');

-- LK-PRE-30: the compatibility-rollback fingerprint. scripts/daily-feedback-compat.sql installs a
-- roll_forward that calls beta.project(p) directly and has no advisory call. The final schema's
-- roll_forward never calls beta.project(p). Either symptom marks the database as non-authoritative.
SELECT pg_temp.lk_label('LK-PRE-30',
 pg_temp.lk_strip(pg_get_functiondef('beta.roll_forward()'::regprocedure::oid))
  !~* 'perform\s+beta\.project\s*\(\s*p\s*\)',
 'installed roll_forward lacks the compat-script fingerprint (PERFORM beta.project(p))');

-- LK-PRE-31: THE precondition. roll_forward's INSTALLED definition must contain the advisory call,
-- unconditionally and before any DML or row lock. FAILS (never skips) on a compat-modified database.
SELECT pg_temp.lk_label('LK-PRE-31',
 pg_temp.lk_lock_first(pg_get_functiondef('beta.roll_forward()'::regprocedure::oid)) = 'OK',
 'installed beta.roll_forward() carries pg_advisory_xact_lock(18890421) first. If this FAILS: '
 || 'NOT an authoritative target (scripts/daily-feedback-compat.sql or equivalent was applied). Result: '
 || pg_temp.lk_lock_first(pg_get_functiondef('beta.roll_forward()'::regprocedure::oid)));

-- LK-GATE: every own-lock writer, same rule.
SELECT pg_temp.lk_gate('00_precondition');

-- LK-PRE-32: delegated writers reach the lock through their callee, and the callee is itself lock-first.
DO $d$
DECLARE w record; v text;
BEGIN
 FOR w IN SELECT sig, via FROM pg_temp.lk_writer WHERE cls = 'delegated' ORDER BY sig LOOP
  v := pg_temp.lk_delegate_first(pg_get_functiondef(to_regprocedure(w.sig)::oid), w.via);
  PERFORM pg_temp.lk_label('LK-PRE-32[' || w.sig || ']', v = 'OK',
   'installed definition calls ' || w.via || ' before any DML or row lock: ' || v);
  PERFORM pg_temp.lk_label('LK-PRE-32b[' || w.via || ']',
   EXISTS (SELECT 1 FROM pg_temp.lk_writer o WHERE o.cls = 'own' AND split_part(o.sig, '(', 1) = w.via),
   'delegate ' || w.via || ' is an own-lock writer in the inventory');
 END LOOP;
END $d$;

-- LK-PRE-33: the advisory call appears in the installed roll_forward (0011:266 / 0012:311) and the
-- planner/materializer functions that exist in 0011_duration.sql and 0012_generic_lunar.sql.
-- Today only roll_forward carries the call; project_candidates, materialize_candidate and
-- project_generic_lunar take no lock of their own (inventory class 'inherit') and rely on being
-- reached from a lock-first caller. So: roll_forward MUST carry it (FAIL otherwise); the others are
-- reported (INFO) and each MUST be a registered 'inherit' writer, so a consolidated replacement that
-- is not in the inventory FAILS instead of being silently skipped. Once database/experimental/stage1/
-- migration/ defines consolidated names, add them to lk_writer and tighten this check.
SELECT pg_temp.lk_label('LK-PRE-33[roll_forward]',
 pg_temp.lk_lock_pos(pg_get_functiondef('beta.roll_forward()'::regprocedure::oid)) > 0,
 'installed beta.roll_forward() contains pg_advisory_xact_lock(18890421)');
DO $d$
DECLARE f text; fn regprocedure;
BEGIN
 FOREACH f IN ARRAY ARRAY['beta.project_candidates(beta.proposal,boolean)',
   'beta.materialize_candidate(beta.proposal,timestamptz,boolean)',
   'beta.project_generic_lunar(beta.proposal,boolean)'] LOOP
  fn := to_regprocedure(f);
  PERFORM pg_temp.lk_label('LK-PRE-33[' || f || ']',
   fn IS NOT NULL AND EXISTS (SELECT 1 FROM pg_temp.lk_writer w WHERE w.sig = f AND w.cls = 'inherit'),
   'installed and registered as an inherit-class writer in lk_writer');
  PERFORM pg_temp.lk_info('LK-PRE-33[' || f || ']',
   'own advisory call present: ' || (pg_temp.lk_lock_pos(pg_get_functiondef(fn::oid)) > 0)::text);
 END LOOP;
END $d$;

-- LK-PRE-40: evidence record. md5 of each installed definition, so a later run can show the same
-- definitions were checked. INFO only: these are not compared against anything here.
DO $d$
DECLARE w record;
BEGIN
 FOR w IN SELECT sig FROM pg_temp.lk_writer ORDER BY sig LOOP
  PERFORM pg_temp.lk_info('LK-PRE-40', w.sig || ' md5=' || md5(pg_get_functiondef(to_regprocedure(w.sig)::oid)));
 END LOOP;
END $d$;

-- LK-PRE-99: verdict. Necessary, NOT sufficient: it says the installed text is lock-first, not that
-- the system is deadlock free or that the runtime behaves as the text suggests.
SELECT pg_temp.lk_label('LK-PRE-99', true,
 'installed writer definitions are lock-first; database ' || current_database() ||
 ' may be used as a target for the remaining lock checks (necessary condition only)');
ROLLBACK;
