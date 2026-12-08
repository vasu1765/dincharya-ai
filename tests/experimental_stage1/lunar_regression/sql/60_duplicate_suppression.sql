-- EXPERIMENTAL / NOT EXECUTED. Stage 1 lunar regression: DUPLICATE SUPPRESSION (native SQL).
-- LAYER: SQL. Re-running the same lunar projection must not create a second occurrence, slot or binding. Three
-- independent suppressors exist and are each exercised:
--   1. the projector skips any forecast identity already bound in beta.lunar_generic_occurrence (PK (rule, identity);
--      0012:190-215 single path, 0015:153-215 paired path) - so a disabled occurrence is never re-created either;
--   2. beta.materialize_candidate (0011:130-148) INSERT ... ON CONFLICT (rule, starts) DO NOTHING;
--   3. storage constraints: occurrence UNIQUE (rule, starts), slot UNIQUE (occurrence, minutes), and the PK above.
-- The 'rolling' runs below are the worker's re-projection (beta.roll_forward calls project_generic_lunar(p, true)); the
-- 'strict' runs are the owner-approval path (beta.decide -> beta.project). Profiles are 'qualified'. Scenarios are
-- rolled back. Concurrency (two sessions projecting at once) is covered by the existing native
-- tests/lunar_verify.sql and lunar_members_concurrent.sql and is not repeated here.
--
-- @@BEGIN-GENERATED-HEADER
-- EXPECTED LABELS (12):
--   DS-01-first-run-wrote-one-occurrence-per-forecast-with-its-reminders-and-bindings
--   DS-02-second-strict-run-changed-nothing
--   DS-03-repeated-rolling-runs-changed-nothing
--   DS-04-disabled-occurrence-is-not-recreated-by-a-rolling-rerun
--   DS-05-duplicate-identity-binding-rejected-23505
--   DS-06-duplicate-rule-and-start-occurrence-rejected-23505
--   DS-07-duplicate-reminder-slot-rejected-23505
--   DS-08-rejected-duplicates-changed-nothing
--   DS-09-paired-first-run-wrote-every-forecast-of-both-members-once
--   DS-10-paired-second-strict-run-changed-nothing
--   DS-11-paired-repeated-rolling-runs-changed-nothing
--   DS-12-materializing-the-same-candidate-three-times-writes-one-occurrence-and-two-reminders
-- EXPECTED REJECTIONS (label -> SQLSTATE):
--   DS-05-duplicate-identity-binding-rejected-23505 -> 23505
--   DS-06-duplicate-rule-and-start-occurrence-rejected-23505 -> 23505
--   DS-07-duplicate-reminder-slot-rejected-23505 -> 23505
-- @@END-GENERATED-HEADER

-- D1 single-profile automatic rule.
DO $scn$
DECLARE rid uuid; d1 text; first_id bigint; occ_id bigint;
BEGIN BEGIN
 PERFORM t_lr.mk_profile('DS-a',14,'monthly',NULL,1,420,ARRAY[200,230],'qualified');
 rid:=t_lr.mk_rule('DS-A','DS-a',true,time '16:01',ARRAY[0,10],NULL);
 PERFORM beta.project_generic_lunar(t_lr.prop('DS-A'),false);
 d1:=t_lr.rule_digest(rid);
 PERFORM t_lr.chk('DS-01-first-run-wrote-one-occurrence-per-forecast-with-its-reminders-and-bindings',
   t_lr.occ_count(rid)=2 AND t_lr.slot_count(rid)=4 AND t_lr.gen_count(rid,'materialized')=2);
 PERFORM beta.project_generic_lunar(t_lr.prop('DS-A'),false);
 PERFORM t_lr.chk('DS-02-second-strict-run-changed-nothing',t_lr.rule_digest(rid)=d1);
 PERFORM beta.project_generic_lunar(t_lr.prop('DS-A'),true);
 PERFORM beta.project_generic_lunar(t_lr.prop('DS-A'),true);
 PERFORM t_lr.chk('DS-03-repeated-rolling-runs-changed-nothing',t_lr.rule_digest(rid)=d1);
 SELECT o.id INTO STRICT first_id FROM beta.occurrence o WHERE o.rule=rid ORDER BY o.starts LIMIT 1;
 UPDATE beta.occurrence SET enabled=false WHERE id=first_id;
 PERFORM beta.project_generic_lunar(t_lr.prop('DS-A'),true);
 PERFORM t_lr.chk('DS-04-disabled-occurrence-is-not-recreated-by-a-rolling-rerun',
   t_lr.occ_count(rid)=2 AND t_lr.enabled_count(rid)=1 AND t_lr.gen_count(rid,'materialized')=2);
 PERFORM t_lr.chk_sqlstate('DS-05-duplicate-identity-binding-rejected-23505','23505',
   format('INSERT INTO beta.lunar_generic_occurrence(rule,profile,identity,occurrence,disposition) '
     || 'SELECT g.rule,g.profile,g.identity,NULL,%L FROM beta.lunar_generic_occurrence g WHERE g.rule=%L::uuid LIMIT 1',
     'conflict',rid));
 PERFORM t_lr.chk_sqlstate('DS-06-duplicate-rule-and-start-occurrence-rejected-23505','23505',
   format('INSERT INTO beta.occurrence(rule,starts) SELECT o.rule,o.starts FROM beta.occurrence o WHERE o.id=%s',first_id));
 SELECT s.occurrence INTO STRICT occ_id FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence
   WHERE o.rule=rid ORDER BY s.id LIMIT 1;
 PERFORM t_lr.chk_sqlstate('DS-07-duplicate-reminder-slot-rejected-23505','23505',
   format('INSERT INTO beta.slot(occurrence,minutes,due) SELECT s.occurrence,s.minutes,s.due FROM beta.slot s '
     || 'WHERE s.occurrence=%s ORDER BY s.id LIMIT 1',occ_id));
 PERFORM t_lr.chk('DS-08-rejected-duplicates-changed-nothing',t_lr.occ_count(rid)=2 AND t_lr.slot_count(rid)=4
   AND t_lr.gen_count(rid)=2);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- D2 paired automatic rule: both members, all forecasts, then reruns.
DO $scn$
DECLARE rid uuid; d1 text;
BEGIN BEGIN
 PERFORM t_lr.mk_profile('DS-b1',11,'monthly',NULL,1,420,ARRAY[210,240],'qualified');
 PERFORM t_lr.mk_profile('DS-b2',26,'monthly',NULL,1,420,ARRAY[211,241],'qualified');
 rid:=t_lr.mk_rule('DS-B','DS-b1',true,time '16:11',ARRAY[0],NULL,'DS-b2');
 PERFORM beta.project_generic_lunar(t_lr.prop('DS-B'),false);
 d1:=t_lr.rule_digest(rid);
 PERFORM t_lr.chk('DS-09-paired-first-run-wrote-every-forecast-of-both-members-once',
   t_lr.occ_count(rid)=4 AND t_lr.gen_count(rid,'materialized')=4 AND t_lr.slot_count(rid)=4);
 PERFORM beta.project_generic_lunar(t_lr.prop('DS-B'),false);
 PERFORM t_lr.chk('DS-10-paired-second-strict-run-changed-nothing',t_lr.rule_digest(rid)=d1);
 PERFORM beta.project_generic_lunar(t_lr.prop('DS-B'),true);
 PERFORM beta.project_generic_lunar(t_lr.prop('DS-B'),true);
 PERFORM t_lr.chk('DS-11-paired-repeated-rolling-runs-changed-nothing',t_lr.rule_digest(rid)=d1);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- D3 the shared writer: the same candidate twice is one occurrence and one set of reminders.
DO $scn$
DECLARE p beta.proposal; ts timestamptz;
BEGIN BEGIN
 p:=t_lr.civil('DS-C','once',t_lr.ist_today()+90,time '16:21',ARRAY[0,10],NULL);
 ts:=((t_lr.ist_today()+90)+time '16:21') AT TIME ZONE 'Asia/Kolkata';
 PERFORM beta.materialize_candidate(p,ts,false);
 PERFORM beta.materialize_candidate(p,ts,false);
 PERFORM beta.materialize_candidate(p,ts,true);
 PERFORM t_lr.chk('DS-12-materializing-the-same-candidate-three-times-writes-one-occurrence-and-two-reminders',
   t_lr.occ_count(p.id)=1 AND t_lr.slot_count(p.id)=2);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;
