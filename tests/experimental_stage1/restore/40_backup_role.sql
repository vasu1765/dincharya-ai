-- EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE. Backup-role compatibility. rh_backup stands in for personal_backup
-- (pg_dump -Fc as the backup login needs USAGE and SELECT on every table and sequence, and must not be able to write).
\set ON_ERROR_STOP on
\set QUIET on
\o /dev/null

SELECT e0034_restore.grant_backup_read('rh_backup',ARRAY['e0034_restore']::name[]);   -- the real 0034 would grant on its own tables
SELECT rh_t.t_assert('R30a-backup-role-has-select-on-every-relation-of-the-0034-archive-and-evidence-schema',
 (SELECT count(*) FROM pg_class WHERE relnamespace='rh_ok'::regnamespace AND relkind='r')=8
 AND NOT EXISTS(SELECT FROM e0034_restore.backup_gaps('rh_backup','rh_ok') WHERE problem<>'writable')
 AND NOT EXISTS(SELECT FROM e0034_restore.backup_gaps('rh_backup','e0034_restore') WHERE problem<>'writable'));
SELECT rh_t.t_ok('R30b-backup-role-can-select-every-table-it-needs',
 $$SELECT (SELECT count(*) FROM rh_ok.occurrence)+(SELECT count(*) FROM rh_ok.override_offer)
   +(SELECT count(*) FROM rh_ok.override_pair)+(SELECT count(*) FROM rh_ok.journal_intent)
   +(SELECT count(*) FROM rh_ok.journal_operation)+(SELECT count(*) FROM rh_ok.authority)
   +(SELECT count(*) FROM rh_ok.recovery_epoch_fence)+(SELECT count(*) FROM rh_ok.migration_ledger)
   +(SELECT count(*) FROM e0034_restore.validation_run)$$,'rh_backup');
SELECT rh_t.t_ok('R30c-backup-role-can-read-the-evidence-identity-sequence',
 $$SELECT last_value FROM e0034_restore.validation_run_id_seq$$,'rh_backup');
SELECT rh_t.t_expect('R30d-backup-role-cannot-insert',
 $$INSERT INTO rh_ok.override_offer VALUES(gen_random_uuid(),gen_random_uuid(),'offered',NULL,NULL)$$,'42501','%permission denied%','rh_backup');
SELECT rh_t.t_expect('R30e-backup-role-cannot-update',
 $$UPDATE rh_ok.occurrence SET enabled=false$$,'42501','%permission denied%','rh_backup');
SELECT rh_t.t_expect('R30f-backup-role-cannot-delete',
 $$DELETE FROM rh_ok.journal_operation$$,'42501','%permission denied%','rh_backup');
SELECT rh_t.t_expect('R30g-backup-role-cannot-truncate-evidence',
 $$TRUNCATE e0034_restore.validation_run$$,'42501','%permission denied%','rh_backup');
SELECT rh_t.t_assert('R30h-no-write-privilege-granted-to-backup-role-on-any-relation',
 NOT EXISTS(SELECT FROM e0034_restore.backup_gaps('rh_backup','rh_ok') WHERE problem='writable')
 AND NOT EXISTS(SELECT FROM e0034_restore.backup_gaps('rh_backup','e0034_restore') WHERE problem='writable'));
CREATE TABLE rh_ok.late_table(x integer);   -- a table created by a later migration whose grant was forgotten
SELECT rh_t.t_assert('R30i-table-added-without-backup-grant-is-reported',
 EXISTS(SELECT FROM e0034_restore.backup_gaps('rh_backup','rh_ok') WHERE problem='missing_select' AND relation LIKE '%late_table'));
DROP TABLE rh_ok.late_table;
SELECT rh_t.t_expect('R30j-backup-role-cannot-run-the-validator-or-record-evidence',
 $$SELECT e0034_restore.record_validation('rh_ok','post_fence')$$,'42501','%permission denied%','rh_backup');
SELECT rh_t.t_expect('R30k-backup-role-cannot-call-fence-restore',
 $$SELECT rh_ok.fence_restore()$$,'42501','%permission denied%','rh_backup');
