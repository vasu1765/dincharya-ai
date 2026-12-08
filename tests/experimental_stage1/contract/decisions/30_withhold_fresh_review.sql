-- EXPERIMENTAL STAGE 1 CONTRACT -- NOT EXECUTED. Item 5: an ORDINARY confirmation can never become an override.
-- Withhold, ordinary reject with an open offer, override intent with accept=false, and the fresh-review lifecycle.
-- Days 70..73, requests 3620001.., messages 7820001.., operations 00000000-0000-4c04-8000-0000000000NN.
\ir ../_prelude.sql
SELECT epoch AS ep FROM beta.authority \gset
:gw
SELECT beta.acquire() AS gwok \gset
:su
SELECT t_c.ok('WH-00 gateway ownership acquired',:'gwok'='t');

-- A. ordinary ACCEPT on a proposal that has an open offer (drift: the owner saw a conflict disclosure, not a plain confirm)
SELECT t_c.partner(3620001,70,'10:00',60) AS pa \gset
\set req 3620101
\set day_off 70
\set tod '10:30'
\set dur 60
\set msg 7820001
\ir _ovr_prepare.sql
\set o1 :o
\set np1 :np
\set bind_ovr :bind
\set acc true
SELECT :'np1' AS np \gset
:gw
SELECT b::text AS bind FROM (SELECT beta.journal_approval_binding(101,102,:'np1',:msg,true) b) q \gset
:su
\set op 00000000-0000-4c04-8000-000000000001
\ir ../_attest.sql
SELECT t_c.ok('WH-01 an ordinary accept intent does not derive to any offer',beta.override_offer_for_intent(:'op') IS NULL);
SELECT t_c.sched() AS s0 \gset
:gw
SELECT status AS st FROM beta.journal_decide(:'op',101,102,:'np1',:msg,true) \gset
:su
SELECT t_c.eq('WH-02 ordinary accept with an open offer is withheld (status expired)',:'st','expired');
SELECT t_c.eq('WH-03 withheld decision wrote no occurrence, slot or stamp',t_c.sched(),:'s0');
SELECT t_c.eq('WH-04 marker outcome is withheld',(SELECT outcome FROM beta.journal_operation WHERE operation=:'op'),'withheld');
SELECT t_c.eq('WH-05 the offer is stale and the proposal expired',
 (SELECT state FROM beta.override_offer WHERE id=:'o1'::uuid)||':'||(SELECT state FROM beta.proposal WHERE id=:'np1'),'stale:expired');
SELECT t_c.ok('WH-06 no pair of the offer was consumed or stamped',
 NOT EXISTS(SELECT FROM beta.occurrence WHERE override_offer=:'o1'::uuid));
-- the stale offer cannot be approved afterwards (override intent for it: stale, no schedule)
:gw
SELECT b::text AS bind FROM (SELECT beta.journal_override_binding(101,102,:'o1',:msg) b) q \gset
:su
\set op 00000000-0000-4c04-8000-000000000002
\ir ../_attest.sql
:gw
SELECT status AS st2 FROM beta.journal_decide(:'op',101,102,:'np1',:msg,true) \gset
:su
SELECT t_c.ok('WH-07 an override approval of the withheld offer is terminal and writes no schedule',
 :'st2' IN ('stale','expired','duplicate','cancelled') AND t_c.sched()=:'s0');
-- fresh review
:gw
SELECT out_proposal AS np2, out_ticket AS tk2, out_offer AS o2, out_pairs AS pc2 FROM beta.reoffer_override(101,102,:'o1',3620102) \gset
SELECT beta.ui_finish(101,102,:'tk2',true,7820002) AS fin2 \gset
:su
SELECT t_c.ok('WH-08 fresh review: a NEW proposal, request identity and offer',
 :'np2'<>:'np1' AND :'o2'<>:'o1' AND :'pc2'='1' AND :'fin2'='t');

-- B. ordinary REJECT with an open offer cancels the offer (nothing left to approve), decision unchanged
SELECT t_c.partner(3620002,71,'10:00',60) AS pb \gset
\set req 3620103
\set day_off 71
\set msg 7820003
\ir _ovr_prepare.sql
\set o3 :o
\set np3 :np
:gw
SELECT b::text AS bind FROM (SELECT beta.journal_approval_binding(101,102,:'np3',:msg,false) b) q \gset
:su
\set op 00000000-0000-4c04-8000-000000000003
\ir ../_attest.sql
SELECT t_c.sched() AS s0 \gset
:gw
SELECT status AS st FROM beta.journal_decide(:'op',101,102,:'np3',:msg,false) \gset
:su
SELECT t_c.eq('WH-09 ordinary reject returns cancelled',:'st','cancelled');
SELECT t_c.eq('WH-10 the open offer is cancelled by the reject',(SELECT state FROM beta.override_offer WHERE id=:'o3'::uuid),'cancelled');
SELECT t_c.eq('WH-11 reject wrote no schedule row',t_c.sched(),:'s0');

-- C. an override intent with accept=false is refused (an override can only be an approval)
SELECT t_c.partner(3620003,72,'10:00',60) AS pc \gset
\set req 3620104
\set day_off 72
\set msg 7820004
\ir _ovr_prepare.sql
\set op 00000000-0000-4c04-8000-000000000004
\ir ../_attest.sql
SELECT t_c.sched() AS s0 \gset
SELECT t_c.counts() AS c0 \gset
:gw
SELECT t_c.try(format('SELECT * FROM beta.journal_decide(%L,101,102,%L,%s,false)','00000000-0000-4c04-8000-000000000004',:'np',:'msg')) AS sq2 \gset
:su
SELECT t_c.eq('WH-12 override intent with accept=false is refused 42501',:'sq2','42501');
SELECT t_c.eq('WH-13 the refusal wrote nothing',t_c.counts(),:'c0');
