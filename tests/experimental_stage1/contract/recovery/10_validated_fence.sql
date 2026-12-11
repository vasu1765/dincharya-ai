-- Shared real-schema contract checks. Run on a clean restored archive before the fence.
-- The archive lifecycle driver supplies arch_sha and operation; lc_00_assert_helpers.sql supplies assertions.
SELECT pg_temp.lc_expect('LC-55-validated-fence-refuses-missing-evidence',
 format('SELECT e0034_restore.fence_with_validation(%L,%L,%L,%L)','beta',:'arch_sha',:'operation',current_database()),
 '42501','matching pre-fence validation required');
SELECT e0034_restore.record_validation('beta','pre_fence',:'arch_sha',:'operation',current_database()) AS nviol \gset
SELECT pg_temp.lc_require(:'nviol'='0','clean archive has clean pre-fence evidence');
SELECT pg_temp.lc_expect('LC-56-validated-fence-refuses-archive-digest-mismatch',
 format('SELECT e0034_restore.fence_with_validation(%L,%L,%L,%L)','beta',repeat('0',64),:'operation',current_database()),
 '42501','pre-fence archive digest mismatch');
SELECT pg_temp.lc_expect('LC-57-validated-fence-refuses-target-mismatch',
 format('SELECT e0034_restore.fence_with_validation(%L,%L,%L,%L)','beta',:'arch_sha',:'operation',current_database()||'_other'),
 '42501','recovery target database mismatch');
SELECT pg_temp.lc_expect('LC-58-validated-fence-refuses-different-operation',
 format('SELECT e0034_restore.fence_with_validation(%L,%L,%L,%L)','beta',:'arch_sha',gen_random_uuid(),current_database()),
 '42501','matching pre-fence validation required');
SELECT pg_temp.lc_expect('LC-59-bare-fence-refuses-even-with-clean-evidence',
 'SELECT beta.fence_restore()','42501','validated recovery operation required before fence_restore');
SELECT pg_temp.lc_require((SELECT enabled FROM beta.authority)
 AND NOT EXISTS(SELECT FROM beta.recovery_epoch_fence)
 AND NOT EXISTS(SELECT FROM e0034_restore.fence_validation)
 AND (SELECT occurrence_sha256 FROM e0034_restore.validation_run WHERE operation_id=:'operation'::uuid)
     =e0034_restore.occurrence_digest('beta'),
 'all fencing refusals preceded mutation');
