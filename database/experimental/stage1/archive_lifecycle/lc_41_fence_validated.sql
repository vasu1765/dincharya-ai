-- EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE. Archive lifecycle harness, step: the ONLY permitted fence.
-- Runs on the CLEAN restore target after lc_30 (clean) and lc_40 (bare fence refused). psql variable: src_occ_digest = the
-- e0034_restore.occurrence_digest('beta') computed on the SOURCE by the driver. Labels LC-44, LC-45, LC-46.
-- The same archive digest and operation bind evidence to the strict fencing entry point.
\set ON_ERROR_STOP on
\ir lc_00_assert_helpers.sql
\o /dev/null
\if :prepare
\ir ../../../../tests/experimental_stage1/contract/recovery/10_validated_fence.sql
\else
SELECT authority_epoch AS ep_before FROM e0034_restore.validation_run
 WHERE stage='pre_fence' AND operation_id=:'operation'::uuid \gset
SELECT pg_temp.lc_ok('LC-44-fence-with-validation-recorded-clean-pre-fence-evidence-then-fenced',
 (SELECT count(*) FROM beta.recovery_epoch_fence f WHERE f.prior_epoch=:'ep_before'::uuid AND f.epoch=(SELECT epoch FROM beta.authority))=1
 AND NOT (SELECT enabled FROM beta.authority)
 AND (SELECT count(*) FROM e0034_restore.validation_run WHERE stage='pre_fence' AND violation_count=0 AND authority_epoch=:'ep_before'::uuid
      AND layout='0034' AND archive='beta' AND archive_sha256=:'arch_sha' AND operation_id=:'operation'::uuid)=1
 AND (SELECT count(*) FROM e0034_restore.fence_validation)=1
 AND (SELECT count(*) FROM e0034_restore.validation_run)=1);
SELECT pg_temp.lc_ok('LC-45-fence-disabled-every-future-row-and-left-elapsed-rows-enabled',
 (SELECT count(*) FROM beta.occurrence WHERE enabled AND starts>clock_timestamp())=0
 AND NOT EXISTS(SELECT FROM beta.occurrence n JOIN beta.proposal p ON p.id=n.rule AND p.title='LC real new' WHERE n.enabled)
 AND EXISTS(SELECT FROM beta.occurrence n JOIN beta.proposal p ON p.id=n.rule AND p.title='LC new ok-elapsed' WHERE n.enabled AND n.override_offer IS NOT NULL)
 AND EXISTS(SELECT FROM beta.occurrence n JOIN beta.proposal p ON p.id=n.rule AND p.title='LC partner ok-elapsed' WHERE n.enabled)
 AND (SELECT count(*) FROM beta.slot WHERE state IN ('pending','sending'))=0);
SELECT pg_temp.lc_ok('LC-86-restore-fences-earlier-epoch-intent-without-changing-authenticated-history',
 (SELECT state FROM beta.override_intent_state WHERE operation='00000000-0000-4c08-8000-000000000032')='fenced'
 AND NOT EXISTS(SELECT FROM beta.journal_operation WHERE operation='00000000-0000-4c08-8000-000000000032'));
-- Content binding of the pre-fence evidence: the digest the validator stored equals the digest computed on the SOURCE database.
SELECT pg_temp.lc_ok('LC-46-pre-fence-evidence-occurrence-digest-equals-the-source-digest',
 (SELECT occurrence_sha256 FROM e0034_restore.validation_run WHERE stage='pre_fence')=:'src_occ_digest'
 AND :'src_occ_digest'~'^[0-9a-f]{64}$');
\endif
\o
