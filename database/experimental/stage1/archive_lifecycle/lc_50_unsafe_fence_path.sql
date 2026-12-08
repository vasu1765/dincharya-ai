-- EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE. Archive lifecycle harness, step: DEMONSTRATE that fencing a defective archive
-- would hide (or not hide) its violations, and that the activation guard still refuses it.
-- This is NOT the pipeline. The driver never fences a defective archive; it restores the same defective archive a SECOND time into
-- a throwaway target (_rhf / _rhe) and runs this file there, to prove two facts the pre-fence rule rests on:
--   future  : record_validation('pre_fence') records violations, a bare fence_restore() is PERMITTED by the evidence trigger (the
--             evidence exists and matches: containment must stay possible), the fence disables every future violator, so
--             post-fence validation reports ZERO and looks clean (LC-70) ... yet activation_guard refuses (42501) because the
--             pre-fence evidence recorded violations and later fencing never clears them (LC-71);
--   elapsed : an elapsed violation is NOT disabled by the fence: post-fence validation still reports it (LC-72) and the guard
--             refuses (LC-73).
-- psql variable: variant = future | elapsed. The authority stays disabled; nothing is activated; the target is discarded.
\set ON_ERROR_STOP on
\ir lc_00_assert_helpers.sql
\o /dev/null
SELECT (:'variant'='future') AS is_future, (:'variant'='elapsed') AS is_elapsed \gset
SELECT pg_temp.lc_require(:'is_future'::boolean OR :'is_elapsed'::boolean,'variant must be future or elapsed');
SELECT pg_temp.lc_require((SELECT count(*) FROM beta.recovery_epoch_fence)=0 AND (SELECT count(*) FROM e0034_restore.validation_run)=0,
  'unsafe-path target is pre-fence');
SELECT e0034_restore.record_validation('beta','pre_fence') AS npre \gset
SELECT pg_temp.lc_require(:'npre'::int>0,'pre-fence evidence recorded violations');
SELECT beta.fence_restore();
SELECT e0034_restore.record_validation('beta','post_fence') AS npost \gset
\if :is_future
SELECT pg_temp.lc_ok('LC-70-a-fence-would-hide-the-future-violations-post-fence-validation-reports-zero',
 :'npre'::int=7 AND :'npost'='0'
 AND (SELECT count(*) FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule AND p.title LIKE 'LC new bf-%' WHERE o.enabled)=0);
SELECT pg_temp.lc_expect('LC-71-activation-guard-still-refuses-42501-because-pre-fence-evidence-recorded-violations',
 'SELECT e0034_restore.activation_guard(''beta'')','42501','%pre-fence validation recorded authorization violations%');
\else
SELECT pg_temp.lc_ok('LC-72-an-elapsed-violation-is-not-hidden-by-a-fence-post-fence-validation-still-reports-it',
 :'npre'::int=2 AND :'npost'::int=2
 AND (SELECT count(*) FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule AND p.title='LC new be-unconsumed' WHERE o.enabled)=1);
SELECT pg_temp.lc_expect('LC-73-activation-guard-refuses-42501-for-the-elapsed-violation',
 'SELECT e0034_restore.activation_guard(''beta'')','42501','%pre-fence validation recorded authorization violations%');
\endif
SELECT pg_temp.lc_require(NOT (SELECT enabled FROM beta.authority) AND (SELECT count(*) FROM e0034_restore.validation_run WHERE stage='activation')=0,
  'the refused guard recorded no activation evidence and nothing is enabled');
\o
