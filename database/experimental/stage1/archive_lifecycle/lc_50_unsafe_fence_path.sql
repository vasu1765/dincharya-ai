-- Defective archives must be refused at the strict entry point, even with recorded validation.
\set ON_ERROR_STOP on
\ir lc_00_assert_helpers.sql
\o /dev/null
SELECT beta.authority.epoch AS original_epoch, e0034_restore.occurrence_digest('beta') AS original_occurrences
 FROM beta.authority \gset
SELECT gen_random_uuid() AS operation \gset
SELECT e0034_restore.record_validation('beta','pre_fence',:'arch_sha',:'operation',current_database()) AS npre \gset
SELECT pg_temp.lc_require(:'npre'::int>0,'pre-fence evidence recorded violations');
SELECT pg_temp.lc_expect(
 CASE WHEN :'variant'='future' THEN 'LC-70-strict-fence-refuses-future-violations' ELSE 'LC-72-strict-fence-refuses-elapsed-violations' END,
 format('SELECT e0034_restore.fence_with_validation(%L,%L,%L,%L)','beta',:'arch_sha',:'operation',current_database()),
 '42501','pre-fence authorization violations');
-- Trusted-administrator control: manufacture a historical-style fence inside a rolled-back
-- transaction. The independent guard must refuse even if a future violation was disabled.
BEGIN;
ALTER TABLE beta.recovery_epoch_fence DISABLE TRIGGER e0034_prefence_evidence;
INSERT INTO e0034_restore.fence_validation(archive,prior_epoch,validation_id)
 SELECT archive,authority_epoch,id FROM e0034_restore.validation_run WHERE operation_id=:'operation'::uuid;
SELECT beta.fence_restore();
SELECT pg_temp.lc_expect(
 CASE WHEN :'variant'='future' THEN 'LC-71-activation-guard-refuses-future-violations-after-bypassed-fence'
 ELSE 'LC-73-activation-guard-refuses-elapsed-violations-after-bypassed-fence' END,
 'SELECT e0034_restore.activation_guard(''beta'')','42501','pre-fence validation recorded authorization violations');
ROLLBACK;
SELECT pg_temp.lc_require((SELECT enabled AND epoch=:'original_epoch'::uuid FROM beta.authority)
 AND e0034_restore.occurrence_digest('beta')=:'original_occurrences'
 AND NOT EXISTS(SELECT FROM beta.recovery_epoch_fence)
 AND NOT EXISTS(SELECT FROM e0034_restore.fence_validation)
 AND NOT EXISTS(SELECT FROM e0034_restore.validation_run WHERE stage<>'pre_fence'),
 'fence and activation refusals changed neither authority, occurrences, nor recovery state');
\o
