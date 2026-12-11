\ir ../../database/experimental/stage1/archive_lifecycle/lc_00_assert_helpers.sql
\if :refusal
-- Independently detect a damaged unified skip after otherwise clean fence
-- evidence. Restore this synthetic mutation before exercising real activation.
BEGIN;
ALTER TABLE beta.occurrence_offer DISABLE TRIGGER occurrence_offer_transition;
UPDATE beta.occurrence_offer SET origin=999001 WHERE state='skipped';
SELECT pg_temp.lc_expect('UN-archive-independent-activation-refuses-damaged-skip',
 'SELECT e0034_restore.activation_guard(''beta'')','42501','%layout or authorization validation failed%');
ROLLBACK;
\else
GRANT personal_recovery_activation_test TO personal_journal_attestor,personal_operator;
SELECT epoch AS ep FROM beta.authority \gset
SELECT jsonb_build_object('burned_requests',jsonb_agg(request ORDER BY request),
  'sent_operations','[]'::jsonb,'withdrawals','[]'::jsonb)::text AS plan
FROM (SELECT (binding_text::jsonb->'evidence'->>'request_id')::bigint AS request
   FROM beta.journal_intent WHERE event='occurrence_review') intents \gset
SELECT encode(sha256(convert_to(:'plan','UTF8')),'hex') AS plan_sha \gset
SET SESSION AUTHORIZATION personal_journal_attestor;
SELECT beta.attest_recovery_activation(:'ep',2,:'arch_sha',repeat('1',64),repeat('2',64),
  repeat('3',64),:'plan',:'plan_sha',repeat('4',64),now()+interval '30 minutes');
RESET SESSION AUTHORIZATION;
SELECT pg_temp.lc_require((SELECT NOT enabled FROM beta.authority),'attesting the restore cannot activate it');
SET SESSION AUTHORIZATION personal_operator;
SELECT beta.activate_recovered_epoch(:'ep',2,repeat('3',64),repeat('4',64)) AS activated \gset
RESET SESSION AUTHORIZATION;
SELECT pg_temp.lc_ok('UN-archive-clean-activation-keeps-journal-outcomes',
 :'activated'='t' AND (SELECT enabled FROM beta.authority)
 AND (SELECT count(*) FROM beta.occurrence_decision)=2
 AND (SELECT count(DISTINCT b.request_id) FROM beta.recovery_burned_request b JOIN beta.authority a USING(epoch)
      WHERE b.request_id IN (948101,948102,948103))=3
 AND NOT EXISTS(SELECT FROM e0034_restore.violations('beta')));
\endif
