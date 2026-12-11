-- EXPERIMENTAL / NOT EXECUTED. Unified native group: occurrence replay, orphan recovery, skip supersession and recovery of the
-- unified authorization state (e0035_03 replay, e0035_04 recovery, supersession and archive validation).
-- Run after run_occurrence_decisions.sql on the same fresh disposable candidate, as a superuser.
-- Real entry points: beta.journal_replay_occurrence, beta.recover_occurrence_intent, beta.supersede_occurrence_skip,
-- beta.occurrence_review_status, e0035_restore.occurrence_violations, e0034_restore.violations (installed text).
-- Every scenario is its own transaction that ends in ROLLBACK. Archive schemas are plain CREATE TABLE AS copies of the live evidence
-- tables inside the scenario (fixture), then tampered where the label says so; the validator is the real function.
--
-- @@BEGIN-GENERATED-HEADER
-- EXPECTED LABELS (43):
--   UV-replay-after-commit-returns-the-stored-approved-outcome
--   UV-replay-writes-nothing
--   UV-replay-with-another-decision-returns-no-row
--   UV-replay-with-another-request-returns-no-row
--   UV-replay-with-the-wrong-origin-returns-no-row
--   UV-replay-by-a-foreign-owner-returns-no-row
--   UV-replay-by-a-non-gateway-session-is-rejected-42501
--   UV-replay-of-a-skip-returns-the-stored-skipped-outcome
--   UV-replay-of-a-stale-refusal-returns-stale-with-its-reason
--   UV-replay-before-the-decision-returns-no-row
--   UV-orphan-decidable-intent-is-refused-recovery-P2111
--   UV-orphan-refused-recovery-writes-no-marker-and-keeps-the-intent
--   UV-orphan-intent-remains-decidable-after-refused-recovery
--   UV-orphan-undecidable-intent-is-closed-with-an-orphaned-marker
--   UV-orphan-recovery-keeps-the-authenticated-intent-unchanged
--   UV-orphan-recovery-retires-the-offer-and-records-the-reason
--   UV-orphan-recovery-applies-no-decision
--   UV-orphan-repeat-recovery-returns-the-stored-outcome-and-writes-nothing
--   UV-orphan-closed-intent-cannot-be-decided-42501
--   UV-orphan-intent-with-a-foreign-receipt-is-rejected-P2110
--   UV-orphan-recovery-by-a-foreign-owner-is-rejected-P0002
--   UV-orphan-unknown-intent-is-rejected-42501
--   UV-orphan-intent-on-a-decided-offer-is-closed-as-duplicate
--   UV-orphan-duplicate-closure-writes-only-its-marker
--   UV-orphan-intent-on-a-retired-offer-is-closed-as-orphaned
--   UV-orphan-retired-offer-is-not-rewritten-by-recovery
--   UV-supersede-after-skip-returns-true
--   UV-supersede-repeat-returns-false
--   UV-supersede-status-reads-superseded
--   UV-supersede-by-a-foreign-owner-is-rejected-P0002
--   UV-supersede-lifts-the-skip-so-the-start-is-withheld-again-without-a-second-review
--   UV-supersede-of-an-undecided-review-is-rejected-P2114
--   UV-supersede-of-a-lunar-skip-is-rejected-P2116
--   UV-archive-clean-approved-decision-has-no-occurrence-violations
--   UV-archive-tampered-offer-is-a-receipt-mismatch
--   UV-archive-decision-without-a-marker-is-unjournaled
--   UV-archive-approval-without-stamped-rows-is-reported
--   UV-archive-stamp-mismatch-is-reported
--   UV-archive-terminal-offer-without-decision-is-reported
--   UV-archive-orphan-intent-is-reported-unresolved
--   UV-archive-without-occurrence-tables-reports-evidence-missing
--   UV-archive-absent-schema-is-rejected-3F000
--   UV-archive-installed-validator-wraps-stage1-and-accepts-approved-bridge-pairs
-- EXPECTED REJECTIONS (label -> SQLSTATE; refusals returned as a status value are not rejections):
--   UV-replay-by-a-non-gateway-session-is-rejected-42501 -> 42501
--   UV-orphan-decidable-intent-is-refused-recovery-P2111 -> P2111
--   UV-orphan-closed-intent-cannot-be-decided-42501 -> 42501
--   UV-orphan-intent-with-a-foreign-receipt-is-rejected-P2110 -> P2110
--   UV-orphan-recovery-by-a-foreign-owner-is-rejected-P0002 -> P0002
--   UV-orphan-unknown-intent-is-rejected-42501 -> 42501
--   UV-supersede-by-a-foreign-owner-is-rejected-P0002 -> P0002
--   UV-supersede-of-an-undecided-review-is-rejected-P2114 -> P2114
--   UV-supersede-of-a-lunar-skip-is-rejected-P2116 -> P2116
--   UV-archive-absent-schema-is-rejected-3F000 -> 3F000
-- @@END-GENERATED-HEADER
\set ON_ERROR_STOP on

-- A. replay after commit returns the stored outcome and writes nothing.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_civil_review('rp',15) AS review \gset
\set tag rp
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c35-8000-000000000015'
\set req 810015
\set decision accept_override
\ir _decide.sql
SELECT t_lr.state_digest() AS sd1, (SELECT count(*) FROM beta.journal_operation) AS jo1,
 (SELECT count(*) FROM beta.journal_intent) AS ji1, (SELECT count(*) FROM beta.occurrence_decision) AS dc1 \gset
:gw
SELECT t_u.replay('rp1',9001,9002,:'offer'::uuid,710001,'accept_override',810015);
SELECT t_u.replay('rp2',9001,9002,:'offer'::uuid,710001,'skip',810015);
SELECT t_u.replay('rp3',9001,9002,:'offer'::uuid,710001,'accept_override',810099);
SELECT t_u.replay('rp4',9001,9002,:'offer'::uuid,710099,'accept_override',810015);
SELECT t_u.replay('rp5',9003,9002,:'offer'::uuid,710001,'accept_override',810015);
:su
SELECT t_u.replay('rp6',9001,9002,:'offer'::uuid,710001,'accept_override',810015);
SELECT t_lr.expect_val('UV-replay-after-commit-returns-the-stored-approved-outcome','rp1','approved|1|-');
SELECT t_lr.chk('UV-replay-writes-nothing',
 t_lr.state_digest()=:'sd1' AND (SELECT count(*) FROM beta.journal_operation)=:jo1
 AND (SELECT count(*) FROM beta.journal_intent)=:ji1 AND (SELECT count(*) FROM beta.occurrence_decision)=:dc1);
SELECT t_lr.expect_val('UV-replay-with-another-decision-returns-no-row','rp2','norow');
SELECT t_lr.expect_val('UV-replay-with-another-request-returns-no-row','rp3','norow');
SELECT t_lr.expect_val('UV-replay-with-the-wrong-origin-returns-no-row','rp4','norow');
SELECT t_lr.expect_val('UV-replay-by-a-foreign-owner-returns-no-row','rp5','norow');
SELECT t_lr.expect('UV-replay-by-a-non-gateway-session-is-rejected-42501','rp6','42501','%gateway fenced%');
ROLLBACK;

-- B. replay of a skip returns the stored skipped outcome.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_civil_review('rs',15) AS review \gset
\set tag rs
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c35-8000-000000000016'
\set req 810016
\set decision skip
\ir _decide.sql
:gw
SELECT t_u.replay('rs1',9001,9002,:'offer'::uuid,710001,'skip',810016);
:su
SELECT t_lr.expect_val('UV-replay-of-a-skip-returns-the-stored-skipped-outcome','rs1','skipped|0|-');
ROLLBACK;

-- C. replay of a stale refusal returns stale with its recorded reason.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_civil_review('rt',15) AS review \gset
\set tag rt
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c35-8000-000000000017'
\set req 810017
\set decision accept_override
:at
SELECT t_u.attest(:'op'::uuid,:'offer'::uuid,:'decision',:req);
:su
SELECT t_u.add_partner('rt','rt-b',time '09:05');
:gw
SELECT t_u.decide('dec-rt',:'op'::uuid,9001,9002,:'offer'::uuid,:origin,:'decision',:req);
:su
SELECT :'offer' AS stale_offer \gset
\set origin 710002
\set tag rt-fresh
\ir _reserve.sql
\set op '00000000-0000-4c35-8000-000000000077'
\set req 810077
\ir _decide.sql
DO $$ BEGIN
 IF (SELECT val FROM t_lr.obs WHERE lbl='dec-rt-fresh') IS DISTINCT FROM 'approved|1|-' THEN
   RAISE EXCEPTION 'fresh offer did not approve after the stale refusal';
 END IF;
END $$;
:gw
SELECT t_u.replay('rt1',9001,9002,:'stale_offer'::uuid,710001,'accept_override',810017);
:su
SELECT t_lr.expect_val('UV-replay-of-a-stale-refusal-returns-stale-with-its-reason','rt1','stale|0|conflict_set_changed');
ROLLBACK;

-- D. replay before any decision returns no row (the offer is still open).
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_civil_review('rb',15) AS review \gset
\set tag rb
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c35-8000-000000000018'
\set req 810018
\set decision accept_override
:at
SELECT t_u.attest(:'op'::uuid,:'offer'::uuid,:'decision',:req);
:gw
SELECT t_u.replay('rb1',9001,9002,:'offer'::uuid,710001,'accept_override',810018);
:su
SELECT t_lr.expect_val('UV-replay-before-the-decision-returns-no-row','rb1','norow');
ROLLBACK;

-- E. orphan intent that is still decidable: recovery refuses, keeps the intent, and the decision still applies.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_civil_review('o1',15) AS review \gset
\set tag o1
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c35-8000-000000000019'
\set req 810019
\set decision accept_override
:at
SELECT t_u.attest(:'op'::uuid,:'offer'::uuid,:'decision',:req);
:su
SELECT md5(j::text) AS ih0 FROM beta.journal_intent j WHERE j.operation=:'op'::uuid \gset
:gw
SELECT t_u.recover('rc1',:'op'::uuid,9001,9002);
:su
SELECT t_lr.expect('UV-orphan-decidable-intent-is-refused-recovery-P2111','rc1','P2111','%still decidable%');
SELECT t_lr.chk('UV-orphan-refused-recovery-writes-no-marker-and-keeps-the-intent',
 NOT EXISTS(SELECT 1 FROM beta.journal_operation WHERE operation=:'op'::uuid)
 AND (SELECT md5(j::text) FROM beta.journal_intent j WHERE j.operation=:'op'::uuid)=:'ih0');
:gw
SELECT t_u.decide('dec-o1',:'op'::uuid,9001,9002,:'offer'::uuid,:origin,:'decision',:req);
:su
SELECT t_lr.expect_val('UV-orphan-intent-remains-decidable-after-refused-recovery','dec-o1','approved|1|-');
ROLLBACK;

-- F. orphan intent whose rule changed: recovery closes it with an orphaned marker, never discarding or applying it.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_civil_review('o2',15) AS review \gset
\set tag o2
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c35-8000-000000000020'
\set req 810020
\set decision accept_override
:at
SELECT t_u.attest(:'op'::uuid,:'offer'::uuid,:'decision',:req);
:su
UPDATE beta.proposal SET revision=revision+1 WHERE id=t_lr.fid('o2');
SELECT md5(j::text) AS ih0 FROM beta.journal_intent j WHERE j.operation=:'op'::uuid \gset
SELECT t_lr.state_digest() AS sd0 \gset
:gw
SELECT t_u.recover('rc2',:'op'::uuid,9001,9002);
:su
SELECT t_lr.expect_val('UV-orphan-undecidable-intent-is-closed-with-an-orphaned-marker','rc2','orphaned');
SELECT t_lr.chk('UV-orphan-recovery-keeps-the-authenticated-intent-unchanged',
 (SELECT md5(j::text) FROM beta.journal_intent j WHERE j.operation=:'op'::uuid)=:'ih0'
 AND (SELECT outcome FROM beta.journal_operation WHERE operation=:'op'::uuid)='orphaned');
SELECT t_lr.chk('UV-orphan-recovery-retires-the-offer-and-records-the-reason',
 (SELECT state FROM beta.occurrence_offer WHERE id=:'offer'::uuid)='expired'
 AND (SELECT operation FROM beta.occurrence_offer WHERE id=:'offer'::uuid)=:'op'::uuid
 AND (SELECT reason FROM beta.occurrence_refusal WHERE operation=:'op'::uuid)='revision_changed');
SELECT t_lr.chk('UV-orphan-recovery-applies-no-decision',
 t_lr.state_digest()=:'sd0' AND NOT EXISTS(SELECT 1 FROM beta.occurrence_decision)
 AND NOT EXISTS(SELECT 1 FROM beta.occurrence_decision_row));
:gw
SELECT t_u.recover('rc3',:'op'::uuid,9001,9002);
SELECT t_u.decide('dec-o2',:'op'::uuid,9001,9002,:'offer'::uuid,:origin,:'decision',:req);
:su
SELECT t_lr.chk('UV-orphan-repeat-recovery-returns-the-stored-outcome-and-writes-nothing',
 (SELECT val FROM t_lr.obs WHERE lbl='rc3')='orphaned' AND (SELECT count(*) FROM beta.journal_operation)=1
 AND (SELECT count(*) FROM beta.occurrence_refusal)=1 AND t_lr.state_digest()=:'sd0');
SELECT t_lr.expect('UV-orphan-closed-intent-cannot-be-decided-42501','dec-o2','42501','%fresh exact journal intent%');
ROLLBACK;

-- G. orphan intent rejections: foreign receipt, foreign owner, unknown intent.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_civil_review('o3',15) AS review \gset
\set tag o3
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c35-8000-000000000021'
:at
SELECT t_u.attest(:'op'::uuid,:'offer'::uuid,'accept_override',810021,true);
:su
:gw
SELECT t_u.recover('rc4',:'op'::uuid,9001,9002);
SELECT t_u.recover('rc5',:'op'::uuid,9003,9002);
SELECT t_u.recover('rc6','00000000-0000-4c35-8000-000000000099'::uuid,9001,9002);
:su
SELECT t_lr.expect('UV-orphan-intent-with-a-foreign-receipt-is-rejected-P2110','rc4','P2110','%receipt differs%');
SELECT t_lr.expect('UV-orphan-recovery-by-a-foreign-owner-is-rejected-P0002','rc5','P0002');
SELECT t_lr.expect('UV-orphan-unknown-intent-is-rejected-42501','rc6','42501','%intent unavailable%');
ROLLBACK;

-- H. orphan intent on an offer another operation already decided is closed as duplicate.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_civil_review('o4',15) AS review \gset
\set tag o4
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c35-8000-000000000022'
\set req 810022
\set decision accept_override
\ir _decide.sql
\set op '00000000-0000-4c35-8000-000000000023'
\set req 810023
:at
SELECT t_u.attest(:'op'::uuid,:'offer'::uuid,:'decision',:req);
:su
SELECT t_lr.state_digest() AS sd0 \gset
:gw
SELECT t_u.recover('rc7',:'op'::uuid,9001,9002);
:su
SELECT t_lr.expect_val('UV-orphan-intent-on-a-decided-offer-is-closed-as-duplicate','rc7','duplicate');
SELECT t_lr.chk('UV-orphan-duplicate-closure-writes-only-its-marker',
 (SELECT outcome FROM beta.journal_operation WHERE operation=:'op'::uuid)='duplicate'
 AND t_lr.state_digest()=:'sd0' AND (SELECT count(*) FROM beta.occurrence_decision)=1);
ROLLBACK;

-- I. orphan intent on an offer that a later reservation retired is closed as orphaned (no refusal, offer untouched).
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_civil_review('o5',15) AS review \gset
\set tag o5
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c35-8000-000000000024'
\set req 810024
\set decision accept_override
:at
SELECT t_u.attest(:'op'::uuid,:'offer'::uuid,:'decision',:req);
:su
SELECT t_u.add_partner('o5','o5-b',time '09:05');
:gw
SELECT t_u.reserve('res-o5b',9001,9002,:'review'::uuid);
SELECT t_u.recover('rc8',:'op'::uuid,9001,9002);
:su
SELECT t_lr.expect_val('UV-orphan-intent-on-a-retired-offer-is-closed-as-orphaned','rc8','orphaned');
SELECT t_lr.chk('UV-orphan-retired-offer-is-not-rewritten-by-recovery',
 (SELECT state FROM beta.occurrence_offer WHERE id=:'offer'::uuid)='stale'
 AND (SELECT operation FROM beta.occurrence_offer WHERE id=:'offer'::uuid) IS NULL
 AND NOT EXISTS(SELECT 1 FROM beta.occurrence_refusal WHERE operation=:'op'::uuid));
ROLLBACK;

-- J. supersession of a civil skip.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_civil_review('sp',15) AS review \gset
\set tag sp
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c35-8000-000000000025'
\set req 810025
\set decision skip
\ir _decide.sql
:gw
SELECT t_u.supersede('sp1',9001,9002,:'review'::uuid);
SELECT t_u.supersede('sp2',9001,9002,:'review'::uuid);
SELECT t_u.status('sp3',9001,9002,:'review'::uuid);
SELECT t_u.supersede('sp4',9003,9002,:'review'::uuid);
:su
SELECT beta.project_candidates(t_lr.cur(t_lr.fid('sp')),true);
SELECT t_lr.expect_val('UV-supersede-after-skip-returns-true','sp1','true');
SELECT t_lr.expect_val('UV-supersede-repeat-returns-false','sp2','false');
SELECT t_lr.expect_val('UV-supersede-status-reads-superseded','sp3','superseded|1');
SELECT t_lr.expect('UV-supersede-by-a-foreign-owner-is-rejected-P0002','sp4','P0002');
SELECT t_lr.chk('UV-supersede-lifts-the-skip-so-the-start-is-withheld-again-without-a-second-review',
 NOT beta.occurrence_skipped(t_lr.fid('sp'),(SELECT conflict_start FROM beta.occurrence_review WHERE id=:'review'::uuid))
 AND t_lr.conflict_count(t_lr.fid('sp'))=1
 AND (SELECT count(*) FROM beta.occurrence_review WHERE rule=t_lr.fid('sp'))=1
 AND NOT EXISTS(SELECT 1 FROM beta.occurrence o WHERE o.rule=t_lr.fid('sp')
   AND o.starts=(SELECT conflict_start FROM beta.occurrence_review WHERE id=:'review'::uuid)));
ROLLBACK;

-- K. supersession is refused for an undecided review and for a lunar skip.
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_civil_review('su',15) AS review \gset
:gw
SELECT beta.acquire() AS gw_ok \gset
SELECT t_u.supersede('su1',9001,9002,:'review'::uuid);
:su
SELECT t_lr.expect('UV-supersede-of-an-undecided-review-is-rejected-P2114','su1','P2114','%no skipped occurrence%');
ROLLBACK;
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_generic_review('sg') AS review \gset
\set tag sg
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c35-8000-000000000026'
\set req 810026
\set decision skip
\ir _decide.sql
:gw
SELECT t_u.supersede('sg1',9001,9002,:'review'::uuid);
:su
SELECT t_lr.expect('UV-supersede-of-a-lunar-skip-is-rejected-P2116','sg1','P2116','%permanent evidence%');
ROLLBACK;

-- L. recovery of the unified authorization state: the archive validator over copies of the live evidence.
BEGIN;
\ir _unified_prelude.sql
CREATE FUNCTION t_u.clone_arch(arch text) RETURNS void LANGUAGE plpgsql AS $$
DECLARE t text;
BEGIN
 EXECUTE format('CREATE SCHEMA %I',arch);
 FOREACH t IN ARRAY ARRAY['journal_intent','journal_operation','occurrence_offer','occurrence_decision',
   'occurrence_decision_row','occurrence_review','occurrence','override_pair'] LOOP
  EXECUTE format('CREATE TABLE %I.%I AS TABLE beta.%I',arch,t,t);
 END LOOP;
END $$;
SELECT t_u.mk_civil_review('ar',15) AS review \gset
\set tag ar
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c35-8000-000000000027'
\set req 810027
\set decision accept_override
\ir _decide.sql
SELECT t_u.clone_arch('t_a1');
SELECT t_u.clone_arch('t_a2');
SELECT t_u.clone_arch('t_a3');
SELECT t_u.clone_arch('t_a4');
SELECT t_u.clone_arch('t_a5');
SELECT t_u.clone_arch('t_a6');
UPDATE t_a2.occurrence_offer SET candidate_digest=repeat('a',64);
DELETE FROM t_a3.journal_operation;
DELETE FROM t_a4.occurrence_decision_row;
UPDATE t_a5.occurrence SET override_offer=NULL WHERE override_offer IS NOT NULL;
DELETE FROM t_a6.occurrence_decision;
\set op '00000000-0000-4c35-8000-000000000028'
\set req 810028
:at
SELECT t_u.attest(:'op'::uuid,:'offer'::uuid,:'decision',:req);
:su
SELECT t_u.clone_arch('t_a7');
CREATE SCHEMA t_a8;
CREATE TABLE t_a8.journal_intent AS TABLE beta.journal_intent;
SELECT t_lr.chk('UV-archive-clean-approved-decision-has-no-occurrence-violations',
 (SELECT count(*) FROM e0035_restore.occurrence_violations('t_a1'))=0);
SELECT t_lr.chk('UV-archive-tampered-offer-is-a-receipt-mismatch',
 (SELECT count(*) FROM e0035_restore.occurrence_violations('t_a2') WHERE reason='receipt_mismatch')=1);
SELECT t_lr.chk('UV-archive-decision-without-a-marker-is-unjournaled',
 (SELECT count(*) FROM e0035_restore.occurrence_violations('t_a3') WHERE reason='decision_unjournaled')=1
 AND (SELECT count(*) FROM e0035_restore.occurrence_violations('t_a3') WHERE reason='intent_unresolved')=1);
SELECT t_lr.chk('UV-archive-approval-without-stamped-rows-is-reported',
 (SELECT count(*) FROM e0035_restore.occurrence_violations('t_a4') WHERE reason='approved_without_stamped_rows')=1);
SELECT t_lr.chk('UV-archive-stamp-mismatch-is-reported',
 (SELECT count(*) FROM e0035_restore.occurrence_violations('t_a5') WHERE reason='stamp_mismatch')=1);
SELECT t_lr.chk('UV-archive-terminal-offer-without-decision-is-reported',
 (SELECT count(*) FROM e0035_restore.occurrence_violations('t_a6') WHERE reason='terminal_offer_without_decision')=1);
SELECT t_lr.chk('UV-archive-orphan-intent-is-reported-unresolved',
 (SELECT count(*) FROM e0035_restore.occurrence_violations('t_a7') WHERE reason='intent_unresolved')=1
 AND (SELECT count(*) FROM e0035_restore.occurrence_violations('t_a7') WHERE reason<>'intent_unresolved')=0);
SELECT t_lr.chk('UV-archive-without-occurrence-tables-reports-evidence-missing',
 (SELECT count(*) FROM e0035_restore.occurrence_violations('t_a8') WHERE reason='evidence_missing')=1);
SELECT t_lr.chk_sqlstate('UV-archive-absent-schema-is-rejected-3F000','3F000',
 'SELECT count(*) FROM e0035_restore.occurrence_violations(''t_absent_archive'')');
SELECT t_lr.chk('UV-archive-installed-validator-wraps-stage1-and-accepts-approved-bridge-pairs',
 position('occurrence_violations' IN pg_get_functiondef('e0034_restore.violations(name)'::regprocedure))>0
 AND position('violations_stage1' IN pg_get_functiondef('e0034_restore.violations(name)'::regprocedure))>0
 AND position('occurrence_review' IN pg_get_functiondef('e0034_restore.violations_stage1(name)'::regprocedure))>0
 AND e0034_restore.accepting_outcomes()=ARRAY['active','replaced']
 AND position('jb.event=''occurrence_review''' IN pg_get_functiondef('e0034_restore.violations_stage1(name)'::regprocedure))>0
 AND position('m.outcome=''approved'' AND EXISTS' IN pg_get_functiondef('e0034_restore.violations_stage1(name)'::regprocedure))>0);
ROLLBACK;
