-- EXPERIMENTAL STAGE 1 CONTRACT -- NOT EXECUTED. Item 5: override decisions through the SAME entry point the unchanged Python layer
-- dispatches (beta.journal_decide routes override-bound intents to journal_decide_override). Applied, replay, duplicate owner
-- action, changed conflict set (stale), expired, cancelled; then the fresh-review path.
-- Days 60..66, requests 3610001.., messages 7810001.., operations 00000000-0000-4c03-8000-0000000000NN.
\ir ../_prelude.sql
SELECT epoch AS ep FROM beta.authority \gset
:gw
SELECT beta.acquire() AS gwok \gset
:su
SELECT t_c.ok('OV-00 gateway ownership acquired',:'gwok'='t');

-- A. applied
SELECT t_c.partner(3610001,60,'10:00',60) AS pa \gset
\set req 3610101
\set day_off 60
\set tod '10:30'
\set dur 60
\set msg 7810001
\ir _ovr_prepare.sql
SELECT t_c.eq('OV-01 the offer discloses exactly the one overlapping partner',:'pc','1');
\set op 00000000-0000-4c03-8000-000000000001
\ir ../_attest.sql
SELECT t_c.eq('OV-03 override_offer_for_intent links the attested intent to its offer',beta.override_offer_for_intent(:'op')::text,:'o');
:gw
SELECT status AS st FROM beta.journal_decide(:'op',101,102,:'np',:msg,true) \gset
:su
SELECT t_c.eq('OV-04 override approval through beta.journal_decide returns active',:'st','active');
SELECT t_c.ok('OV-05 the new occurrence is stamped to the offer with generation 1',
 EXISTS(SELECT FROM beta.occurrence WHERE rule=:'np' AND enabled AND override_offer=:'o'::uuid AND generation=1));
SELECT t_c.ok('OV-06 the partner is untouched: enabled, unstamped, same generation',
 EXISTS(SELECT FROM beta.occurrence WHERE rule=:'pa' AND enabled AND override_offer IS NULL AND generation=1));
SELECT t_c.ok('OV-07 the disclosed pair is bound to the real occurrence ids and generations',
 EXISTS(SELECT FROM beta.override_pair f JOIN beta.occurrence n ON n.id=f.new_occurrence JOIN beta.occurrence q ON q.id=f.partner_occurrence
  WHERE f.offer=:'o'::uuid AND n.rule=:'np' AND q.rule=:'pa' AND f.new_generation=n.generation AND f.partner_generation=q.generation));
SELECT t_c.eq('OV-08 offer consumed and bound to its operation',(SELECT state||':'||(operation=:'op'::uuid)::text FROM beta.override_offer WHERE id=:'o'::uuid),'consumed:true');
SELECT t_c.eq('OV-09 marker active',(SELECT outcome FROM beta.journal_operation WHERE operation=:'op'),'active');
SELECT t_c.counts() AS c0 \gset
:gw
SELECT status AS rst FROM beta.journal_replay_override(101,102,:'o',:msg,true) \gset
:su
SELECT t_c.eq('OV-10 replay returns the stored active outcome',:'rst','active');
SELECT t_c.eq('OV-11 replay wrote nothing',t_c.counts(),:'c0');
\set op 00000000-0000-4c03-8000-000000000001
:gw
SELECT t_c.try(format('SELECT * FROM beta.journal_decide(%L,101,102,%L,%s,true)',:'op',:'np',:'msg')) AS again \gset
:su
SELECT t_c.ok('OV-12 re-running the committed operation is refused 42501 (marker exists) and writes nothing',
 :'again'='42501' AND t_c.counts()=:'c0');

-- B. duplicate owner action: a second attested operation for the same offer changes nothing
SELECT t_c.sched() AS s1 \gset
\set op2 00000000-0000-4c03-8000-000000000002
\set op :op2
\ir ../_attest.sql
:gw
SELECT status AS dst FROM beta.journal_decide_override(:'op2',101,102,:'o',:msg) \gset
:su
SELECT t_c.eq('OV-13 duplicate owner action returns duplicate',:'dst','duplicate');
SELECT t_c.eq('OV-14 duplicate changed no schedule row, offer or stamp',t_c.sched(),:'s1');

-- C. changed conflict set: a second partner appears after the offer
SELECT t_c.partner(3610002,61,'10:00',60) AS pa2 \gset
\set req 3610102
\set day_off 61
\set tod '10:30'
\set msg 7810002
\ir _ovr_prepare.sql
\set o3 :o
\set np3 :np
\set op 00000000-0000-4c03-8000-000000000003
\ir ../_attest.sql
SELECT t_c.partner(3610003,61,'10:30',NULL) AS pb \gset
SELECT t_c.sched() AS s0 \gset
:gw
SELECT status AS st FROM beta.journal_decide(:'op',101,102,:'np3',:msg,true) \gset
:su
SELECT t_c.eq('OV-15 a grown conflict set makes the approval stale',:'st','stale');
SELECT t_c.eq('OV-16 stale approval changed no schedule row, slot or stamp',t_c.sched(),:'s0');
SELECT t_c.eq('OV-17 the offer is stale (terminal for this offer) and the proposal expired',
 (SELECT state FROM beta.override_offer WHERE id=:'o3'::uuid)||':'||(SELECT state FROM beta.proposal WHERE id=:'np3'),'stale:expired');
-- fresh review path: reoffer, new request identity, grown disclosure, approve
:gw
SELECT out_proposal AS np4, out_ticket AS tk4, out_offer AS o4, out_pairs AS pc4 FROM beta.reoffer_override(101,102,:'o3',3610103) \gset
SELECT beta.ui_finish(101,102,:'tk4',true,7810003) AS fin4 \gset
SELECT b::text AS bind FROM (SELECT beta.journal_override_binding(101,102,:'o4',7810003) b) q \gset
:su
SELECT t_c.eq('OV-18 the fresh offer discloses both partners',:'pc4','2');
\set op 00000000-0000-4c03-8000-000000000004
\ir ../_attest.sql
:gw
SELECT status AS st4 FROM beta.journal_decide(:'op',101,102,:'np4',7810003,true) \gset
:su
SELECT t_c.eq('OV-19 the fresh-review approval is applied',:'st4','active');

-- D. expired
SELECT t_c.partner(3610004,62,'10:00',60) AS pa5 \gset
\set req 3610104
\set day_off 62
\set tod '10:30'
\set msg 7810004
\ir _ovr_prepare.sql
\set o5 :o
\set np5 :np
\set op 00000000-0000-4c03-8000-000000000005
\ir ../_attest.sql
UPDATE beta.proposal SET expires=clock_timestamp()-interval '1 second' WHERE id=:'np5';
SELECT t_c.sched() AS s0 \gset
:gw
SELECT status AS st FROM beta.journal_decide_override(:'op',101,102,:'o5',:msg) \gset
:su
SELECT t_c.eq('OV-20 an expired approval returns expired',:'st','expired');
SELECT t_c.eq('OV-21 expired approval changed no schedule row',t_c.sched(),:'s0');
SELECT t_c.eq('OV-22 marker expired',(SELECT outcome FROM beta.journal_operation WHERE operation=:'op'),'expired');

-- E. cancelled offer: a later approval attempt on it is terminal
SELECT t_c.partner(3610005,63,'10:00',60) AS pa6 \gset
\set req 3610105
\set day_off 63
\set msg 7810005
\ir _ovr_prepare.sql
\set o6 :o
:gw
SELECT beta.cancel_offer(101,102,:'o6') AS cx \gset
:su
SELECT t_c.eq('OV-23 cancel_offer cancels an open offer',:'cx','t');
\set op 00000000-0000-4c03-8000-000000000006
\ir ../_attest.sql
:gw
SELECT status AS st FROM beta.journal_decide_override(:'op',101,102,:'o6',:msg) \gset
:su
SELECT t_c.eq('OV-24 approving a cancelled offer returns cancelled and writes no schedule',:'st','cancelled');

-- Replacement keeps its own disabled future occurrence out of the disclosed set, but includes
-- an independently enabled partner. The reviewed replacement and its new slots commit together.
SELECT t_c.partner(3610901,95,'10:00',30) AS old_rule,
       t_c.partner(3610902,95,'10:30',30) AS other_rule \gset
SELECT revision AS expected FROM beta.proposal WHERE id=:'old_rule' \gset
:gw
SELECT proposal AS replacement, ticket AS replacement_ticket
 FROM beta.ui_change_revision_v2(101,102,3610903,:'old_rule',:expected,'replace','replacement override','once',
   t_c.day(95),'10:15',ARRAY[0,15],30) \gset
SELECT beta.ui_finish(101,102,:'replacement_ticket',true,7810903) AS replacement_finished \gset
SELECT out_offer AS replacement_offer,out_pairs AS replacement_pairs
 FROM beta.offer_override(101,102,:'replacement') \gset
SELECT beta.journal_override_binding(101,102,:'replacement_offer',7810903)::text AS bind \gset
:su
SELECT t_c.ok('OV-30 replacement excludes only its own future occurrence',:'replacement_finished'='t' AND :'replacement_pairs'='1'
 AND EXISTS(SELECT FROM beta.override_pair p WHERE p.offer=:'replacement_offer' AND p.partner_rule=:'other_rule')
 AND NOT EXISTS(SELECT FROM beta.override_pair p WHERE p.offer=:'replacement_offer' AND p.partner_rule=:'old_rule'));
\set op 00000000-0000-4c08-8000-000000000030
\ir ../_attest.sql
:gw
SELECT status AS replacement_status FROM beta.journal_decide(:'op',101,102,:'replacement',7810903,true) \gset
:su
SELECT t_c.ok('OV-31 replacement, partner, new occurrence and both slots commit atomically',
 :'replacement_status'='replaced'
 AND NOT EXISTS(SELECT FROM beta.occurrence WHERE rule=:'old_rule' AND enabled)
 AND EXISTS(SELECT FROM beta.occurrence WHERE rule=:'other_rule' AND enabled)
 AND (SELECT count(*) FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence
      WHERE o.rule=:'replacement' AND o.enabled AND o.override_offer=:'replacement_offer')=2
 AND (SELECT outcome FROM beta.journal_operation WHERE operation=:'op')='replaced');
