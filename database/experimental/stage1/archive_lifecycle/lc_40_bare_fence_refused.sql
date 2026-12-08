-- EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE. Archive lifecycle harness, step: a BARE beta.fence_restore() must be refused.
-- Runs on the CLEAN restore target after a clean pre-fence validation and BEFORE fence_with_validation. The refusal comes from the
-- trigger e0034_prefence_evidence (installed by e0034_05 and restored in post-data), which finds no pre_fence evidence row.
-- Label LC-43. The statement runs in a rolled-back subtransaction; the unlabelled preconditions below prove it wrote nothing.
\set ON_ERROR_STOP on
\ir lc_00_assert_helpers.sql
\o /dev/null
SELECT pg_temp.lc_require((SELECT tgenabled FROM pg_trigger WHERE tgrelid='beta.recovery_epoch_fence'::regclass
  AND tgname='e0034_prefence_evidence')='O','fence precondition trigger was restored in post-data and is enabled');
SELECT pg_temp.lc_expect('LC-43-bare-fence-restore-refused-42501-until-pre-fence-evidence-exists',
 'SELECT beta.fence_restore()','42501','%pre-fence validation required before fence_restore%');
SELECT pg_temp.lc_require((SELECT count(*) FROM beta.recovery_epoch_fence)=0 AND (SELECT enabled FROM beta.authority)
  AND (SELECT count(*) FROM e0034_restore.validation_run)=0
  AND (SELECT count(*) FROM beta.occurrence WHERE enabled AND starts>clock_timestamp())>0,
  'the refused bare fence changed nothing: no fence row, authority still enabled, future rows still enabled');
\o
