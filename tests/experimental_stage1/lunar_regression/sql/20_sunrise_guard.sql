-- EXPERIMENTAL / NOT EXECUTED. Stage 1 lunar regression: SUNRISE GUARD, STORAGE SIDE (native SQL).
-- LAYER SPLIT, decided from source:
--   * The sunrise value and the 300-second date guard are COMPUTED in Python (prototypes/panchang/recurrence.py
--     DATE_GUARD_SECONDS=300, preview(): reason 'boundary_uncertainty') and re-validated by
--     dincharya/lunar_persistence.validate_bundle. Those tests are offline Python:
--     tests/experimental_stage1/lunar_regression/py/test_sunrise_guard.py. NO database test exists for the astronomy,
--     because the sunrise never exists inside PostgreSQL.
--   * PostgreSQL STORES the guard result and refuses to hold an unguarded selected date:
--       beta.lunar_forecast CHECK (0012:33-37): a selected / repeated_selected row needs selected_day = anchor and
--         margin_seconds BETWEEN 301 AND 172800; every other disposition needs selected_day and margin_seconds NULL;
--         disposition IN (selected, repeated_selected, skipped, repeated, guarded, unsupported);
--       beta.admit_synthetic_lunar (0012, wrapped by 0017 and 0020): guard_seconds pinned to 300.
--     This file tests exactly that storage layer. Every rejection is a CHECK violation (SQLSTATE 23514) except the
--     guard_seconds pin, which is a plain RAISE EXCEPTION (SQLSTATE P0001).
-- Admission runs as the real role personal_lunar_publisher with the disposable test-authority membership granted inside
-- this transaction (0017: a synthetic profile may only be admitted by a publisher that holds personal_lunar_test_authority;
-- 0020: admission is refused while a recovery fence exists, which the run precondition rules out).
--
-- @@BEGIN-GENERATED-HEADER
-- EXPECTED LABELS (17):
--   SG-01-selected-margin-equal-to-guard-300-rejected-23514
--   SG-02-selected-margin-301-accepted
--   SG-03-selected-margin-172800-accepted
--   SG-04-selected-margin-172801-rejected-23514
--   SG-05-selected-without-margin-rejected-23514
--   SG-06-guarded-disposition-cannot-carry-a-selected-day-23514
--   SG-07-guarded-disposition-cannot-carry-a-margin-23514
--   SG-08-guarded-disposition-without-day-or-margin-accepted
--   SG-09-selected-day-must-equal-the-anchor-23514
--   SG-10-unknown-disposition-rejected-23514
--   SG-11-only-the-three-valid-rows-were-stored
--   SG-12-admission-accepts-the-reviewed-guard-pins
--   SG-13-admitted-profile-keeps-its-selected-margin-and-synthetic-scope
--   SG-14-admission-rejects-guard-seconds-299-P0001
--   SG-15-admission-rejects-margin-equal-to-guard-300-23514
--   SG-16-admission-rejects-margin-172801-23514
--   SG-17-rejected-admissions-left-no-profile-and-no-forecast
-- EXPECTED REJECTIONS (label -> SQLSTATE):
--   SG-01-selected-margin-equal-to-guard-300-rejected-23514 -> 23514
--   SG-04-selected-margin-172801-rejected-23514 -> 23514
--   SG-05-selected-without-margin-rejected-23514 -> 23514
--   SG-06-guarded-disposition-cannot-carry-a-selected-day-23514 -> 23514
--   SG-07-guarded-disposition-cannot-carry-a-margin-23514 -> 23514
--   SG-09-selected-day-must-equal-the-anchor-23514 -> 23514
--   SG-10-unknown-disposition-rejected-23514 -> 23514
--   SG-14-admission-rejects-guard-seconds-299-P0001 -> P0001
--   SG-15-admission-rejects-margin-equal-to-guard-300-23514 -> 23514
--   SG-16-admission-rejects-margin-172801-23514 -> 23514
-- @@END-GENERATED-HEADER

-- Direct forecast storage checks. Each failing INSERT is its own sub-transaction (nothing is left behind).
CREATE FUNCTION t_lr.forecast_sql(profile_arg text, disposition_arg text, cycle_arg integer, anchor_arg date,
  day_arg date, margin_arg integer) RETURNS text LANGUAGE sql AS $$
 SELECT format('INSERT INTO beta.lunar_forecast(profile,identity,cycle,anchor,selected_day,disposition,margin_seconds) '
   || 'VALUES(%L,jsonb_build_object(''version'',2,''lunation_cycle'',%s),%s,%L,%L,%L,%s)',
   profile_arg,cycle_arg,cycle_arg,anchor_arg,day_arg,disposition_arg,coalesce(margin_arg::text,'NULL'))
$$;

DO $scn$
DECLARE dg text; d date:=t_lr.ist_today()+20;
BEGIN BEGIN
 dg:=t_lr.mk_profile('SG-store',14,'monthly',NULL,1,420,ARRAY[]::integer[],'synthetic');
 PERFORM t_lr.chk_sqlstate('SG-01-selected-margin-equal-to-guard-300-rejected-23514','23514',
   t_lr.forecast_sql(dg,'selected',1,d,d,300));
 PERFORM t_lr.chk_sqlstate('SG-02-selected-margin-301-accepted','none',t_lr.forecast_sql(dg,'selected',2,d+1,d+1,301));
 PERFORM t_lr.chk_sqlstate('SG-03-selected-margin-172800-accepted','none',t_lr.forecast_sql(dg,'selected',3,d+2,d+2,172800));
 PERFORM t_lr.chk_sqlstate('SG-04-selected-margin-172801-rejected-23514','23514',t_lr.forecast_sql(dg,'selected',4,d+3,d+3,172801));
 PERFORM t_lr.chk_sqlstate('SG-05-selected-without-margin-rejected-23514','23514',t_lr.forecast_sql(dg,'selected',5,d+4,d+4,NULL));
 PERFORM t_lr.chk_sqlstate('SG-06-guarded-disposition-cannot-carry-a-selected-day-23514','23514',
   t_lr.forecast_sql(dg,'guarded',6,d+5,d+5,NULL));
 PERFORM t_lr.chk_sqlstate('SG-07-guarded-disposition-cannot-carry-a-margin-23514','23514',
   t_lr.forecast_sql(dg,'guarded',7,d+6,NULL,900));
 PERFORM t_lr.chk_sqlstate('SG-08-guarded-disposition-without-day-or-margin-accepted','none',
   t_lr.forecast_sql(dg,'guarded',8,d+7,NULL,NULL));
 PERFORM t_lr.chk_sqlstate('SG-09-selected-day-must-equal-the-anchor-23514','23514',t_lr.forecast_sql(dg,'selected',9,d+8,d+9,500));
 PERFORM t_lr.chk_sqlstate('SG-10-unknown-disposition-rejected-23514','23514',t_lr.forecast_sql(dg,'approved',10,d+10,NULL,NULL));
 PERFORM t_lr.chk('SG-11-only-the-three-valid-rows-were-stored',
   (SELECT count(*) FROM beta.lunar_forecast f WHERE f.profile=dg)=3
   AND (SELECT count(*) FROM beta.lunar_forecast f WHERE f.profile=dg AND f.selected_day IS NULL)=1);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- Admission pins. The artifact is built in SQL; its digest is the sha256 of its exact text, as the real function checks.
-- The 13 top-level keys are exactly the set beta.admit_synthetic_lunar accepts; engine_sha256 is the pinned constant.
CREATE FUNCTION t_lr.synthetic_artifact(guard integer, margin integer) RETURNS text LANGUAGE sql AS $$
 SELECT jsonb_build_object('version',1,'scope','synthetic',
   'engine_sha256','5e1942e08cd5578377ac8b081b0adaac7fe74cea7073d741221f9a4a1dd16077',
   'source_sha256',repeat('1',64),'location','delhi','timezone','Asia/Kolkata',
   'guard_seconds',guard,'publisher_seconds',90,
   'sunrise_models',jsonb_build_array('upper_limb_50','pac_47_hypothesis'),
   'first',(t_lr.ist_today()+2)::text,'end',(t_lr.ist_today()+60)::text,
   'rule',jsonb_build_object('frequency','monthly','ordinal',14,'month',NULL::text,'convention','purnimanta',
     'intercalation','ordinary','repeated','review','birth_basis','explicit_rule'),
   'forecasts',jsonb_build_array(jsonb_build_object('cycle',1,'month','chaitra','intercalation','ordinary',
     'anchor',(t_lr.ist_today()+10)::text,'status','selected','day',(t_lr.ist_today()+10)::text,
     'margin_seconds',margin)))::text
$$;
CREATE FUNCTION t_lr.admit_sql(tag_arg text) RETURNS text LANGUAGE sql AS $$
 SELECT format('SELECT beta.admit_synthetic_lunar(%L,%L,%L)',a.artifact,a.digest,repeat('1',64))
 FROM t_lr.art a WHERE a.tag=tag_arg
$$;

GRANT personal_lunar_test_authority TO personal_lunar_publisher;
INSERT INTO t_lr.art(tag,artifact,digest)
SELECT v.tag,a.artifact,encode(sha256(convert_to(a.artifact,'UTF8')),'hex')
FROM (VALUES ('SG-ok',300,500),('SG-guard299',299,500),('SG-margin300',300,300),('SG-margin172801',300,172801))
     AS v(tag,guard,margin)
CROSS JOIN LATERAL (SELECT t_lr.synthetic_artifact(v.guard,v.margin) AS artifact) a;

SET SESSION AUTHORIZATION personal_lunar_publisher;
DO $$ BEGIN
 PERFORM t_lr.probe('SG-pa-admit-ok',t_lr.admit_sql('SG-ok'));
 PERFORM t_lr.probe('SG-pa-admit-guard299',t_lr.admit_sql('SG-guard299'));
 PERFORM t_lr.probe('SG-pa-admit-margin300',t_lr.admit_sql('SG-margin300'));
 PERFORM t_lr.probe('SG-pa-admit-margin172801',t_lr.admit_sql('SG-margin172801'));
END $$;
RESET SESSION AUTHORIZATION;

DO $$ BEGIN
 PERFORM t_lr.expect('SG-12-admission-accepts-the-reviewed-guard-pins','SG-pa-admit-ok','none');
 PERFORM t_lr.chk('SG-13-admitted-profile-keeps-its-selected-margin-and-synthetic-scope',
   (SELECT count(*) FROM beta.lunar_forecast f WHERE f.profile=(SELECT a.digest FROM t_lr.art a WHERE a.tag='SG-ok')
      AND f.margin_seconds=500 AND f.disposition='selected')=1
   AND (SELECT s.scope FROM beta.lunar_profile_scope s WHERE s.profile=(SELECT a.digest FROM t_lr.art a WHERE a.tag='SG-ok'))
       ='synthetic');
 PERFORM t_lr.expect('SG-14-admission-rejects-guard-seconds-299-P0001','SG-pa-admit-guard299','P0001',
   '%unreviewed lunar profile%');
 PERFORM t_lr.expect('SG-15-admission-rejects-margin-equal-to-guard-300-23514','SG-pa-admit-margin300','23514');
 PERFORM t_lr.expect('SG-16-admission-rejects-margin-172801-23514','SG-pa-admit-margin172801','23514');
 PERFORM t_lr.chk('SG-17-rejected-admissions-left-no-profile-and-no-forecast',
   (SELECT count(*) FROM beta.lunar_profile p WHERE p.digest IN
      (SELECT a.digest FROM t_lr.art a WHERE a.tag IN ('SG-guard299','SG-margin300','SG-margin172801')))=0
   AND (SELECT count(*) FROM beta.lunar_forecast f WHERE f.profile IN
      (SELECT a.digest FROM t_lr.art a WHERE a.tag IN ('SG-guard299','SG-margin300','SG-margin172801')))=0);
END $$;
