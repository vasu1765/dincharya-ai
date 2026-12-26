-- EXPERIMENTAL / NOT EXECUTED. Unified native group: remediation cycle 2 (B1 event-bound accepting outcome, B2 held-batch
-- dismissal, B3 complete lunar skip markers, resume of a withheld start, N1 fail-closed resume, N2 integrity classification).
-- Requires e0035_00..09. Every scenario rolls back. Fixture damage (DISABLE TRIGGER inside the scenario) is synthetic and is the
-- only way to produce a damaged archive in place; it is undone by the ROLLBACK.
-- @@BEGIN-GENERATED-HEADER
-- EXPECTED LABELS (61):
--   UV-remediation-series-approval-is-valid-with-the-stage1-outcome
--   UV-remediation-approved-outcome-on-a-series-operation-is-journal-marker-missing
--   UV-remediation-damaged-series-pre-fence-evidence-records-violations
--   UV-remediation-damaged-series-fence-is-rejected-42501
--   UV-remediation-damaged-series-stays-unfenced
--   UV-remediation-paired-skip-writes-a-conflict-marker-for-every-identity
--   UV-remediation-skip-missing-one-of-four-markers-is-incomplete
--   UV-remediation-incomplete-skip-pre-fence-evidence-records-violations
--   UV-remediation-incomplete-skip-fence-is-rejected-42501
--   UV-remediation-clean-skip-archive-fences-and-validates-post-fence
--   UV-remediation-incomplete-skip-activation-is-rejected-42501
--   UD-dismissal-of-a-decidable-review-is-refused
--   UD-dismissal-from-another-message-is-rejected-42501
--   UD-dismissal-after-the-partner-cleared-is-dismissed
--   UD-dismissal-writes-no-decision-marker-or-occurrence
--   UD-dismissal-releases-the-sticky-halt
--   UD-dismissed-review-cannot-be-offered-or-dismissed-again
--   UD-dismissal-lets-the-cleared-batch-project-normally
--   UV-remediation-dismissal-evidence-is-valid-in-the-archive
--   UD-dismissal-after-a-member-passed-is-dismissed
--   UD-renewed-conflict-captures-a-new-review-round
--   UD-renewed-conflict-keeps-the-batch-held-without-a-new-marker
--   UD-renewed-conflict-gets-a-new-notice-and-offer
--   UD-renewed-round-reaches-a-terminal-skip-decision
--   UD-held-review-without-an-acknowledged-notice-has-no-notice-entry
--   UD-dismissal-without-a-received-message-is-rejected-42501
--   UD-dismissal-prompt-for-a-foreign-owner-is-rejected-P0002
--   UD-owner-retrieves-a-fresh-dismissal-prompt-for-the-held-review
--   UD-dismissal-from-the-fresh-prompt-is-dismissed
--   UD-prompted-dismissal-writes-no-decision-marker-or-occurrence
--   UD-dismissed-held-review-is-not-prompted-or-dismissed-again
--   UD-after-prompted-dismissal-the-remaining-batch-projects-normally
--   UV-remediation-dismissal-archive-is-clean-before-damage
--   UV-remediation-mismatched-dismissal-row-is-a-receipt-mismatch
--   UV-remediation-missing-dismissal-row-is-reported
--   UV-remediation-missing-dismissal-row-pre-fence-evidence-records-violations
--   UV-remediation-missing-dismissal-row-fence-is-rejected-42501
--   UV-remediation-clean-dismissal-archive-fences-and-validates-post-fence
--   UV-remediation-missing-dismissal-row-activation-is-rejected-42501
--   UT-remediation-resume-preview-counts-the-withheld-start
--   UT-remediation-resume-with-a-withheld-start-stays-refused
--   UT-remediation-withheld-resume-refusal-writes-nothing
--   UT-remediation-resume-after-an-approved-override-is-refused
--   UT-remediation-override-occurrence-stays-disabled-after-the-refused-resume
--   UD-remediation-unrelated-integrity-fault-is-rejected-23505
--   UD-remediation-unrelated-integrity-fault-writes-nothing
--   UV-remediation-wrong-event-dismissal-intent-is-reported
--   UV-remediation-wrong-event-dismissal-intent-pre-fence-evidence-records-violations
--   UV-remediation-wrong-event-dismissal-intent-fence-is-rejected-42501
--   UV-remediation-wrong-event-dismissal-intent-activation-fixture-fences-cleanly
--   UV-remediation-wrong-event-dismissal-intent-activation-is-rejected-42501
--   UV-remediation-missing-dismissal-table-is-reported
--   UV-remediation-missing-dismissal-table-pre-fence-evidence-records-violations
--   UV-remediation-missing-dismissal-table-fence-is-rejected-42501
--   UV-remediation-missing-dismissal-table-activation-fixture-fences-cleanly
--   UV-remediation-missing-dismissal-table-activation-is-rejected-42501
--   UV-remediation-incomplete-dismissal-row-is-reported
--   UV-remediation-incomplete-dismissal-row-pre-fence-evidence-records-violations
--   UV-remediation-incomplete-dismissal-row-fence-is-rejected-42501
--   UV-remediation-incomplete-dismissal-row-activation-fixture-fences-cleanly
--   UV-remediation-incomplete-dismissal-row-activation-is-rejected-42501
-- EXPECTED REJECTIONS:
--   UV-remediation-damaged-series-fence-is-rejected-42501 -> 42501
--   UV-remediation-incomplete-skip-fence-is-rejected-42501 -> 42501
--   UV-remediation-incomplete-skip-activation-is-rejected-42501 -> 42501
--   UD-dismissal-from-another-message-is-rejected-42501 -> 42501
--   UD-dismissal-without-a-received-message-is-rejected-42501 -> 42501
--   UD-dismissal-prompt-for-a-foreign-owner-is-rejected-P0002 -> P0002
--   UV-remediation-missing-dismissal-row-fence-is-rejected-42501 -> 42501
--   UV-remediation-missing-dismissal-row-activation-is-rejected-42501 -> 42501
--   UD-remediation-unrelated-integrity-fault-is-rejected-23505 -> 23505
--   UV-remediation-wrong-event-dismissal-intent-fence-is-rejected-42501 -> 42501
--   UV-remediation-wrong-event-dismissal-intent-activation-is-rejected-42501 -> 42501
--   UV-remediation-missing-dismissal-table-fence-is-rejected-42501 -> 42501
--   UV-remediation-missing-dismissal-table-activation-is-rejected-42501 -> 42501
--   UV-remediation-incomplete-dismissal-row-fence-is-rejected-42501 -> 42501
--   UV-remediation-incomplete-dismissal-row-activation-is-rejected-42501 -> 42501
-- @@END-GENERATED-HEADER
\set ON_ERROR_STOP on

-- A. B1: a Stage 1 series approval keeps its accepting outcome; an 'approved' marker on a NON occurrence_review operation is
--    journal_marker_missing, and the damaged state is rejected before fencing.
BEGIN;
\ir _unified_prelude.sql
\ir _remediation.sql
\ir _initial_lunar_fixture.sql
\set tag rem-series
\set kind monthly
\set day_offset 31
\set msg 770001
\set op 00000000-0000-4c37-8000-000000000001
\ir _initial_lunar_offer.sql
\ir _initial_lunar_decide.sql
SELECT t_lr.chk('UV-remediation-series-approval-is-valid-with-the-stage1-outcome',
 :'status'='active' AND (SELECT outcome FROM beta.journal_operation WHERE operation=:'op')='active'
 AND e0034_restore.accepting_outcomes()=ARRAY['active','replaced']
 AND (SELECT j.event FROM beta.journal_intent j WHERE j.operation=:'op')<>'occurrence_review'
 AND NOT EXISTS(SELECT FROM e0034_restore.violations('beta')));
ALTER TABLE beta.journal_operation DISABLE TRIGGER USER;
UPDATE beta.journal_operation SET outcome='approved' WHERE operation=:'op';
ALTER TABLE beta.journal_operation ENABLE TRIGGER USER;
SELECT t_lr.chk('UV-remediation-approved-outcome-on-a-series-operation-is-journal-marker-missing',
 EXISTS(SELECT FROM e0034_restore.violations('beta') v WHERE v.reason='journal_marker_missing'));
SELECT t_lr.chk('UV-remediation-damaged-series-pre-fence-evidence-records-violations',
 e0034_restore.record_validation('beta','pre_fence',repeat('a',64),'00000000-0000-4c37-8000-0000000000a1',current_database())>0);
SELECT t_lr.chk_sqlstate('UV-remediation-damaged-series-fence-is-rejected-42501','42501',
 'SELECT e0034_restore.fence_with_validation(''beta'',repeat(''a'',64),''00000000-0000-4c37-8000-0000000000a1'',current_database())',
 '%pre-fence authorization violations%');
SELECT t_lr.chk('UV-remediation-damaged-series-stays-unfenced',
 (SELECT enabled FROM beta.authority) AND NOT EXISTS(SELECT FROM beta.recovery_epoch_fence)
 AND NOT EXISTS(SELECT FROM e0034_restore.fence_validation));
ROLLBACK;

-- B. B3: a paired skip writes a permanent conflict marker for EVERY identity; one missing marker of four is a violation and
--    the archive is rejected before fencing.
BEGIN;
\ir _unified_prelude.sql
\ir _remediation.sql
SELECT t_u.mk_paired_review('rsk') AS review \gset
\set tag rsk
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c37-8000-000000000002'
\set req 870002
\set decision skip
\ir _decide.sql
SELECT t_lr.chk('UV-remediation-paired-skip-writes-a-conflict-marker-for-every-identity',
 (SELECT val FROM t_lr.obs WHERE lbl='dec-rsk') LIKE 'skipped|%'
 AND t_lr.gen_count(t_lr.fid('rsk'),'conflict')=4 AND t_lr.gen_count(t_lr.fid('rsk'))=4
 AND NOT EXISTS(SELECT FROM e0034_restore.violations('beta')));
ALTER TABLE beta.lunar_generic_occurrence DISABLE TRIGGER USER;
DELETE FROM beta.lunar_generic_occurrence g WHERE g.rule=t_lr.fid('rsk') AND g.identity=
 (SELECT c.e->'identity' FROM beta.occurrence_review r CROSS JOIN LATERAL jsonb_array_elements(r.candidates) c(e)
  WHERE r.id=:'review'::uuid ORDER BY c.e->>'start' DESC LIMIT 1);
ALTER TABLE beta.lunar_generic_occurrence ENABLE TRIGGER USER;
SELECT t_lr.chk('UV-remediation-skip-missing-one-of-four-markers-is-incomplete',
 t_lr.gen_count(t_lr.fid('rsk'))=3
 AND EXISTS(SELECT FROM e0034_restore.violations('beta') v WHERE v.reason='incomplete_skip_markers'));
SELECT t_lr.chk('UV-remediation-incomplete-skip-pre-fence-evidence-records-violations',
 e0034_restore.record_validation('beta','pre_fence',repeat('b',64),'00000000-0000-4c37-8000-0000000000b1',current_database())>0);
SELECT t_lr.chk_sqlstate('UV-remediation-incomplete-skip-fence-is-rejected-42501','42501',
 'SELECT e0034_restore.fence_with_validation(''beta'',repeat(''b'',64),''00000000-0000-4c37-8000-0000000000b1'',current_database())',
 '%pre-fence authorization violations%');
ROLLBACK;

-- C. B3 at activation: a clean paired skip fences and validates post-fence; a marker lost afterwards is rejected by the
--    activation guard.
BEGIN;
\ir _unified_prelude.sql
\ir _remediation.sql
SELECT t_u.mk_paired_review('rsa') AS review \gset
\set tag rsa
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c37-8000-000000000003'
\set req 870003
\set decision skip
\ir _decide.sql
SELECT e0034_restore.record_validation('beta','pre_fence',repeat('c',64),'00000000-0000-4c37-8000-0000000000c1',
 current_database()) AS pre_count \gset
SELECT e0034_restore.fence_with_validation('beta',repeat('c',64),'00000000-0000-4c37-8000-0000000000c1',current_database());
SELECT e0034_restore.record_validation('beta','post_fence',repeat('c',64),'00000000-0000-4c37-8000-0000000000c1',
 current_database()) AS post_count \gset
SELECT t_lr.chk('UV-remediation-clean-skip-archive-fences-and-validates-post-fence',
 :pre_count=0 AND :post_count=0 AND NOT (SELECT enabled FROM beta.authority) AND t_lr.gen_count(t_lr.fid('rsa'),'conflict')=4);
ALTER TABLE beta.lunar_generic_occurrence DISABLE TRIGGER USER;
DELETE FROM beta.lunar_generic_occurrence g WHERE g.rule=t_lr.fid('rsa') AND g.identity=
 (SELECT c.e->'identity' FROM beta.occurrence_review r CROSS JOIN LATERAL jsonb_array_elements(r.candidates) c(e)
  WHERE r.id=:'review'::uuid ORDER BY c.e->>'start' LIMIT 1);
ALTER TABLE beta.lunar_generic_occurrence ENABLE TRIGGER USER;
SELECT t_lr.chk_sqlstate('UV-remediation-incomplete-skip-activation-is-rejected-42501','42501',
 'SELECT e0034_restore.activation_guard(''beta'')','%layout or authorization validation failed%');
ROLLBACK;

-- D. B2, cleared partner: the held paired review becomes undecidable (no_conflict). The owner dismisses it from the delivered
--    notice; nothing is approved, skipped or materialized by the dismissal; the halt is released and the next projection
--    qualifies and conflict-checks the batch normally.
BEGIN;
\ir _unified_prelude.sql
\ir _remediation.sql
SELECT t_u.mk_paired_review('rdc') AS review \gset
:gw
SELECT beta.acquire() AS gw_ok \gset
SELECT t_u.notice('ntc-rdc',9001,9002,720001);
:su
:at
SELECT t_u.attest_dismissal('00000000-0000-4c37-8000-000000000041',:'review'::uuid,720001,870041);
:gw
SELECT t_u.dismiss('dm0-rdc','00000000-0000-4c37-8000-000000000041',9001,9002,:'review'::uuid,720001,870041);
SELECT t_u.dismiss('dmx-rdc','00000000-0000-4c37-8000-000000000049',9001,9002,:'review'::uuid,720099,870049);
:su
SELECT t_lr.chk('UD-dismissal-of-a-decidable-review-is-refused',
 (SELECT val FROM t_lr.obs WHERE lbl='ntc-rdc')=:'review'
 AND (SELECT val FROM t_lr.obs WHERE lbl='dm0-rdc')='refused|decidable'
 AND (SELECT outcome FROM beta.journal_operation WHERE operation='00000000-0000-4c37-8000-000000000041')='refused'
 AND NOT EXISTS(SELECT FROM beta.occurrence_dismissal) AND beta.lunar_conflict_unresolved(t_lr.fid('rdc')));
SELECT t_lr.expect('UD-dismissal-from-another-message-is-rejected-42501','dmx-rdc','42501','%origin mismatch%');
UPDATE beta.occurrence SET enabled=false WHERE rule=t_lr.fid('rdc-partner');
SELECT t_lr.state_digest() AS sd0 \gset
:at
SELECT t_u.attest_dismissal('00000000-0000-4c37-8000-000000000042',:'review'::uuid,720001,870042);
:gw
SELECT t_u.dismiss('dm1-rdc','00000000-0000-4c37-8000-000000000042',9001,9002,:'review'::uuid,720001,870042);
:su
SELECT t_lr.expect_val('UD-dismissal-after-the-partner-cleared-is-dismissed','dm1-rdc','dismissed|no_conflict');
SELECT t_lr.chk('UD-dismissal-writes-no-decision-marker-or-occurrence',
 NOT EXISTS(SELECT FROM beta.occurrence_decision WHERE review=:'review'::uuid)
 AND t_lr.gen_count(t_lr.fid('rdc'))=1 AND t_lr.gen_count(t_lr.fid('rdc'),'conflict')=1
 AND t_lr.occ_count(t_lr.fid('rdc'))=0 AND t_lr.conflict_count(t_lr.fid('rdc'))=0
 AND (SELECT outcome FROM beta.journal_operation WHERE operation='00000000-0000-4c37-8000-000000000042')='dismissed'
 AND (SELECT x.reason||':'||x.origin FROM beta.occurrence_dismissal x WHERE x.review=:'review'::uuid)='no_conflict:720001');
SELECT t_lr.chk('UD-dismissal-releases-the-sticky-halt', NOT beta.lunar_conflict_unresolved(t_lr.fid('rdc')));
:at
SELECT t_u.attest_dismissal('00000000-0000-4c37-8000-000000000043',:'review'::uuid,720001,870043);
:gw
SELECT t_u.dismiss('dm2-rdc','00000000-0000-4c37-8000-000000000043',9001,9002,:'review'::uuid,720001,870043);
SELECT t_u.reserve('res2-rdc',9001,9002,:'review'::uuid);
SELECT t_u.status('st-rdc',9001,9002,:'review'::uuid);
:su
-- No offer was ever reserved for this review, so status carries no pair count (concat_ws drops the NULL): exactly 'dismissed'.
SELECT t_lr.chk('UD-dismissed-review-cannot-be-offered-or-dismissed-again',
 (SELECT val FROM t_lr.obs WHERE lbl='dm2-rdc')='duplicate|dismissed'
 AND (SELECT val FROM t_lr.obs WHERE lbl='res2-rdc')='norow'
 AND (SELECT val FROM t_lr.obs WHERE lbl='st-rdc')='dismissed');
SELECT beta.project_generic_lunar(t_lr.cur(t_lr.fid('rdc')),true);
SELECT t_lr.chk('UD-dismissal-lets-the-cleared-batch-project-normally',
 t_lr.occ_count(t_lr.fid('rdc'))=4 AND t_lr.gen_count(t_lr.fid('rdc'),'materialized')=3
 AND t_lr.gen_count(t_lr.fid('rdc'),'conflict')=1 AND t_lr.conflict_count(t_lr.fid('rdc'))=0
 AND (SELECT count(*) FROM beta.occurrence_review WHERE rule=t_lr.fid('rdc'))=1
 AND NOT beta.lunar_conflict_unresolved(t_lr.fid('rdc')));
SELECT beta.project_generic_lunar(t_lr.cur(t_lr.fid('rdc')),true);
SELECT t_lr.chk('UV-remediation-dismissal-evidence-is-valid-in-the-archive',
 t_lr.occ_count(t_lr.fid('rdc'))=4
 AND NOT EXISTS(SELECT FROM e0034_restore.violations('beta'))
 AND NOT EXISTS(SELECT FROM e0035_restore.dismissal_violations('beta')));
ROLLBACK;

-- E. B2, passed member with a persisting partner: a captured member start has passed (synthetic forecast shift), so the held
--    review can no longer be decided (candidate_unavailable). After dismissal the remaining batch meets the partner again: a NEW
--    review round is captured, notified and offered, the halt is actionable again and no second marker is written.
BEGIN;
\ir _unified_prelude.sql
\ir _remediation.sql
SELECT t_u.mk_paired_review('rdp') AS review \gset
:gw
SELECT beta.acquire() AS gw_ok \gset
SELECT t_u.notice('ntc-rdp',9001,9002,720002);
:su
SELECT c.e->'identity' AS passed_identity FROM beta.occurrence_review r
 CROSS JOIN LATERAL jsonb_array_elements(r.candidates) c(e) WHERE r.id=:'review'::uuid
 AND c.e->>'profile'=t_lr.dg('rdp-a') ORDER BY c.e->>'start' LIMIT 1 \gset
ALTER TABLE beta.lunar_forecast DISABLE TRIGGER USER;
UPDATE beta.lunar_forecast SET anchor=t_lr.ist_today()-1,selected_day=t_lr.ist_today()-1
 WHERE profile=t_lr.dg('rdp-a') AND identity=:'passed_identity'::jsonb;
ALTER TABLE beta.lunar_forecast ENABLE TRIGGER USER;
:at
SELECT t_u.attest_dismissal('00000000-0000-4c37-8000-000000000051',:'review'::uuid,720002,870051);
:gw
SELECT t_u.dismiss('dm1-rdp','00000000-0000-4c37-8000-000000000051',9001,9002,:'review'::uuid,720002,870051);
:su
SELECT t_lr.expect_val('UD-dismissal-after-a-member-passed-is-dismissed','dm1-rdp','dismissed|candidate_unavailable');
SELECT beta.project_generic_lunar(t_lr.cur(t_lr.fid('rdp')),true);
SELECT x.id AS review2 FROM beta.occurrence_review x WHERE x.rule=t_lr.fid('rdp') AND x.id<>:'review'::uuid \gset
SELECT t_lr.chk('UD-renewed-conflict-captures-a-new-review-round',
 (SELECT count(*) FROM beta.occurrence_review WHERE rule=t_lr.fid('rdp'))=2
 AND (SELECT r2.round=2 AND r2.conflict_start=r1.conflict_start AND r2.rule_revision=r1.rule_revision
        AND NOT r2.candidates @> jsonb_build_array(jsonb_build_object('identity',:'passed_identity'::jsonb))
      FROM beta.occurrence_review r1, beta.occurrence_review r2 WHERE r1.id=:'review'::uuid AND r2.id=:'review2'::uuid));
SELECT t_lr.chk('UD-renewed-conflict-keeps-the-batch-held-without-a-new-marker',
 beta.lunar_conflict_unresolved(t_lr.fid('rdp')) AND t_lr.gen_count(t_lr.fid('rdp'))=1
 AND t_lr.occ_count(t_lr.fid('rdp'))=0 AND t_lr.conflict_count(t_lr.fid('rdp'))=1
 AND NOT EXISTS(SELECT FROM beta.occurrence_decision));
:gw
SELECT t_u.notice('ntc2-rdp',9001,9002,720003);
SELECT t_u.reserve('res2-rdp',9001,9002,:'review2'::uuid);
:su
SELECT t_lr.chk('UD-renewed-conflict-gets-a-new-notice-and-offer',
 (SELECT val FROM t_lr.obs WHERE lbl='ntc2-rdp')=:'review2'
 AND (SELECT count(*) FROM beta.occurrence_review_notice WHERE rule=t_lr.fid('rdp'))=2
 AND (SELECT val FROM t_lr.obs WHERE lbl='res2-rdp') ~ '^[0-9a-f-]{36}$');
SELECT val AS offer2 FROM t_lr.obs WHERE lbl='res2-rdp' \gset
:gw
SELECT t_u.finish('fin2-rdp',9001,9002,:'offer2'::uuid,710002);
:su
:at
SELECT t_u.attest('00000000-0000-4c37-8000-000000000052'::uuid,:'offer2'::uuid,'skip',870052);
:gw
SELECT t_u.decide('dec2-rdp','00000000-0000-4c37-8000-000000000052'::uuid,9001,9002,:'offer2'::uuid,710002,'skip',870052);
:su
SELECT t_lr.chk('UD-renewed-round-reaches-a-terminal-skip-decision',
 (SELECT val FROM t_lr.obs WHERE lbl='fin2-rdp')='true'
 AND (SELECT val FROM t_lr.obs WHERE lbl='dec2-rdp') LIKE 'skipped|%'
 AND (SELECT d.decision FROM beta.occurrence_decision d WHERE d.review=:'review2'::uuid)='skipped'
 AND NOT EXISTS(SELECT FROM beta.occurrence_decision d WHERE d.review=:'review'::uuid)
 AND NOT beta.lunar_conflict_unresolved(t_lr.fid('rdp')) AND t_lr.occ_count(t_lr.fid('rdp'))=0
 AND t_lr.gen_count(t_lr.fid('rdp'),'conflict')=(SELECT jsonb_array_length(candidates) FROM beta.occurrence_review
                                                 WHERE id=:'review2'::uuid)
 AND NOT EXISTS(SELECT FROM e0034_restore.violations('beta')));
ROLLBACK;

-- J. B2.1 recoverable dismissal access: the notice was reserved but never acknowledged, a captured member has passed (synthetic
--    forecast shift) and the withheld conflict row was removed as the worker does for a lapsed start. No notice or offer
--    origin exists, so the original entry points are unusable. The owner requests a fresh dismissal prompt; eligibility is
--    rechecked at dismissal under the writer lock; the remaining batch then qualifies and projects normally.
BEGIN;
\ir _unified_prelude.sql
\ir _remediation.sql
SELECT t_u.mk_paired_review('rhp') AS review \gset
:gw
SELECT beta.acquire() AS gw_ok \gset
SELECT review_id AS unacked FROM beta.reserve_occurrence_review_notice(9001,9002) \gset
:su
SELECT c.e->'identity' AS passed_identity FROM beta.occurrence_review r
 CROSS JOIN LATERAL jsonb_array_elements(r.candidates) c(e) WHERE r.id=:'review'::uuid
 AND c.e->>'profile'=t_lr.dg('rhp-a') ORDER BY c.e->>'start' LIMIT 1 \gset
ALTER TABLE beta.lunar_forecast DISABLE TRIGGER USER;
UPDATE beta.lunar_forecast SET anchor=t_lr.ist_today()-1,selected_day=t_lr.ist_today()-1
 WHERE profile=t_lr.dg('rhp-a') AND identity=:'passed_identity'::jsonb;
ALTER TABLE beta.lunar_forecast ENABLE TRIGGER USER;
DELETE FROM beta.projection_conflict WHERE rule=t_lr.fid('rhp');
:gw
SELECT t_u.notice('ntc-rhp',9001,9002,730001);
SELECT t_u.dismiss('dm0-rhp','00000000-0000-4c37-8000-000000000061',9001,9002,:'review'::uuid,730001,870061);
SELECT t_u.prompt('pf-rhp',9003,9002,730002);
:su
SELECT t_lr.chk('UD-held-review-without-an-acknowledged-notice-has-no-notice-entry',
 :'unacked'=:'review' AND (SELECT message FROM beta.occurrence_review_notice WHERE review=:'review'::uuid) IS NULL
 AND (SELECT val FROM t_lr.obs WHERE lbl='ntc-rhp')='norow' AND t_lr.conflict_count(t_lr.fid('rhp'))=0
 AND beta.lunar_conflict_unresolved(t_lr.fid('rhp')));
SELECT t_lr.expect('UD-dismissal-without-a-received-message-is-rejected-42501','dm0-rhp','42501','%origin mismatch%');
SELECT t_lr.expect('UD-dismissal-prompt-for-a-foreign-owner-is-rejected-P0002','pf-rhp','P0002');
:gw
SELECT t_u.prompt('pr-rhp',9001,9002,730003);
:su
SELECT t_lr.chk('UD-owner-retrieves-a-fresh-dismissal-prompt-for-the-held-review',
 (SELECT val FROM t_lr.obs WHERE lbl='pr-rhp')=:'review'||'|candidate_unavailable'
 AND (SELECT count(*) FROM beta.occurrence_dismissal_prompt q WHERE q.review=:'review'::uuid AND q.message=730003)=1
 AND NOT EXISTS(SELECT FROM beta.occurrence_dismissal_prompt q WHERE q.chat=9003));
:at
SELECT t_u.attest_dismissal('00000000-0000-4c37-8000-000000000062',:'review'::uuid,730003,870062);
:gw
SELECT t_u.dismiss('dm1-rhp','00000000-0000-4c37-8000-000000000062',9001,9002,:'review'::uuid,730003,870062);
:su
SELECT t_lr.expect_val('UD-dismissal-from-the-fresh-prompt-is-dismissed','dm1-rhp','dismissed|candidate_unavailable');
SELECT t_lr.chk('UD-prompted-dismissal-writes-no-decision-marker-or-occurrence',
 NOT EXISTS(SELECT FROM beta.occurrence_decision WHERE review=:'review'::uuid)
 AND t_lr.gen_count(t_lr.fid('rhp'))=1 AND t_lr.occ_count(t_lr.fid('rhp'))=0
 AND (SELECT x.origin FROM beta.occurrence_dismissal x WHERE x.review=:'review'::uuid)=730003
 AND NOT beta.lunar_conflict_unresolved(t_lr.fid('rhp')));
:at
SELECT t_u.attest_dismissal('00000000-0000-4c37-8000-000000000063',:'review'::uuid,730003,870063);
:gw
SELECT t_u.dismiss('dm2-rhp','00000000-0000-4c37-8000-000000000063',9001,9002,:'review'::uuid,730003,870063);
SELECT t_u.prompt('pr2-rhp',9001,9002,730004);
:su
SELECT t_lr.chk('UD-dismissed-held-review-is-not-prompted-or-dismissed-again',
 (SELECT val FROM t_lr.obs WHERE lbl='dm2-rhp')='duplicate|dismissed'
 AND (SELECT val FROM t_lr.obs WHERE lbl='pr2-rhp')='norow'
 AND (SELECT count(*) FROM beta.occurrence_dismissal)=1);
UPDATE beta.occurrence SET enabled=false WHERE rule=t_lr.fid('rhp-partner');
SELECT beta.project_generic_lunar(t_lr.cur(t_lr.fid('rhp')),true);
SELECT t_lr.chk('UD-after-prompted-dismissal-the-remaining-batch-projects-normally',
 t_lr.occ_count(t_lr.fid('rhp'))=3 AND t_lr.gen_count(t_lr.fid('rhp'),'materialized')=2
 AND t_lr.gen_count(t_lr.fid('rhp'),'conflict')=1
 AND NOT EXISTS(SELECT FROM beta.lunar_generic_occurrence g WHERE g.rule=t_lr.fid('rhp') AND g.identity=:'passed_identity'::jsonb)
 AND (SELECT count(*) FROM beta.occurrence_review WHERE rule=t_lr.fid('rhp'))=1
 AND NOT beta.lunar_conflict_unresolved(t_lr.fid('rhp'))
 AND NOT EXISTS(SELECT FROM e0034_restore.violations('beta')));
ROLLBACK;

-- K. B2.2 dismissal archive completeness at pre-fence validation: a mismatched dismissal row is a receipt mismatch; a
--    'dismissed' operation whose dismissal row is missing is reported and the archive is rejected before fencing.
BEGIN;
\ir _unified_prelude.sql
\ir _remediation.sql
SELECT t_u.mk_paired_review('rdm') AS review \gset
:gw
SELECT beta.acquire() AS gw_ok \gset
SELECT t_u.notice('ntc-rdm',9001,9002,720011);
:su
UPDATE beta.occurrence SET enabled=false WHERE rule=t_lr.fid('rdm-partner');
:at
SELECT t_u.attest_dismissal('00000000-0000-4c37-8000-000000000091',:'review'::uuid,720011,870091);
:gw
SELECT t_u.dismiss('dm-rdm','00000000-0000-4c37-8000-000000000091',9001,9002,:'review'::uuid,720011,870091);
:su
SELECT t_lr.chk('UV-remediation-dismissal-archive-is-clean-before-damage',
 (SELECT val FROM t_lr.obs WHERE lbl='dm-rdm')='dismissed|no_conflict'
 AND NOT EXISTS(SELECT FROM e0034_restore.violations('beta')));
ALTER TABLE beta.occurrence_dismissal DISABLE TRIGGER USER;
UPDATE beta.occurrence_dismissal SET origin=origin+1 WHERE review=:'review'::uuid;
SELECT t_lr.chk('UV-remediation-mismatched-dismissal-row-is-a-receipt-mismatch',
 EXISTS(SELECT FROM e0034_restore.violations('beta') v WHERE v.reason='receipt_mismatch' AND v.kind='occurrence_dismissal'));
UPDATE beta.occurrence_dismissal SET origin=origin-1 WHERE review=:'review'::uuid;
DELETE FROM beta.occurrence_dismissal WHERE review=:'review'::uuid;
ALTER TABLE beta.occurrence_dismissal ENABLE TRIGGER USER;
SELECT t_lr.chk('UV-remediation-missing-dismissal-row-is-reported',
 EXISTS(SELECT FROM e0034_restore.violations('beta') v WHERE v.reason='dismissal_missing')
 AND (SELECT outcome FROM beta.journal_operation WHERE operation='00000000-0000-4c37-8000-000000000091')='dismissed');
SELECT t_lr.chk('UV-remediation-missing-dismissal-row-pre-fence-evidence-records-violations',
 e0034_restore.record_validation('beta','pre_fence',repeat('d',64),'00000000-0000-4c37-8000-0000000000d1',current_database())>0);
SELECT t_lr.chk_sqlstate('UV-remediation-missing-dismissal-row-fence-is-rejected-42501','42501',
 'SELECT e0034_restore.fence_with_validation(''beta'',repeat(''d'',64),''00000000-0000-4c37-8000-0000000000d1'',current_database())',
 '%pre-fence authorization violations%');
ROLLBACK;

-- L. B2.2 at activation: a clean dismissal archive fences and validates post-fence; a dismissal row lost afterwards is
--    rejected by the activation guard.
BEGIN;
\ir _unified_prelude.sql
\ir _remediation.sql
SELECT t_u.mk_paired_review('rda') AS review \gset
:gw
SELECT beta.acquire() AS gw_ok \gset
SELECT t_u.notice('ntc-rda',9001,9002,720012);
:su
UPDATE beta.occurrence SET enabled=false WHERE rule=t_lr.fid('rda-partner');
:at
SELECT t_u.attest_dismissal('00000000-0000-4c37-8000-000000000092',:'review'::uuid,720012,870092);
:gw
SELECT t_u.dismiss('dm-rda','00000000-0000-4c37-8000-000000000092',9001,9002,:'review'::uuid,720012,870092);
:su
SELECT e0034_restore.record_validation('beta','pre_fence',repeat('e',64),'00000000-0000-4c37-8000-0000000000e1',
 current_database()) AS pre_count \gset
SELECT e0034_restore.fence_with_validation('beta',repeat('e',64),'00000000-0000-4c37-8000-0000000000e1',current_database());
SELECT e0034_restore.record_validation('beta','post_fence',repeat('e',64),'00000000-0000-4c37-8000-0000000000e1',
 current_database()) AS post_count \gset
SELECT t_lr.chk('UV-remediation-clean-dismissal-archive-fences-and-validates-post-fence',
 (SELECT val FROM t_lr.obs WHERE lbl='dm-rda')='dismissed|no_conflict'
 AND :pre_count=0 AND :post_count=0 AND NOT (SELECT enabled FROM beta.authority));
ALTER TABLE beta.occurrence_dismissal DISABLE TRIGGER USER;
DELETE FROM beta.occurrence_dismissal WHERE review=:'review'::uuid;
ALTER TABLE beta.occurrence_dismissal ENABLE TRIGGER USER;
SELECT t_lr.chk_sqlstate('UV-remediation-missing-dismissal-row-activation-is-rejected-42501','42501',
 'SELECT e0034_restore.activation_guard(''beta'')','%layout or authorization validation failed%');
ROLLBACK;

-- F. Resume of a civil rule whose first start was withheld before the pause: the preview counts the withheld start's conflict,
--    so resume is refused before any write instead of the apply failing on a scheduling constraint.
BEGIN;
\ir _unified_prelude.sql
\ir _remediation.sql
SELECT t_u.mk_civil_review('rrw',15) AS review \gset
SELECT r.rule AS rule FROM beta.occurrence_review r WHERE r.id=:'review'::uuid \gset
:gw
SELECT beta.acquire() AS gw_ok \gset
SELECT out_revision AS pv_rev, out_generation AS pv_gen, out_conflicts AS pv_cf
 FROM beta.preview_rule_transition(9001,9002,:'rule'::uuid,'pause') \gset
SELECT t_u.apply_tr('rw0',9001,9002,:'rule'::uuid,'pause',970001,:pv_rev,:'pv_gen',:'pv_cf');
SELECT t_u.preview_tr('rw1',9001,9002,:'rule'::uuid,'resume');
SELECT out_revision AS rv_rev, out_generation AS rv_gen, out_conflicts AS rv_cf
 FROM beta.preview_rule_transition(9001,9002,:'rule'::uuid,'resume') \gset
:su
SELECT t_lr.state_digest() AS sd0 \gset
:gw
SELECT t_u.apply_tr('rw2',9001,9002,:'rule'::uuid,'resume',970002,:rv_rev,:'rv_gen',:'rv_cf');
:su
SELECT t_lr.chk('UT-remediation-resume-preview-counts-the-withheld-start',
 (SELECT val FROM t_lr.obs WHERE lbl='rw0')='applied|-|paused'
 AND (SELECT val FROM t_lr.obs WHERE lbl='rw1')='refused|conflict|1');
SELECT t_lr.expect_val('UT-remediation-resume-with-a-withheld-start-stays-refused','rw2','refused|conflict|paused');
SELECT t_lr.chk('UT-remediation-withheld-resume-refusal-writes-nothing',
 t_lr.state_digest()=:'sd0' AND (SELECT state FROM beta.proposal WHERE id=:'rule'::uuid)='paused');
ROLLBACK;

-- G. N1: an approved override grant does not survive a pause. Resume meets the same partner and is refused (fail-closed);
--    the overridden occurrence stays disabled.
BEGIN;
\ir _unified_prelude.sql
\ir _remediation.sql
SELECT t_u.mk_civil_review('rro',15) AS review \gset
SELECT r.rule AS rule FROM beta.occurrence_review r WHERE r.id=:'review'::uuid \gset
\set tag rro
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c37-8000-000000000071'
\set req 870071
\set decision accept_override
\ir _decide.sql
SELECT count(*) AS stamped_before FROM beta.occurrence o
 WHERE o.rule=:'rule'::uuid AND o.enabled AND o.override_offer=:'offer'::uuid
   AND o.starts=(SELECT r.conflict_start FROM beta.occurrence_review r WHERE r.id=:'review'::uuid) \gset
:gw
SELECT out_revision AS pv_rev, out_generation AS pv_gen, out_conflicts AS pv_cf
 FROM beta.preview_rule_transition(9001,9002,:'rule'::uuid,'pause') \gset
SELECT t_u.apply_tr('ro0',9001,9002,:'rule'::uuid,'pause',970003,:pv_rev,:'pv_gen',:'pv_cf');
SELECT t_u.preview_tr('ro1',9001,9002,:'rule'::uuid,'resume');
SELECT out_revision AS rv_rev, out_generation AS rv_gen, out_conflicts AS rv_cf
 FROM beta.preview_rule_transition(9001,9002,:'rule'::uuid,'resume') \gset
SELECT t_u.apply_tr('ro2',9001,9002,:'rule'::uuid,'resume',970004,:rv_rev,:'rv_gen',:'rv_cf');
:su
SELECT t_lr.chk('UT-remediation-resume-after-an-approved-override-is-refused',
 (SELECT val FROM t_lr.obs WHERE lbl='dec-rro') LIKE 'approved|%'
 AND (SELECT val FROM t_lr.obs WHERE lbl='ro0')='applied|-|paused'
 AND (SELECT val FROM t_lr.obs WHERE lbl='ro1')='refused|conflict|1'
 AND (SELECT val FROM t_lr.obs WHERE lbl='ro2')='refused|conflict|paused');
-- Pause disables the overridden occurrence and the Stage 1 override guard (e0034_05) clears its stamp on disable: the grant
-- is revoked, not kept. The same occurrence, stamped and enabled before the pause, stays disabled and unstamped.
SELECT t_lr.chk('UT-remediation-override-occurrence-stays-disabled-after-the-refused-resume',
 (SELECT state FROM beta.proposal WHERE id=:'rule'::uuid)='paused' AND :stamped_before=1
 AND EXISTS(SELECT FROM beta.occurrence o WHERE o.rule=:'rule'::uuid AND NOT o.enabled AND o.override_offer IS NULL
   AND o.starts=(SELECT r.conflict_start FROM beta.occurrence_review r WHERE r.id=:'review'::uuid))
 AND NOT EXISTS(SELECT FROM beta.occurrence o WHERE o.rule=:'rule'::uuid AND o.override_offer IS NOT NULL)
 AND NOT EXISTS(SELECT FROM beta.occurrence o WHERE o.rule=:'rule'::uuid AND o.starts>now() AND o.enabled));
ROLLBACK;

-- H. N2: an integrity error that is NOT one of the two scheduling constraints is an internal fault. It propagates out of the
--    decision with no write (the intent stays open for recovery) instead of being reported as a stale refusal.
BEGIN;
\ir _unified_prelude.sql
\ir _remediation.sql
SELECT t_u.mk_civil_review('rui',15) AS review \gset
\set tag rui
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c37-8000-000000000081'
\set req 870081
\set decision accept_override
:at
SELECT t_u.attest(:'op'::uuid,:'offer'::uuid,:'decision',:req);
:su
CREATE FUNCTION t_u.fail_unrelated() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 RAISE EXCEPTION 'injected unrelated integrity fault' USING ERRCODE='23505', CONSTRAINT='t_u_unrelated_key';
END $$;
CREATE TRIGGER t_u_fail_unrelated BEFORE INSERT ON beta.occurrence FOR EACH ROW EXECUTE FUNCTION t_u.fail_unrelated();
SELECT t_lr.state_digest() AS sd0 \gset
:gw
SELECT t_u.decide('dec-rui',:'op'::uuid,9001,9002,:'offer'::uuid,:origin,:'decision',:req);
:su
SELECT t_lr.expect('UD-remediation-unrelated-integrity-fault-is-rejected-23505','dec-rui','23505','%unrelated integrity fault%');
SELECT t_lr.chk('UD-remediation-unrelated-integrity-fault-writes-nothing',
 t_lr.state_digest()=:'sd0'
 AND NOT EXISTS(SELECT FROM beta.occurrence_decision WHERE review=:'review'::uuid)
 AND NOT EXISTS(SELECT FROM beta.occurrence_refusal WHERE offer=:'offer'::uuid)
 AND NOT EXISTS(SELECT FROM beta.journal_operation WHERE operation=:'op'::uuid)
 AND (SELECT state FROM beta.occurrence_offer WHERE id=:'offer'::uuid)='offered');
ROLLBACK;

-- M. B2.2 Pre-fence. A completed dismissal keeps its marker, but the intent records a different event and the row is lost.
BEGIN;
\ir _unified_prelude.sql
\ir _remediation.sql
\set op 00000000-0000-4c37-8000-0000000000a2
SELECT t_u.mk_paired_review('rdef') AS review \gset
:gw
SELECT beta.acquire() AS gw_ok \gset
SELECT t_u.notice('ntc-rdef',9001,9002,720013);
:su
UPDATE beta.occurrence SET enabled=false WHERE rule=t_lr.fid('rdef-partner');
:at
SELECT t_u.attest_dismissal(:'op'::uuid,:'review'::uuid,720013,870103);
:gw
SELECT t_u.dismiss('dm-rdef',:'op'::uuid,9001,9002,:'review'::uuid,720013,870103);
:su
ALTER TABLE beta.journal_intent DISABLE TRIGGER USER;
UPDATE beta.journal_intent SET event='preference_change' WHERE operation=:'op'::uuid;
ALTER TABLE beta.journal_intent ENABLE TRIGGER USER;
ALTER TABLE beta.occurrence_dismissal DISABLE TRIGGER USER;
DELETE FROM beta.occurrence_dismissal WHERE operation=:'op'::uuid;
ALTER TABLE beta.occurrence_dismissal ENABLE TRIGGER USER;
SELECT t_lr.chk('UV-remediation-wrong-event-dismissal-intent-is-reported',
 (SELECT val FROM t_lr.obs WHERE lbl='dm-rdef')='dismissed|no_conflict'
 AND (SELECT outcome FROM beta.journal_operation WHERE operation=:'op'::uuid)='dismissed'
 AND EXISTS(SELECT FROM e0034_restore.violations('beta') v
   WHERE v.kind='occurrence_dismissal' AND v.reason='dismissal_intent_invalid')
 AND EXISTS(SELECT FROM e0034_restore.violations('beta') v
   WHERE v.kind='occurrence_dismissal' AND v.reason='dismissal_missing'));
SELECT t_lr.chk('UV-remediation-wrong-event-dismissal-intent-pre-fence-evidence-records-violations',
 e0034_restore.record_validation('beta','pre_fence',repeat('c',64),'00000000-0000-4c37-8000-0000000000c2',current_database())>0);
SELECT t_lr.chk_sqlstate('UV-remediation-wrong-event-dismissal-intent-fence-is-rejected-42501','42501',
 'SELECT e0034_restore.fence_with_validation(''beta'',repeat(''c'',64),''00000000-0000-4c37-8000-0000000000c2'',current_database())',
 '%pre-fence authorization violations%');
ROLLBACK;

-- N. B2.2 Activation. A completed dismissal keeps its marker, but the intent records a different event and the row is lost.
BEGIN;
\ir _unified_prelude.sql
\ir _remediation.sql
\set op 00000000-0000-4c37-8000-0000000000a3
SELECT t_u.mk_paired_review('rdea') AS review \gset
:gw
SELECT beta.acquire() AS gw_ok \gset
SELECT t_u.notice('ntc-rdea',9001,9002,720014);
:su
UPDATE beta.occurrence SET enabled=false WHERE rule=t_lr.fid('rdea-partner');
:at
SELECT t_u.attest_dismissal(:'op'::uuid,:'review'::uuid,720014,870104);
:gw
SELECT t_u.dismiss('dm-rdea',:'op'::uuid,9001,9002,:'review'::uuid,720014,870104);
:su
SELECT e0034_restore.record_validation('beta','pre_fence',repeat('c',64),'00000000-0000-4c37-8000-0000000000c3',
 current_database()) AS pre_count \gset
SELECT e0034_restore.fence_with_validation('beta',repeat('c',64),'00000000-0000-4c37-8000-0000000000c3',current_database());
SELECT e0034_restore.record_validation('beta','post_fence',repeat('c',64),'00000000-0000-4c37-8000-0000000000c3',
 current_database()) AS post_count \gset
SELECT t_lr.chk('UV-remediation-wrong-event-dismissal-intent-activation-fixture-fences-cleanly',
 (SELECT val FROM t_lr.obs WHERE lbl='dm-rdea')='dismissed|no_conflict'
 AND :pre_count=0 AND :post_count=0 AND NOT (SELECT enabled FROM beta.authority));
ALTER TABLE beta.journal_intent DISABLE TRIGGER USER;
UPDATE beta.journal_intent SET event='preference_change' WHERE operation=:'op'::uuid;
ALTER TABLE beta.journal_intent ENABLE TRIGGER USER;
ALTER TABLE beta.occurrence_dismissal DISABLE TRIGGER USER;
DELETE FROM beta.occurrence_dismissal WHERE operation=:'op'::uuid;
ALTER TABLE beta.occurrence_dismissal ENABLE TRIGGER USER;
SELECT t_lr.chk_sqlstate('UV-remediation-wrong-event-dismissal-intent-activation-is-rejected-42501','42501',
 'SELECT e0034_restore.activation_guard(''beta'')','%layout or authorization validation failed%');
ROLLBACK;

-- O. B2.2 Pre-fence. A completed dismissal is the only dismissal journal evidence and the dismissal table is absent.
BEGIN;
\ir _unified_prelude.sql
\ir _remediation.sql
\set op 00000000-0000-4c37-8000-0000000000a4
SELECT t_u.mk_paired_review('rdtf') AS review \gset
:gw
SELECT beta.acquire() AS gw_ok \gset
SELECT t_u.notice('ntc-rdtf',9001,9002,720015);
:su
UPDATE beta.occurrence SET enabled=false WHERE rule=t_lr.fid('rdtf-partner');
:at
SELECT t_u.attest_dismissal(:'op'::uuid,:'review'::uuid,720015,870105);
:gw
SELECT t_u.dismiss('dm-rdtf',:'op'::uuid,9001,9002,:'review'::uuid,720015,870105);
:su
ALTER TABLE beta.journal_intent DISABLE TRIGGER USER;
UPDATE beta.journal_intent SET event='preference_change' WHERE operation=:'op'::uuid;
ALTER TABLE beta.journal_intent ENABLE TRIGGER USER;
ALTER TABLE beta.occurrence_dismissal RENAME TO damaged_occurrence_dismissal;
SELECT t_lr.chk('UV-remediation-missing-dismissal-table-is-reported',
 (SELECT val FROM t_lr.obs WHERE lbl='dm-rdtf')='dismissed|no_conflict'
 AND (SELECT outcome FROM beta.journal_operation WHERE operation=:'op'::uuid)='dismissed'
 AND NOT EXISTS(SELECT FROM beta.journal_intent WHERE event='occurrence_dismissal')
 AND EXISTS(SELECT FROM e0034_restore.violations('beta') v
   WHERE v.kind='occurrence_dismissal' AND v.reason='evidence_missing'));
SELECT t_lr.chk('UV-remediation-missing-dismissal-table-pre-fence-evidence-records-violations',
 e0034_restore.record_validation('beta','pre_fence',repeat('c',64),'00000000-0000-4c37-8000-0000000000c4',current_database())>0);
SELECT t_lr.chk_sqlstate('UV-remediation-missing-dismissal-table-fence-is-rejected-42501','42501',
 'SELECT e0034_restore.fence_with_validation(''beta'',repeat(''c'',64),''00000000-0000-4c37-8000-0000000000c4'',current_database())',
 '%pre-fence authorization violations%');
ROLLBACK;

-- P. B2.2 Activation. A completed dismissal is the only dismissal journal evidence and the dismissal table is absent.
BEGIN;
\ir _unified_prelude.sql
\ir _remediation.sql
\set op 00000000-0000-4c37-8000-0000000000a5
SELECT t_u.mk_paired_review('rdta') AS review \gset
:gw
SELECT beta.acquire() AS gw_ok \gset
SELECT t_u.notice('ntc-rdta',9001,9002,720016);
:su
UPDATE beta.occurrence SET enabled=false WHERE rule=t_lr.fid('rdta-partner');
:at
SELECT t_u.attest_dismissal(:'op'::uuid,:'review'::uuid,720016,870106);
:gw
SELECT t_u.dismiss('dm-rdta',:'op'::uuid,9001,9002,:'review'::uuid,720016,870106);
:su
SELECT e0034_restore.record_validation('beta','pre_fence',repeat('c',64),'00000000-0000-4c37-8000-0000000000c5',
 current_database()) AS pre_count \gset
SELECT e0034_restore.fence_with_validation('beta',repeat('c',64),'00000000-0000-4c37-8000-0000000000c5',current_database());
SELECT e0034_restore.record_validation('beta','post_fence',repeat('c',64),'00000000-0000-4c37-8000-0000000000c5',
 current_database()) AS post_count \gset
SELECT t_lr.chk('UV-remediation-missing-dismissal-table-activation-fixture-fences-cleanly',
 (SELECT val FROM t_lr.obs WHERE lbl='dm-rdta')='dismissed|no_conflict'
 AND :pre_count=0 AND :post_count=0 AND NOT (SELECT enabled FROM beta.authority));
ALTER TABLE beta.journal_intent DISABLE TRIGGER USER;
UPDATE beta.journal_intent SET event='preference_change' WHERE operation=:'op'::uuid;
ALTER TABLE beta.journal_intent ENABLE TRIGGER USER;
ALTER TABLE beta.occurrence_dismissal RENAME TO damaged_occurrence_dismissal;
SELECT t_lr.chk_sqlstate('UV-remediation-missing-dismissal-table-activation-is-rejected-42501','42501',
 'SELECT e0034_restore.activation_guard(''beta'')','%layout or authorization validation failed%');
ROLLBACK;

-- Q. B2.2 Pre-fence. A dismissal row still matches its marker and review but has incomplete fields.
BEGIN;
\ir _unified_prelude.sql
\ir _remediation.sql
\set op 00000000-0000-4c37-8000-0000000000a6
SELECT t_u.mk_paired_review('rdif') AS review \gset
:gw
SELECT beta.acquire() AS gw_ok \gset
SELECT t_u.notice('ntc-rdif',9001,9002,720017);
:su
UPDATE beta.occurrence SET enabled=false WHERE rule=t_lr.fid('rdif-partner');
:at
SELECT t_u.attest_dismissal(:'op'::uuid,:'review'::uuid,720017,870107);
:gw
SELECT t_u.dismiss('dm-rdif',:'op'::uuid,9001,9002,:'review'::uuid,720017,870107);
:su
ALTER TABLE beta.occurrence_dismissal ALTER COLUMN dismissed_at DROP NOT NULL;
ALTER TABLE beta.occurrence_dismissal DISABLE TRIGGER USER;
UPDATE beta.occurrence_dismissal SET dismissed_at=NULL WHERE operation=:'op'::uuid;
ALTER TABLE beta.occurrence_dismissal ENABLE TRIGGER USER;
SELECT t_lr.chk('UV-remediation-incomplete-dismissal-row-is-reported',
 (SELECT val FROM t_lr.obs WHERE lbl='dm-rdif')='dismissed|no_conflict'
 AND (SELECT outcome FROM beta.journal_operation WHERE operation=:'op'::uuid)='dismissed'
 AND EXISTS(SELECT FROM e0034_restore.violations('beta') v
   WHERE v.kind='occurrence_dismissal' AND v.reason='dismissal_incomplete')
 AND EXISTS(SELECT FROM e0034_restore.violations('beta') v
   WHERE v.kind='occurrence_dismissal' AND v.reason='dismissal_missing'));
SELECT t_lr.chk('UV-remediation-incomplete-dismissal-row-pre-fence-evidence-records-violations',
 e0034_restore.record_validation('beta','pre_fence',repeat('c',64),'00000000-0000-4c37-8000-0000000000c6',current_database())>0);
SELECT t_lr.chk_sqlstate('UV-remediation-incomplete-dismissal-row-fence-is-rejected-42501','42501',
 'SELECT e0034_restore.fence_with_validation(''beta'',repeat(''c'',64),''00000000-0000-4c37-8000-0000000000c6'',current_database())',
 '%pre-fence authorization violations%');
ROLLBACK;

-- R. B2.2 Activation. A dismissal row still matches its marker and review but has incomplete fields.
BEGIN;
\ir _unified_prelude.sql
\ir _remediation.sql
\set op 00000000-0000-4c37-8000-0000000000a7
SELECT t_u.mk_paired_review('rdia') AS review \gset
:gw
SELECT beta.acquire() AS gw_ok \gset
SELECT t_u.notice('ntc-rdia',9001,9002,720018);
:su
UPDATE beta.occurrence SET enabled=false WHERE rule=t_lr.fid('rdia-partner');
:at
SELECT t_u.attest_dismissal(:'op'::uuid,:'review'::uuid,720018,870108);
:gw
SELECT t_u.dismiss('dm-rdia',:'op'::uuid,9001,9002,:'review'::uuid,720018,870108);
:su
SELECT e0034_restore.record_validation('beta','pre_fence',repeat('c',64),'00000000-0000-4c37-8000-0000000000c7',
 current_database()) AS pre_count \gset
SELECT e0034_restore.fence_with_validation('beta',repeat('c',64),'00000000-0000-4c37-8000-0000000000c7',current_database());
SELECT e0034_restore.record_validation('beta','post_fence',repeat('c',64),'00000000-0000-4c37-8000-0000000000c7',
 current_database()) AS post_count \gset
SELECT t_lr.chk('UV-remediation-incomplete-dismissal-row-activation-fixture-fences-cleanly',
 (SELECT val FROM t_lr.obs WHERE lbl='dm-rdia')='dismissed|no_conflict'
 AND :pre_count=0 AND :post_count=0 AND NOT (SELECT enabled FROM beta.authority));
ALTER TABLE beta.occurrence_dismissal DROP CONSTRAINT occurrence_dismissal_reason_check;
ALTER TABLE beta.occurrence_dismissal DISABLE TRIGGER USER;
UPDATE beta.occurrence_dismissal SET reason='decidable' WHERE operation=:'op'::uuid;
ALTER TABLE beta.occurrence_dismissal ENABLE TRIGGER USER;
SELECT t_lr.chk_sqlstate('UV-remediation-incomplete-dismissal-row-activation-is-rejected-42501','42501',
 'SELECT e0034_restore.activation_guard(''beta'')','%layout or authorization validation failed%');
ROLLBACK;
