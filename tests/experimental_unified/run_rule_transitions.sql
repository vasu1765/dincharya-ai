-- EXPERIMENTAL / NOT EXECUTED. Unified native group: pause and resume bound to the CURRENT rule revision and enabling generation,
-- and supported civil modification with source self-exclusion (e0035_06).
-- Run after run_occurrence_recovery.sql on the same fresh disposable candidate, as a superuser.
-- Real entry points: beta.preview_rule_transition, beta.apply_rule_transition, beta.rule_transition_replay (gateway session),
-- beta.civil_enumerate (third definition), beta.source_occurrence_ids, beta.modification_unsupported.
-- Every scenario is its own transaction that ends in ROLLBACK. Fixture-only writes: partner/stranger occurrences (t_lr.put_occ) and
-- direct occurrence UPDATEs that change the world after a preview (disable, disable then re-enable).
--
-- @@BEGIN-GENERATED-HEADER
-- EXPECTED LABELS (40):
--   UT-pause-preview-is-ok-and-binds-the-revision-and-enabling-generation
--   UT-pause-applies-against-the-reviewed-revision
--   UT-pause-disables-every-future-occurrence-and-cancels-pending-reminders
--   UT-pause-replay-returns-the-stored-state
--   UT-resume-preview-is-ok-with-no-conflict
--   UT-resume-applies-the-reviewed-revision
--   UT-resume-re-enables-every-future-occurrence
--   UT-pause-with-an-old-revision-needs-a-fresh-review
--   UT-fresh-review-writes-nothing
--   UT-pause-after-a-generation-change-needs-a-fresh-review
--   UT-generation-fresh-review-writes-nothing
--   UT-resume-preview-into-a-conflict-is-refused
--   UT-resume-into-a-conflict-stays-refused
--   UT-resume-refusal-writes-nothing-and-the-rule-stays-paused
--   UT-resume-with-a-changed-conflict-set-needs-a-fresh-review
--   UT-conflict-fresh-review-writes-nothing
--   UT-apply-with-an-incomplete-review-is-rejected-P2113
--   UT-apply-by-a-foreign-owner-is-rejected-P0002
--   UT-apply-to-an-unknown-rule-is-rejected-P2105
--   UT-apply-of-an-unsupported-action-is-refused
--   UT-resume-of-an-active-rule-is-refused-wrong-state
--   UT-preview-of-an-unknown-rule-is-refused
--   UT-preview-by-a-foreign-owner-is-rejected-42501
--   UT-preview-by-a-non-gateway-session-is-rejected-42501
--   UT-apply-by-a-non-gateway-session-is-rejected-42501
--   UT-replay-of-an-unknown-request-returns-no-row
--   UT-replay-by-a-foreign-owner-returns-no-row
--   UT-replay-by-a-non-gateway-session-is-rejected-42501
--   UT-refused-transitions-wrote-nothing
--   UT-resume-preview-of-a-lunar-rule-is-fenced
--   UT-resume-of-a-lunar-rule-is-fenced
--   UT-modify-stranger-occurrence-stays-a-real-conflict
--   UT-modify-source-occurrence-is-excluded-by-its-real-identity
--   UT-modify-source-only-overlap-is-not-a-conflict
--   UT-modify-without-a-source-claim-the-source-occurrence-conflicts
--   UT-modify-exclusion-is-only-the-enabled-future-source-rows
--   UT-modify-classification-reports-supported-lunar-self-and-unknown-sources
--   UT-modify-self-replacement-is-rejected-22023
--   UT-modify-unknown-source-is-rejected-22023
--   UT-modify-lunar-source-is-rejected-22023
-- EXPECTED REJECTIONS (label -> SQLSTATE; refusals returned as a status value are not rejections):
--   UT-apply-with-an-incomplete-review-is-rejected-P2113 -> P2113
--   UT-apply-by-a-foreign-owner-is-rejected-P0002 -> P0002
--   UT-apply-to-an-unknown-rule-is-rejected-P2105 -> P2105
--   UT-preview-by-a-foreign-owner-is-rejected-42501 -> 42501
--   UT-preview-by-a-non-gateway-session-is-rejected-42501 -> 42501
--   UT-apply-by-a-non-gateway-session-is-rejected-42501 -> 42501
--   UT-replay-by-a-non-gateway-session-is-rejected-42501 -> 42501
--   UT-modify-self-replacement-is-rejected-22023 -> 22023
--   UT-modify-unknown-source-is-rejected-22023 -> 22023
--   UT-modify-lunar-source-is-rejected-22023 -> 22023
-- @@END-GENERATED-HEADER
\set ON_ERROR_STOP on

-- A. pause, replay, resume, and a stale review of the old revision.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_active_rule('tp',10,time '10:00') AS rule \gset
:gw
SELECT beta.acquire() AS gw_ok \gset
SELECT out_status AS pv_status, out_revision AS pv_rev, out_generation AS pv_gen, out_conflicts AS pv_cf,
 out_conflict_count AS pv_n FROM beta.preview_rule_transition(9001,9002,:'rule'::uuid,'pause') \gset
:su
SELECT t_lr.chk('UT-pause-preview-is-ok-and-binds-the-revision-and-enabling-generation',
 :'pv_status'='ok' AND :'pv_rev'='1' AND :'pv_gen' ~ '^[0-9a-f]{64}$' AND :'pv_n'='0');
:gw
SELECT t_u.apply_tr('ap1',9001,9002,:'rule'::uuid,'pause',920001,:pv_rev,:'pv_gen',:'pv_cf');
SELECT t_u.replay_tr('rp1',9001,9002,:'rule'::uuid,'pause',920001);
:su
SELECT t_lr.expect_val('UT-pause-applies-against-the-reviewed-revision','ap1','applied|-|paused');
SELECT t_lr.chk('UT-pause-disables-every-future-occurrence-and-cancels-pending-reminders',
 (SELECT state||':'||revision FROM beta.proposal WHERE id=:'rule'::uuid)='paused:2'
 AND NOT EXISTS(SELECT 1 FROM beta.occurrence o WHERE o.rule=:'rule'::uuid AND o.starts>now() AND o.enabled)
 AND NOT EXISTS(SELECT 1 FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence
   WHERE o.rule=:'rule'::uuid AND s.state='pending'));
SELECT t_lr.expect_val('UT-pause-replay-returns-the-stored-state','rp1','paused');
:gw
SELECT out_status AS rv_status, out_revision AS rv_rev, out_generation AS rv_gen, out_conflicts AS rv_cf,
 out_conflict_count AS rv_n FROM beta.preview_rule_transition(9001,9002,:'rule'::uuid,'resume') \gset
:su
SELECT t_lr.chk('UT-resume-preview-is-ok-with-no-conflict',
 :'rv_status'='ok' AND :'rv_rev'='2' AND :'rv_n'='0');
:gw
SELECT t_u.apply_tr('ap2',9001,9002,:'rule'::uuid,'resume',920002,:rv_rev,:'rv_gen',:'rv_cf');
:su
SELECT t_lr.expect_val('UT-resume-applies-the-reviewed-revision','ap2','applied|-|active');
SELECT t_lr.chk('UT-resume-re-enables-every-future-occurrence',
 (SELECT state||':'||revision FROM beta.proposal WHERE id=:'rule'::uuid)='active:3'
 AND EXISTS(SELECT 1 FROM beta.occurrence o WHERE o.rule=:'rule'::uuid AND o.starts>now() AND o.enabled)
 AND NOT EXISTS(SELECT 1 FROM beta.occurrence o WHERE o.rule=:'rule'::uuid AND o.starts>now() AND NOT o.enabled));
SELECT t_lr.state_digest() AS sd0 \gset
:gw
SELECT t_u.apply_tr('ap3',9001,9002,:'rule'::uuid,'pause',920003,:pv_rev,:'pv_gen',:'pv_cf');
:su
SELECT t_lr.expect_val('UT-pause-with-an-old-revision-needs-a-fresh-review','ap3','fresh_review|rule_revision_changed|active');
SELECT t_lr.chk('UT-fresh-review-writes-nothing',
 t_lr.state_digest()=:'sd0' AND (SELECT count(*) FROM beta.change_review)=2);
ROLLBACK;

-- B. the enabling generation of a future occurrence changed after the preview.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_active_rule('tg',10,time '10:00') AS rule \gset
:gw
SELECT beta.acquire() AS gw_ok \gset
SELECT out_revision AS pv_rev, out_generation AS pv_gen, out_conflicts AS pv_cf
 FROM beta.preview_rule_transition(9001,9002,:'rule'::uuid,'pause') \gset
:su
SELECT o.id AS first_occ FROM beta.occurrence o WHERE o.rule=:'rule'::uuid AND o.starts>now() ORDER BY o.starts LIMIT 1 \gset
UPDATE beta.occurrence SET enabled=false WHERE id=:first_occ;
UPDATE beta.occurrence SET enabled=true WHERE id=:first_occ;
SELECT t_lr.state_digest() AS sd0 \gset
:gw
SELECT t_u.apply_tr('gen1',9001,9002,:'rule'::uuid,'pause',920004,:pv_rev,:'pv_gen',:'pv_cf');
:su
SELECT t_lr.expect_val('UT-pause-after-a-generation-change-needs-a-fresh-review','gen1','fresh_review|enabling_generation_changed|active');
SELECT t_lr.chk('UT-generation-fresh-review-writes-nothing',
 t_lr.state_digest()=:'sd0' AND (SELECT count(*) FROM beta.change_review)=0);
ROLLBACK;

-- C. resume into a conflict is refused (there is no override route for resume).
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_active_rule('tc',10,time '10:00') AS rule \gset
:gw
SELECT beta.acquire() AS gw_ok \gset
SELECT out_revision AS pv_rev, out_generation AS pv_gen, out_conflicts AS pv_cf
 FROM beta.preview_rule_transition(9001,9002,:'rule'::uuid,'pause') \gset
SELECT t_u.apply_tr('c0',9001,9002,:'rule'::uuid,'pause',920005,:pv_rev,:'pv_gen',:'pv_cf');
:su
SELECT min(o.starts) AS first_start FROM beta.occurrence o WHERE o.rule=:'rule'::uuid AND o.starts>now() \gset
SELECT t_lr.civil('tc-x','once',t_lr.ist_today()+1,time '12:00',ARRAY[0],30);
SELECT t_lr.put_occ(t_lr.fid('tc-x'),:'first_start'::timestamptz,true,ARRAY[0]);
:gw
SELECT t_u.preview_tr('c1',9001,9002,:'rule'::uuid,'resume');
SELECT out_revision AS rv_rev, out_generation AS rv_gen, out_conflicts AS rv_cf
 FROM beta.preview_rule_transition(9001,9002,:'rule'::uuid,'resume') \gset
:su
SELECT t_lr.state_digest() AS sd0 \gset
:gw
SELECT t_u.apply_tr('c2',9001,9002,:'rule'::uuid,'resume',920006,:rv_rev,:'rv_gen',:'rv_cf');
:su
SELECT t_lr.expect_val('UT-resume-preview-into-a-conflict-is-refused','c1','refused|conflict|1');
SELECT t_lr.expect_val('UT-resume-into-a-conflict-stays-refused','c2','refused|conflict|paused');
SELECT t_lr.chk('UT-resume-refusal-writes-nothing-and-the-rule-stays-paused',
 t_lr.state_digest()=:'sd0' AND (SELECT state FROM beta.proposal WHERE id=:'rule'::uuid)='paused'
 AND NOT EXISTS(SELECT 1 FROM beta.occurrence o WHERE o.rule=:'rule'::uuid AND o.starts>now() AND o.enabled));
ROLLBACK;

-- D. the conflict set changed between the resume preview and the resume.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_active_rule('td',10,time '10:00') AS rule \gset
:gw
SELECT beta.acquire() AS gw_ok \gset
SELECT out_revision AS pv_rev, out_generation AS pv_gen, out_conflicts AS pv_cf
 FROM beta.preview_rule_transition(9001,9002,:'rule'::uuid,'pause') \gset
SELECT t_u.apply_tr('d0',9001,9002,:'rule'::uuid,'pause',920007,:pv_rev,:'pv_gen',:'pv_cf');
SELECT out_revision AS rv_rev, out_generation AS rv_gen, out_conflicts AS rv_cf
 FROM beta.preview_rule_transition(9001,9002,:'rule'::uuid,'resume') \gset
:su
SELECT min(o.starts) AS first_start FROM beta.occurrence o WHERE o.rule=:'rule'::uuid AND o.starts>now() \gset
SELECT t_lr.civil('td-x','once',t_lr.ist_today()+1,time '12:00',ARRAY[0],30);
SELECT t_lr.put_occ(t_lr.fid('td-x'),:'first_start'::timestamptz,true,ARRAY[0]);
SELECT t_lr.state_digest() AS sd0 \gset
:gw
SELECT t_u.apply_tr('d1',9001,9002,:'rule'::uuid,'resume',920008,:rv_rev,:'rv_gen',:'rv_cf');
:su
SELECT t_lr.expect_val('UT-resume-with-a-changed-conflict-set-needs-a-fresh-review','d1','fresh_review|conflict_set_changed|paused');
SELECT t_lr.chk('UT-conflict-fresh-review-writes-nothing', t_lr.state_digest()=:'sd0');
ROLLBACK;

-- E. refusals and rejections of the transition entry points.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_active_rule('te',10,time '10:00') AS rule \gset
:gw
SELECT beta.acquire() AS gw_ok \gset
SELECT t_u.apply_tr('e1',9001,9002,:'rule'::uuid,'pause',920010,1,NULL,'x');
SELECT t_u.apply_tr('e2',9003,9002,:'rule'::uuid,'pause',920011,1,'x','x');
SELECT t_u.apply_tr('e3',9001,9002,gen_random_uuid(),'pause',920012,1,'x','x');
SELECT t_u.apply_tr('e4',9001,9002,:'rule'::uuid,'cancel',920013,1,'x','x');
SELECT t_u.apply_tr('e5',9001,9002,:'rule'::uuid,'resume',920014,1,'x','x');
SELECT t_u.preview_tr('e6',9001,9002,gen_random_uuid(),'pause');
SELECT t_u.preview_tr('e7',9003,9002,:'rule'::uuid,'pause');
SELECT t_u.replay_tr('e10',9001,9002,:'rule'::uuid,'pause',920099);
SELECT t_u.replay_tr('e11',9003,9002,:'rule'::uuid,'pause',920099);
:su
SELECT t_u.preview_tr('e8',9001,9002,:'rule'::uuid,'pause');
SELECT t_u.apply_tr('e9',9001,9002,:'rule'::uuid,'pause',920015,1,'x','x');
SELECT t_u.replay_tr('e12',9001,9002,:'rule'::uuid,'pause',920099);
SELECT t_lr.expect('UT-apply-with-an-incomplete-review-is-rejected-P2113','e1','P2113','%incomplete transition review%');
SELECT t_lr.expect('UT-apply-by-a-foreign-owner-is-rejected-P0002','e2','P0002');
SELECT t_lr.expect('UT-apply-to-an-unknown-rule-is-rejected-P2105','e3','P2105','%rule unavailable%');
SELECT t_lr.expect_val('UT-apply-of-an-unsupported-action-is-refused','e4','refused|unsupported_action|active');
SELECT t_lr.expect_val('UT-resume-of-an-active-rule-is-refused-wrong-state','e5','refused|wrong_state|active');
SELECT t_lr.expect_val('UT-preview-of-an-unknown-rule-is-refused','e6','refused|unknown_rule|0');
SELECT t_lr.expect('UT-preview-by-a-foreign-owner-is-rejected-42501','e7','42501','%owner authority unavailable%');
SELECT t_lr.expect('UT-preview-by-a-non-gateway-session-is-rejected-42501','e8','42501','%gateway fenced%');
SELECT t_lr.expect('UT-apply-by-a-non-gateway-session-is-rejected-42501','e9','42501','%gateway fenced%');
SELECT t_lr.expect_val('UT-replay-of-an-unknown-request-returns-no-row','e10','norow');
SELECT t_lr.expect_val('UT-replay-by-a-foreign-owner-returns-no-row','e11','norow');
SELECT t_lr.expect('UT-replay-by-a-non-gateway-session-is-rejected-42501','e12','42501','%gateway fenced%');
SELECT t_lr.chk('UT-refused-transitions-wrote-nothing',
 (SELECT state||':'||revision FROM beta.proposal WHERE id=:'rule'::uuid)='active:1'
 AND NOT EXISTS(SELECT 1 FROM beta.change_review));
ROLLBACK;

-- F. a paused lunar rule never resumes through this entry point.
BEGIN;
\ir _unified_prelude.sql
SELECT t_lr.mk_profile('tl-p',12,'monthly',NULL,1,420,ARRAY[40,70],'qualified');
SELECT t_lr.mk_rule('tl','tl-p',true,time '11:00',ARRAY[0],NULL) AS rule \gset
UPDATE beta.proposal SET state='paused' WHERE id=:'rule'::uuid;
:gw
SELECT beta.acquire() AS gw_ok \gset
SELECT t_u.preview_tr('l1',9001,9002,:'rule'::uuid,'resume');
SELECT t_u.apply_tr('l2',9001,9002,:'rule'::uuid,'resume',920016,1,'x','x');
:su
SELECT t_lr.expect_val('UT-resume-preview-of-a-lunar-rule-is-fenced','l1','refused|lunar_resume_fenced|0');
SELECT t_lr.expect_val('UT-resume-of-a-lunar-rule-is-fenced','l2','refused|lunar_resume_fenced|paused');
ROLLBACK;

-- G. supported civil modification: the source is excluded by REAL occurrence identity; a stranger stays a conflict.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_active_rule('ms',20,time '10:00') AS src \gset
SELECT t_lr.civil('mn','weekly',t_lr.ist_today()+20,time '10:15',ARRAY[15],30);
SELECT t_u.add_partner('ms','mx',time '10:40');
SELECT t_lr.mk_profile('ml-p',12,'monthly',NULL,1,420,ARRAY[40,70],'qualified');
SELECT t_lr.mk_rule('ml','ml-p',true,time '11:00',ARRAY[0],NULL);
SELECT t_lr.chk('UT-modify-stranger-occurrence-stays-a-real-conflict',
 (SELECT e.conflict_with FROM beta.civil_enumerate(t_lr.cur(t_lr.fid('mn')),t_lr.fid('ms'),now()) e
   WHERE e.cand_day=t_lr.ist_today()+20)
 =ARRAY[(SELECT o.id FROM beta.occurrence o WHERE o.rule=t_lr.fid('mx'))]);
SELECT t_lr.chk('UT-modify-source-occurrence-is-excluded-by-its-real-identity',
 (SELECT e.cand_self_excluded FROM beta.civil_enumerate(t_lr.cur(t_lr.fid('mn')),t_lr.fid('ms'),now()) e
   WHERE e.cand_day=t_lr.ist_today()+20)
 =ARRAY[(SELECT o.id FROM beta.occurrence o WHERE o.rule=t_lr.fid('ms')
   AND o.starts=((t_lr.ist_today()+20)+time '10:00') AT TIME ZONE 'Asia/Kolkata')]);
SELECT t_lr.chk('UT-modify-source-only-overlap-is-not-a-conflict',
 (SELECT e.conflict_with FROM beta.civil_enumerate(t_lr.cur(t_lr.fid('mn')),t_lr.fid('ms'),now()) e
   WHERE e.cand_day=t_lr.ist_today()+27)='{}'::bigint[]
 AND (SELECT e.cand_self_excluded FROM beta.civil_enumerate(t_lr.cur(t_lr.fid('mn')),t_lr.fid('ms'),now()) e
   WHERE e.cand_day=t_lr.ist_today()+27)
 =ARRAY[(SELECT o.id FROM beta.occurrence o WHERE o.rule=t_lr.fid('ms')
   AND o.starts=((t_lr.ist_today()+27)+time '10:00') AT TIME ZONE 'Asia/Kolkata')]);
SELECT t_lr.chk('UT-modify-without-a-source-claim-the-source-occurrence-conflicts',
 (SELECT e.conflict_with FROM beta.civil_enumerate(t_lr.cur(t_lr.fid('mn')),NULL,now()) e
   WHERE e.cand_day=t_lr.ist_today()+27)
 =ARRAY[(SELECT o.id FROM beta.occurrence o WHERE o.rule=t_lr.fid('ms')
   AND o.starts=((t_lr.ist_today()+27)+time '10:00') AT TIME ZONE 'Asia/Kolkata')]);
SELECT o.id AS wk1 FROM beta.occurrence o WHERE o.rule=t_lr.fid('ms')
 AND o.starts=((t_lr.ist_today()+20)+time '10:00') AT TIME ZONE 'Asia/Kolkata' \gset
UPDATE beta.occurrence SET enabled=false WHERE id=:wk1;
SELECT t_lr.chk('UT-modify-exclusion-is-only-the-enabled-future-source-rows',
 beta.source_occurrence_ids(t_lr.fid('ms'),now())
 =ARRAY(SELECT o.id FROM beta.occurrence o WHERE o.rule=t_lr.fid('ms') AND o.enabled AND o.starts>now() ORDER BY o.id)
 AND NOT (:wk1=ANY(beta.source_occurrence_ids(t_lr.fid('ms'),now())))
 AND NOT ((SELECT o.id FROM beta.occurrence o WHERE o.rule=t_lr.fid('mx'))=ANY(beta.source_occurrence_ids(t_lr.fid('ms'),now()))));
SELECT t_lr.chk('UT-modify-classification-reports-supported-lunar-self-and-unknown-sources',
 beta.modification_unsupported(t_lr.fid('ms'),t_lr.fid('mn'),(SELECT epoch FROM beta.proposal WHERE id=t_lr.fid('mn'))) IS NULL
 AND beta.modification_unsupported(t_lr.fid('ml'),t_lr.fid('mn'),(SELECT epoch FROM beta.proposal WHERE id=t_lr.fid('mn')))='lunar_unsupported'
 AND beta.modification_unsupported(t_lr.fid('mn'),t_lr.fid('mn'),(SELECT epoch FROM beta.proposal WHERE id=t_lr.fid('mn')))='self_reference'
 AND beta.modification_unsupported(gen_random_uuid(),t_lr.fid('mn'),(SELECT epoch FROM beta.proposal WHERE id=t_lr.fid('mn')))='unknown_source');
SELECT t_lr.chk_sqlstate('UT-modify-self-replacement-is-rejected-22023','22023',
 format('SELECT count(*) FROM beta.civil_enumerate(t_lr.cur(%L::uuid),%L::uuid,now())',t_lr.fid('mn'),t_lr.fid('mn')));
SELECT t_lr.chk_sqlstate('UT-modify-unknown-source-is-rejected-22023','22023',
 format('SELECT count(*) FROM beta.civil_enumerate(t_lr.cur(%L::uuid),%L::uuid,now())',t_lr.fid('mn'),gen_random_uuid()));
SELECT t_lr.chk_sqlstate('UT-modify-lunar-source-is-rejected-22023','22023',
 format('SELECT count(*) FROM beta.civil_enumerate(t_lr.cur(%L::uuid),%L::uuid,now())',t_lr.fid('mn'),t_lr.fid('ml')));
ROLLBACK;
