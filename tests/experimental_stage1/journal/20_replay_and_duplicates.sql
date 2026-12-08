-- NOT EXECUTED. Blocker 1 (d)(e)(f): replay of a committed outcome writes nothing and survives a later cancellation;
-- duplicate approvals cannot create duplicate occurrences or reminder slots; historical journal shape is unchanged.
-- Days used: 100..104. Request ids 34002xx. Preview messages 70002xx. Operations 00000000-0000-4e34-8000-00000000(2xx).
--
-- (f) COMPATIBILITY CHECK, by construction and by assertion. dincharya/authority_journal.py is not changed. Its reader
-- (:212-217) accepts approval_consumption only with object keys {proposal_id,revision,decision} (decision accept|reject),
-- evidence keys {request_id,receipt_sha256}, a uuid, an integer, a 64-hex digest, and dedupes on ("approval",(proposal,
-- revision)) and ("request",id) (:552-558). RP-01..RP-05 assert the override binding has EXACTLY the key set and value types of the
-- binding produced by the UNCHANGED historical beta.journal_approval_binding, stays within the 4096-byte/unique-key CHECK of
-- beta.journal_intent, and that offer identity enters only through receipt_sha256. RP-06..RP-10 run the unchanged historical
-- journal_decide and the replaced journal_replay_decision end to end.
\ir _prelude.sql
SELECT epoch AS ep FROM beta.authority \gset
:gw
SELECT beta.acquire() AS gwok \gset
:su
SELECT t_e0034.ok('RP-00 gateway ownership acquired',:'gwok'='t');

SELECT t_e0034.partner(3400201,100,'10:00',60) AS pa \gset
\set req 3400211
\set day_off 100
\set tod '10:30'
\set dur 60
\set msg 7000211
\ir _draft.sql
\set np1 :np
\set req 3400212
\set day_off 101
\set tod '09:00'
\set dur 30
\set msg 7000212
\ir _draft.sql
\set npp :np
:gw
SELECT out_offer AS o1 FROM beta.offer_override(101,102,:'np1') \gset
SELECT b::text AS bind FROM (SELECT beta.journal_override_binding(101,102,:'o1',7000211) b) q \gset
SELECT beta.journal_approval_binding(101,102,:'npp',7000212,true)::text AS bindp \gset
:su
SELECT t_e0034.eq('RP-01 override binding has exactly the historical key set',
 t_e0034.shape(:'bind'::jsonb),'evidence,object/decision,proposal_id,revision/receipt_sha256,request_id');
SELECT t_e0034.eq('RP-02 historical plain binding has the same key set (baseline for the comparison)',
 t_e0034.shape(:'bindp'::jsonb),t_e0034.shape(:'bind'::jsonb));
SELECT t_e0034.ok('RP-03 override binding value types match the reader: accept, integer revision, integer request id, 64-hex receipt, uuid',
 :'bind'::jsonb->'object'->>'decision'='accept'
 AND jsonb_typeof(:'bind'::jsonb->'object'->'revision')='number' AND jsonb_typeof(:'bind'::jsonb->'evidence'->'request_id')='number'
 AND (:'bind'::jsonb->'evidence'->>'receipt_sha256')~'^[0-9a-f]{64}$'
 AND (:'bind'::jsonb->'object'->>'proposal_id')~'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$');
SELECT t_e0034.ok('RP-04 override binding fits the journal_intent CHECK (<=4096 bytes, JSON object with unique keys)',
 octet_length(:'bind')<=4096 AND (:'bind') IS JSON OBJECT WITH UNIQUE KEYS);
SELECT t_e0034.ok('RP-05 offer identity enters only through the receipt: it differs from the historical receipt of the same preview call',
 (:'bind'::jsonb->'evidence'->>'receipt_sha256')<>(SELECT encode(sha256(convert_to(concat_ws(':','preview-v1',c.id,c.chat,c.message),'UTF8')),'hex')
   FROM beta.ui_call c WHERE c.proposal=:'np1' AND c.method='sendMessage'));

-- historical plain path, unchanged
\set op 00000000-0000-4e34-8000-000000000201
:gw
SELECT beta.journal_approval_binding(101,102,:'npp',7000212,true)::text AS bind \gset
:su
\ir _attest.sql
:gw
SELECT status AS stp FROM beta.journal_decide(:'op',101,102,:'npp',7000212,true) \gset
SELECT count(*) AS hn, min(status) AS hs FROM beta.journal_replay_decision(101,102,:'npp',7000212,true) \gset
SELECT count(*) AS hn_rej FROM beta.journal_replay_decision(101,102,:'npp',7000212,false) \gset
:su
SELECT t_e0034.eq('RP-06 unchanged journal_decide approves a plain proposal',:'stp','active');
SELECT t_e0034.ok('RP-07 historical replay of the committed accept returns the stored state',:'hn'='1' AND :'hs'='active');
SELECT t_e0034.eq('RP-08 historical replay now requires the same decision: reject does not replay an accept',:'hn_rej','0');
SELECT t_e0034.ok('RP-09 the plain approval created one unstamped occurrence and one slot',
 (SELECT count(*) FROM beta.occurrence WHERE rule=:'npp' AND override_offer IS NULL)=1
 AND (SELECT count(*) FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=:'npp')=1);

-- ===== override approval =====
SELECT b::text AS bind FROM (SELECT beta.override_binding_for(o,r,c) b FROM beta.override_offer o
  JOIN beta.proposal r ON r.id=o.proposal JOIN beta.ui_call c ON c.id=o.preview_call WHERE o.id=:'o1') q \gset
\set op 00000000-0000-4e34-8000-000000000202
\ir _attest.sql
:gw
SELECT status AS st1 FROM beta.journal_decide_override(:'op',101,102,:'o1',7000211) \gset
SELECT count(*) AS hn_ov FROM beta.journal_replay_decision(101,102,:'np1',7000211,true) \gset
:su
SELECT t_e0034.eq('RP-10 override approval of the exact offer is active',:'st1','active');
SELECT t_e0034.eq('RP-11 historical replay never matches an override-bound intent (fails closed)',:'hn_ov','0');
SELECT t_e0034.sched() AS s1 \gset

-- ===== (e) duplicates =====
:gw
SELECT t_e0034.try(format('SELECT * FROM beta.journal_decide_override(%L,101,102,%L,7000211)',:'op',:'o1')) AS r_same_op \gset
SELECT t_e0034.try(format('SELECT * FROM beta.offer_override(101,102,%L)',:'np1')) AS r_offer_active \gset
SELECT t_e0034.try(format('SELECT * FROM beta.reoffer_override(101,102,%L,3400219)',:'o1')) AS r_reoffer_consumed \gset
:su
SELECT t_e0034.eq('RP-12 re-running the same operation is refused: marker exists (42501)',:'r_same_op','42501');
SELECT t_e0034.eq('RP-13 a consumed offer cannot be re-previewed (P2108)',:'r_reoffer_consumed','P2108');
SELECT t_e0034.eq('RP-14 an active proposal cannot receive a new offer (P2105)',:'r_offer_active','P2105');
-- A second, separately attested operation against the same consumed offer (a duplicate button press that slipped past the reader).
SELECT b::text AS bind FROM (SELECT beta.override_binding_for(o,r,c) b FROM beta.override_offer o
  JOIN beta.proposal r ON r.id=o.proposal JOIN beta.ui_call c ON c.id=o.preview_call WHERE o.id=:'o1') q \gset
\set op 00000000-0000-4e34-8000-000000000203
\ir _attest.sql
:gw
SELECT status AS st_dup FROM beta.journal_decide_override(:'op',101,102,:'o1',7000211) \gset
:su
SELECT t_e0034.eq('RP-15 duplicate approval of a consumed offer returns duplicate',:'st_dup','duplicate');
SELECT t_e0034.eq('RP-16 duplicate approval changed no schedule row',t_e0034.sched(),:'s1');
SELECT t_e0034.ok('RP-17 exactly one occurrence and exactly one reminder slot exist for the override rule',
 (SELECT count(*) FROM beta.occurrence WHERE rule=:'np1')=1
 AND (SELECT count(*) FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=:'np1')=1);
SELECT t_e0034.eq('RP-18 duplicate is recorded as its own committed marker, not as an approval',
 (SELECT outcome FROM beta.journal_operation WHERE operation=:'op'),'duplicate');
SELECT t_e0034.ok('RP-19 the offer still names the FIRST operation',
 (SELECT operation FROM beta.override_offer WHERE id=:'o1')='00000000-0000-4e34-8000-000000000202'::uuid);

-- ===== (d) replay: stored outcome, exact verification, no writes, survives cancellation =====
SELECT t_e0034.counts() AS c0 \gset
:gw
SELECT count(*) AS n, min(f.status) AS rs, pg_current_xact_id_if_assigned() IS NULL AS clean
 FROM beta.journal_replay_override(101,102,:'o1',7000211,true) f \gset
:su
SELECT t_e0034.ok('RP-20 replay returns the stored active outcome in a transaction that never obtained an xid',
 :'n'='1' AND :'rs'='active' AND :'clean'='t');
SELECT t_e0034.eq('RP-21 replay wrote nothing (full write fingerprint unchanged)',t_e0034.counts(),:'c0');
SELECT t_e0034.eq('RP-22 replay function is declared STABLE',
 (SELECT provolatile::text FROM pg_proc WHERE proname='journal_replay_override' AND pronamespace='beta'::regnamespace),'s');

SELECT beta.review_change(101,3400290,:'np1','cancel') AS tok \gset
SELECT beta.apply_change(101,:'tok') AS cres \gset
SELECT t_e0034.ok('RP-23 the rule is cancelled afterwards: state cancelled, revision bumped, occurrence disabled',
 :'cres'='cancelled' AND (SELECT state FROM beta.proposal WHERE id=:'np1')='cancelled'
 AND (SELECT revision FROM beta.proposal WHERE id=:'np1')=2
 AND NOT (SELECT enabled FROM beta.occurrence WHERE rule=:'np1'));
SELECT t_e0034.counts() AS c1 \gset
:gw
SELECT count(*) AS n2, min(f.status) AS rs2, pg_current_xact_id_if_assigned() IS NULL AS clean2
 FROM beta.journal_replay_override(101,102,:'o1',7000211,true) f \gset
SELECT count(*) AS n_rej FROM beta.journal_replay_override(101,102,:'o1',7000211,false) f \gset
SELECT count(*) AS n_origin FROM beta.journal_replay_override(101,102,:'o1',7000299,true) f \gset
SELECT count(*) AS n_actor FROM beta.journal_replay_override(999,102,:'o1',7000211,true) f \gset
SELECT count(*) AS n_bot FROM beta.journal_replay_override(101,999,:'o1',7000211,true) f \gset
SELECT count(*) AS n_offer FROM beta.journal_replay_override(101,102,gen_random_uuid(),7000211,true) f \gset
:su
SELECT t_e0034.ok('RP-24 replay AFTER cancellation still returns the stored active outcome, not cancelled, with no xid',
 :'n2'='1' AND :'rs2'='active' AND :'clean2'='t');
SELECT t_e0034.eq('RP-25 replay after cancellation wrote nothing',t_e0034.counts(),:'c1');
SELECT t_e0034.eq('RP-26 replay of a different decision (reject) returns nothing',:'n_rej','0');
SELECT t_e0034.eq('RP-27 replay with a different origin message returns nothing',:'n_origin','0');
SELECT t_e0034.eq('RP-28 replay by a foreign actor returns nothing',:'n_actor','0');
SELECT t_e0034.eq('RP-29 replay for a foreign bot returns nothing',:'n_bot','0');
SELECT t_e0034.eq('RP-30 replay of an unknown offer returns nothing',:'n_offer','0');

-- an offer with no committed operation is not replayable
SELECT t_e0034.partner(3400221,102,'10:00',60) AS pg \gset
\set req 3400231
\set day_off 102
\set tod '10:00'
\set dur 60
\set msg 7000231
\ir _draft.sql
\set np_open :np
:gw
SELECT out_offer AS o_open FROM beta.offer_override(101,102,:'np_open') \gset
SELECT count(*) AS n_open FROM beta.journal_replay_override(101,102,:'o_open',7000231,true) f \gset
:su
SELECT t_e0034.eq('RP-31 an open offer without a committed marker is not replayable',:'n_open','0');

-- a stale outcome replays as stale and never as active
SELECT t_e0034.partner(3400222,103,'10:00',60) AS ph \gset
\set req 3400241
\set day_off 103
\set tod '10:00'
\set dur 60
\set msg 7000241
\ir _draft.sql
\set np_s :np
:gw
SELECT out_offer AS o_s FROM beta.offer_override(101,102,:'np_s') \gset
SELECT b::text AS bind FROM (SELECT beta.journal_override_binding(101,102,:'o_s',7000241) b) q \gset
:su
\set op 00000000-0000-4e34-8000-000000000204
\ir _attest.sql
UPDATE beta.occurrence SET enabled=false WHERE rule=:'ph';
:gw
SELECT status AS st_s FROM beta.journal_decide_override(:'op',101,102,:'o_s',7000241) \gset
SELECT count(*) AS n_s, min(f.status) AS rs_s FROM beta.journal_replay_override(101,102,:'o_s',7000241,true) f \gset
:su
SELECT t_e0034.ok('RP-32 a stale outcome replays as stale, never active',:'st_s'='stale' AND :'n_s'='1' AND :'rs_s'='stale');

-- replay is gateway-fenced
:gw
SELECT pg_advisory_unlock(943821,1) AS unlocked \gset
SELECT t_e0034.try(format('SELECT * FROM beta.journal_replay_override(101,102,%L,7000211,true)',:'o1')) AS r_fenced \gset
SELECT beta.acquire() AS relock \gset
:su
SELECT t_e0034.ok('RP-33 replay without the gateway lock is refused with 42501',:'unlocked'='t' AND :'r_fenced'='42501' AND :'relock'='t');
