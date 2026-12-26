-- Run on a fresh disposable PG17 candidate after the Stage 1 and unified migrations.
\set ON_ERROR_STOP on
BEGIN;
DO $gate$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR NOT (SELECT rolsuper FROM pg_roles WHERE rolname=session_user)
    OR EXISTS(SELECT FROM beta.authority) OR EXISTS(SELECT FROM beta.proposal)
    OR to_regprocedure('beta.recurring_occurrence_plan(uuid,timestamptz)') IS NULL
 THEN RAISE EXCEPTION 'empty disposable unified candidate required'; END IF;
END $gate$;
\ir ../experimental_stage1/lunar_regression/sql/00_helpers.sql

CREATE FUNCTION t_lr.planned(id_arg uuid, path_arg text) RETURNS jsonb
LANGUAGE sql AS $$
 SELECT coalesce(jsonb_agg(jsonb_build_array((x.plan).cand_starts,(x.plan).cand_ends,
   (x.plan).slot_minutes,(x.plan).slot_due,x.member_profile,x.identity)
   ORDER BY (x.plan).cand_starts),'[]'::jsonb)
 FROM beta.recurring_occurrence_plan(id_arg) x
 WHERE x.path=path_arg
$$;
CREATE FUNCTION t_lr.result(id_arg uuid) RETURNS jsonb
LANGUAGE sql AS $$
 SELECT coalesce(jsonb_agg(jsonb_build_array(o.starts,o.ends,
  ARRAY(SELECT s.minutes FROM beta.slot s WHERE s.occurrence=o.id ORDER BY s.minutes),
  ARRAY(SELECT s.due FROM beta.slot s WHERE s.occurrence=o.id ORDER BY s.minutes),
  m.profile,coalesce(m.identity,jsonb_build_object('day',(o.starts AT TIME ZONE 'Asia/Kolkata')::date)))
  ORDER BY o.starts),'[]'::jsonb)
 FROM beta.occurrence o LEFT JOIN beta.lunar_generic_occurrence m ON m.occurrence=o.id
 WHERE o.rule=id_arg AND o.enabled
$$;

DO $check$
DECLARE id_arg uuid; p beta.proposal; before jsonb; day date:=t_lr.ist_today();
 path_arg text; fixture text;
BEGIN
 UPDATE beta.authority SET enabled=true;
 PERFORM t_lr.mk_profile('unified-month',11,'monthly',NULL,1,420,ARRAY[22,52],'qualified');
 PERFORM t_lr.mk_profile('unified-year',15,'annual','chaitra',1,420,ARRAY[82],'qualified');
 PERFORM t_lr.mk_profile('unified-pair-a',10,'monthly',NULL,1,420,ARRAY[110,140],'qualified');
 PERFORM t_lr.mk_profile('unified-pair-b',25,'monthly',NULL,1,420,ARRAY[111,141],'qualified');
 FOREACH fixture IN ARRAY ARRAY['unified-month','unified-year','unified-pair-a'] LOOP
   id_arg:=t_lr.mk_rule(fixture,fixture,true,time '14:00',ARRAY[30,0],20,
                      CASE WHEN fixture='unified-pair-a' THEN 'unified-pair-b' END);
   UPDATE beta.proposal SET state='active' WHERE id=id_arg;
   p:=t_lr.cur(id_arg);
   path_arg:=CASE WHEN fixture='unified-pair-a' THEN 'paired' ELSE 'generic' END;
   before:=t_lr.planned(id_arg,path_arg);
   PERFORM beta.project_generic_lunar(p,true);
   PERFORM t_lr.chk('UC-equivalence-'||fixture,
      jsonb_array_length(before)>0 AND t_lr.result(id_arg)=before);
 END LOOP;

 p:=t_lr.civil('unified-civil','weekly',day+10,time '01:30',ARRAY[0,15],30);
 UPDATE beta.proposal SET state='active' WHERE id=p.id;
 p:=t_lr.cur(p.id);
 before:=t_lr.planned(p.id,'civil');
 PERFORM beta.project_candidates(p,true);
 PERFORM t_lr.chk('UC-equivalence-civil',jsonb_array_length(before)>0 AND t_lr.result(p.id)=before);

 INSERT INTO beta.lunar_reference(lunar_key,month_kind,civil_year,day,selection)
 VALUES('t-unified-legacy','ordinary',extract(year FROM day+170)::integer,day+170,'single');
 p:=t_lr.civil('unified-legacy','once',day+2,time '12:25',ARRAY[0,18],30);
 UPDATE beta.proposal SET state='active' WHERE id=p.id;
 INSERT INTO beta.lunar_schedule VALUES(p.id,'t-unified-legacy','ordinary',true,'instant','review');
 p:=t_lr.cur(p.id);
 before:=t_lr.planned(p.id,'legacy');
 PERFORM beta.project_lunar(p);
 PERFORM t_lr.chk('UC-equivalence-legacy',jsonb_array_length(before)=1 AND t_lr.result(p.id)=before);

 PERFORM t_lr.mk_profile('unified-unqualified',21,'monthly',NULL,1,420,ARRAY[90],'synthetic');
 id_arg:=t_lr.mk_rule('unified-unqualified','unified-unqualified',true,time '05:00',ARRAY[0],NULL);
 UPDATE beta.proposal SET state='active' WHERE id=id_arg;
 p:=t_lr.civil('unified-paused','daily',day+22,time '06:00',ARRAY[0],NULL);
 UPDATE beta.proposal SET state='paused' WHERE id=p.id;
 PERFORM t_lr.chk('UC-paused-withheld',NOT EXISTS(SELECT FROM beta.recurring_occurrence_plan(p.id)));
END $check$;
-- Synthetic scope is allowed to a superuser through PostgreSQL role membership.
-- Test the deployment boundary from the existing production-like session.
SET SESSION AUTHORIZATION t_lr_actor;
SELECT t_lr.chk('UC-unqualified-withheld',
 NOT beta.lunar_test_authority()
 AND NOT EXISTS(SELECT FROM beta.recurring_occurrence_plan(t_lr.fid('unified-unqualified'))));
RESET SESSION AUTHORIZATION;
ROLLBACK;
