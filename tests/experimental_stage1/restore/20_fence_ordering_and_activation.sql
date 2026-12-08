-- EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE. Pre-fence validation, fence, post-fence recheck, activation. Synthetic only.
-- BINDING PROPERTY (Blocker 3): invalid overlap authorization cannot disappear through fencing or disabling before validation.
\set ON_ERROR_STOP on
\set QUIET on
\o /dev/null

-- Valid archive: elapsed pair (1,2) and future pair (3,4), each authorized; row 5 is an unrelated future row.
CREATE FUNCTION rh_t.mk_valid(arch name,with_trigger boolean DEFAULT true) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
 PERFORM rh_t.mk0034(arch);
 PERFORM rh_t.occ(arch,1,rh_t.rid(1),rh_t.t_past(),60);
 PERFORM rh_t.occ(arch,2,rh_t.rid(2),rh_t.t_past()+interval '30 minutes',60);
 PERFORM rh_t.occ(arch,3,rh_t.rid(3),rh_t.t_future(),60);
 PERFORM rh_t.occ(arch,4,rh_t.rid(4),rh_t.t_future()+interval '30 minutes',60);
 PERFORM rh_t.occ(arch,5,rh_t.rid(5),rh_t.t_future()+interval '3 hours',60);
 PERFORM rh_t.grant_overlap(arch,1,2);
 PERFORM rh_t.grant_overlap(arch,3,4);
 PERFORM rh_t.post_data(arch);
 IF with_trigger THEN PERFORM e0034_restore.install_fence_precondition(arch); END IF;
END $$;

-- Invalid archive: pair (1,2) at the elapsed or future base with an UNCONSUMED offer; row 3 future solo; row 4 elapsed solo.
CREATE FUNCTION rh_t.mk_bad(arch name,future_pair boolean) RETURNS void LANGUAGE plpgsql AS $$
DECLARE base timestamptz:=CASE WHEN future_pair THEN rh_t.t_future() ELSE rh_t.t_past() END;
BEGIN
 PERFORM rh_t.mk0034(arch);
 PERFORM rh_t.occ(arch,1,rh_t.rid(1),base,60);
 PERFORM rh_t.occ(arch,2,rh_t.rid(2),base+interval '30 minutes',60);
 PERFORM rh_t.occ(arch,3,rh_t.rid(3),rh_t.t_future()+interval '10 days',60);
 PERFORM rh_t.occ(arch,4,rh_t.rid(4),rh_t.t_past()-interval '10 days',60);
 PERFORM rh_t.grant_overlap(arch,1,2,'unconsumed');
 PERFORM rh_t.post_data(arch);
 PERFORM e0034_restore.install_fence_precondition(arch);
END $$;

-- F1: the invalid pair is FUTURE. Pre-fence validation must see it; the fence then disables it.
SELECT rh_t.mk_bad('rh_f1',true);
SELECT e0034_restore.fence_with_validation('rh_f1') AS pre_n \gset
SELECT rh_t.t_assert('R10a-pre-fence-validation-runs-before-any-disabling',
 :pre_n>0 AND (SELECT count(*) FROM e0034_restore.validation_run r JOIN rh_f1.recovery_epoch_fence f
   ON r.authority_epoch=f.prior_epoch WHERE r.archive='rh_f1' AND r.stage='pre_fence' AND r.recorded_at<=f.fenced_at
   AND r.enabled_occurrences=4 AND r.future_enabled_occurrences=3 AND r.violation_count=:pre_n)=1);

-- A bare fence_restore() without matching pre-fence evidence is refused before it disables anything.
SELECT rh_t.mk_valid('rh_f8');
SELECT rh_t.t_expect('R10b-bare-fence-restore-refused-without-prefence-evidence',
 $$SELECT rh_f8.fence_restore()$$,'42501','%pre-fence validation required%');
SELECT rh_t.t_assert('R10c-refused-fence-left-authority-and-rows-untouched',
 (SELECT enabled FROM rh_f8.authority) AND NOT EXISTS(SELECT FROM rh_f8.recovery_epoch_fence)
 AND (SELECT count(*) FROM rh_f8.occurrence WHERE enabled)=5);
-- Evidence must describe the content that is fenced: disabling a row after validating is refused.
SELECT rh_t.mk_valid('rh_f9');
SELECT e0034_restore.record_validation('rh_f9','pre_fence');
UPDATE rh_f9.occurrence SET enabled=false WHERE id=5;
SELECT rh_t.t_expect('R10d-fence-refused-when-archive-changed-after-validation',
 $$SELECT rh_f9.fence_restore()$$,'42501','%changed since pre-fence validation%');
SELECT rh_t.t_expect('R10e-prefence-stage-refused-once-fenced',
 $$SELECT e0034_restore.record_validation('rh_f1','pre_fence')$$,'55000','%before fence_restore%');

-- Post-fence recheck of F1: the future violation is gone from the data, yet the pre-fence evidence stays and decides.
SELECT e0034_restore.record_validation('rh_f1','post_fence') AS post_n \gset
SELECT rh_t.t_assert('R11a-post-fence-validation-hides-future-violation-hazard-shown',
 :post_n=0 AND rh_t.overlap_count('rh_f1')=0 AND (SELECT count(*) FROM rh_f1.occurrence WHERE enabled)=1
 AND (SELECT violation_count FROM e0034_restore.validation_run WHERE archive='rh_f1' AND stage='pre_fence')=:pre_n);
-- F2: the invalid pair is ELAPSED; the fence cannot touch it, so post-fence validation still sees it.
SELECT rh_t.mk_bad('rh_f2',false);
SELECT e0034_restore.fence_with_validation('rh_f2') AS pre_n2 \gset
SELECT e0034_restore.record_validation('rh_f2','post_fence') AS post_n2 \gset
SELECT rh_t.t_assert('R11b-elapsed-violation-survives-fence-and-post-fence-validation-sees-it',
 :pre_n2>0 AND :post_n2=:pre_n2 AND rh_t.overlap_count('rh_f2')=1);
-- OK archive: clean before and after the fence.
SELECT rh_t.mk_valid('rh_ok');
SELECT e0034_restore.fence_with_validation('rh_ok') AS ok_pre \gset
SELECT e0034_restore.record_validation('rh_ok','post_fence') AS ok_post \gset
SELECT rh_t.t_assert('R11c-post-fence-validation-clean-on-valid-archive',
 :ok_pre=0 AND :ok_post=0 AND (SELECT count(*) FROM e0034_restore.validation_run r JOIN rh_ok.recovery_epoch_fence f
   ON r.authority_epoch=f.epoch WHERE r.archive='rh_ok' AND r.stage='post_fence' AND r.layout='0034'
   AND r.recorded_at>=f.fenced_at AND r.violation_count=0)=1);

-- Activation refusals. Every one is SQLSTATE 42501 and leaves the authority disabled.
SELECT rh_t.t_expect('R12a-activation-refused-when-future-violation-was-hidden-by-fence',
 $$SELECT rh_t.activate('rh_f1')$$,'42501','%pre-fence validation recorded authorization violations%');
SELECT rh_t.t_expect('R12g-activation-refused-with-elapsed-violations',
 $$SELECT rh_t.activate('rh_f2')$$,'42501','%pre-fence validation recorded authorization violations%');
-- Pre-fence and post-fence clean, then a violating row appears before activation: the fresh recheck refuses.
SELECT rh_t.mk_valid('rh_f3');
SELECT e0034_restore.fence_with_validation('rh_f3');
SELECT e0034_restore.record_validation('rh_f3','post_fence');
SELECT rh_t.occ('rh_f3',90,rh_t.rid(90),rh_t.t_past()+interval '10 minutes',60,true,1,gen_random_uuid());
SELECT rh_t.t_expect('R12b-activation-refused-by-fresh-recheck-after-clean-evidence',
 $$SELECT rh_t.activate('rh_f3')$$,'42501','%authorization violations present at activation%');
-- A restore that never ran the validator: fence by bypass, no pre-fence evidence.
SELECT rh_t.mk_valid('rh_f4',false);
SELECT rh_f4.fence_restore();
SELECT e0034_restore.record_validation('rh_f4','post_fence');
SELECT rh_t.t_expect('R12c-activation-refused-without-prefence-evidence',
 $$SELECT rh_t.activate('rh_f4')$$,'42501','%pre-fence validation evidence missing%');
SELECT rh_t.mk_valid('rh_f5');
SELECT e0034_restore.fence_with_validation('rh_f5');
SELECT rh_t.t_expect('R12d-activation-refused-without-postfence-evidence',
 $$SELECT rh_t.activate('rh_f5')$$,'42501','%post-fence validation evidence missing%');
SELECT rh_t.mk_valid('rh_f6');
SELECT rh_t.t_expect('R12e-activation-refused-when-not-fenced',
 $$SELECT rh_t.activate('rh_f6')$$,'42501','%not fenced%');
-- Laundering: validate (bad), disable the bad rows, validate again (clean), fence. The earlier bad run stays authoritative.
SELECT rh_t.mk_bad('rh_f7',true);
SELECT e0034_restore.record_validation('rh_f7','pre_fence');
UPDATE rh_f7.occurrence SET enabled=false WHERE id IN (1,2);
SELECT e0034_restore.fence_with_validation('rh_f7');
SELECT e0034_restore.record_validation('rh_f7','post_fence');
SELECT rh_t.t_assert('R12f1-laundering-attempt-leaves-latest-prefence-run-clean-and-first-run-bad',
 (SELECT array_agg(violation_count>0 ORDER BY id) FROM e0034_restore.validation_run WHERE archive='rh_f7' AND stage='pre_fence')
  =ARRAY[true,false] AND rh_t.vcount('rh_f7')=0);
SELECT rh_t.t_expect('R12f2-activation-refused-despite-clean-revalidation-after-disabling',
 $$SELECT rh_t.activate('rh_f7')$$,'42501','%pre-fence validation recorded authorization violations%');

-- Clean archive activates.
SELECT rh_t.t_ok('R13a-activation-accepted-when-clean',$$SELECT rh_t.activate('rh_ok')$$);
SELECT rh_t.t_assert('R13b-evidence-ordered-and-authority-enabled',
 (SELECT enabled FROM rh_ok.authority)
 AND (SELECT array_agg(stage ORDER BY id) FROM e0034_restore.validation_run WHERE archive='rh_ok')
     =ARRAY['pre_fence','post_fence','activation']
 AND (SELECT max(violation_count) FROM e0034_restore.validation_run WHERE archive='rh_ok')=0);
SELECT rh_t.t_assert('R13c-authorized-elapsed-overlap-survives-fence-and-activation',
 rh_t.overlap_count('rh_ok')=1 AND rh_t.vcount('rh_ok')=0
 AND (SELECT count(*) FROM rh_ok.occurrence WHERE id IN (3,4) AND enabled)=0);
SELECT rh_t.t_expect('R13d-validation-evidence-update-refused',
 $$UPDATE e0034_restore.validation_run SET violation_count=0$$,'42501','%immutable%');
SELECT rh_t.t_expect('R13e-validation-evidence-delete-refused',
 $$DELETE FROM e0034_restore.validation_run$$,'42501','%immutable%');
