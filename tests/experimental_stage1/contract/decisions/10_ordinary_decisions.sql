-- EXPERIMENTAL STAGE 1 CONTRACT -- NOT EXECUTED. Item 5: ordinary journal_decide regressions. Ordinary scheduling is unchanged:
-- accept without conflict, reject, and a conflict that appears after a conflict-free preview (existing outcome 'conflict').
-- An ordinary decision never stamps, never consumes an offer, never routes to the override path.
-- Days 50..52, requests 3600001.., messages 7800001.., operations 00000000-0000-4c02-8000-0000000000NN.
\ir ../_prelude.sql
SELECT epoch AS ep FROM beta.authority \gset
:gw
SELECT beta.acquire() AS gwok \gset
:su
SELECT t_c.ok('OD-00 gateway ownership acquired',:'gwok'='t');

-- A. accept, no conflict
\set req 3600001
\set day_off 50
\set tod '09:00'
\set dur 30
\set msg 7800001
\set acc true
\ir _ord_prepare.sql
\set op 00000000-0000-4c02-8000-000000000001
\ir ../_attest.sql
SELECT t_c.ok('OD-01 an ordinary intent is not an override intent (no offer is derived from it)',
 beta.override_offer_for_intent(:'op') IS NULL);
:gw
SELECT status AS st FROM beta.journal_decide(:'op',101,102,:'np',:msg,true) \gset
:su
SELECT t_c.eq('OD-02 ordinary accept without conflict returns active',:'st','active');
SELECT t_c.ok('OD-03 the occurrence exists, is enabled, unstamped, generation 1',
 EXISTS(SELECT FROM beta.occurrence WHERE rule=:'np' AND enabled AND override_offer IS NULL AND generation=1));
SELECT t_c.eq('OD-04 marker outcome is active',(SELECT outcome FROM beta.journal_operation WHERE operation=:'op'),'active');

-- B. reject
\set req 3600002
\set day_off 50
\set tod '15:00'
\set msg 7800002
\set acc false
\ir _ord_prepare.sql
\set op 00000000-0000-4c02-8000-000000000002
\ir ../_attest.sql
SELECT t_c.sched() AS s0 \gset
:gw
SELECT status AS st FROM beta.journal_decide(:'op',101,102,:'np',:msg,false) \gset
:su
SELECT t_c.eq('OD-05 ordinary reject returns cancelled',:'st','cancelled');
SELECT t_c.eq('OD-06 reject changed no schedule row',t_c.sched(),:'s0');

-- C. conflict appears AFTER a conflict-free preview: existing outcome 'conflict', proposal expired, nothing written, no stamp
\set req 3600003
\set day_off 51
\set tod '10:30'
\set dur 60
\set msg 7800003
\set acc true
\ir _ord_prepare.sql
SELECT t_c.partner(3600010,51,'10:00',60) AS pa \gset
\set op 00000000-0000-4c02-8000-000000000003
\ir ../_attest.sql
SELECT t_c.sched() AS s0 \gset
:gw
SELECT status AS st FROM beta.journal_decide(:'op',101,102,:'np',:msg,true) \gset
:su
SELECT t_c.eq('OD-07 conflict after a clean preview keeps the existing outcome conflict',:'st','conflict');
SELECT t_c.eq('OD-08 the conflicting decision changed no schedule row, slot or stamp',t_c.sched(),:'s0');
SELECT t_c.eq('OD-09 the proposal is expired (owner must draft again: fresh review)',(SELECT state FROM beta.proposal WHERE id=:'np'),'expired');
SELECT t_c.eq('OD-10 marker outcome is conflict',(SELECT outcome FROM beta.journal_operation WHERE operation=:'op'),'conflict');
SELECT t_c.ok('OD-11 no occurrence anywhere is stamped by ordinary decisions',
 NOT EXISTS(SELECT FROM beta.occurrence WHERE override_offer IS NOT NULL));
SELECT t_c.ok('OD-12 no override offer exists for ordinary proposals',
 NOT EXISTS(SELECT FROM beta.override_offer WHERE proposal IN(SELECT id FROM beta.proposal WHERE request_id BETWEEN 3600001 AND 3600003)));

-- D. the guard itself refuses an uncovered overlap, whoever writes (superuser DML included: the trigger is not bypassed by role)
SELECT t_c.ok('OD-13 an uncovered overlapping insert is refused by the guard with the native SQLSTATE',
 t_c.try(format('INSERT INTO beta.occurrence(rule,starts) VALUES(%L,%L)',(SELECT id FROM beta.proposal WHERE request_id=3600003),
   (t_c.day(51)+time '10:30') AT TIME ZONE 'Asia/Kolkata')) IN ('23505','23P01'));
SELECT t_c.ok('OD-14 the worker role cannot execute journal_decide',
 NOT has_function_privilege('personal_worker','beta.journal_decide(uuid,bigint,bigint,uuid,bigint,boolean)','EXECUTE'));
