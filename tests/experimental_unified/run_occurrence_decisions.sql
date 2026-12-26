-- EXPERIMENTAL / NOT EXECUTED. Unified native group: occurrence decisions (e0035_03, e0035_04, e0035_05).
-- Run after run_review_inbox.sql on the same fresh disposable candidate, as a superuser (psql -X -v ON_ERROR_STOP=1).
-- Families: approval and skip; stale and changed conflict sets; expired offers; duplicate decisions; paired batch atomicity;
-- civil and lunar (generic, paired) approval paths. Real entry points: beta.reserve_occurrence_offer,
-- beta.finish_occurrence_offer, beta.journal_decide_occurrence (gateway session), beta.attest_journal_intent (attestor session).
-- Every scenario is its own transaction that ends in ROLLBACK. A failed check prints FAIL and raises T0001, which stops the run.
-- Fixture-only writes (documented, never the asserted action): partner occurrences (t_lr.put_occ), the rule preview call row,
-- direct partner/rule UPDATEs that change the world after the offer, offer aging (_age_offer.sql) and one injected member failure
-- (a BEFORE INSERT trigger raising 23505 for one start, scenario pf).
--
-- @@BEGIN-GENERATED-HEADER
-- EXPECTED LABELS (45):
--   UD-approve-reserve-freezes-one-offer-with-its-disclosed-partner
--   UD-approve-reserve-again-returns-the-same-open-offer
--   UD-approve-civil-returns-approved-with-one-written-start
--   UD-approve-civil-stamps-the-reviewed-start-with-the-offer
--   UD-approve-reminder-slots-follow-the-written-occurrences
--   UD-approve-journals-the-approved-marker-and-closes-the-offer
--   UD-approve-leaves-the-disclosed-partner-unchanged
--   UD-approve-reserve-after-the-decision-is-rejected-P2112
--   UD-duplicate-second-approval-of-a-decided-offer-returns-duplicate
--   UD-duplicate-second-approval-writes-only-its-marker
--   UD-duplicate-reusing-a-consumed-intent-is-rejected-42501
--   UD-skip-returns-skipped-and-no-occurrence-is-written
--   UD-skip-records-one-terminal-decision-and-journals-skipped
--   UD-skip-closes-the-withheld-conflict-marker
--   UD-skip-start-is-not-enumerated-again
--   UD-skip-reprojection-does-not-recreate-the-skipped-start
--   UD-duplicate-approval-after-skip-returns-duplicate
--   UD-duplicate-approval-after-skip-writes-no-occurrence
--   UD-stale-added-partner-returns-conflict-set-changed
--   UD-stale-decision-writes-nothing-and-leaves-the-review-open
--   UD-stale-burns-only-its-offer-and-records-the-reason
--   UD-stale-fresh-offer-discloses-the-changed-conflict-set
--   UD-stale-fresh-offer-approves-with-both-partners-disclosed
--   UD-stale-removed-partner-returns-no-conflict
--   UD-stale-removed-partner-records-the-refusal-and-writes-nothing
--   UD-expired-revision-change-returns-revision-changed
--   UD-expired-revision-change-records-the-refusal-and-writes-nothing
--   UD-expired-reserve-after-a-revision-change-returns-no-offer
--   UD-expired-paused-rule-returns-rule-inactive
--   UD-expired-finish-after-expiry-returns-false
--   UD-expired-open-offer-is-retired-and-replaced
--   UD-expired-offer-returns-offer-expired
--   UD-expired-offer-records-the-refusal-and-writes-nothing
--   UD-paired-approval-returns-approved
--   UD-paired-approval-writes-every-member-occurrence
--   UD-paired-approval-stamps-exactly-the-disclosed-pair-row
--   UD-paired-approval-keeps-the-conflict-marker-and-marks-the-rest-materialized
--   UD-paired-approval-lifts-the-sticky-halt
--   UD-paired-member-failure-returns-stale-and-writes-no-member
--   UD-paired-member-failure-leaves-no-slot-bridge-or-marker
--   UD-paired-member-failure-keeps-the-batch-withheld-and-the-review-open
--   UD-lunar-generic-approval-returns-approved
--   UD-lunar-generic-approval-materializes-the-withheld-start-and-keeps-other-starts
--   UD-lunar-generic-skip-returns-skipped-and-writes-no-occurrence
--   UD-lunar-generic-skip-is-permanent-and-not-retried
-- EXPECTED REJECTIONS (label -> SQLSTATE; refusals returned as a status value are not rejections):
--   UD-approve-reserve-after-the-decision-is-rejected-P2112 -> P2112
--   UD-duplicate-reusing-a-consumed-intent-is-rejected-42501 -> 42501
-- @@END-GENERATED-HEADER
\set ON_ERROR_STOP on

-- A. approve a civil withheld start; duplicate action after the approval.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_civil_review('ap',15) AS review \gset
SELECT t_lr.rule_digest(t_lr.fid('ap-partner')) AS pd0 \gset
SELECT t_lr.occ_count(t_lr.fid('ap')) AS n0 \gset
\set tag ap
\set origin 710001
\ir _reserve.sql
SELECT t_lr.chk('UD-approve-reserve-freezes-one-offer-with-its-disclosed-partner',
 (SELECT val FROM t_lr.obs WHERE lbl='fin-ap')='true'
 AND EXISTS(SELECT 1 FROM beta.occurrence_offer o WHERE o.id=:'offer'::uuid AND o.state='offered' AND o.pair_count=1
   AND o.origin=710001 AND o.chat=9001 AND o.bot=9002 AND o.review=:'review'::uuid)
 AND (SELECT count(*) FROM beta.occurrence_offer_pair p WHERE p.offer=:'offer'::uuid)=1);
:gw
SELECT t_u.reserve('res-ap-again',9001,9002,:'review'::uuid);
:su
SELECT t_lr.chk('UD-approve-reserve-again-returns-the-same-open-offer',
 (SELECT val FROM t_lr.obs WHERE lbl='res-ap-again')=:'offer'
 AND (SELECT count(*) FROM beta.occurrence_offer WHERE review=:'review'::uuid)=1);
\set op '00000000-0000-4c35-8000-000000000001'
\set req 810001
\set decision accept_override
\ir _decide.sql
SELECT t_lr.expect_val('UD-approve-civil-returns-approved-with-one-written-start','dec-ap','approved|1|-');
SELECT t_lr.chk('UD-approve-civil-stamps-the-reviewed-start-with-the-offer',
 (SELECT count(*) FROM beta.occurrence o WHERE o.rule=t_lr.fid('ap') AND o.enabled AND o.override_offer=:'offer'::uuid
    AND o.starts=(SELECT conflict_start FROM beta.occurrence_review WHERE id=:'review'::uuid))=1
 AND t_lr.occ_count(t_lr.fid('ap'))=:n0+1
 AND (SELECT count(*) FROM beta.occurrence_decision_row k WHERE k.review=:'review'::uuid)=1);
SELECT t_lr.chk('UD-approve-reminder-slots-follow-the-written-occurrences',
 t_lr.slot_count(t_lr.fid('ap'))=t_lr.occ_count(t_lr.fid('ap')));
SELECT t_lr.chk('UD-approve-journals-the-approved-marker-and-closes-the-offer',
 (SELECT outcome FROM beta.journal_operation WHERE operation=:'op'::uuid)='approved'
 AND (SELECT state FROM beta.occurrence_offer WHERE id=:'offer'::uuid)='approved'
 AND (SELECT operation FROM beta.occurrence_offer WHERE id=:'offer'::uuid)=:'op'::uuid
 AND (SELECT decision FROM beta.occurrence_decision WHERE review=:'review'::uuid)='approved');
SELECT t_lr.chk('UD-approve-leaves-the-disclosed-partner-unchanged',
 t_lr.rule_digest(t_lr.fid('ap-partner'))=:'pd0');
:gw
SELECT t_u.reserve('res-ap-late',9001,9002,:'review'::uuid);
:su
SELECT t_lr.expect('UD-approve-reserve-after-the-decision-is-rejected-P2112','res-ap-late','P2112','%already decided%');
SELECT t_lr.state_digest() AS sd1 \gset
\set op '00000000-0000-4c35-8000-000000000002'
\set req 810002
\set tag ap2
\ir _decide.sql
SELECT t_lr.expect_val('UD-duplicate-second-approval-of-a-decided-offer-returns-duplicate','dec-ap2','duplicate|0|-');
SELECT t_lr.chk('UD-duplicate-second-approval-writes-only-its-marker',
 t_lr.state_digest()=:'sd1'
 AND (SELECT outcome FROM beta.journal_operation WHERE operation=:'op'::uuid)='duplicate'
 AND (SELECT count(*) FROM beta.occurrence_decision)=1
 AND (SELECT operation FROM beta.occurrence_decision WHERE review=:'review'::uuid)='00000000-0000-4c35-8000-000000000001'::uuid);
:gw
SELECT t_u.decide('dec-ap3','00000000-0000-4c35-8000-000000000001'::uuid,9001,9002,:'offer'::uuid,710001,'accept_override',810001);
:su
SELECT t_lr.expect('UD-duplicate-reusing-a-consumed-intent-is-rejected-42501','dec-ap3','42501','%fresh exact journal intent%');
ROLLBACK;

-- B. skip a civil withheld start; approval after the skip is a duplicate.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_civil_review('sk',15) AS review \gset
\set tag sk
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c35-8000-000000000003'
\set req 810003
\set decision skip
\ir _decide.sql
SELECT t_lr.expect_val('UD-skip-returns-skipped-and-no-occurrence-is-written','dec-sk','skipped|0|-');
SELECT t_lr.chk('UD-skip-records-one-terminal-decision-and-journals-skipped',
 (SELECT decision FROM beta.occurrence_decision WHERE review=:'review'::uuid)='skipped'
 AND NOT EXISTS(SELECT 1 FROM beta.occurrence_decision_row WHERE review=:'review'::uuid)
 AND NOT EXISTS(SELECT 1 FROM beta.occurrence o WHERE o.rule=t_lr.fid('sk')
   AND o.starts=(SELECT conflict_start FROM beta.occurrence_review WHERE id=:'review'::uuid))
 AND (SELECT outcome FROM beta.journal_operation WHERE operation=:'op'::uuid)='skipped'
 AND (SELECT state FROM beta.occurrence_offer WHERE id=:'offer'::uuid)='skipped');
SELECT t_lr.chk('UD-skip-closes-the-withheld-conflict-marker',
 NOT EXISTS(SELECT 1 FROM beta.projection_conflict c WHERE c.rule=t_lr.fid('sk')
   AND c.starts=(SELECT conflict_start FROM beta.occurrence_review WHERE id=:'review'::uuid)));
SELECT t_lr.chk('UD-skip-start-is-not-enumerated-again',
 beta.occurrence_skipped(t_lr.fid('sk'),(SELECT conflict_start FROM beta.occurrence_review WHERE id=:'review'::uuid))
 AND NOT EXISTS(SELECT 1 FROM beta.civil_enumerate(t_lr.cur(t_lr.fid('sk')),NULL,now()) e
   WHERE e.cand_starts=(SELECT conflict_start FROM beta.occurrence_review WHERE id=:'review'::uuid)));
SELECT beta.project_candidates(t_lr.cur(t_lr.fid('sk')),true);
SELECT t_lr.chk('UD-skip-reprojection-does-not-recreate-the-skipped-start',
 NOT EXISTS(SELECT 1 FROM beta.occurrence o WHERE o.rule=t_lr.fid('sk')
   AND o.starts=(SELECT conflict_start FROM beta.occurrence_review WHERE id=:'review'::uuid))
 AND t_lr.conflict_count(t_lr.fid('sk'))=0
 AND (SELECT count(*) FROM beta.occurrence_review WHERE rule=t_lr.fid('sk'))=1);
SELECT t_lr.state_digest() AS sd1 \gset
\set op '00000000-0000-4c35-8000-000000000004'
\set req 810004
\set decision accept_override
\set tag sk2
\ir _decide.sql
SELECT t_lr.expect_val('UD-duplicate-approval-after-skip-returns-duplicate','dec-sk2','duplicate|0|-');
SELECT t_lr.chk('UD-duplicate-approval-after-skip-writes-no-occurrence',
 t_lr.state_digest()=:'sd1'
 AND (SELECT decision FROM beta.occurrence_decision WHERE review=:'review'::uuid)='skipped'
 AND (SELECT outcome FROM beta.journal_operation WHERE operation=:'op'::uuid)='duplicate');
ROLLBACK;

-- C. a partner appears after the offer: changed conflict set; the fresh offer then approves with both partners disclosed.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_civil_review('st',15) AS review \gset
\set tag st
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c35-8000-000000000005'
\set req 810005
\set decision accept_override
\set tag st
:at
SELECT t_u.attest(:'op'::uuid,:'offer'::uuid,:'decision',:req);
:su
SELECT t_u.add_partner('st','st-b',time '09:05');
SELECT t_lr.state_digest() AS sd0 \gset
:gw
SELECT t_u.decide('dec-st',:'op'::uuid,9001,9002,:'offer'::uuid,:origin,:'decision',:req);
:su
SELECT t_lr.expect_val('UD-stale-added-partner-returns-conflict-set-changed','dec-st','stale|0|conflict_set_changed');
SELECT t_lr.chk('UD-stale-decision-writes-nothing-and-leaves-the-review-open',
 t_lr.state_digest()=:'sd0'
 AND NOT EXISTS(SELECT 1 FROM beta.occurrence_decision WHERE review=:'review'::uuid)
 AND NOT EXISTS(SELECT 1 FROM beta.occurrence o WHERE o.rule=t_lr.fid('st')
   AND o.starts=(SELECT conflict_start FROM beta.occurrence_review WHERE id=:'review'::uuid)));
SELECT t_lr.chk('UD-stale-burns-only-its-offer-and-records-the-reason',
 (SELECT state FROM beta.occurrence_offer WHERE id=:'offer'::uuid)='stale'
 AND (SELECT reason FROM beta.occurrence_refusal WHERE operation=:'op'::uuid)='conflict_set_changed'
 AND (SELECT outcome FROM beta.journal_operation WHERE operation=:'op'::uuid)='stale');
:gw
SELECT t_u.reserve('res-st2',9001,9002,:'review'::uuid);
:su
SELECT val AS offer2 FROM t_lr.obs WHERE lbl='res-st2' \gset
SELECT t_lr.chk('UD-stale-fresh-offer-discloses-the-changed-conflict-set',
 :'offer2'<>:'offer'
 AND (SELECT pair_count FROM beta.occurrence_offer WHERE id=:'offer2'::uuid)=2
 AND (SELECT count(DISTINCT partner_rule) FROM beta.occurrence_offer_pair WHERE offer=:'offer2'::uuid)=2);
\set offer :offer2
\set origin 710002
:gw
SELECT t_u.finish('fin-st2',9001,9002,:'offer'::uuid,:origin);
:su
\set op '00000000-0000-4c35-8000-000000000006'
\set req 810006
\set tag st2
\ir _decide.sql
SELECT t_lr.expect_val('UD-stale-fresh-offer-approves-with-both-partners-disclosed','dec-st2','approved|1|-');
ROLLBACK;

-- D. the only partner disappears after the offer: no conflict remains.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_civil_review('sn',15) AS review \gset
SELECT o.id AS pocc FROM beta.occurrence o WHERE o.rule=t_lr.fid('sn-partner') \gset
\set tag sn
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c35-8000-000000000007'
\set req 810007
\set decision accept_override
:at
SELECT t_u.attest(:'op'::uuid,:'offer'::uuid,:'decision',:req);
:su
UPDATE beta.occurrence SET enabled=false WHERE id=:pocc;
SELECT t_lr.state_digest() AS sd0 \gset
:gw
SELECT t_u.decide('dec-sn',:'op'::uuid,9001,9002,:'offer'::uuid,:origin,:'decision',:req);
:su
SELECT t_lr.expect_val('UD-stale-removed-partner-returns-no-conflict','dec-sn','stale|0|no_conflict');
SELECT t_lr.chk('UD-stale-removed-partner-records-the-refusal-and-writes-nothing',
 (SELECT reason FROM beta.occurrence_refusal WHERE operation=:'op'::uuid)='no_conflict'
 AND t_lr.state_digest()=:'sd0'
 AND NOT EXISTS(SELECT 1 FROM beta.occurrence_decision WHERE review=:'review'::uuid));
ROLLBACK;

-- E. the rule revision changes after the offer: the offer is expired, never applied.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_civil_review('ex',15) AS review \gset
\set tag ex
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c35-8000-000000000008'
\set req 810008
\set decision accept_override
:at
SELECT t_u.attest(:'op'::uuid,:'offer'::uuid,:'decision',:req);
:su
UPDATE beta.proposal SET revision=revision+1 WHERE id=t_lr.fid('ex');
SELECT t_lr.state_digest() AS sd0 \gset
:gw
SELECT t_u.decide('dec-ex',:'op'::uuid,9001,9002,:'offer'::uuid,:origin,:'decision',:req);
:su
SELECT t_lr.expect_val('UD-expired-revision-change-returns-revision-changed','dec-ex','expired|0|revision_changed');
SELECT t_lr.chk('UD-expired-revision-change-records-the-refusal-and-writes-nothing',
 (SELECT reason FROM beta.occurrence_refusal WHERE operation=:'op'::uuid)='revision_changed'
 AND (SELECT state FROM beta.occurrence_offer WHERE id=:'offer'::uuid)='expired'
 AND t_lr.state_digest()=:'sd0'
 AND NOT EXISTS(SELECT 1 FROM beta.occurrence_decision WHERE review=:'review'::uuid));
:gw
SELECT t_u.reserve('res-ex2',9001,9002,:'review'::uuid);
:su
SELECT t_lr.chk('UD-expired-reserve-after-a-revision-change-returns-no-offer',
 (SELECT val FROM t_lr.obs WHERE lbl='res-ex2')='norow');
ROLLBACK;

-- F. the rule is paused after the offer: the offer is expired.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_civil_review('pa',15) AS review \gset
\set tag pa
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c35-8000-000000000009'
\set req 810009
\set decision accept_override
:at
SELECT t_u.attest(:'op'::uuid,:'offer'::uuid,:'decision',:req);
:su
UPDATE beta.proposal SET state='paused' WHERE id=t_lr.fid('pa');
:gw
SELECT t_u.decide('dec-pa',:'op'::uuid,9001,9002,:'offer'::uuid,:origin,:'decision',:req);
:su
SELECT t_lr.expect_val('UD-expired-paused-rule-returns-rule-inactive','dec-pa','expired|0|rule_inactive');
ROLLBACK;

-- G. the offer outlives its 15 minutes (aged by fixture): finish refuses, the open offer is retired, the decision is expired.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_civil_review('tm',15) AS review \gset
:gw
SELECT beta.acquire() AS gw_ok \gset
SELECT t_u.reserve('res-tm1',9001,9002,:'review'::uuid);
:su
SELECT val AS offer1 FROM t_lr.obs WHERE lbl='res-tm1' \gset
\set offer :offer1
\ir _age_offer.sql
:gw
SELECT t_u.finish('fin-tm1',9001,9002,:'offer1'::uuid,710001);
:su
SELECT t_lr.expect_val('UD-expired-finish-after-expiry-returns-false','fin-tm1','false');
:gw
SELECT t_u.reserve('res-tm2',9001,9002,:'review'::uuid);
:su
SELECT val AS offer2 FROM t_lr.obs WHERE lbl='res-tm2' \gset
SELECT t_lr.chk('UD-expired-open-offer-is-retired-and-replaced',
 :'offer2'<>:'offer1'
 AND (SELECT state FROM beta.occurrence_offer WHERE id=:'offer1'::uuid)='expired'
 AND (SELECT state FROM beta.occurrence_offer WHERE id=:'offer2'::uuid)='offered');
\set offer :offer2
\set origin 710002
:gw
SELECT t_u.finish('fin-tm2',9001,9002,:'offer'::uuid,:origin);
:su
\set op '00000000-0000-4c35-8000-000000000010'
\set req 810010
\set decision accept_override
:at
SELECT t_u.attest(:'op'::uuid,:'offer'::uuid,:'decision',:req);
:su
\ir _age_offer.sql
SELECT t_lr.state_digest() AS sd0 \gset
:gw
SELECT t_u.decide('dec-tm',:'op'::uuid,9001,9002,:'offer'::uuid,:origin,:'decision',:req);
:su
SELECT t_lr.expect_val('UD-expired-offer-returns-offer-expired','dec-tm','expired|0|offer_expired');
SELECT t_lr.chk('UD-expired-offer-records-the-refusal-and-writes-nothing',
 (SELECT reason FROM beta.occurrence_refusal WHERE operation=:'op'::uuid)='offer_expired'
 AND (SELECT state FROM beta.occurrence_offer WHERE id=:'offer'::uuid)='expired'
 AND t_lr.state_digest()=:'sd0'
 AND NOT EXISTS(SELECT 1 FROM beta.occurrence_decision WHERE review=:'review'::uuid));
ROLLBACK;

-- H. paired batch approval: every member occurrence is written together.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_paired_review('pp') AS review \gset
\set tag pp
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c35-8000-000000000011'
\set req 810011
\set decision accept_override
\ir _decide.sql
SELECT t_lr.expect_val('UD-paired-approval-returns-approved','dec-pp','approved|4|-');
SELECT t_lr.chk('UD-paired-approval-writes-every-member-occurrence',
 (SELECT array_agg((o.starts AT TIME ZONE 'Asia/Kolkata')::date ORDER BY o.starts) FROM beta.occurrence o
   WHERE o.rule=t_lr.fid('pp'))
 =ARRAY[t_lr.ist_today()+180,t_lr.ist_today()+181,t_lr.ist_today()+210,t_lr.ist_today()+211]);
:gw
SELECT t_u.replay('replay-pp',9001,9002,:'offer'::uuid,:origin,:'decision',:req);
:su
SELECT t_lr.chk('UD-paired-approval-stamps-exactly-the-disclosed-pair-row',
 (SELECT count(*) FROM beta.occurrence_decision_row k WHERE k.review=:'review'::uuid)=4
 AND (SELECT count(*) FROM beta.override_pair f WHERE f.offer=:'offer'::uuid AND f.new_occurrence IS NOT NULL)=1
 AND (SELECT val FROM t_lr.obs WHERE lbl='replay-pp')='approved|4|-');
SELECT t_lr.chk('UD-paired-approval-keeps-the-conflict-marker-and-marks-the-rest-materialized',
 t_lr.gen_count(t_lr.fid('pp'),'conflict')=1 AND t_lr.gen_count(t_lr.fid('pp'),'materialized')=3);
SELECT t_lr.chk('UD-paired-approval-lifts-the-sticky-halt',
 NOT beta.lunar_conflict_unresolved(t_lr.fid('pp')));
ROLLBACK;

-- I. paired batch failure at the LAST member (injected 23505 on beta_active_start at one start): every member, slot, bridge and marker is rolled back.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_paired_review('pf') AS review \gset
\set tag pf
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c35-8000-000000000012'
\set req 810012
\set decision accept_override
:at
SELECT t_u.attest(:'op'::uuid,:'offer'::uuid,:'decision',:req);
:su
CREATE FUNCTION t_u.fail_member() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NEW.starts=current_setting('t_u.fail_start',true)::timestamptz THEN
  RAISE EXCEPTION 'injected member failure' USING ERRCODE='23505', CONSTRAINT='beta_active_start';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER t_u_fail_member BEFORE INSERT ON beta.occurrence FOR EACH ROW EXECUTE FUNCTION t_u.fail_member();
SELECT set_config('t_u.fail_start',(((t_lr.ist_today()+211)+time '15:30') AT TIME ZONE 'Asia/Kolkata')::text,true);
:gw
SELECT t_u.decide('dec-pf',:'op'::uuid,9001,9002,:'offer'::uuid,:origin,:'decision',:req);
:su
SELECT t_lr.expect_val('UD-paired-member-failure-returns-stale-and-writes-no-member','dec-pf','stale|0|conflict_set_changed');
SELECT t_lr.chk('UD-paired-member-failure-leaves-no-slot-bridge-or-marker',
 t_lr.occ_count(t_lr.fid('pf'))=0 AND t_lr.slot_count(t_lr.fid('pf'))=0
 AND NOT EXISTS(SELECT 1 FROM beta.override_offer WHERE id=:'offer'::uuid)
 AND NOT EXISTS(SELECT 1 FROM beta.override_pair WHERE offer=:'offer'::uuid)
 AND t_lr.gen_count(t_lr.fid('pf'),'materialized')=0);
SELECT t_lr.chk('UD-paired-member-failure-keeps-the-batch-withheld-and-the-review-open',
 NOT EXISTS(SELECT 1 FROM beta.occurrence_decision WHERE review=:'review'::uuid)
 AND beta.lunar_conflict_unresolved(t_lr.fid('pf'))
 AND t_lr.gen_count(t_lr.fid('pf'),'conflict')=1
 AND (SELECT state FROM beta.occurrence_offer WHERE id=:'offer'::uuid)='stale'
 AND (SELECT reason FROM beta.occurrence_refusal WHERE operation=:'op'::uuid)='conflict_set_changed');
ROLLBACK;

-- J. generic (single) lunar approval.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_generic_review('ga') AS review \gset
SELECT t_lr.occ_count(t_lr.fid('ga')) AS n0 \gset
\set tag ga
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c35-8000-000000000013'
\set req 810013
\set decision accept_override
\ir _decide.sql
SELECT t_lr.expect_val('UD-lunar-generic-approval-returns-approved','dec-ga','approved|1|-');
SELECT t_lr.chk('UD-lunar-generic-approval-materializes-the-withheld-start-and-keeps-other-starts',
 t_lr.occ_count(t_lr.fid('ga'))=:n0+1
 AND EXISTS(SELECT 1 FROM beta.occurrence o WHERE o.rule=t_lr.fid('ga') AND o.enabled AND o.override_offer=:'offer'::uuid
   AND o.starts=(SELECT conflict_start FROM beta.occurrence_review WHERE id=:'review'::uuid)));
ROLLBACK;

-- K. generic (single) lunar skip is permanent.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_generic_review('gs') AS review \gset
SELECT t_lr.occ_count(t_lr.fid('gs')) AS n0 \gset
\set tag gs
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c35-8000-000000000014'
\set req 810014
\set decision skip
\ir _decide.sql
SELECT t_lr.expect_val('UD-lunar-generic-skip-returns-skipped-and-writes-no-occurrence','dec-gs','skipped|0|-');
SELECT beta.project_generic_lunar(t_lr.cur(t_lr.fid('gs')),true);
SELECT t_lr.chk('UD-lunar-generic-skip-is-permanent-and-not-retried',
 t_lr.occ_count(t_lr.fid('gs'))=:n0
 AND t_lr.gen_count(t_lr.fid('gs'),'conflict')=1
 AND (SELECT count(*) FROM beta.occurrence_review WHERE rule=t_lr.fid('gs'))=1
 AND NOT EXISTS(SELECT 1 FROM beta.occurrence o WHERE o.rule=t_lr.fid('gs')
   AND o.starts=(SELECT conflict_start FROM beta.occurrence_review WHERE id=:'review'::uuid)));
ROLLBACK;
