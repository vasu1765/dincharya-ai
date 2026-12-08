-- NOT EXECUTED. Blocker 1 (a)(b)(c): stale/expired conflict approvals mutate nothing, do not burn the retry, and the
-- retry carries a NEW offer id and a NEW request id. Calls the real entry points: ui_draft_v2/ui_finish (historical),
-- offer_override, reoffer_override, journal_override_binding, attest_journal_intent, journal_decide_override, journal_decide.
-- Days used: 10..13. Request ids 34001xx. Preview messages 70001xx. Operations 00000000-0000-4e34-8000-00000000xxxx.
\ir _prelude.sql
SELECT epoch AS ep FROM beta.authority \gset
:gw
SELECT beta.acquire() AS gwok \gset
:su
SELECT t_e0034.ok('ST-00 gateway ownership acquired',:'gwok'='t');

-- ===== A. the conflict set GROWS after the offer =====
SELECT t_e0034.partner(3400001,10,'10:00',60) AS pa \gset
\set req 3400101
\set day_off 10
\set tod '10:30'
\set dur 60
\set msg 7000101
\ir _draft.sql
\set np1 :np
:gw
SELECT out_offer AS o1, out_pairs AS pc1, out_digest AS d1 FROM beta.offer_override(101,102,:'np1') \gset
SELECT b::text AS bind, b::text AS bind1 FROM (SELECT beta.journal_override_binding(101,102,:'o1',7000101) b) q \gset
:su
SELECT t_e0034.eq('ST-01 first offer discloses exactly the one overlapping partner',:'pc1','1');
\set op 00000000-0000-4e34-8000-000000000101
\ir _attest.sql
-- A second activity appears at the proposed start AFTER the owner saw the offer (point inside the duration is legal).
SELECT t_e0034.partner(3400002,10,'10:30',NULL) AS pb \gset
SELECT t_e0034.eq('ST-02 conflict set grew from one to two partners after the offer',
 (SELECT count(*)::text FROM beta.proposal pr CROSS JOIN LATERAL beta.override_plan(pr) WHERE pr.id=:'np1'),'2');
SELECT t_e0034.sched() AS s_before \gset
:gw
SELECT status AS st1 FROM beta.journal_decide_override(:'op',101,102,:'o1',7000101) \gset
:su
SELECT t_e0034.eq('ST-03 stale approval returns status stale',:'st1','stale');
SELECT t_e0034.eq('ST-04 stale approval changed no schedule row, slot or stamp',t_e0034.sched(),:'s_before');
SELECT t_e0034.ok('ST-05 stale approval wrote no occurrence for the proposal',
 NOT EXISTS(SELECT FROM beta.occurrence WHERE rule=:'np1'));
SELECT t_e0034.ok('ST-06 stale approval wrote no reminder slot for the proposal',
 NOT EXISTS(SELECT FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=:'np1'));
SELECT t_e0034.ok('ST-07 both partners stay enabled, unstamped and untouched',
 (SELECT count(*) FROM beta.occurrence WHERE rule IN(:'pa',:'pb') AND enabled AND override_offer IS NULL)=2);
SELECT t_e0034.eq('ST-08 offer is terminal for this offer only and bound to its operation',
 (SELECT state||':'||(operation=:'op')::text FROM beta.override_offer WHERE id=:'o1'),'stale:true');
SELECT t_e0034.eq('ST-09 stale marker is committed in the journal operation table',
 (SELECT outcome FROM beta.journal_operation WHERE operation=:'op'),'stale');
SELECT t_e0034.eq('ST-10 stale proposal is expired, not pending',(SELECT state FROM beta.proposal WHERE id=:'np1'),'expired');

-- ----- retry: a NEW proposal, NEW request id, NEW offer id over the CURRENT conflict set -----
:gw
SELECT out_proposal AS np2, out_ticket AS tk2, out_offer AS o2, out_pairs AS pc2, out_digest AS d2
 FROM beta.reoffer_override(101,102,:'o1',3400102) \gset
SELECT out_proposal AS np2b, coalesce(out_ticket::text,'<none>') AS tk2b, out_offer AS o2b
 FROM beta.reoffer_override(101,102,:'o1',3400102) \gset
SELECT t_e0034.try(format('SELECT * FROM beta.reoffer_override(101,102,%L,3400103)',:'o1')) AS r_other \gset
SELECT t_e0034.try(format('SELECT * FROM beta.reoffer_override(101,102,%L,3400101)',:'o1')) AS r_same \gset
SELECT t_e0034.try(format('SELECT * FROM beta.reoffer_override(101,102,%L,3400104)',:'o2')) AS r_live \gset
:su
SELECT t_e0034.ok('ST-11 retry is a different proposal identity',:'np2'<>:'np1');
SELECT t_e0034.ok('ST-12 retry carries a new request identity; the stale one is untouched',
 (SELECT request_id FROM beta.proposal WHERE id=:'np2')=3400102 AND (SELECT request_id FROM beta.proposal WHERE id=:'np1')=3400101);
SELECT t_e0034.ok('ST-13 retry carries a new offer identity',:'o2'<>:'o1');
SELECT t_e0034.ok('ST-14 retry offer discloses the grown set with a different digest',:'pc2'='2' AND :'d2'<>:'d1');
SELECT t_e0034.ok('ST-15 same request id replays the same proposal and offer without a ticket or a second offer',
 :'np2b'=:'np2' AND :'o2b'=:'o2' AND :'tk2b'='<none>'
 AND (SELECT count(*) FROM beta.override_offer WHERE proposal=:'np2')=1
 AND (SELECT count(*) FROM beta.override_retry WHERE prior_offer=:'o1')=1);
SELECT t_e0034.eq('ST-16 a different request id for an already re-previewed offer is refused with P2107',:'r_other','P2107');
SELECT t_e0034.eq('ST-17 re-using the stale request identity is refused with P2104',:'r_same','P2104');
SELECT t_e0034.eq('ST-18 a still-open offer cannot be re-previewed (P2108)',:'r_live','P2108');
:gw
SELECT beta.ui_finish(101,102,:'tk2',true,7000102) AS fin2 \gset
SELECT b::text AS bind, b::text AS bind2 FROM (SELECT beta.journal_override_binding(101,102,:'o2',7000102) b) q \gset
:su
SELECT t_e0034.ok('ST-19 fresh binding differs from the stale binding in proposal, request id and receipt',
 (:'bind1'::jsonb->'object'->>'proposal_id')<>(:'bind2'::jsonb->'object'->>'proposal_id')
 AND (:'bind1'::jsonb->'evidence'->>'request_id')<>(:'bind2'::jsonb->'evidence'->>'request_id')
 AND (:'bind1'::jsonb->'evidence'->>'receipt_sha256')<>(:'bind2'::jsonb->'evidence'->>'receipt_sha256'));
\set op 00000000-0000-4e34-8000-000000000102
\ir _attest.sql
:gw
SELECT status AS st2 FROM beta.journal_decide_override(:'op',101,102,:'o2',7000102) \gset
:su
SELECT t_e0034.eq('ST-20 fresh approval with the new identity succeeds',:'st2','active');
SELECT t_e0034.ok('ST-21 exactly one occurrence, stamped with the NEW offer',
 (SELECT count(*) FROM beta.occurrence WHERE rule=:'np2')=1
 AND (SELECT count(*) FROM beta.occurrence WHERE rule=:'np2' AND override_offer=:'o2')=1);
SELECT t_e0034.ok('ST-22 exactly one reminder slot for the new occurrence',
 (SELECT count(*) FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=:'np2')=1);
SELECT t_e0034.ok('ST-23 partners are unchanged by the override',
 (SELECT count(*) FROM beta.occurrence WHERE rule IN(:'pa',:'pb') AND enabled AND override_offer IS NULL)=2);
SELECT t_e0034.eq('ST-24 new offer is consumed and bound to its own operation',
 (SELECT state||':'||(operation=:'op')::text FROM beta.override_offer WHERE id=:'o2'),'consumed:true');
SELECT t_e0034.ok('ST-25 both disclosed pairs are realized against the single new occurrence',
 (SELECT count(*) FROM beta.override_pair WHERE offer=:'o2' AND new_occurrence IS NOT NULL)=2
 AND (SELECT count(DISTINCT new_occurrence) FROM beta.override_pair WHERE offer=:'o2')=1);
SELECT t_e0034.ok('ST-26 retry proposal active, stale proposal stays expired, old offer stays stale',
 (SELECT state FROM beta.proposal WHERE id=:'np2')='active' AND (SELECT state FROM beta.proposal WHERE id=:'np1')='expired'
 AND (SELECT state FROM beta.override_offer WHERE id=:'o1')='stale');

-- ===== B. the conflict set is CLEARED after the offer: stale, then a plain retry succeeds =====
SELECT t_e0034.partner(3400003,11,'10:00',60) AS pc \gset
\set req 3400111
\set day_off 11
\set tod '10:00'
\set dur 30
\set msg 7000111
\ir _draft.sql
\set np3 :np
:gw
SELECT out_offer AS o3 FROM beta.offer_override(101,102,:'np3') \gset
SELECT b::text AS bind FROM (SELECT beta.journal_override_binding(101,102,:'o3',7000111) b) q \gset
:su
\set op 00000000-0000-4e34-8000-000000000103
\ir _attest.sql
UPDATE beta.occurrence SET enabled=false WHERE rule=:'pc';
SELECT t_e0034.sched() AS s_before \gset
:gw
SELECT status AS st3 FROM beta.journal_decide_override(:'op',101,102,:'o3',7000111) \gset
:su
SELECT t_e0034.eq('ST-30 approval after the conflict cleared is stale, never silently plain',:'st3','stale');
SELECT t_e0034.eq('ST-31 cleared-set stale approval changed no schedule row',t_e0034.sched(),:'s_before');
:gw
SELECT out_proposal AS np4, out_ticket AS tk4, coalesce(out_offer::text,'<none>') AS o4
 FROM beta.reoffer_override(101,102,:'o3',3400112) \gset
:su
SELECT t_e0034.eq('ST-32 retry over a now-empty set offers no override',:'o4','<none>');
:gw
SELECT beta.ui_finish(101,102,:'tk4',true,7000112) AS fin4 \gset
SELECT beta.journal_approval_binding(101,102,:'np4',7000112,true)::text AS bind \gset
:su
\set op 00000000-0000-4e34-8000-000000000104
\ir _attest.sql
:gw
SELECT status AS st4 FROM beta.journal_decide(:'op',101,102,:'np4',7000112,true) \gset
:su
SELECT t_e0034.eq('ST-33 plain journal_decide retry succeeds with a new request identity',:'st4','active');
SELECT t_e0034.ok('ST-34 plain retry created one unstamped occurrence under native constraints',
 (SELECT count(*) FROM beta.occurrence WHERE rule=:'np4')=1 AND (SELECT override_offer FROM beta.occurrence WHERE rule=:'np4') IS NULL);
SELECT t_e0034.ok('ST-35 retry has a new proposal and request identity',
 :'np4'<>:'np3' AND (SELECT request_id FROM beta.proposal WHERE id=:'np4')=3400112);

-- ===== C. identity reuse: the partner is replaced by a different row at the SAME time =====
SELECT t_e0034.partner(3400004,12,'10:00',60) AS pd \gset
\set req 3400121
\set day_off 12
\set tod '10:15'
\set dur 30
\set msg 7000121
\ir _draft.sql
\set np5 :np
:gw
SELECT out_offer AS o5 FROM beta.offer_override(101,102,:'np5') \gset
SELECT b::text AS bind FROM (SELECT beta.journal_override_binding(101,102,:'o5',7000121) b) q \gset
:su
\set op 00000000-0000-4e34-8000-000000000105
\ir _attest.sql
UPDATE beta.occurrence SET enabled=false WHERE rule=:'pd';
SELECT t_e0034.partner(3400005,12,'10:00',60) AS pe \gset
SELECT t_e0034.sched() AS s_before \gset
:gw
SELECT status AS st5 FROM beta.journal_decide_override(:'op',101,102,:'o5',7000121) \gset
:su
SELECT t_e0034.eq('ST-40 a replacement partner at the identical time is stale (row identity is bound)',:'st5','stale');
SELECT t_e0034.eq('ST-41 identity-reuse stale approval changed no schedule row',t_e0034.sched(),:'s_before');
:gw
SELECT out_proposal AS np6, out_ticket AS tk6, out_offer AS o6 FROM beta.reoffer_override(101,102,:'o5',3400122) \gset
SELECT beta.ui_finish(101,102,:'tk6',true,7000122) AS fin6 \gset
SELECT b::text AS bind FROM (SELECT beta.journal_override_binding(101,102,:'o6',7000122) b) q \gset
:su
SELECT t_e0034.ok('ST-42 retry offer names the replacement partner row, not the disabled one',
 (SELECT count(*) FROM beta.override_pair p JOIN beta.occurrence o ON o.id=p.partner_occurrence
   WHERE p.offer=:'o6' AND o.rule=:'pe')=1
 AND NOT EXISTS(SELECT FROM beta.override_pair p JOIN beta.occurrence o ON o.id=p.partner_occurrence
   WHERE p.offer=:'o6' AND o.rule=:'pd'));
\set op 00000000-0000-4e34-8000-000000000106
\ir _attest.sql
:gw
SELECT status AS st6 FROM beta.journal_decide_override(:'op',101,102,:'o6',7000122) \gset
:su
SELECT t_e0034.eq('ST-43 fresh approval against the replacement partner succeeds',:'st6','active');

-- ===== D. the offer/proposal EXPIRES before approval =====
SELECT t_e0034.partner(3400006,13,'10:00',60) AS pf \gset
\set req 3400131
\set day_off 13
\set tod '10:00'
\set dur 60
\set msg 7000131
\ir _draft.sql
\set np7 :np
:gw
SELECT out_offer AS o7 FROM beta.offer_override(101,102,:'np7') \gset
SELECT b::text AS bind FROM (SELECT beta.journal_override_binding(101,102,:'o7',7000131) b) q \gset
:su
\set op 00000000-0000-4e34-8000-000000000107
\ir _attest.sql
UPDATE beta.proposal SET expires=clock_timestamp()-interval '1 second' WHERE id=:'np7';
SELECT t_e0034.sched() AS s_before \gset
:gw
SELECT status AS st7 FROM beta.journal_decide_override(:'op',101,102,:'o7',7000131) \gset
:su
SELECT t_e0034.eq('ST-50 expired approval returns status expired',:'st7','expired');
SELECT t_e0034.eq('ST-51 expired approval changed no schedule row',t_e0034.sched(),:'s_before');
SELECT t_e0034.eq('ST-52 expired offer is terminal with its operation and an expired marker',
 (SELECT o.state||':'||(o.operation=:'op')::text||':'||m.outcome FROM beta.override_offer o
   JOIN beta.journal_operation m ON m.operation=o.operation WHERE o.id=:'o7'),'expired:true:expired');
:gw
SELECT out_proposal AS np8, out_ticket AS tk8, out_offer AS o8 FROM beta.reoffer_override(101,102,:'o7',3400132) \gset
SELECT beta.ui_finish(101,102,:'tk8',true,7000132) AS fin8 \gset
SELECT b::text AS bind FROM (SELECT beta.journal_override_binding(101,102,:'o8',7000132) b) q \gset
:su
\set op 00000000-0000-4e34-8000-000000000108
\ir _attest.sql
:gw
SELECT status AS st8 FROM beta.journal_decide_override(:'op',101,102,:'o8',7000132) \gset
:su
SELECT t_e0034.ok('ST-53 retry after expiry uses new offer and request identities and succeeds',
 :'st8'='active' AND :'o8'<>:'o7' AND (SELECT request_id FROM beta.proposal WHERE id=:'np8')=3400132);
SELECT t_e0034.ok('ST-54 no retry was burned: each of the four stale/expired offers has exactly one successor',
 (SELECT count(*) FROM beta.override_retry WHERE prior_offer IN(:'o1',:'o3',:'o5',:'o7'))=4
 AND (SELECT count(*) FROM beta.journal_operation
      WHERE operation IN('00000000-0000-4e34-8000-000000000101','00000000-0000-4e34-8000-000000000103',
        '00000000-0000-4e34-8000-000000000105','00000000-0000-4e34-8000-000000000107') AND outcome IN('stale','expired'))=4);
