-- EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE. Archive lifecycle harness, step: PRE-FENCE validation of the CLEAN restored archive.
-- Runs on the restore target after pre-data, data and post-data, BEFORE any fence. Read-only. Labels LC-40, LC-41, LC-42.
-- The validator is the contract's read-only e0034_restore.violations('beta'); nothing is recorded here (fence_with_validation records).
\set ON_ERROR_STOP on
\ir lc_00_assert_helpers.sql
\o /dev/null
SELECT pg_temp.lc_ok('LC-40-valid-archived-overlap-accepted-pre-fence-zero-violations',
 (SELECT count(*) FROM e0034_restore.violations('beta'))=0
 AND e0034_restore.layout('beta')='0034'
 AND (SELECT enabled FROM beta.authority)
 AND (SELECT count(*) FROM beta.recovery_epoch_fence)=0
 AND (SELECT count(*) FROM e0034_restore.validation_run)=0
 AND (SELECT count(*) FROM beta.occurrence WHERE enabled AND override_offer IS NOT NULL)=2);
-- Elapsed: the stamped overlap lies wholly in the past, both rows are still enabled, and the validator examined it (it is a pair
-- the validator would flag if its chain were broken; the refused scenarios prove it would).
SELECT pg_temp.lc_ok('LC-41-elapsed-archived-overlap-accepted-pre-fence',
 EXISTS(SELECT FROM beta.occurrence n JOIN beta.proposal pn ON pn.id=n.rule AND pn.title='LC new ok-elapsed'
        JOIN beta.occurrence q ON q.enabled AND q.override_offer IS NULL AND q.starts<n.ends AND n.starts<q.ends
        JOIN beta.proposal pq ON pq.id=q.rule AND pq.title='LC partner ok-elapsed'
        WHERE n.enabled AND n.override_offer IS NOT NULL AND n.ends<now())
 AND (SELECT count(*) FROM e0034_restore.violations('beta'))=0);
SELECT pg_temp.lc_ok('LC-42-future-archived-overlap-accepted-pre-fence-built-by-the-real-gateway-path',
 EXISTS(SELECT FROM beta.occurrence n JOIN beta.proposal pn ON pn.id=n.rule AND pn.title='LC real new'
        JOIN beta.occurrence q ON q.enabled AND q.override_offer IS NULL AND q.starts<n.ends AND n.starts<q.ends
        JOIN beta.proposal pq ON pq.id=q.rule AND pq.title='LC real partner'
        WHERE n.enabled AND n.override_offer IS NOT NULL AND n.starts>clock_timestamp() AND n.generation=1)
 AND (SELECT count(*) FROM e0034_restore.violations('beta'))=0);
\o
