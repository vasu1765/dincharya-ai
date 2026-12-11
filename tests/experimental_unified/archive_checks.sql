\ir ../../database/experimental/stage1/archive_lifecycle/lc_00_assert_helpers.sql
SELECT pg_temp.lc_require(current_setting('server_version_num')::int=170011
 AND inet_server_addr() IS NULL AND :'arch_sha' ~ '^[0-9a-f]{64}$'
 AND EXISTS(SELECT FROM beta.occurrence_decision WHERE decision='approved')
 AND EXISTS(SELECT FROM beta.occurrence_decision WHERE decision='skipped'),
 'exact private unified restore fixture required');

\if :clean
SELECT pg_temp.lc_ok('UN-archive-new-authorization-valid-after-restore',
 NOT EXISTS(SELECT FROM e0034_restore.violations('beta'))
 AND (SELECT count(*) FROM beta.occurrence_decision)=2
 AND (SELECT count(*) FROM beta.occurrence_refusal WHERE reason='conflict_set_changed')=1);
SELECT pg_temp.lc_ok('UN-archive-clean-pre-fence-evidence-bound',
 e0034_restore.record_validation('beta','pre_fence',:'arch_sha',:'operation',current_database())=0);
SELECT e0034_restore.fence_with_validation('beta',:'arch_sha',:'operation',current_database());
SELECT pg_temp.lc_ok('UN-archive-fence-retains-decisions-and-exact-evidence',
 (SELECT NOT enabled FROM beta.authority)
 AND EXISTS(SELECT FROM e0034_restore.fence_validation f
   JOIN e0034_restore.validation_run v ON v.id=f.validation_id
   JOIN beta.recovery_epoch_fence e ON e.prior_epoch=f.prior_epoch
   WHERE v.archive_sha256=:'arch_sha' AND v.operation_id=:'operation'::uuid
     AND v.target_database=current_database() AND v.target_oid=(SELECT oid FROM pg_database WHERE datname=current_database()))
 AND (SELECT count(*) FROM beta.occurrence_decision)=2);

\else
SELECT pg_temp.lc_ok('UN-archive-actual-damaged-backup-reports-receipt-mismatch',
 EXISTS(SELECT FROM e0035_restore.occurrence_violations('beta') v
   JOIN beta.occurrence_offer o ON o.id=v.offer WHERE v.reason='receipt_mismatch' AND o.state='skipped'));
SELECT pg_temp.lc_ok('UN-archive-damaged-pre-fence-evidence-records-violations',
 e0034_restore.record_validation('beta','pre_fence',:'arch_sha',:'operation',current_database())>0);
SELECT pg_temp.lc_expect('UN-archive-damaged-fence-refused-before-mutation',format(
 'SELECT e0034_restore.fence_with_validation(''beta'',%L,%L,current_database())',:'arch_sha',:'operation'),
 '42501','%pre-fence authorization violations%');
SELECT pg_temp.lc_require((SELECT enabled FROM beta.authority)
 AND NOT EXISTS(SELECT FROM beta.recovery_epoch_fence)
 AND NOT EXISTS(SELECT FROM e0034_restore.fence_validation)
 AND (SELECT count(*) FROM beta.occurrence_decision)=2,
 'damaged archive must remain unfenced and decisions unchanged');
\endif
