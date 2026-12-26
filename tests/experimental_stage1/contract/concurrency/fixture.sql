-- EXPERIMENTAL STAGE 1 CONTRACT -- NOT EXECUTED. Fixture for the two-session tests (run once by run_two_session.sh, as superuser,
-- after ../01_setup.sql). Creates, through the real entry points:
--   ROLL  an ACTIVE daily rule (roll_forward has real work: 400 occurrences, row locks on every active proposal, the guard per insert)
--   TG    an ACTIVE once-rule with one enabled occurrence (the replace target: ui_decide locks it FOR UPDATE, as roll_forward does)
--   ORD   a pending REPLACE proposal for TG with a received preview and an attested approval_consumption intent (ordinary path)
--   PAR/VRD a partner occurrence and a pending civil proposal that overlaps it, with an offer, a received preview and an attested
--         override intent (override path)
-- Hand-over to the session scripts is through t_c.fx (k,v).
\ir ../_prelude.sql
SELECT epoch AS ep FROM beta.authority \gset
INSERT INTO beta.proposal(request_id,epoch,expires,title,frequency,starts,at_time,offsets,state,duration_minutes)
 VALUES(3500001,:'ep',now()+interval '1 day','ROLL','daily',t_c.day(1),'05:00',ARRAY[0],'active',15);
SELECT t_c.partner(3500002,40,'12:00',30) AS tg \gset
SELECT revision AS target_revision FROM beta.proposal WHERE id=:'tg' \gset
:gw
SELECT beta.acquire() AS gwok \gset
SELECT proposal AS ord_p, ticket AS ord_tk FROM beta.ui_change_revision_v2(101,102,3500010,:'tg',:target_revision,'replace','TG moved','once',
  t_c.day(41),'13:00',ARRAY[0],30) \gset
SELECT beta.ui_finish(101,102,:'ord_tk',true,7500001) AS fin1 \gset
SELECT b::text AS ord_bind FROM (SELECT beta.journal_approval_binding(101,102,:'ord_p',7500001,true) b) q \gset
:su
SELECT t_c.must(:'gwok'='t' AND :'fin1'='t','ordinary fixture');
SELECT t_c.partner(3500003,42,'10:00',60) AS par \gset
\set req 3500011
\set day_off 42
\set tod '10:30'
\set dur 60
\set msg 7500002
\ir ../_draft.sql
:gw
SELECT out_offer AS ovr_offer, out_pairs AS ovr_pairs FROM beta.offer_override(101,102,:'np') \gset
SELECT b::text AS ovr_bind FROM (SELECT beta.journal_override_binding(101,102,:'ovr_offer',7500002) b) q \gset
:su
SELECT t_c.must(:'ovr_pairs'='1','override fixture discloses one partner');
\set op 00000000-0000-4c01-8000-000000000001
SELECT :'ord_bind' AS bind \gset
\ir ../_attest.sql
\set op 00000000-0000-4c01-8000-000000000002
SELECT :'ovr_bind' AS bind \gset
\ir ../_attest.sql
INSERT INTO t_c.fx VALUES('ord_op','00000000-0000-4c01-8000-000000000001'),('ord_p',:'ord_p'),('ord_msg','7500001'),
 ('ovr_op','00000000-0000-4c01-8000-000000000002'),('ovr_offer',:'ovr_offer'),('ovr_msg','7500002'),('ovr_p',:'np');
SELECT 'fixture ready' ;
