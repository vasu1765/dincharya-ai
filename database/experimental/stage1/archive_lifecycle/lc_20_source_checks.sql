-- EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE. Archive lifecycle harness, step: checks on the seeded BASE source,
-- run by the driver immediately BEFORE pg_dump. Read-only except inside rolled-back subtransactions. psql variable: brole.
-- Labels LC-15 .. LC-22. Synthetic data only.
\set ON_ERROR_STOP on
\ir lc_00_assert_helpers.sql
\o /dev/null
SELECT id::text AS probe FROM beta.proposal WHERE title='LC guard probe' \gset
SELECT pg_temp.lc_require(:'probe' <> '','probe rule exists');

-- The source is clean: every enabled overlap (real future, elapsed) has a complete chain; the lunar rows are not overlaps.
SELECT pg_temp.lc_ok('LC-15-validator-reports-zero-violations-on-the-source-real-elapsed-and-lunar-rows',
 (SELECT count(*) FROM e0034_restore.violations('beta'))=0
 AND (SELECT count(*) FROM beta.occurrence WHERE enabled AND override_offer IS NOT NULL)=2);

-- Nothing that belongs to the restore pipeline exists on the source: no evidence, no fence, no fixture, guard enabled.
SELECT pg_temp.lc_ok('LC-16-source-carries-no-validation-evidence-no-fence-no-fixture-residue-guard-enabled',
 (SELECT count(*) FROM e0034_restore.validation_run)=0
 AND (SELECT count(*) FROM beta.recovery_epoch_fence)=0
 AND (SELECT enabled FROM beta.authority)
 AND to_regnamespace('lc_fix') IS NULL AND to_regnamespace('t_c') IS NULL
 AND (SELECT tgenabled FROM pg_trigger WHERE tgrelid='beta.occurrence'::regclass AND tgname='zz_override_guard')='O'
 AND (SELECT tgenabled FROM pg_trigger WHERE tgrelid='beta.recovery_epoch_fence'::regclass AND tgname='e0034_prefence_evidence')='O');

-- Backup role: SELECT everywhere in the archive schemas, never a write.
SELECT pg_temp.lc_require(EXISTS(SELECT FROM pg_roles WHERE rolname=:'brole'
  AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole AND NOT rolreplication AND NOT rolbypassrls AND NOT rolcanlogin),
  'backup role exists, is unprivileged and has no login');
SELECT pg_temp.lc_ok('LC-17-backup-role-can-select-every-archive-relation-and-write-none',
 (SELECT count(*) FROM e0034_restore.backup_gaps(:'brole','beta'))=0
 AND (SELECT count(*) FROM e0034_restore.backup_gaps(:'brole','e0034_restore'))=0);
-- A missing sequence grant must still be detected in a schema that also has tables and indexes.
BEGIN;
REVOKE SELECT ON SEQUENCE e0034_restore.validation_run_id_seq FROM :"brole";
SELECT pg_temp.lc_require(EXISTS(
 SELECT FROM e0034_restore.backup_gaps(:'brole','e0034_restore')
 WHERE relation='e0034_restore.validation_run_id_seq' AND problem='missing_sequence_select'
),'backup coverage reports a missing sequence grant');
ROLLBACK;
SELECT pg_temp.lc_expect('LC-17b-backup-role-select-succeeds-on-occurrence-and-evidence-tables',
 'SELECT count(*) FROM beta.occurrence o, e0034_restore.validation_run v, beta.override_offer f','none','%',:'brole');
SELECT pg_temp.lc_expect('LC-18-backup-role-insert-with-otherwise-valid-inputs-refused-42501',
 format('INSERT INTO beta.occurrence(rule,starts,enabled) VALUES(%L::uuid,now()+interval ''300 days'',false)',:'probe'),
 '42501','permission denied%',:'brole');
SELECT pg_temp.lc_expect('LC-19-backup-role-update-with-otherwise-valid-inputs-refused-42501',
 format('UPDATE beta.proposal SET title=title WHERE id=%L::uuid',:'probe'),'42501','permission denied%',:'brole');
SELECT pg_temp.lc_expect('LC-20-backup-role-delete-with-otherwise-valid-inputs-refused-42501',
 format('DELETE FROM beta.proposal WHERE id=%L::uuid',:'probe'),'42501','permission denied%',:'brole');
SELECT pg_temp.lc_expect('LC-21-backup-role-truncate-refused-42501','TRUNCATE beta.projection_conflict','42501','permission denied%',:'brole');
SELECT pg_temp.lc_expect('LC-22-backup-role-cannot-call-the-fence-entry-points-42501',
 'SELECT e0034_restore.fence_with_validation(''beta'',NULL,NULL,current_database())','42501','permission denied%',:'brole');
SELECT pg_temp.lc_expect('LC-22b-backup-role-cannot-call-bare-fence-restore-42501','SELECT beta.fence_restore()','42501','permission denied%',:'brole');
\o
