-- EXPERIMENTAL STAGE 1 CONTRACT -- NOT EXECUTED. Item 4: DB-side intent state machine and recovery (contract/JOURNAL_RECOVERY.md).
-- Boundary labels B1..B11 are the eleven crash boundaries of that document. Boundaries that live entirely in the external file
-- journal (B1, B2) are marked NOT-DB: nothing to assert in PostgreSQL except that no intent/marker exists.
-- Days 80..86, requests 3630001.., messages 7830001.., operations 00000000-0000-4c05-8000-0000000000NN.
\ir ../_prelude.sql
SELECT epoch AS ep FROM beta.authority \gset
:gw
SELECT beta.acquire() AS gwok \gset
:su
SELECT t_c.ok('JR-00 gateway ownership acquired',:'gwok'='t');
SELECT t_c.ok('JR-01 B1/B2 NOT-DB: before attestation no intent exists, so no mutating entry point can run',
 NOT EXISTS(SELECT FROM beta.journal_intent WHERE operation='00000000-0000-4c05-8000-0000000000FF'));

-- helper: a fresh override fixture (partner, proposal, offer, binding) -> :o :np :bind
-- A. B3: attested, no marker, crash before the DB transaction. State 'attested'; replay still decides it.
SELECT t_c.partner(3630001,80,'10:00',60) AS pa \gset
\set req 3630101
\set day_off 80
\set tod '10:30'
\set dur 60
\set msg 7830001
\ir ../decisions/_ovr_prepare.sql
\set oA :o
\set npA :np
\set op 00000000-0000-4c05-8000-000000000001
\ir ../_attest.sql
SELECT t_c.eq('JR-02 B3 attested intent, no marker: state attested',
 (SELECT state FROM beta.override_intent_state WHERE operation=:'op'),'attested');
SELECT t_c.eq('JR-03 the intent derives to its offer and proposal',
 (SELECT offer::text||':'||proposal::text FROM beta.override_intent_state WHERE operation=:'op'),:'oA'||':'||:'npA');
SELECT t_c.counts() AS c0 \gset
-- B4: crash INSIDE the DB transaction: everything rolls back, the state is unchanged
BEGIN;
:gw
SELECT status FROM beta.journal_decide(:'op',101,102,:'npA',:msg,true) \g /dev/null
:su
ROLLBACK;
SELECT t_c.eq('JR-04 B4 rollback of the decision transaction restores the counts exactly',t_c.counts(),:'c0');
SELECT t_c.eq('JR-05 B4 state still attested, no marker',
 (SELECT state FROM beta.override_intent_state WHERE operation=:'op'),'attested');
-- recovery of a still-decidable intent is refused: replay it instead
:gw
SELECT t_c.try(format('SELECT * FROM beta.recover_override_intent(%L,101,102)',:'op')) AS rq \gset
:su
SELECT t_c.eq('JR-06 recover_override_intent on a decidable intent is refused P2111',:'rq','P2111');
SELECT t_c.eq('JR-07 the refusal wrote nothing',t_c.counts(),:'c0');
-- the replay (the decision, re-run with the same attested intent) now commits
:gw
SELECT status AS sta FROM beta.journal_decide(:'op',101,102,:'npA',:msg,true) \gset
:su
SELECT t_c.eq('JR-08 B3 recovery by replay: the original intent is decided exactly once',:'sta','active');
-- B5/B6: committed marker, file still at intent: the attestor-visible outcome is what reconcile_committed reads
SELECT t_c.eq('JR-09 B5/B6 marker visible: state applied',(SELECT state FROM beta.override_intent_state WHERE operation=:'op'),'applied');
SELECT intent_sha256 AS sha FROM beta.journal_intent WHERE operation=:'op' \gset
:at
SELECT beta.journal_operation_outcome(:'op',:'ep',:'sha') AS outa \gset
:su
SELECT t_c.eq('JR-10 B5/B6 journal_operation_outcome returns the committed marker (reconcile_committed finalises from it)',:'outa','active');
SELECT t_c.counts() AS committed_counts \gset
:gw
SELECT out_status AS ra FROM beta.recover_override_intent(:'op',101,102) \gset
:su
SELECT t_c.eq('JR-11 B7 recovery of a finalized decision preserves database state',t_c.counts(),:'committed_counts');
SELECT t_c.eq('JR-12 recover on an applied intent returns the stored outcome (idempotent)',:'ra','active');

-- B. B8: attested intent, the proposal then expires while the process is down: orphaned -> recovered
SELECT t_c.partner(3630002,81,'10:00',60) AS pb \gset
\set req 3630102
\set day_off 81
\set msg 7830002
\ir ../decisions/_ovr_prepare.sql
\set oB :o
\set npB :np
\set op 00000000-0000-4c05-8000-000000000002
\ir ../_attest.sql
SELECT t_c.partner(3630003,82,'09:00',30) AS other_partner \gset
\set req 3630103
\set day_off 82
\set tod '09:10'
\set dur 30
\set msg 7830003
\ir ../decisions/_ovr_prepare.sql
\set oOther :o
\set npOther :np
UPDATE beta.proposal SET expires=clock_timestamp()-interval '1 second' WHERE id=:'npB';
SELECT t_c.eq('JR-13 B8 expired while crashed: state orphaned',(SELECT state FROM beta.override_intent_state WHERE operation='00000000-0000-4c05-8000-000000000002'),'orphaned');
SELECT t_c.sched() AS s0 \gset
:gw
SELECT out_status AS rb FROM beta.recover_override_intent('00000000-0000-4c05-8000-000000000002',101,102) \gset
:su
SELECT t_c.eq('JR-14 recovery closes the orphan with marker orphaned',:'rb','orphaned');
SELECT t_c.eq('JR-15 recovery wrote no occurrence, slot or stamp',t_c.sched(),:'s0');
SELECT t_c.eq('JR-16 the intent is now recovered and its marker is final',
 (SELECT state FROM beta.override_intent_state WHERE operation='00000000-0000-4c05-8000-000000000002'),'recovered');
SELECT t_c.eq('JR-17 the offer with a drifted proposal expiry is stale and bound to that operation',
 (SELECT state||':'||(operation='00000000-0000-4c05-8000-000000000002')::text FROM beta.override_offer WHERE id=:'oB'::uuid),'stale:true');
SELECT t_c.eq('JR-18 stale/expired is terminal ONLY for that offer: the unrelated offer is still open and its proposal pending',
 (SELECT state FROM beta.override_offer WHERE id=:'oOther'::uuid)||':'||(SELECT state FROM beta.proposal WHERE id=:'npOther'),'offered:pending');
:gw
SELECT out_status AS rb2 FROM beta.recover_override_intent('00000000-0000-4c05-8000-000000000002',101,102) \gset
:su
SELECT t_c.eq('JR-19 second recovery is idempotent (returns the stored marker)',:'rb2','orphaned');
-- B10: crash after the recovery marker, before the file finish: the marker is what reconcile_committed reads
SELECT intent_sha256 AS shab FROM beta.journal_intent WHERE operation='00000000-0000-4c05-8000-000000000002' \gset
:at
SELECT beta.journal_operation_outcome('00000000-0000-4c05-8000-000000000002',:'ep',:'shab') AS outb \gset
:su
SELECT t_c.eq('JR-20 B10 recovery marker is visible to the unchanged reader',:'outb','orphaned');
-- fresh review after expiry: reoffer for a NEW proposal
:gw
SELECT t_c.try(format('SELECT * FROM beta.reoffer_override(101,102,%L,3630104)',:'oB')) AS ro \gset
:su
SELECT t_c.eq('JR-21 the expired offer leads to a fresh review (reoffer_override creates a new proposal)',:'ro','ok');

-- C. B9: intent attested for an offer that ANOTHER operation consumed first: orphaned -> duplicate
SELECT t_c.partner(3630004,83,'10:00',60) AS pc \gset
\set req 3630105
\set day_off 83
\set tod '10:30'
\set dur 60
\set msg 7830005
\ir ../decisions/_ovr_prepare.sql
\set oC :o
\set npC :np
\set op 00000000-0000-4c05-8000-000000000003
\ir ../_attest.sql
\set op 00000000-0000-4c05-8000-000000000004
\ir ../_attest.sql
:gw
SELECT status AS stc FROM beta.journal_decide('00000000-0000-4c05-8000-000000000003',101,102,:'npC',:msg,true) \gset
:su
SELECT t_c.eq('JR-22 first operation applies',:'stc','active');
SELECT t_c.eq('JR-23 B9 the second attested operation is orphaned (offer consumed by another)',
 (SELECT state FROM beta.override_intent_state WHERE operation='00000000-0000-4c05-8000-000000000004'),'orphaned');
SELECT t_c.sched() AS s0 \gset
:gw
SELECT out_status AS rc FROM beta.recover_override_intent('00000000-0000-4c05-8000-000000000004',101,102) \gset
:su
SELECT t_c.eq('JR-24 recovery marks it duplicate',:'rc','duplicate');
SELECT t_c.eq('JR-25 the winner is untouched and nothing was written',t_c.sched(),:'s0');
SELECT t_c.eq('JR-26 the offer still belongs to the winning operation',
 (SELECT state||':'||(operation='00000000-0000-4c05-8000-000000000003')::text FROM beta.override_offer WHERE id=:'oC'::uuid),'consumed:true');

-- D. cancel with an attested intent pending is refused (never discards a pending intent)
SELECT t_c.partner(3630005,84,'10:00',60) AS pd \gset
\set req 3630106
\set day_off 84
\set msg 7830006
\ir ../decisions/_ovr_prepare.sql
\set oD :o
\set op 00000000-0000-4c05-8000-000000000005
\ir ../_attest.sql
:gw
SELECT t_c.try(format('SELECT beta.cancel_offer(101,102,%L)',:'oD')) AS cq \gset
:su
SELECT t_c.eq('JR-27 cancel_offer with a pending attested intent is refused P2109',:'cq','P2109');
SELECT t_c.eq('JR-28 the offer is still open',(SELECT state FROM beta.override_offer WHERE id=:'oD'::uuid),'offered');

-- E. recovery refusals
:gw
SELECT t_c.try('SELECT * FROM beta.recover_override_intent(''00000000-0000-4c05-8000-0000000000EE'',101,102)') AS q1 \gset
:su
SELECT t_c.eq('JR-29 unknown operation refused 42501',:'q1','42501');
SELECT t_c.partner(3630006,85,'10:00',60) AS pe \gset
\set req 3630107
\set day_off 85
\set tod '10:30'
\set msg 7830007
\set acc true
\ir ../decisions/_ord_prepare.sql
\set op 00000000-0000-4c05-8000-000000000006
\ir ../_attest.sql
:gw
SELECT t_c.try(format('SELECT * FROM beta.recover_override_intent(%L,101,102)',:'op')) AS q2 \gset
:su
SELECT t_c.eq('JR-30 an ordinary approval intent is not an override intent: refused P2110',:'q2','P2110');
:wk
SELECT t_c.try('SELECT * FROM beta.recover_override_intent(''00000000-0000-4c05-8000-000000000006'',101,102)') AS q3 \gset
:su
SELECT t_c.eq('JR-31 the worker role cannot execute recovery (42501)',:'q3','42501');
-- B11 is exercised by LC-85/86 on a real archive restore.
:gw
SELECT t_c.try(format('SELECT beta.recover_approval_intent(%L,101,102)',:'op')) AS fresh_recovery \gset
:su
SELECT t_c.eq('JR-32 recovering a still-actionable ordinary approval refuses P2111',:'fresh_recovery','P2111');
UPDATE beta.proposal SET expires=clock_timestamp()-interval '1 second' WHERE id=:'np';
SELECT t_c.sched() AS before_plain_recovery \gset
:gw
SELECT beta.recover_approval_intent(:'op',101,102) AS plain_recovery \gset
SELECT count(*) AS plain_replay_rows, min(status) AS plain_replay_status
 FROM beta.journal_replay_decision(101,102,:'np',:msg,true) \gset
:su
SELECT t_c.ok('JR-33 expired ordinary intent retained and closed without writing any schedule',
 :'plain_recovery'='orphaned' AND :'plain_replay_rows'='1' AND :'plain_replay_status'='expired'
 AND t_c.sched()=:'before_plain_recovery'
 AND EXISTS(SELECT FROM beta.journal_intent WHERE operation=:'op'));
