-- EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE. Archive lifecycle harness, step: post-fence evidence and the activation guard.
-- CLEAN restore target, after lc_41. Order matters and is asserted:
--   1. activation_guard('beta') is REFUSED (42501) while post-fence evidence is missing        -> LC-47
--   2. record_validation('beta','post_fence') returns 0                                          -> LC-48
--   3. activation_guard('beta') now ACCEPTS the clean evidence                                   -> LC-49
-- The guard writes an 'activation' evidence row when it accepts; that row is evidence of a guard run, NOT of an activation: the
-- success marker is only written by the driver after beta.activate_recovered_epoch returned true (lc_43).
\set ON_ERROR_STOP on
\ir lc_00_assert_helpers.sql
\o /dev/null
SELECT pg_temp.lc_expect('LC-47-activation-guard-refuses-42501-while-post-fence-evidence-is-missing',
 'SELECT e0034_restore.activation_guard(''beta'')','42501','%post-fence validation evidence missing%');
SELECT pg_temp.lc_require((SELECT count(*) FROM e0034_restore.validation_run WHERE stage IN ('post_fence','activation'))=0,
  'the refused guard left no post-fence or activation evidence');
SELECT e0034_restore.record_validation('beta','post_fence',:'arch_sha',:'operation',current_database()) AS npost \gset
SELECT pg_temp.lc_ok('LC-48-post-fence-validation-clean-and-recorded-on-the-0034-layout',
 :'npost'='0'
 AND (SELECT count(*) FROM e0034_restore.validation_run WHERE stage='post_fence' AND violation_count=0 AND layout='0034'
      AND authority_epoch=(SELECT epoch FROM beta.authority))=1);
SELECT pg_temp.lc_expect('LC-49-activation-guard-accepts-clean-evidence','SELECT e0034_restore.activation_guard(''beta'')','none');
SELECT pg_temp.lc_require(NOT (SELECT enabled FROM beta.authority),'the guard alone never enables the authority');
\o
