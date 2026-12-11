-- Experimental native initial lunar approval. All fixtures roll back.
-- @@BEGIN-GENERATED-HEADER
-- EXPECTED LABELS (12):
--   UD-initial-lunar-offer-freezes-the-real-partner
--   UD-initial-monthly-lunar-materializes-only-selected-forecasts
--   UD-initial-lunar-records-the-exact-consumption-in-the-archive-contract
--   UD-initial-lunar-replays-its-original-receipt
--   UD-initial-annual-lunar-without-auto-projects-first-identity-only
--   UD-initial-paired-lunar-activates-every-required-member
--   UD-initial-legacy-annual-lunar-materializes-the-reviewed-anchor
--   UD-initial-legacy-monthly-lunar-materializes-the-reviewed-anchor
--   UD-initial-lunar-withdrawal-refuses-the-whole-batch
--   UD-initial-paired-lunar-second-write-failure-rolls-back-the-batch
--   UD-initial-paired-lunar-failure-burns-only-the-failed-offer
--   UD-initial-unqualified-lunar-offer-rejected-P2105
-- EXPECTED REJECTIONS:
--   UD-initial-unqualified-lunar-offer-rejected-P2105 -> P2105
-- @@END-GENERATED-HEADER

BEGIN;
\ir _unified_prelude.sql
\ir _initial_lunar_fixture.sql
\set tag init-monthly
\set kind monthly
\set day_offset 31
\set msg 760001
\set op 00000000-0000-4c36-8000-000000000001
\ir _initial_lunar_offer.sql
SELECT t_lr.chk('UD-initial-lunar-offer-freezes-the-real-partner',
 :'owned_gateway'='t' AND :'finished'='t' AND :'pairs'='1'
 AND (SELECT count(*) FROM beta.override_pair p WHERE p.offer=:'offer'
      AND p.partner_rule=t_lr.fid('init-monthly-partner'))=1);
\ir _initial_lunar_decide.sql
SELECT t_lr.chk('UD-initial-monthly-lunar-materializes-only-selected-forecasts',
 :'status'='active' AND t_lr.occ_count(:'proposal')=2 AND t_lr.slot_count(:'proposal')=4
 AND t_lr.gen_count(:'proposal','materialized')=2
 AND NOT EXISTS(SELECT FROM beta.lunar_generic_occurrence m WHERE m.rule=:'proposal' AND m.identity='{"guarded":true}'));
SELECT t_lr.chk('UD-initial-lunar-records-the-exact-consumption-in-the-archive-contract',
 (SELECT outcome FROM beta.journal_operation WHERE operation=:'op')='active'
 AND (SELECT count(*) FROM beta.occurrence WHERE rule=:'proposal' AND override_offer=:'offer' AND generation=1)=1
 AND NOT EXISTS(SELECT FROM e0034_restore.violations('beta')));
:gw
SELECT status AS replay_status FROM beta.journal_replay_override(9001,9002,:'offer',:msg,true) \gset
:su
SELECT t_lr.chk('UD-initial-lunar-replays-its-original-receipt',:'replay_status'='active' AND t_lr.occ_count(:'proposal')=2);
ROLLBACK;

BEGIN;
\ir _unified_prelude.sql
\ir _initial_lunar_fixture.sql
\set tag init-annual
\set kind annual
\set day_offset 85
\set msg 760002
\set op 00000000-0000-4c36-8000-000000000002
\ir _initial_lunar_offer.sql
\ir _initial_lunar_decide.sql
SELECT t_lr.chk('UD-initial-annual-lunar-without-auto-projects-first-identity-only',
 :'status'='active' AND t_lr.occ_count(:'proposal')=1 AND t_lr.slot_count(:'proposal')=2
 AND t_lr.gen_count(:'proposal','materialized')=1);
ROLLBACK;

BEGIN;
\ir _unified_prelude.sql
\ir _initial_lunar_fixture.sql
\set tag init-paired
\set kind paired
\set day_offset 130
\set msg 760003
\set op 00000000-0000-4c36-8000-000000000003
\ir _initial_lunar_offer.sql
\ir _initial_lunar_decide.sql
SELECT t_lr.chk('UD-initial-paired-lunar-activates-every-required-member',
 :'status'='active' AND t_lr.occ_count(:'proposal')=2 AND t_lr.slot_count(:'proposal')=4
 AND (SELECT count(DISTINCT profile) FROM beta.lunar_generic_occurrence WHERE rule=:'proposal' AND disposition='materialized')=2);
ROLLBACK;

BEGIN;
\ir _unified_prelude.sql
\ir _initial_lunar_fixture.sql
\set tag init-legacy
\set kind legacy
\set day_offset 70
\set msg 760004
\set op 00000000-0000-4c36-8000-000000000004
\ir _initial_lunar_offer.sql
\ir _initial_lunar_decide.sql
SELECT t_lr.chk('UD-initial-legacy-annual-lunar-materializes-the-reviewed-anchor',
 :'status'='active' AND t_lr.occ_count(:'proposal')=1 AND t_lr.slot_count(:'proposal')=2
 AND EXISTS(SELECT FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule WHERE o.rule=:'proposal'
   AND o.starts=(p.starts+p.at_time) AT TIME ZONE 'Asia/Kolkata' AND o.override_offer=:'offer'));
ROLLBACK;

BEGIN;
\ir _unified_prelude.sql
\ir _initial_lunar_fixture.sql
\set tag init-legacy-month
\set kind legacy-monthly
\set day_offset 15
\set msg 760005
\set op 00000000-0000-4c36-8000-000000000005
\ir _initial_lunar_offer.sql
\ir _initial_lunar_decide.sql
SELECT t_lr.chk('UD-initial-legacy-monthly-lunar-materializes-the-reviewed-anchor',
 :'status'='active' AND t_lr.occ_count(:'proposal')=1 AND t_lr.slot_count(:'proposal')=2
 AND EXISTS(SELECT FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule
   JOIN beta.monthly_dashami_rule m ON m.rule=p.id
   JOIN beta.monthly_dashami_calendar c ON (c.convention,c.day)=(m.convention,p.starts)
   WHERE o.rule=:'proposal' AND o.starts=(p.starts+p.at_time) AT TIME ZONE 'Asia/Kolkata' AND o.override_offer=:'offer'));
ROLLBACK;

BEGIN;
\ir _unified_prelude.sql
\ir _initial_lunar_fixture.sql
\set tag init-withdrawn-pair
\set kind paired
\set day_offset 146
\set msg 760006
\set op 00000000-0000-4c36-8000-000000000006
\ir _initial_lunar_offer.sql
INSERT INTO beta.lunar_profile_withdrawal(profile) VALUES(t_lr.dg('init-withdrawn-pair-b'));
\ir _initial_lunar_decide.sql
SELECT t_lr.chk('UD-initial-lunar-withdrawal-refuses-the-whole-batch',
 :'status'='expired' AND t_lr.occ_count(:'proposal')=0 AND t_lr.slot_count(:'proposal')=0 AND t_lr.gen_count(:'proposal')=0);
ROLLBACK;

BEGIN;
\ir _unified_prelude.sql
\ir _initial_lunar_fixture.sql
\set tag init-pair-rollback
\set kind paired
\set day_offset 159
\set msg 760007
\set op 00000000-0000-4c36-8000-000000000007
\ir _initial_lunar_offer.sql
CREATE FUNCTION t_u.fail_second_initial_member() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
 IF NEW.rule=t_lr.fid('init-pair-rollback') AND
    NEW.starts=((t_lr.ist_today()+160)+time '12:30') AT TIME ZONE 'Asia/Kolkata' THEN
   IF NOT EXISTS(SELECT FROM beta.occurrence WHERE rule=NEW.rule AND starts<NEW.starts) THEN
     RAISE EXCEPTION 'fixture did not materialize the first batch member';
   END IF;
   RAISE EXCEPTION 'fixture blocks the second batch member' USING ERRCODE='23505',CONSTRAINT='beta_active_start';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER zzzz_fail_second_initial_member BEFORE INSERT ON beta.occurrence
FOR EACH ROW EXECUTE FUNCTION t_u.fail_second_initial_member();
\ir _initial_lunar_decide.sql
SELECT t_lr.chk('UD-initial-paired-lunar-second-write-failure-rolls-back-the-batch',
 :'status'='stale' AND t_lr.occ_count(:'proposal')=0 AND t_lr.slot_count(:'proposal')=0 AND t_lr.gen_count(:'proposal')=0);
SELECT t_lr.chk('UD-initial-paired-lunar-failure-burns-only-the-failed-offer',
 (SELECT outcome FROM beta.journal_operation WHERE operation=:'op')='stale'
 AND EXISTS(SELECT FROM beta.override_offer WHERE id=:'offer' AND state='stale')
 AND NOT EXISTS(SELECT FROM beta.override_pair WHERE offer=:'offer' AND new_occurrence IS NOT NULL));
ROLLBACK;

BEGIN;
\ir _unified_prelude.sql
\ir _initial_lunar_fixture.sql
SELECT proposal FROM t_u.initial_draft('init-unqualified','synthetic',195) \gset
:gw
SELECT beta.acquire();
SELECT t_lr.probe(
 'init-unqualified',format('SELECT * FROM beta.offer_override(9001,9002,%L::uuid)',:'proposal'));
:su
SELECT t_lr.expect('UD-initial-unqualified-lunar-offer-rejected-P2105','init-unqualified','P2105','%unavailable%');
ROLLBACK;
