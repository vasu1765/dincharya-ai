-- EXPERIMENTAL / NOT EXECUTED. Unified native group: approval of the LEGACY recurrence paths (annual lunar and monthly Dashami)
-- through the occurrence review path (e0035_00 legacy enumeration, e0035_03 and e0035_05 approval). Run after
-- run_occurrence_recovery.sql on the same fresh disposable candidate, as a superuser (psql -X -v ON_ERROR_STOP=1).
-- Real entry points: beta.project_lunar (writes the occurrences and the withheld conflict; the installed capture trigger writes the
-- legacy-path review), beta.reserve_occurrence_offer, beta.finish_occurrence_offer, beta.journal_decide_occurrence (gateway
-- session), beta.journal_replay_occurrence, beta.attest_journal_intent (attestor session), via _reserve.sql and _decide.sql.
-- Every scenario is its own transaction that ends in ROLLBACK. A failed check prints FAIL and raises T0001, which stops the run.
-- Fixture-only writes (documented, never the asserted action): the synthetic lunar_reference row (annual), the partner occurrences
-- (t_lr.put_occ), the rule preview call row, and the intent with a corrupted receipt (t_u.attest bad_receipt).
-- A changed conflict set is a returned refusal (status stale, reason conflict_set_changed), not a raised SQLSTATE: the internal
-- P2103 of the approval writer is caught by the decision function and converted. The only raised SQLSTATE here is 42501.
--
-- @@BEGIN-GENERATED-HEADER
-- EXPECTED LABELS (25):
--   UD-legacy-capture-records-one-review-on-the-legacy-path
--   UD-legacy-reserve-freezes-one-receipt-bound-offer-with-its-disclosed-partner
--   UD-legacy-approval-returns-approved-with-one-written-start
--   UD-legacy-approval-stamps-the-reviewed-start-with-the-offer
--   UD-legacy-approval-journals-the-offer-receipt-and-closes-the-offer
--   UD-legacy-approval-writes-the-reminder-slot-of-the-written-occurrence
--   UD-legacy-approval-leaves-the-disclosed-partner-unchanged
--   UD-legacy-approval-closes-the-withheld-conflict-marker
--   UD-legacy-reprojection-after-approval-adds-nothing
--   UD-legacy-replay-returns-the-stored-approved-outcome
--   UD-legacy-replay-writes-nothing
--   UD-legacy-replay-with-another-request-returns-no-row
--   UD-legacy-replay-with-the-wrong-origin-returns-no-row
--   UD-legacy-second-approval-of-the-decided-offer-returns-duplicate
--   UD-legacy-second-approval-writes-only-its-marker
--   UD-legacy-stale-added-partner-returns-conflict-set-changed
--   UD-legacy-stale-decision-writes-nothing-and-leaves-the-review-open
--   UD-legacy-stale-burns-only-its-offer-and-records-the-reason
--   UD-legacy-stale-fresh-offer-discloses-the-changed-conflict-set
--   UD-legacy-stale-fresh-offer-approves-with-both-partners-disclosed
--   UD-legacy-intent-with-a-foreign-receipt-is-rejected-42501
--   UD-legacy-foreign-receipt-wrote-nothing
--   UD-legacy-monthly-dashami-capture-is-on-the-legacy-path
--   UD-legacy-monthly-dashami-approval-returns-approved
--   UD-legacy-monthly-dashami-approval-stamps-only-the-reviewed-day
-- EXPECTED REJECTIONS (label -> SQLSTATE; refusals returned as a status value are not rejections):
--   UD-legacy-intent-with-a-foreign-receipt-is-rejected-42501 -> 42501
-- @@END-GENERATED-HEADER
\set ON_ERROR_STOP on

-- A. approval of an annual lunar legacy occurrence through the review path: receipt-bound offer, journal, partner, reprojection.
BEGIN;
\ir _unified_prelude.sql
\ir _legacy_fixtures.sql
SELECT t_u.mk_legacy_review('lg','annual') AS review \gset
SELECT t_lr.chk('UD-legacy-capture-records-one-review-on-the-legacy-path',
 (SELECT path FROM beta.occurrence_review WHERE id=:'review'::uuid)='legacy'
 AND (SELECT count(*) FROM beta.occurrence_review WHERE rule=t_lr.fid('lg'))=1
 AND (SELECT jsonb_array_length(candidates) FROM beta.occurrence_review WHERE id=:'review'::uuid)=1
 AND t_lr.conflict_count(t_lr.fid('lg'))=1
 AND t_lr.occ_count(t_lr.fid('lg'))=0);
SELECT t_lr.rule_digest(t_lr.fid('lg-partner')) AS pd0 \gset
\set tag lg
\set origin 710001
\ir _reserve.sql
SELECT t_lr.chk('UD-legacy-reserve-freezes-one-receipt-bound-offer-with-its-disclosed-partner',
 (SELECT val FROM t_lr.obs WHERE lbl='fin-lg')='true'
 AND EXISTS(SELECT 1 FROM beta.occurrence_offer o WHERE o.id=:'offer'::uuid AND o.state='offered' AND o.pair_count=1
   AND o.origin=710001 AND o.chat=9001 AND o.bot=9002 AND o.review=:'review'::uuid AND o.rule=t_lr.fid('lg'))
 AND (SELECT count(*) FROM beta.occurrence_offer_pair p WHERE p.offer=:'offer'::uuid
      AND p.partner_rule=t_lr.fid('lg-partner'))=1);
\set op '00000000-0000-4c37-8000-000000000001'
\set req 850001
\set decision accept_override
\ir _decide.sql
SELECT t_lr.expect_val('UD-legacy-approval-returns-approved-with-one-written-start','dec-lg','approved|1|-');
SELECT t_lr.chk('UD-legacy-approval-stamps-the-reviewed-start-with-the-offer',
 (SELECT count(*) FROM beta.occurrence o WHERE o.rule=t_lr.fid('lg') AND o.enabled AND o.override_offer=:'offer'::uuid
    AND o.starts=(SELECT conflict_start FROM beta.occurrence_review WHERE id=:'review'::uuid))=1
 AND t_lr.occ_count(t_lr.fid('lg'))=1
 AND (SELECT count(*) FROM beta.occurrence_decision_row k WHERE k.review=:'review'::uuid)=1);
SELECT t_lr.chk('UD-legacy-approval-journals-the-offer-receipt-and-closes-the-offer',
 (SELECT outcome FROM beta.journal_operation WHERE operation=:'op'::uuid)='approved'
 AND (SELECT j.binding_text::jsonb->'evidence'->>'receipt_sha256' FROM beta.journal_intent j WHERE j.operation=:'op'::uuid)
   =beta.occurrence_receipt((SELECT o FROM beta.occurrence_offer o WHERE o.id=:'offer'::uuid))
 AND (SELECT j.binding_text::jsonb->'object'->>'offer_id' FROM beta.journal_intent j WHERE j.operation=:'op'::uuid)=:'offer'
 AND (SELECT state FROM beta.occurrence_offer WHERE id=:'offer'::uuid)='approved'
 AND (SELECT operation FROM beta.occurrence_offer WHERE id=:'offer'::uuid)=:'op'::uuid
 AND (SELECT decision FROM beta.occurrence_decision WHERE review=:'review'::uuid)='approved');
SELECT t_lr.chk('UD-legacy-approval-writes-the-reminder-slot-of-the-written-occurrence',
 t_lr.slot_count(t_lr.fid('lg'))=t_lr.occ_count(t_lr.fid('lg')) AND t_lr.slot_count(t_lr.fid('lg'))=1);
SELECT t_lr.chk('UD-legacy-approval-leaves-the-disclosed-partner-unchanged',
 t_lr.rule_digest(t_lr.fid('lg-partner'))=:'pd0');
SELECT t_lr.chk('UD-legacy-approval-closes-the-withheld-conflict-marker',
 t_lr.conflict_count(t_lr.fid('lg'))=0);
SELECT t_lr.rule_digest(t_lr.fid('lg')) AS rd1 \gset
SELECT beta.project_lunar(t_lr.cur(t_lr.fid('lg')));
SELECT t_lr.chk('UD-legacy-reprojection-after-approval-adds-nothing',
 t_lr.rule_digest(t_lr.fid('lg'))=:'rd1' AND (SELECT count(*) FROM beta.occurrence_review WHERE rule=t_lr.fid('lg'))=1);
ROLLBACK;

-- B. the same offer replayed: the stored outcome, no writes; a second attested decision of the decided offer is only a marker.
BEGIN;
\ir _unified_prelude.sql
\ir _legacy_fixtures.sql
SELECT t_u.mk_legacy_review('lr','annual') AS review \gset
\set tag lr
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c37-8000-000000000002'
\set req 850002
\set decision accept_override
\ir _decide.sql
SELECT t_lr.state_digest() AS sd1, (SELECT count(*) FROM beta.journal_operation) AS jo1,
 (SELECT count(*) FROM beta.journal_intent) AS ji1, (SELECT count(*) FROM beta.occurrence_decision) AS dc1 \gset
:gw
SELECT t_u.replay('lr1',9001,9002,:'offer'::uuid,710001,'accept_override',850002);
SELECT t_u.replay('lr2',9001,9002,:'offer'::uuid,710001,'accept_override',850099);
SELECT t_u.replay('lr3',9001,9002,:'offer'::uuid,710099,'accept_override',850002);
:su
SELECT t_lr.expect_val('UD-legacy-replay-returns-the-stored-approved-outcome','lr1','approved|1|-');
SELECT t_lr.chk('UD-legacy-replay-writes-nothing',
 t_lr.state_digest()=:'sd1' AND (SELECT count(*) FROM beta.journal_operation)=:jo1
 AND (SELECT count(*) FROM beta.journal_intent)=:ji1 AND (SELECT count(*) FROM beta.occurrence_decision)=:dc1);
SELECT t_lr.expect_val('UD-legacy-replay-with-another-request-returns-no-row','lr2','norow');
SELECT t_lr.expect_val('UD-legacy-replay-with-the-wrong-origin-returns-no-row','lr3','norow');
\set op '00000000-0000-4c37-8000-000000000003'
\set req 850003
\set tag lr2
\ir _decide.sql
SELECT t_lr.expect_val('UD-legacy-second-approval-of-the-decided-offer-returns-duplicate','dec-lr2','duplicate|0|-');
SELECT t_lr.chk('UD-legacy-second-approval-writes-only-its-marker',
 t_lr.state_digest()=:'sd1'
 AND (SELECT outcome FROM beta.journal_operation WHERE operation=:'op'::uuid)='duplicate'
 AND (SELECT count(*) FROM beta.occurrence_decision)=:dc1);
ROLLBACK;

-- C. the conflict set of a legacy occurrence changes after the offer: stale, nothing written; the fresh offer approves.
BEGIN;
\ir _unified_prelude.sql
\ir _legacy_fixtures.sql
SELECT t_u.mk_legacy_review('lc','annual') AS review \gset
\set tag lc
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c37-8000-000000000004'
\set req 850004
\set decision accept_override
:at
SELECT t_u.attest(:'op'::uuid,:'offer'::uuid,:'decision',:req);
:su
SELECT t_u.add_partner_for_review('lc-b',:'review'::uuid,time '06:05');
SELECT t_lr.state_digest() AS sd0 \gset
:gw
SELECT t_u.decide('dec-lc',:'op'::uuid,9001,9002,:'offer'::uuid,:origin,:'decision',:req);
:su
SELECT t_lr.expect_val('UD-legacy-stale-added-partner-returns-conflict-set-changed','dec-lc','stale|0|conflict_set_changed');
SELECT t_lr.chk('UD-legacy-stale-decision-writes-nothing-and-leaves-the-review-open',
 t_lr.state_digest()=:'sd0'
 AND NOT EXISTS(SELECT 1 FROM beta.occurrence_decision WHERE review=:'review'::uuid)
 AND t_lr.occ_count(t_lr.fid('lc'))=0 AND t_lr.conflict_count(t_lr.fid('lc'))=1);
SELECT t_lr.chk('UD-legacy-stale-burns-only-its-offer-and-records-the-reason',
 (SELECT state FROM beta.occurrence_offer WHERE id=:'offer'::uuid)='stale'
 AND (SELECT reason FROM beta.occurrence_refusal WHERE operation=:'op'::uuid)='conflict_set_changed'
 AND (SELECT outcome FROM beta.journal_operation WHERE operation=:'op'::uuid)='stale');
:gw
SELECT t_u.reserve('res-lc2',9001,9002,:'review'::uuid);
:su
SELECT val AS offer2 FROM t_lr.obs WHERE lbl='res-lc2' \gset
SELECT t_lr.chk('UD-legacy-stale-fresh-offer-discloses-the-changed-conflict-set',
 :'offer2'<>:'offer'
 AND (SELECT pair_count FROM beta.occurrence_offer WHERE id=:'offer2'::uuid)=2
 AND (SELECT count(DISTINCT partner_rule) FROM beta.occurrence_offer_pair WHERE offer=:'offer2'::uuid)=2);
\set offer :offer2
\set origin 710002
:gw
SELECT t_u.finish('fin-lc2',9001,9002,:'offer'::uuid,:origin);
:su
\set op '00000000-0000-4c37-8000-000000000005'
\set req 850005
\set tag lc2
\ir _decide.sql
SELECT t_lr.expect_val('UD-legacy-stale-fresh-offer-approves-with-both-partners-disclosed','dec-lc2','approved|1|-');
ROLLBACK;

-- D. an intent that carries a foreign receipt never approves a legacy occurrence.
BEGIN;
\ir _unified_prelude.sql
\ir _legacy_fixtures.sql
SELECT t_u.mk_legacy_review('lb','annual') AS review \gset
\set tag lb
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c37-8000-000000000006'
\set req 850006
:at
SELECT t_u.attest(:'op'::uuid,:'offer'::uuid,'accept_override',:req,true);
:su
SELECT t_lr.state_digest() AS sd0 \gset
:gw
SELECT t_u.decide('dec-lb',:'op'::uuid,9001,9002,:'offer'::uuid,:origin,'accept_override',:req);
:su
SELECT t_lr.expect('UD-legacy-intent-with-a-foreign-receipt-is-rejected-42501','dec-lb','42501','%fresh exact journal intent%');
SELECT t_lr.chk('UD-legacy-foreign-receipt-wrote-nothing',
 t_lr.state_digest()=:'sd0' AND NOT EXISTS(SELECT 1 FROM beta.journal_operation)
 AND NOT EXISTS(SELECT 1 FROM beta.occurrence_decision)
 AND (SELECT state FROM beta.occurrence_offer WHERE id=:'offer'::uuid)='offered');
ROLLBACK;

-- E. approval of a monthly Dashami legacy occurrence (the other legacy source): only the reviewed day is written.
BEGIN;
\ir _unified_prelude.sql
\ir _legacy_fixtures.sql
SELECT t_u.mk_legacy_review('ld','monthly') AS review \gset
SELECT t_lr.chk('UD-legacy-monthly-dashami-capture-is-on-the-legacy-path',
 (SELECT path FROM beta.occurrence_review WHERE id=:'review'::uuid)='legacy'
 AND (SELECT count(*) FROM beta.occurrence_review WHERE rule=t_lr.fid('ld'))=1
 AND t_lr.conflict_count(t_lr.fid('ld'))=1);
SELECT t_lr.occ_count(t_lr.fid('ld')) AS n0 \gset
\set tag ld
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c37-8000-000000000007'
\set req 850007
\set decision accept_override
\ir _decide.sql
SELECT t_lr.expect_val('UD-legacy-monthly-dashami-approval-returns-approved','dec-ld','approved|1|-');
SELECT t_lr.chk('UD-legacy-monthly-dashami-approval-stamps-only-the-reviewed-day',
 (SELECT count(*) FROM beta.occurrence o WHERE o.rule=t_lr.fid('ld') AND o.override_offer=:'offer'::uuid
    AND o.starts=(SELECT conflict_start FROM beta.occurrence_review WHERE id=:'review'::uuid))=1
 AND (SELECT count(*) FROM beta.occurrence o WHERE o.rule=t_lr.fid('ld') AND o.override_offer IS NOT NULL)=1
 AND t_lr.occ_count(t_lr.fid('ld'))=:n0+1
 AND t_lr.conflict_count(t_lr.fid('ld'))=0);
ROLLBACK;
