-- EXPERIMENTAL / NOT EXECUTED. Unified native group: PRODUCTION-PATH counterparts of fixture-only writes of the other groups.
-- Run last of the rolled-back groups on the same fresh disposable candidate, as a superuser (psql -X -v ON_ERROR_STOP=1).
-- Replaces, where the real path is reachable: the bare ui_call insert (real ui_draft_v2 and ui_finish), the direct state UPDATE to
-- active (real journaled approval journal_decide), the direct project_candidates call (real worker roll_forward) and the direct
-- occurrence UPDATE that re-enables (real pause and resume through apply_rule_transition). No existing assertion is replaced.
-- Not reachable and therefore still fixtures: partner occurrences that conflict with a rule (a conflicting rule or partner cannot be
-- approved through the ordinary path and the rolling horizon cannot advance in a test), the offer expiry (15 real minutes) and the
-- injected last-member failure (injection is the purpose of that test).
--
-- @@BEGIN-GENERATED-HEADER
-- EXPECTED LABELS (5):
--   UD-prod-draft-reserves-the-preview-call-through-the-gateway
--   UD-prod-preview-acknowledgement-marks-the-call-received
--   UD-prod-journaled-approval-activates-and-projects-generation-one
--   UD-prod-resume-through-the-gateway-bumps-each-occurrence-generation-to-two
--   UD-prod-worker-roll-forward-keeps-the-review-and-its-withheld-start
-- EXPECTED REJECTIONS (label -> SQLSTATE; refusals returned as a status value are not rejections):
-- @@END-GENERATED-HEADER
\set ON_ERROR_STOP on

-- A. a civil rule drafted, acknowledged and approved only through the real gateway entry points.
BEGIN;
\ir _unified_prelude.sql
\ir _journey_fixtures.sql
SELECT (t_lr.ist_today()+30)::text AS day \gset
:gw
SELECT beta.acquire() AS gw_ok \gset
SELECT d.proposal AS np, d.ticket AS tk
 FROM beta.ui_draft_v2(9001,9002,850001,'T prod rule','weekly',:'day'::date,time '09:30',ARRAY[0],30) d \gset
:su
SELECT t_lr.chk('UD-prod-draft-reserves-the-preview-call-through-the-gateway',
 :'tk' ~ '^[0-9a-f-]{36}$'
 AND EXISTS(SELECT 1 FROM beta.ui_call c WHERE c.proposal=:'np'::uuid AND c.method='sendMessage' AND c.id=:'tk'::uuid)
 AND (SELECT state FROM beta.proposal WHERE id=:'np'::uuid)='pending');
:gw
SELECT t_u.finish_preview('pr-f',:'tk'::uuid,850011);
:su
SELECT t_lr.chk('UD-prod-preview-acknowledgement-marks-the-call-received',
 (SELECT val FROM t_lr.obs WHERE lbl='pr-f')='true'
 AND EXISTS(SELECT 1 FROM beta.ui_call c WHERE c.proposal=:'np'::uuid AND c.method='sendMessage' AND c.state='received'
   AND c.chat=9001 AND c.message=850011));
:gw
SELECT beta.journal_approval_binding(9001,9002,:'np'::uuid,850011,true)::text AS bind \gset
:su
\set op '00000000-0000-4c37-8000-000000000001'
:at
SELECT t_u.attest_raw(:'op'::uuid,'approval_consumption',:'bind');
:su
:gw
SELECT t_u.jdecide('pr-d',:'op'::uuid,:'np'::uuid,850011,true);
:su
SELECT t_lr.chk('UD-prod-journaled-approval-activates-and-projects-generation-one',
 (SELECT val FROM t_lr.obs WHERE lbl='pr-d')='active'
 AND (SELECT state FROM beta.proposal WHERE id=:'np'::uuid)='active'
 AND (SELECT outcome FROM beta.journal_operation WHERE operation=:'op'::uuid)='active'
 AND (SELECT count(*) FROM beta.occurrence o WHERE o.rule=:'np'::uuid AND o.enabled)>0
 AND (SELECT bool_and(o.generation=1) FROM beta.occurrence o WHERE o.rule=:'np'::uuid AND o.enabled));
ROLLBACK;

-- B. pause and resume through the real gateway transition: every re-enabled future occurrence starts a new enabling generation.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_active_rule('pg',10,time '10:00') AS rule \gset
:gw
SELECT beta.acquire() AS gw_ok \gset
SELECT out_revision AS pv_rev, out_generation AS pv_gen, out_conflicts AS pv_cf
 FROM beta.preview_rule_transition(9001,9002,:'rule'::uuid,'pause') \gset
SELECT t_u.apply_tr('pg1',9001,9002,:'rule'::uuid,'pause',860001,:pv_rev,:'pv_gen',:'pv_cf');
SELECT out_revision AS rv_rev, out_generation AS rv_gen, out_conflicts AS rv_cf
 FROM beta.preview_rule_transition(9001,9002,:'rule'::uuid,'resume') \gset
SELECT t_u.apply_tr('pg2',9001,9002,:'rule'::uuid,'resume',860002,:rv_rev,:'rv_gen',:'rv_cf');
:su
SELECT t_lr.chk('UD-prod-resume-through-the-gateway-bumps-each-occurrence-generation-to-two',
 (SELECT val FROM t_lr.obs WHERE lbl='pg2')='applied|-|active'
 AND EXISTS(SELECT 1 FROM beta.occurrence o WHERE o.rule=:'rule'::uuid AND o.starts>now() AND o.enabled)
 AND (SELECT bool_and(o.generation=2) FROM beta.occurrence o WHERE o.rule=:'rule'::uuid AND o.starts>now() AND o.enabled));
ROLLBACK;

-- C. the real worker projection repeats a withheld review: same review identity, the blocked start stays unwritten.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_civil_review('pw',20) AS review \gset
SELECT t_lr.fid('pw') AS rule \gset
SELECT count(*) AS occ0 FROM beta.occurrence WHERE rule=:'rule'::uuid \gset
SET SESSION AUTHORIZATION personal_worker;
SELECT beta.acquire() AS wk_ok \gset
SELECT beta.roll_forward();
:su
SELECT t_lr.chk('UD-prod-worker-roll-forward-keeps-the-review-and-its-withheld-start',
 (SELECT count(*) FROM beta.occurrence_review x WHERE x.rule=:'rule'::uuid)=1
 AND (SELECT x.id FROM beta.occurrence_review x WHERE x.rule=:'rule'::uuid)=:'review'::uuid
 AND (SELECT count(*) FROM beta.occurrence WHERE rule=:'rule'::uuid)=:occ0
 AND NOT EXISTS(SELECT 1 FROM beta.occurrence o JOIN beta.occurrence_review x ON x.rule=o.rule AND x.conflict_start=o.starts
   WHERE o.rule=:'rule'::uuid));
ROLLBACK;
