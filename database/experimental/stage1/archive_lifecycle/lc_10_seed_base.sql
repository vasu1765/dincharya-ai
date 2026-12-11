-- EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE. Archive lifecycle harness, step: seed the BASE source (synthetic data only).
-- Target: the disposable source database after 0001..0033 and experimental 00..09, superuser session, guard ENABLED at entry.
-- Contents seeded (scenario of the archive that must restore, validate, fence and activate cleanly):
--   R  one VALID authorized overlap built through the REAL gateway entry points (future-dated; ui_draft_v2, ui_finish,
--      offer_override, journal_override_binding, attest_journal_intent, journal_decide), guard enabled throughout;
--   E  one VALID authorized overlap in the PAST (elapsed), built by the fixture with a complete evidence chain;
--   L  one reviewed monthly-Dashami lunar schedule (0009), unrelated to every overlap, projected by the unchanged projector;
--   P  one dormant active civil rule used only to probe the guard.
-- The fixture schema lc_fix is dropped before this file ends (nothing of it may enter a dump).
-- The superuser can write anything; see lc_05_fixture_builders.sql for the trusted-administrator boundary.
\set ON_ERROR_STOP on
\ir lc_00_assert_helpers.sql
\o /dev/null
\set gw 'SET SESSION AUTHORIZATION personal_gateway;'
\set at 'SET SESSION AUTHORIZATION personal_journal_attestor;'
\set su 'RESET SESSION AUTHORIZATION;'
\ir lc_05_fixture_builders.sql

INSERT INTO beta.authority(singleton,recipient,bot,enabled,lookback) VALUES(true,101,102,true,interval '5 minutes');
SELECT epoch AS ep FROM beta.authority \gset
SELECT ((now() AT TIME ZONE 'Asia/Kolkata')::date+31)::text AS d_real \gset

-- R. Real gateway chain. Partner 10:00-11:00 IST on day+31, new series 10:30-11:30 the same day.
SELECT lc_fix.mk_partner(7710001,31,'10:00',60,'LC real partner') AS pa \gset
:gw
SELECT beta.acquire() AS gwok \gset
SELECT proposal AS np, ticket AS tk FROM beta.ui_draft_v2(101,102,7710101,'LC real new','once',:'d_real'::date,'10:30'::time,ARRAY[0],60) \gset
SELECT beta.ui_finish(101,102,:'tk',true,7810001) AS fin \gset
SELECT out_offer AS o, out_pairs AS pc FROM beta.offer_override(101,102,:'np') \gset
SELECT count(*) AS frozen_rows, min(partner_title) AS frozen_title, min(pair_count) AS frozen_count
 FROM beta.ui_override_disclosure(101,102,:'o') \gset
SELECT b::text AS bind FROM (SELECT beta.journal_override_binding(101,102,:'o',7810001) b) q \gset
:su
SELECT pg_temp.lc_ok('LC-87-gateway-reads-the-complete-frozen-disclosure',
 :'frozen_rows'='1' AND :'frozen_count'='1' AND :'frozen_title'='LC real partner');
SELECT gen_random_uuid()::text AS op \gset
:at
SELECT beta.attest_journal_intent(:'op','approval_consumption',:'ep',encode(sha256(convert_to(:'op','UTF8')),'hex'),
  :'bind',encode(sha256(convert_to(:'bind','UTF8')),'hex')) \g /dev/null
:gw
SELECT status AS st FROM beta.journal_decide(:'op',101,102,:'np',7810001,true) \gset
:su
SELECT pg_temp.lc_ok('LC-10-real-gateway-override-applied-and-stamped-generation-1',
 :'gwok'='t' AND :'fin'='t' AND :'pc'='1' AND :'st'='active'
 AND EXISTS(SELECT FROM beta.occurrence n WHERE n.rule=:'np'::uuid AND n.enabled AND n.override_offer=:'o'::uuid AND n.generation=1)
 AND EXISTS(SELECT FROM beta.occurrence q WHERE q.rule=:'pa'::uuid AND q.enabled AND q.override_offer IS NULL AND q.generation=1)
 AND (SELECT state FROM beta.override_offer WHERE id=:'o'::uuid)='consumed'
 AND (SELECT outcome FROM beta.journal_operation WHERE operation=:'op'::uuid)='active');

-- An authenticated intent left unresolved when the archive was taken. Restore must preserve it
-- and fence it by epoch; the application cannot silently apply or discard it.
SELECT lc_fix.mk_partner(7710002,32,'10:00',60,'LC pending partner');
SELECT ((now() AT TIME ZONE 'Asia/Kolkata')::date+32)::text AS d_pending \gset
:gw
SELECT proposal AS pn, ticket AS pt FROM beta.ui_draft_v2(101,102,7710102,'LC pending override','once',
 :'d_pending'::date,'10:30'::time,ARRAY[0],60) \gset
SELECT beta.ui_finish(101,102,:'pt',true,7810002) AS finished \gset
SELECT out_offer AS pending_offer FROM beta.offer_override(101,102,:'pn') \gset
SELECT beta.journal_override_binding(101,102,:'pending_offer',7810002)::text AS pending_binding \gset
:at
SELECT beta.attest_journal_intent('00000000-0000-4c08-8000-000000000032','approval_consumption',:'ep',repeat('a',64),
 :'pending_binding',encode(sha256(convert_to(:'pending_binding','UTF8')),'hex'));
:su
SELECT pg_temp.lc_ok('LC-85-authenticated-pending-intent-included-in-archive',
 :'finished'='t' AND (SELECT state FROM beta.override_intent_state
  WHERE operation='00000000-0000-4c08-8000-000000000032')='attested');

-- L. Reviewed monthly Dashami lunar schedule (0009 policy, amanta), projected by the unchanged beta.project_lunar. Time of day
-- 05:07 never coincides with any overlap fixture (10:00..11:30 and 14:00..). It is unrelated to every overlap pair.
SELECT beta.draft_v2(101,7700001,'LC lunar unrelated','once',(now() AT TIME ZONE 'Asia/Kolkata')::date+1,'05:07'::time,
  ARRAY[0,60],NULL) AS lu \gset
UPDATE beta.proposal SET state='active' WHERE id=:'lu'::uuid;
INSERT INTO beta.lunar_schedule VALUES(:'lu'::uuid,'delhi-krishna-dashami-monthly-2027-2028-v1','ordinary',false,'sunrise','review');
INSERT INTO beta.monthly_dashami_rule VALUES(:'lu'::uuid,'amanta');
SELECT beta.project_lunar(r) FROM beta.proposal r WHERE r.id=:'lu'::uuid \g /dev/null
SELECT pg_temp.lc_ok('LC-12-qualified-unrelated-lunar-schedule-projected-to-the-reference-calendar',
 (SELECT count(*) FROM beta.monthly_dashami_calendar c WHERE c.convention='amanta'
    AND c.day>(SELECT starts FROM beta.proposal WHERE id=:'lu'::uuid)
    AND c.day<=(now() AT TIME ZONE 'Asia/Kolkata')::date+400
    AND (c.day+time '05:07') AT TIME ZONE 'Asia/Kolkata'>now())
  = (SELECT count(*) FROM beta.occurrence o WHERE o.rule=:'lu'::uuid AND o.enabled AND o.override_offer IS NULL)
 AND (SELECT count(*) FROM beta.occurrence o WHERE o.rule=:'lu'::uuid)>=1);

-- P. Dormant probe rule (active, no occurrence): used to prove the guard still refuses unauthorized overlaps on the source.
SELECT lc_fix.mk_rule(7720001,31,'10:15',60,'LC guard probe') AS probe \gset
SELECT pg_temp.lc_expect('LC-13-guard-on-source-refuses-unauthorized-overlapping-start-23p01',
 format('INSERT INTO beta.occurrence(rule,starts) VALUES(%L::uuid,%L::timestamptz)',:'probe',
        (SELECT o.starts+interval '15 minutes' FROM beta.occurrence o WHERE o.rule=:'pa'::uuid)),'23P01','%conflicting schedule range%');
SELECT pg_temp.lc_expect('LC-14-guard-on-source-refuses-unauthorized-identical-start-23505',
 format('INSERT INTO beta.occurrence(rule,starts) VALUES(%L::uuid,%L::timestamptz)',:'lu',
        (SELECT o.starts FROM beta.occurrence o WHERE o.rule=:'pa'::uuid)),'23505','%conflicting schedule row%');

-- E. Elapsed VALID authorized overlap (45 days in the past): partner 14:00-15:00, new 14:30-15:30. Needs the guard disabled
-- by the trusted administrator; it is re-enabled and verified below.
ALTER TABLE beta.occurrence DISABLE TRIGGER zz_override_guard;
SELECT lc_fix.mk_chain('ok-elapsed',-45,'14:00','14:30',60,NULL,7730001);
ALTER TABLE beta.occurrence ENABLE TRIGGER zz_override_guard;
SELECT pg_temp.lc_ok('LC-11-elapsed-valid-overlap-seeded-with-complete-evidence-chain',
 (SELECT tgenabled FROM pg_trigger WHERE tgrelid='beta.occurrence'::regclass AND tgname='zz_override_guard')='O'
 AND (SELECT count(*) FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule
      WHERE p.title IN ('LC partner ok-elapsed','LC new ok-elapsed') AND o.enabled AND o.starts<now())=2
 AND (SELECT count(*) FROM beta.occurrence o WHERE o.override_offer IS NOT NULL)=2);

-- Fixture removal. Nothing of lc_fix may remain.
DROP SCHEMA lc_fix CASCADE;
\o
