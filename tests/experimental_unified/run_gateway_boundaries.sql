-- EXPERIMENTAL / NOT EXECUTED. Unified native group: gateway routing and disclosure of the occurrence entry points
-- (e0035_03, e0035_04, e0035_06, e0035_07). A foreign owner, bot, origin or offer is rejected with an explicit SQLSTATE, a
-- non-gateway session is fenced, disclosure and status are owner-bound and read-only, and the privilege boundary is checked.
-- Run after run_rule_transitions.sql on the same fresh disposable candidate, as a superuser.
-- Real entry points: beta.reserve_occurrence_offer, beta.finish_occurrence_offer, beta.journal_occurrence_binding,
-- beta.journal_decide_occurrence, beta.occurrence_offer_disclosure, beta.occurrence_review_status (gateway session).
-- Every scenario is its own transaction that ends in ROLLBACK. Foreign values: actor 9003, bot 9999, origin 710099 (the single
-- synthetic owner is 9001 with bot 9002).
--
-- @@BEGIN-GENERATED-HEADER
-- EXPECTED LABELS (32):
--   UG-reserve-by-a-foreign-actor-is-rejected-P0002
--   UG-reserve-for-a-foreign-bot-is-rejected-P0002
--   UG-reserve-of-an-unknown-review-is-rejected-P2105
--   UG-reserve-by-a-non-gateway-session-is-rejected-42501
--   UG-finish-by-a-foreign-actor-is-rejected-P0002
--   UG-finish-cannot-replace-the-acknowledged-origin
--   UG-binding-returns-the-exact-binding-the-intent-must-carry
--   UG-binding-by-a-foreign-actor-is-rejected-P0002
--   UG-binding-with-a-foreign-origin-is-rejected-P0002
--   UG-binding-of-an-unsupported-decision-is-rejected-P2113
--   UG-decide-by-a-foreign-actor-is-rejected-P0002
--   UG-decide-for-a-foreign-bot-is-rejected-P0002
--   UG-decide-with-a-foreign-origin-is-rejected-42501
--   UG-decide-of-an-unknown-offer-is-rejected-42501
--   UG-decide-of-an-unsupported-decision-is-rejected-P2113
--   UG-decide-by-a-non-gateway-session-is-rejected-42501
--   UG-decide-without-an-attested-intent-is-rejected-42501
--   UG-routing-failures-wrote-nothing
--   UG-disclosure-returns-the-frozen-partner-set-of-the-offer
--   UG-disclosure-for-a-foreign-actor-returns-no-row
--   UG-disclosure-for-a-foreign-bot-returns-no-row
--   UG-disclosure-of-an-unknown-offer-returns-no-row
--   UG-disclosure-by-a-non-gateway-session-is-rejected-42501
--   UG-disclosure-writes-nothing
--   UG-status-of-an-unoffered-review-is-withheld
--   UG-status-of-an-open-offer-is-offered
--   UG-status-of-a-decided-review-is-its-decision
--   UG-status-by-a-foreign-owner-returns-no-row
--   UG-worker-cannot-execute-any-occurrence-entry-point
--   UG-gateway-executes-every-occurrence-entry-point
--   UG-internal-occurrence-functions-are-not-executable-by-the-gateway
--   UG-gateway-cannot-write-the-occurrence-evidence-tables-directly
-- EXPECTED REJECTIONS (label -> SQLSTATE; refusals returned as a status value are not rejections):
--   UG-reserve-by-a-foreign-actor-is-rejected-P0002 -> P0002
--   UG-reserve-for-a-foreign-bot-is-rejected-P0002 -> P0002
--   UG-reserve-of-an-unknown-review-is-rejected-P2105 -> P2105
--   UG-reserve-by-a-non-gateway-session-is-rejected-42501 -> 42501
--   UG-finish-by-a-foreign-actor-is-rejected-P0002 -> P0002
--   UG-binding-by-a-foreign-actor-is-rejected-P0002 -> P0002
--   UG-binding-with-a-foreign-origin-is-rejected-P0002 -> P0002
--   UG-binding-of-an-unsupported-decision-is-rejected-P2113 -> P2113
--   UG-decide-by-a-foreign-actor-is-rejected-P0002 -> P0002
--   UG-decide-for-a-foreign-bot-is-rejected-P0002 -> P0002
--   UG-decide-with-a-foreign-origin-is-rejected-42501 -> 42501
--   UG-decide-of-an-unknown-offer-is-rejected-42501 -> 42501
--   UG-decide-of-an-unsupported-decision-is-rejected-P2113 -> P2113
--   UG-decide-by-a-non-gateway-session-is-rejected-42501 -> 42501
--   UG-decide-without-an-attested-intent-is-rejected-42501 -> 42501
--   UG-disclosure-by-a-non-gateway-session-is-rejected-42501 -> 42501
-- @@END-GENERATED-HEADER
\set ON_ERROR_STOP on

-- A. routing rejections on a reserved and acknowledged offer; nothing is written by any of them.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_civil_review('gw',15) AS review \gset
\set tag gw
\set origin 710001
\ir _reserve.sql
SELECT t_lr.state_digest() AS sd0, (SELECT count(*) FROM beta.journal_operation) AS jo0,
 (SELECT count(*) FROM beta.occurrence_offer) AS of0, (SELECT count(*) FROM beta.occurrence_refusal) AS rf0 \gset
:gw
SELECT t_u.reserve('g1',9003,9002,:'review'::uuid);
SELECT t_u.reserve('g2',9001,9999,:'review'::uuid);
SELECT t_u.reserve('g3',9001,9002,gen_random_uuid());
SELECT t_u.finish('g5',9003,9002,:'offer'::uuid,710005);
SELECT t_u.finish('g6',9001,9002,:'offer'::uuid,710006);
SELECT t_u.binding('g7',9001,9002,:'offer'::uuid,710001,'skip',810030);
SELECT t_u.binding('g8',9003,9002,:'offer'::uuid,710001,'skip',810030);
SELECT t_u.binding('g9',9001,9002,:'offer'::uuid,710099,'skip',810030);
SELECT t_u.binding('g10',9001,9002,:'offer'::uuid,710001,'approve',810030);
SELECT t_u.decide('g11','00000000-0000-4c35-8000-000000000030'::uuid,9003,9002,:'offer'::uuid,710001,'skip',810030);
SELECT t_u.decide('g12','00000000-0000-4c35-8000-000000000030'::uuid,9001,9999,:'offer'::uuid,710001,'skip',810030);
SELECT t_u.decide('g13','00000000-0000-4c35-8000-000000000030'::uuid,9001,9002,:'offer'::uuid,710099,'skip',810030);
SELECT t_u.decide('g14','00000000-0000-4c35-8000-000000000030'::uuid,9001,9002,gen_random_uuid(),710001,'skip',810030);
SELECT t_u.decide('g15','00000000-0000-4c35-8000-000000000030'::uuid,9001,9002,:'offer'::uuid,710001,'approve',810030);
SELECT t_u.decide('g17','00000000-0000-4c35-8000-000000000030'::uuid,9001,9002,:'offer'::uuid,710001,'skip',810030);
:su
SELECT t_u.reserve('g4',9001,9002,:'review'::uuid);
SELECT t_u.decide('g16','00000000-0000-4c35-8000-000000000030'::uuid,9001,9002,:'offer'::uuid,710001,'skip',810030);
SELECT t_lr.expect('UG-reserve-by-a-foreign-actor-is-rejected-P0002','g1','P0002');
SELECT t_lr.expect('UG-reserve-for-a-foreign-bot-is-rejected-P0002','g2','P0002');
SELECT t_lr.expect('UG-reserve-of-an-unknown-review-is-rejected-P2105','g3','P2105','%review unavailable%');
SELECT t_lr.expect('UG-reserve-by-a-non-gateway-session-is-rejected-42501','g4','42501','%gateway fenced%');
SELECT t_lr.expect('UG-finish-by-a-foreign-actor-is-rejected-P0002','g5','P0002');
SELECT t_lr.chk('UG-finish-cannot-replace-the-acknowledged-origin',
 (SELECT val FROM t_lr.obs WHERE lbl='g6')='false'
 AND (SELECT origin FROM beta.occurrence_offer WHERE id=:'offer'::uuid)=710001);
SELECT t_lr.chk('UG-binding-returns-the-exact-binding-the-intent-must-carry',
 (SELECT got FROM t_lr.obs WHERE lbl='g7')='none'
 AND (SELECT val::jsonb FROM t_lr.obs WHERE lbl='g7')
   =beta.occurrence_binding_for((SELECT o FROM beta.occurrence_offer o WHERE o.id=:'offer'::uuid),'skip',810030));
SELECT t_lr.expect('UG-binding-by-a-foreign-actor-is-rejected-P0002','g8','P0002');
SELECT t_lr.expect('UG-binding-with-a-foreign-origin-is-rejected-P0002','g9','P0002');
SELECT t_lr.expect('UG-binding-of-an-unsupported-decision-is-rejected-P2113','g10','P2113','%unsupported occurrence decision%');
SELECT t_lr.expect('UG-decide-by-a-foreign-actor-is-rejected-P0002','g11','P0002');
SELECT t_lr.expect('UG-decide-for-a-foreign-bot-is-rejected-P0002','g12','P0002');
SELECT t_lr.expect('UG-decide-with-a-foreign-origin-is-rejected-42501','g13','42501','%origin mismatch%');
SELECT t_lr.expect('UG-decide-of-an-unknown-offer-is-rejected-42501','g14','42501','%offer unavailable%');
SELECT t_lr.expect('UG-decide-of-an-unsupported-decision-is-rejected-P2113','g15','P2113','%unsupported occurrence decision%');
SELECT t_lr.expect('UG-decide-by-a-non-gateway-session-is-rejected-42501','g16','42501','%gateway fenced%');
SELECT t_lr.expect('UG-decide-without-an-attested-intent-is-rejected-42501','g17','42501','%fresh exact journal intent%');
SELECT t_lr.chk('UG-routing-failures-wrote-nothing',
 t_lr.state_digest()=:'sd0' AND (SELECT count(*) FROM beta.journal_operation)=:jo0
 AND (SELECT count(*) FROM beta.occurrence_offer)=:of0 AND (SELECT count(*) FROM beta.occurrence_refusal)=:rf0
 AND NOT EXISTS(SELECT 1 FROM beta.occurrence_decision));
ROLLBACK;

-- B. frozen disclosure of the exact partner set, owner bound and read only.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_civil_review('gd',15) AS review \gset
\set tag gd
\set origin 710001
\ir _reserve.sql
SELECT t_lr.state_digest() AS sd0 \gset
:gw
SELECT t_u.disclosure('d1',9001,9002,:'offer'::uuid);
SELECT t_u.disclosure('d2',9003,9002,:'offer'::uuid);
SELECT t_u.disclosure('d3',9001,9999,:'offer'::uuid);
SELECT t_u.disclosure('d4',9001,9002,gen_random_uuid());
:su
SELECT t_u.disclosure('d5',9001,9002,:'offer'::uuid);
SELECT t_lr.chk('UG-disclosure-returns-the-frozen-partner-set-of-the-offer',
 (SELECT val FROM t_lr.obs WHERE lbl='d1')='1|'||t_lr.fid('gd-partner')::text||':0'
 AND (SELECT pair_count FROM beta.occurrence_offer WHERE id=:'offer'::uuid)=1);
SELECT t_lr.expect_val('UG-disclosure-for-a-foreign-actor-returns-no-row','d2','0|-');
SELECT t_lr.expect_val('UG-disclosure-for-a-foreign-bot-returns-no-row','d3','0|-');
SELECT t_lr.expect_val('UG-disclosure-of-an-unknown-offer-returns-no-row','d4','0|-');
SELECT t_lr.expect('UG-disclosure-by-a-non-gateway-session-is-rejected-42501','d5','42501','%gateway fenced%');
SELECT t_lr.chk('UG-disclosure-writes-nothing', t_lr.state_digest()=:'sd0');
ROLLBACK;

-- C. read-only status of a review: withheld, offered, decided, foreign owner.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_civil_review('gt',15) AS review \gset
:gw
SELECT beta.acquire() AS gw_ok \gset
SELECT t_u.status('s1',9001,9002,:'review'::uuid);
SELECT t_u.status('s4',9003,9002,:'review'::uuid);
:su
\set tag gt
\set origin 710001
\ir _reserve.sql
:gw
SELECT t_u.status('s2',9001,9002,:'review'::uuid);
:su
\set op '00000000-0000-4c35-8000-000000000031'
\set req 810031
\set decision skip
\ir _decide.sql
:gw
SELECT t_u.status('s3',9001,9002,:'review'::uuid);
:su
SELECT t_lr.expect_val('UG-status-of-an-unoffered-review-is-withheld','s1','withheld');
SELECT t_lr.expect_val('UG-status-of-an-open-offer-is-offered','s2','offered|1');
SELECT t_lr.expect_val('UG-status-of-a-decided-review-is-its-decision','s3','skipped|1');
SELECT t_lr.expect_val('UG-status-by-a-foreign-owner-returns-no-row','s4','norow');
ROLLBACK;

-- D. the privilege boundary of the occurrence entry points.
BEGIN;
\ir _unified_prelude.sql
SELECT t_lr.chk('UG-worker-cannot-execute-any-occurrence-entry-point',
 NOT EXISTS(SELECT 1 FROM unnest(ARRAY[
  'beta.reserve_occurrence_offer(bigint,bigint,uuid)','beta.finish_occurrence_offer(bigint,bigint,uuid,bigint)',
  'beta.journal_occurrence_binding(bigint,bigint,uuid,bigint,text,bigint)',
  'beta.journal_decide_occurrence(uuid,bigint,bigint,uuid,bigint,text,bigint)',
  'beta.journal_replay_occurrence(bigint,bigint,uuid,bigint,text,bigint)',
  'beta.supersede_occurrence_skip(bigint,bigint,uuid)','beta.occurrence_review_status(bigint,bigint,uuid)',
  'beta.recover_occurrence_intent(uuid,bigint,bigint)','beta.preview_rule_transition(bigint,bigint,uuid,text)',
  'beta.rule_transition_replay(bigint,bigint,uuid,text,bigint)',
  'beta.apply_rule_transition(bigint,bigint,uuid,text,bigint,integer,text,text)',
  'beta.occurrence_offer_disclosure(bigint,bigint,uuid)']) AS f(sig)
  WHERE has_function_privilege('personal_worker',f.sig,'EXECUTE')));
SELECT t_lr.chk('UG-gateway-executes-every-occurrence-entry-point',
 (SELECT bool_and(has_function_privilege('personal_gateway',f.sig,'EXECUTE')) FROM unnest(ARRAY[
  'beta.reserve_occurrence_offer(bigint,bigint,uuid)','beta.finish_occurrence_offer(bigint,bigint,uuid,bigint)',
  'beta.journal_occurrence_binding(bigint,bigint,uuid,bigint,text,bigint)',
  'beta.journal_decide_occurrence(uuid,bigint,bigint,uuid,bigint,text,bigint)',
  'beta.journal_replay_occurrence(bigint,bigint,uuid,bigint,text,bigint)',
  'beta.supersede_occurrence_skip(bigint,bigint,uuid)','beta.occurrence_review_status(bigint,bigint,uuid)',
  'beta.recover_occurrence_intent(uuid,bigint,bigint)','beta.preview_rule_transition(bigint,bigint,uuid,text)',
  'beta.rule_transition_replay(bigint,bigint,uuid,text,bigint)',
  'beta.apply_rule_transition(bigint,bigint,uuid,text,bigint,integer,text,text)',
  'beta.occurrence_offer_disclosure(bigint,bigint,uuid)']) AS f(sig)));
SELECT t_lr.chk('UG-internal-occurrence-functions-are-not-executable-by-the-gateway',
 NOT EXISTS(SELECT 1 FROM unnest(ARRAY[
  'beta.apply_occurrence_approval(beta.occurrence_offer,beta.occurrence_review,beta.proposal,uuid)',
  'beta.apply_occurrence_skip(beta.occurrence_review,beta.proposal)',
  'beta.occurrence_review_snapshot(beta.occurrence_review)',
  'beta.occurrence_review_candidates(beta.occurrence_review,beta.proposal,timestamptz)',
  'beta.occurrence_receipt(beta.occurrence_offer)','beta.occurrence_binding_for(beta.occurrence_offer,text,bigint)',
  'beta.occurrence_skipped(uuid,timestamptz)','beta.rule_transition_snapshot(uuid,text)',
  'e0035_restore.occurrence_violations(name)']) AS f(sig)
  WHERE has_function_privilege('personal_gateway',f.sig,'EXECUTE')));
SELECT t_lr.chk('UG-gateway-cannot-write-the-occurrence-evidence-tables-directly',
 NOT EXISTS(SELECT 1 FROM unnest(ARRAY['beta.occurrence_review','beta.occurrence_offer','beta.occurrence_offer_pair',
  'beta.occurrence_decision','beta.occurrence_decision_row','beta.occurrence_refusal','beta.occurrence_supersession']) AS t(rel)
  WHERE has_table_privilege('personal_gateway',t.rel,'INSERT,UPDATE,DELETE,TRUNCATE')));
ROLLBACK;
