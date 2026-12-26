-- EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE. Archive lifecycle harness, step: reviewed activation through the REAL functions.
-- CLEAN restore target, after lc_42. psql variable: arch_sha = SHA-256 of the archive file actually restored (the contract's
-- SHA-256 is carried by both validation evidence and the reviewed activation).
--   beta.attest_recovery_activation (session_user personal_journal_attestor, member of personal_recovery_activation_test)
--   beta.activate_recovered_epoch   (session_user personal_operator,         member of personal_recovery_activation_test)
-- Both pass through the replaced beta.check_activation_plan -> e0034_restore.activation_guard. The checkpoint, tip, activation and
-- owner digests are SYNTHETIC constants derived from the epoch: the journal tip custody and the owner signature are Python/native-only
-- (dincharya/recovery_activation.py) and not exercised here. Labels LC-50, LC-51, LC-54. The driver writes the success marker only
-- after this file exits 0 AND its own post-check query agrees.
\set ON_ERROR_STOP on
\ir lc_00_assert_helpers.sql
\o /dev/null
\set at 'SET SESSION AUTHORIZATION personal_journal_attestor;'
\set op 'SET SESSION AUTHORIZATION personal_operator;'
\set su 'RESET SESSION AUTHORIZATION;'
SELECT pg_temp.lc_require(:'arch_sha'~'^[0-9a-f]{64}$','archive digest supplied');
GRANT personal_recovery_activation_test TO personal_journal_attestor,personal_operator;
SELECT epoch::text AS ep FROM beta.authority \gset
SELECT encode(sha256(convert_to('lc-checkpoint:'||:'ep','UTF8')),'hex') AS ckpt,
       encode(sha256(convert_to('lc-tip:'||:'ep','UTF8')),'hex') AS tip,
       encode(sha256(convert_to('lc-activation:'||:'ep','UTF8')),'hex') AS act,
       encode(sha256(convert_to('lc-owner:'||:'ep','UTF8')),'hex') AS owner,
       '{"burned_requests":[],"sent_operations":[],"withdrawals":[]}' AS plan \gset
SELECT encode(sha256(convert_to(:'plan','UTF8')),'hex') AS plan_sha \gset
:at
\set ON_ERROR_STOP off
SELECT beta.attest_recovery_activation(:'ep'::uuid,2,repeat('0',64),:'ckpt',:'tip',:'act',:'plan',:'plan_sha',:'owner',
  now()+interval '30 minutes') \g /dev/null
\set bad_review_state :SQLSTATE
\set ON_ERROR_STOP on
:su
SELECT pg_temp.lc_ok('LC-75-activation-attestation-rejects-wrong-archive-digest',
 :'bad_review_state'='42501' AND NOT EXISTS(SELECT FROM beta.recovery_activation_review WHERE epoch=:'ep'::uuid));
:at
SELECT beta.attest_recovery_activation(:'ep'::uuid,2,:'arch_sha',:'ckpt',:'tip',:'act',:'plan',:'plan_sha',:'owner',
  now()+interval '30 minutes') \g /dev/null
:su
SELECT pg_temp.lc_require(NOT (SELECT enabled FROM beta.authority),'attestation alone does not activate');
:op
SELECT beta.activate_recovered_epoch(:'ep'::uuid,2,:'act',:'owner') AS activated \gset
:su
SELECT pg_temp.lc_ok('LC-50-reviewed-activation-accepted-by-the-real-activation-function-after-the-guard',
 :'activated'='t'
 AND (SELECT enabled FROM beta.authority)
 AND (SELECT count(*) FROM beta.recovery_activation_commit WHERE epoch=:'ep'::uuid)=1
 AND (SELECT count(*) FROM beta.recovery_enable_in_progress)=0
 AND (SELECT count(*) FROM e0034_restore.validation_run WHERE stage='activation' AND violation_count=0)>=2);
SELECT pg_temp.lc_ok('LC-51-evidence-order-pre-fence-then-fence-then-post-fence-then-activation-all-clean',
 (SELECT max(recorded_at) FROM e0034_restore.validation_run WHERE stage='pre_fence')
   <= (SELECT fenced_at FROM beta.recovery_epoch_fence)
 AND (SELECT fenced_at FROM beta.recovery_epoch_fence)
   <= (SELECT min(recorded_at) FROM e0034_restore.validation_run WHERE stage='post_fence')
 AND (SELECT min(recorded_at) FROM e0034_restore.validation_run WHERE stage='post_fence')
   <= (SELECT min(recorded_at) FROM e0034_restore.validation_run WHERE stage='activation')
 AND (SELECT count(*) FROM e0034_restore.validation_run WHERE violation_count>0)=0);
SELECT pg_temp.lc_ok('LC-54-activation-review-is-bound-to-the-sha256-of-the-archive-that-was-restored',
 (SELECT archive_sha256 FROM beta.recovery_activation_review WHERE epoch=:'ep'::uuid)=:'arch_sha');
\o
