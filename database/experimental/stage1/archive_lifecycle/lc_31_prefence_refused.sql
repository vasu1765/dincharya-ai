-- EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE. Archive lifecycle harness, step: PRE-FENCE validation of a DEFECTIVE restored archive.
-- Runs on the restore target before any fence; read-only. psql variable: variant = future | elapsed. The pipeline stops after this
-- file and discards the target (a validated refusal); nothing here writes. Labels LC-60..LC-64 (future) or LC-65 (elapsed).
\set ON_ERROR_STOP on
\ir lc_00_assert_helpers.sql
\o /dev/null
CREATE FUNCTION pg_temp.lc_vcount(ttl text, k text, r text) RETURNS bigint LANGUAGE sql AS $f$
 SELECT count(*) FROM e0034_restore.violations('beta') v
 JOIN beta.occurrence o ON o.id IN (v.occurrence_a,v.occurrence_b)
 JOIN beta.proposal p ON p.id=o.rule
 WHERE p.title=ttl AND v.kind=k AND v.reason=r $f$;
CREATE FUNCTION pg_temp.lc_vany(ttl text) RETURNS bigint LANGUAGE sql AS $f$
 SELECT count(*) FROM e0034_restore.violations('beta') v
 JOIN beta.occurrence o ON o.id IN (v.occurrence_a,v.occurrence_b)
 JOIN beta.proposal p ON p.id=o.rule WHERE p.title=ttl $f$;
SELECT (:'variant'='future') AS is_future, (:'variant'='elapsed') AS is_elapsed \gset
SELECT pg_temp.lc_require(:'is_future'::boolean OR :'is_elapsed'::boolean,'variant must be future or elapsed');
SELECT pg_temp.lc_require((SELECT count(*) FROM beta.recovery_epoch_fence)=0 AND (SELECT count(*) FROM e0034_restore.validation_run)=0
  AND (SELECT enabled FROM beta.authority),'target is pre-fence and carries no evidence');
\if :is_future
SELECT pg_temp.lc_ok('LC-60-invalid-future-overlap-with-unconsumed-offer-refused-pre-fence',
 pg_temp.lc_vcount('LC new bf-unconsumed','unauthorized_overlap','offer_not_consumed')=1
 AND pg_temp.lc_vcount('LC new bf-unconsumed','orphan_stamp','offer_not_consumed')=1
 AND EXISTS(SELECT FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule AND p.title='LC new bf-unconsumed'
            WHERE o.enabled AND o.starts>clock_timestamp()));
SELECT pg_temp.lc_ok('LC-61-incorrect-enabling-generation-refused-pre-fence',
 pg_temp.lc_vcount('LC new bf-gen','unauthorized_overlap','generation_mismatch')=1
 AND (SELECT generation FROM beta.occurrence q JOIN beta.proposal p ON p.id=q.rule AND p.title='LC partner bf-gen')=2
 AND (SELECT partner_generation FROM beta.override_pair f JOIN beta.proposal p ON p.id=f.new_rule AND p.title='LC new bf-gen')=1);
SELECT pg_temp.lc_ok('LC-62-missing-journal-marker-refused-pre-fence',
 pg_temp.lc_vcount('LC new bf-marker','unauthorized_overlap','journal_marker_missing')=1
 AND pg_temp.lc_vcount('LC new bf-marker','orphan_stamp','journal_marker_missing')=1
 AND NOT EXISTS(SELECT FROM beta.override_offer f JOIN beta.proposal p ON p.id=f.proposal AND p.title='LC new bf-marker'
                JOIN beta.journal_operation m ON m.operation=f.operation));
SELECT pg_temp.lc_ok('LC-63-journal-intent-evidence-not-matching-the-offer-refused-pre-fence',
 pg_temp.lc_vcount('LC new bf-intent','unauthorized_overlap','journal_intent_missing')=1
 AND pg_temp.lc_vcount('LC new bf-intent','orphan_stamp','journal_intent_missing')=1);
SELECT pg_temp.lc_ok('LC-76-missing-grant-refused-pre-fence',
 pg_temp.lc_vcount('LC new bf-no-grant','unauthorized_overlap','no_grant')=1);
SELECT pg_temp.lc_ok('LC-77-stamp-mismatch-refused-pre-fence',
 pg_temp.lc_vcount('LC new bf-bad-stamp','unauthorized_overlap','stamp_mismatch')=1);
SELECT pg_temp.lc_ok('LC-78-digest-mismatch-refused-pre-fence',
 pg_temp.lc_vcount('LC new bf-bad-digest','unauthorized_overlap','digest_mismatch')=1);
SELECT pg_temp.lc_ok('LC-64-violation-set-is-exactly-the-injected-faults-valid-real-elapsed-and-lunar-rows-not-reported',
 (SELECT count(*) FROM e0034_restore.violations('beta'))=13
 AND (SELECT count(*) FROM e0034_restore.violations('beta') WHERE kind='evidence_missing')=0
 AND pg_temp.lc_vany('LC new ok-elapsed')=0 AND pg_temp.lc_vany('LC partner ok-elapsed')=0
 AND pg_temp.lc_vany('LC new bf-gen')=1 AND pg_temp.lc_vany('LC real new')=0 AND pg_temp.lc_vany('LC real partner')=0
 AND pg_temp.lc_vany('LC lunar unrelated')=0);
\else
SELECT pg_temp.lc_ok('LC-65-invalid-elapsed-overlap-with-unconsumed-offer-refused-pre-fence',
 pg_temp.lc_vcount('LC new be-unconsumed','unauthorized_overlap','offer_not_consumed')=1
 AND pg_temp.lc_vcount('LC new be-unconsumed','orphan_stamp','offer_not_consumed')=1
 AND (SELECT count(*) FROM e0034_restore.violations('beta'))=2
 AND EXISTS(SELECT FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule AND p.title='LC new be-unconsumed'
            WHERE o.enabled AND o.ends<now())
 AND pg_temp.lc_vany('LC new ok-elapsed')=0 AND pg_temp.lc_vany('LC real new')=0);
\endif
\o
