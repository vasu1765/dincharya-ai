-- EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE. Archive lifecycle harness: content fingerprint of a database.
-- Run with psql -X -At. Prints "<relation>|<sha256 of the sorted row texts>" lines, one per relation, plus the evidence-model
-- occurrence digest. The driver compares the source output with the restored output BEFORE any fence (they must be identical)
-- and re-reads it after the fence to check which rows changed. Read-only. Synthetic data only.
SELECT n||'|'||h FROM (
 SELECT 'authority' AS n, encode(sha256(convert_to(coalesce(string_agg(to_jsonb(t)::text,E'\n' ORDER BY to_jsonb(t)::text),''),'UTF8')),'hex') AS h FROM beta.authority t
 UNION ALL SELECT 'proposal', encode(sha256(convert_to(coalesce(string_agg(to_jsonb(t)::text,E'\n' ORDER BY to_jsonb(t)::text),''),'UTF8')),'hex') FROM beta.proposal t
 UNION ALL SELECT 'occurrence', encode(sha256(convert_to(coalesce(string_agg(to_jsonb(t)::text,E'\n' ORDER BY to_jsonb(t)::text),''),'UTF8')),'hex') FROM beta.occurrence t
 UNION ALL SELECT 'slot', encode(sha256(convert_to(coalesce(string_agg(to_jsonb(t)::text,E'\n' ORDER BY to_jsonb(t)::text),''),'UTF8')),'hex') FROM beta.slot t
 UNION ALL SELECT 'ui_call', encode(sha256(convert_to(coalesce(string_agg(to_jsonb(t)::text,E'\n' ORDER BY to_jsonb(t)::text),''),'UTF8')),'hex') FROM beta.ui_call t
 UNION ALL SELECT 'override_offer', encode(sha256(convert_to(coalesce(string_agg(to_jsonb(t)::text,E'\n' ORDER BY to_jsonb(t)::text),''),'UTF8')),'hex') FROM beta.override_offer t
 UNION ALL SELECT 'override_pair', encode(sha256(convert_to(coalesce(string_agg(to_jsonb(t)::text,E'\n' ORDER BY to_jsonb(t)::text),''),'UTF8')),'hex') FROM beta.override_pair t
 UNION ALL SELECT 'journal_intent', encode(sha256(convert_to(coalesce(string_agg(to_jsonb(t)::text,E'\n' ORDER BY to_jsonb(t)::text),''),'UTF8')),'hex') FROM beta.journal_intent t
 UNION ALL SELECT 'journal_operation', encode(sha256(convert_to(coalesce(string_agg(to_jsonb(t)::text,E'\n' ORDER BY to_jsonb(t)::text),''),'UTF8')),'hex') FROM beta.journal_operation t
 UNION ALL SELECT 'lunar_schedule', encode(sha256(convert_to(coalesce(string_agg(to_jsonb(t)::text,E'\n' ORDER BY to_jsonb(t)::text),''),'UTF8')),'hex') FROM beta.lunar_schedule t
 UNION ALL SELECT 'monthly_dashami_rule', encode(sha256(convert_to(coalesce(string_agg(to_jsonb(t)::text,E'\n' ORDER BY to_jsonb(t)::text),''),'UTF8')),'hex') FROM beta.monthly_dashami_rule t
 UNION ALL SELECT 'recovery_epoch_fence', encode(sha256(convert_to(coalesce(string_agg(to_jsonb(t)::text,E'\n' ORDER BY to_jsonb(t)::text),''),'UTF8')),'hex') FROM beta.recovery_epoch_fence t
 UNION ALL SELECT 'validation_run_rows', count(*)::text FROM e0034_restore.validation_run
 UNION ALL SELECT 'occurrence_digest', e0034_restore.occurrence_digest('beta')
) q ORDER BY n;
