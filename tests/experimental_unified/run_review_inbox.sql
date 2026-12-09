-- Run after candidate equivalence, on the same empty disposable candidate.
\set ON_ERROR_STOP on
BEGIN;
DO $gate$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR NOT (SELECT rolsuper FROM pg_roles WHERE rolname=session_user)
    OR EXISTS(SELECT FROM beta.authority) OR EXISTS(SELECT FROM beta.proposal)
    OR to_regclass('beta.occurrence_review') IS NULL
 THEN RAISE EXCEPTION 'empty disposable unified candidate required'; END IF;
END $gate$;
\ir ../experimental_stage1/lunar_regression/sql/00_helpers.sql
DO $check$
DECLARE recurring beta.proposal; partner beta.proposal; pair uuid; day date:=t_lr.ist_today();
 blocked timestamptz; existing uuid;
BEGIN
 PERFORM t_lr.seed();
 UPDATE beta.authority SET enabled=true;
 PERFORM pg_advisory_xact_lock(18890421);

 recurring:=t_lr.civil('review-civil','weekly',day+15,time '09:30',ARRAY[0],30);
 UPDATE beta.proposal SET state='active' WHERE id=recurring.id;
 recurring:=t_lr.cur(recurring.id);
 partner:=t_lr.civil('review-civil-partner','once',day+15,time '09:40',ARRAY[0],30);
 blocked:=((day+15)+time '09:30') AT TIME ZONE 'Asia/Kolkata';
 PERFORM t_lr.put_occ(partner.id,blocked+interval '10 minutes',true,ARRAY[0]);
 PERFORM beta.project_candidates(recurring,true);
 SELECT id INTO existing FROM beta.occurrence_review WHERE rule=recurring.id AND conflict_start=blocked;
 PERFORM t_lr.chk('UR-civil-one-review-and-unaffected-occurrences',
   existing IS NOT NULL AND t_lr.occ_count(recurring.id)>1
   AND NOT EXISTS(SELECT FROM beta.occurrence WHERE rule=recurring.id AND starts=blocked)
   AND (SELECT state FROM beta.proposal WHERE id=recurring.id)='active'
   AND t_lr.slot_count(recurring.id)=t_lr.occ_count(recurring.id));
 PERFORM beta.project_candidates(recurring,true);
 PERFORM t_lr.chk('UR-civil-repeat-keeps-review-identity',
   (SELECT array_agg(id) FROM beta.occurrence_review WHERE rule=recurring.id)=ARRAY[existing]);

 PERFORM t_lr.mk_profile('review-pair-a',11,'monthly',NULL,1,420,ARRAY[180,210],'qualified');
 PERFORM t_lr.mk_profile('review-pair-b',26,'monthly',NULL,1,420,ARRAY[181,211],'qualified');
 pair:=t_lr.mk_rule('review-pair','review-pair-a',true,time '15:30',ARRAY[10],NULL,'review-pair-b');
 UPDATE beta.proposal SET state='active' WHERE id=pair;
 partner:=t_lr.civil('review-pair-partner','once',day+181,time '15:30',ARRAY[0],NULL);
 blocked:=((day+181)+time '15:30') AT TIME ZONE 'Asia/Kolkata';
 PERFORM t_lr.put_occ(partner.id,blocked,true,ARRAY[0]);
 PERFORM beta.project_generic_lunar(t_lr.cur(pair),true);
 PERFORM t_lr.chk('UR-paired-conflict-retains-entire-batch',
   (SELECT count(*)=1 AND min(jsonb_array_length(candidates))=4 AND bool_and(path='paired')
    FROM beta.occurrence_review WHERE rule=pair)
   AND t_lr.occ_count(pair)=0 AND t_lr.slot_count(pair)=0 AND t_lr.gen_count(pair,'conflict')=1);
 PERFORM beta.project_generic_lunar(t_lr.cur(pair),true);
 PERFORM t_lr.chk('UR-paired-repeat-keeps-one-batch',
   (SELECT count(*) FROM beta.occurrence_review WHERE rule=pair)=1 AND t_lr.occ_count(pair)=0);
END $check$;
SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.acquire() AS owns_gateway \gset
SELECT review_id AS first_review, notice_ticket AS first_ticket
 FROM beta.reserve_occurrence_review_notice(9001,9002) \gset
SELECT review_id AS second_review FROM beta.reserve_occurrence_review_notice(9001,9002) \gset
SELECT count(*) AS repeat_count FROM beta.reserve_occurrence_review_notice(9001,9002) \gset
SELECT beta.finish_occurrence_review_notice(9001,9002,:'first_ticket',839101) AS acknowledged \gset
SELECT beta.finish_occurrence_review_notice(9001,9002,:'first_ticket',839102) AS changed \gset
RESET SESSION AUTHORIZATION;
DO $$ BEGIN
 PERFORM t_lr.chk('UR-notice-worker-cannot-reserve',NOT has_function_privilege('personal_worker',
   'beta.reserve_occurrence_review_notice(bigint,bigint)','EXECUTE'));
END $$;
SELECT t_lr.chk('UR-notice-reserve-once-even-without-ack',
 :'owns_gateway'='t' AND :'first_review'<>:'second_review' AND :'repeat_count'='0');
SELECT t_lr.chk('UR-notice-receipt-remains-bound-to-original-message',
 :'acknowledged'='t' AND :'changed'='f' AND EXISTS(
   SELECT FROM beta.occurrence_review_notice WHERE review=:'first_review' AND chat=9001 AND message=839101));
UPDATE beta.proposal SET revision=revision+1 WHERE id=t_lr.fid('review-civil');
UPDATE beta.projection_conflict SET revision=revision+1 WHERE rule=t_lr.fid('review-civil');
SET SESSION AUTHORIZATION personal_gateway;
SELECT count(*) AS refreshed_notice FROM beta.reserve_occurrence_review_notice(9001,9002) \gset
RESET SESSION AUTHORIZATION;
SELECT t_lr.chk('UR-notice-schedule-revision-does-not-repeat-push',
 :'refreshed_notice'='0' AND
 (SELECT count(*) FROM beta.occurrence_review WHERE rule=t_lr.fid('review-civil'))=2);
ROLLBACK;
