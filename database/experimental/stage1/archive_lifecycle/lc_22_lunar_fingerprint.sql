-- EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE. Archive lifecycle harness: fingerprint of the unrelated lunar schedule.
-- Run with psql -X -At. Prints "<name>|<value>". Columns that a fence legitimately changes (occurrence.enabled) are excluded, so
-- the SAME output must appear on the source, on the restored target before the fence, and after fence and activation.
-- Read-only. Synthetic data only.
WITH lu AS (SELECT rule FROM beta.monthly_dashami_rule)
SELECT n||'|'||v FROM (
 SELECT 'lunar_rule_rows' AS n, encode(sha256(convert_to(
   coalesce((SELECT string_agg(to_jsonb(p)::text,E'\n' ORDER BY p.id) FROM beta.proposal p WHERE p.id IN (SELECT rule FROM lu)),'')
   ||'#'||coalesce((SELECT string_agg(to_jsonb(s)::text,E'\n' ORDER BY s.rule) FROM beta.lunar_schedule s WHERE s.rule IN (SELECT rule FROM lu)),'')
   ||'#'||coalesce((SELECT string_agg(to_jsonb(m)::text,E'\n' ORDER BY m.rule) FROM beta.monthly_dashami_rule m),''),'UTF8')),'hex') AS v
 UNION ALL SELECT 'lunar_occurrence_identity', encode(sha256(convert_to(coalesce((SELECT string_agg(o.id||'@'||o.starts::text,E'\n' ORDER BY o.id)
   FROM beta.occurrence o WHERE o.rule IN (SELECT rule FROM lu)),''),'UTF8')),'hex')
 UNION ALL SELECT 'lunar_occurrence_count', (SELECT count(*) FROM beta.occurrence o WHERE o.rule IN (SELECT rule FROM lu))::text
 UNION ALL SELECT 'lunar_stamped_count', (SELECT count(*) FROM beta.occurrence o WHERE o.rule IN (SELECT rule FROM lu) AND o.override_offer IS NOT NULL)::text
) q ORDER BY n;
