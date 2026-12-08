-- EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE. Ordered schema upgrade: 0032 archive -> 0033 -> experimental 0034, with the
-- lineage asserted. The 0033/0034 steps are fixture stand-ins; the 0032 and 0033 checksums are those of the real, unmodified
-- migration files, which the driver hashed read-only and compared with docs/daily-release.sha256.
\set ON_ERROR_STOP on
\set QUIET on
\o /dev/null

SELECT rh_t.new_archive('rh_l1');
SELECT rh_t.occ('rh_l1',1,rh_t.rid(1),rh_t.t_past(),60);
SELECT rh_t.occ('rh_l1',2,rh_t.rid(2),rh_t.t_future(),60);
SELECT rh_t.t_expect('R20a-0034-refused-on-0032-archive-that-skips-0033',
 $$SELECT rh_t.apply_0034('rh_l1')$$,'55000','%requires ledger tip 0033%');
SELECT rh_t.t_assert('R20b-pre0034-archive-validates-clean-with-no-stamps',
 e0034_restore.layout('rh_l1')='pre0034' AND rh_t.vcount('rh_l1')=0);
SELECT rh_t.new_archive('rh_l2');
SELECT rh_t.occ('rh_l2',1,rh_t.rid(1),rh_t.t_past(),60);
SELECT rh_t.occ('rh_l2',2,rh_t.rid(2),rh_t.t_past()+interval '30 minutes',60);
SELECT rh_t.t_assert('R20c-pre0034-archive-overlap-without-evidence-detected',
 e0034_restore.layout('rh_l2')='pre0034' AND rh_t.overlap_count('rh_l2')=1
 AND rh_t.vcount('rh_l2','unauthorized_overlap','no_grant')=1);

SELECT rh_t.apply_0033('rh_l1');
SELECT rh_t.apply_0034('rh_l1');
SELECT rh_t.t_expect('R20d-0033-cannot-be-reapplied',$$SELECT rh_t.apply_0033('rh_l1')$$,'55000','%requires ledger tip 0032%');
SELECT rh_t.t_expect('R20e-0034-cannot-be-reapplied',$$SELECT rh_t.apply_0034('rh_l1')$$,'55000','%requires ledger tip 0033%');
SELECT rh_t.t_assert('R21a-lineage-0032-0033-0034-contiguous-ordered-and-pinned',
 (SELECT array_agg(version ORDER BY seq) FROM rh_l1.migration_ledger)=ARRAY['0032','0033','0034']
 AND (SELECT array_agg(seq ORDER BY seq) FROM rh_l1.migration_ledger)=ARRAY[1,2,3]
 AND (SELECT checksum FROM rh_l1.migration_ledger WHERE version='0032')=rh_t.pin('mig0032_pin')
 AND (SELECT checksum FROM rh_l1.migration_ledger WHERE version='0033')=rh_t.pin('mig0033_pin')
 AND rh_t.pin('mig0032_file')=rh_t.pin('mig0032_pin') AND rh_t.pin('mig0033_file')=rh_t.pin('mig0033_pin')
 AND (SELECT bool_and(applied_at>prev) FROM (SELECT applied_at,lag(applied_at) OVER (ORDER BY seq) AS prev
      FROM rh_l1.migration_ledger) s WHERE prev IS NOT NULL));
SELECT rh_t.t_assert('R21b-upgraded-archive-keeps-rows-with-default-generation-and-no-stamps',
 e0034_restore.layout('rh_l1')='0034' AND rh_t.vcount('rh_l1')=0 AND (SELECT count(*) FROM rh_l1.occurrence)=2
 AND (SELECT bool_and(generation=1 AND override_offer IS NULL) FROM rh_l1.occurrence));

-- Full pipeline on one archive: validate (0032 layout) -> fence -> 0033 -> 0034 under the fence -> post-fence -> activate.
SELECT rh_t.new_archive('rh_l3');
SELECT rh_t.occ('rh_l3',1,rh_t.rid(1),rh_t.t_past(),60);
SELECT rh_t.occ('rh_l3',2,rh_t.rid(2),rh_t.t_future(),60);
SELECT e0034_restore.install_fence_precondition('rh_l3');
SELECT e0034_restore.fence_with_validation('rh_l3');
SELECT e0034_restore.record_validation('rh_l3','post_fence');
SELECT rh_t.t_expect('R22a-activation-refused-before-upgrade-to-0034',
 $$SELECT rh_t.activate('rh_l3')$$,'42501','%0034%');
SELECT rh_t.apply_0033('rh_l3');
SELECT rh_t.apply_0034('rh_l3');
SELECT e0034_restore.record_validation('rh_l3','post_fence');
SELECT rh_t.t_ok('R22b-activation-accepted-after-ordered-upgrade-and-clean-validation',$$SELECT rh_t.activate('rh_l3')$$);
SELECT rh_t.t_assert('R22c-pipeline-order-prefence-fence-0033-0034-postfence-activation',
 (SELECT r.layout='pre0034' AND r.recorded_at<=f.fenced_at AND f.fenced_at<=l3.applied_at AND l3.applied_at<l4.applied_at
   AND l4.applied_at<=p.recorded_at AND p.layout='0034' AND p.recorded_at<=a.recorded_at
  FROM e0034_restore.validation_run r,rh_l3.recovery_epoch_fence f,rh_l3.migration_ledger l3,rh_l3.migration_ledger l4,
   e0034_restore.validation_run p,e0034_restore.validation_run a
  WHERE r.archive='rh_l3' AND r.stage='pre_fence' AND l3.version='0033' AND l4.version='0034'
   AND p.archive='rh_l3' AND p.stage='post_fence' AND p.layout='0034' AND a.archive='rh_l3' AND a.stage='activation')
 AND (SELECT array_agg(version ORDER BY seq) FROM rh_l3.migration_ledger)=ARRAY['0032','0033','0034']);
