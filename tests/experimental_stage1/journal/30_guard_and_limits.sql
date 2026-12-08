-- NOT EXECUTED. Guard, cap, isolation and immutability checks for the minimal e0034 objects. Native constraint behavior for
-- ordinary rows is asserted unchanged (same SQLSTATE and same CONSTRAINT_NAME the historical handlers match on).
-- Days used: 200..275. Request ids 34003xx. Preview messages 70003xx. Operations 00000000-0000-4e34-8000-00000000(3xx).
\ir _prelude.sql
SELECT epoch AS ep FROM beta.authority \gset
:gw
SELECT beta.acquire() AS gwok \gset
:su
SELECT t_e0034.ok('GD-00 gateway ownership acquired',:'gwok'='t');

-- ===== ordinary rows keep native protection =====
SELECT t_e0034.partner(3400301,200,'10:00',60) AS pa \gset
SELECT t_e0034.rule(3400302,200,'10:00',30) AS x_same \gset
SELECT t_e0034.rule(3400303,200,'10:30',30) AS x_over \gset
SELECT t_e0034.tryc(format('INSERT INTO beta.occurrence(rule,starts) VALUES(%L,%L)',:'x_same',
  (t_e0034.day(200)+time '10:00') AT TIME ZONE 'Asia/Kolkata')) AS g1 \gset
SELECT t_e0034.tryc(format('INSERT INTO beta.occurrence(rule,starts) VALUES(%L,%L)',:'x_over',
  (t_e0034.day(200)+time '10:30') AT TIME ZONE 'Asia/Kolkata')) AS g2 \gset
SELECT t_e0034.eq('GD-01 ordinary identical-start insert still raises 23505 beta_active_start',:'g1','23505:beta_active_start');
SELECT t_e0034.eq('GD-02 ordinary overlapping-duration insert still raises 23P01 beta_active_duration',:'g2','23P01:beta_active_duration');

-- ===== the stamp is server-assigned, never caller-supplied =====
\set req 3400311
\set day_off 201
\set tod '10:30'
\set dur 60
\set msg 7000311
SELECT t_e0034.partner(3400304,201,'10:00',60) AS pf \gset
\ir _draft.sql
\set np_f :np
:gw
SELECT out_offer AS ofr FROM beta.offer_override(101,102,:'np_f') \gset
:su
SELECT t_e0034.eq('GD-03 a caller-supplied stamp cannot admit a conflicting row without a consumed offer',
 t_e0034.tryc(format('INSERT INTO beta.occurrence(rule,starts,override_offer) VALUES(%L,%L,%L)',:'x_same',
  (t_e0034.day(200)+time '10:00') AT TIME ZONE 'Asia/Kolkata',:'ofr')),'23505:beta_active_start');
SELECT t_e0034.rule(3400305,205,'10:00',30) AS x_free \gset
INSERT INTO beta.occurrence(rule,starts,override_offer) VALUES(:'x_free',(t_e0034.day(205)+time '10:00') AT TIME ZONE 'Asia/Kolkata',:'ofr');
SELECT t_e0034.ok('GD-04 a non-conflicting insert ignores a supplied stamp and stores NULL',
 (SELECT override_offer FROM beta.occurrence WHERE rule=:'x_free') IS NULL);
UPDATE beta.occurrence SET override_offer=:'ofr' WHERE rule=:'x_free';
SELECT t_e0034.ok('GD-05 an UPDATE cannot set a stamp',(SELECT override_offer FROM beta.occurrence WHERE rule=:'x_free') IS NULL);

-- ===== an approved override cannot be resumed into the same overlap (a prior grant is never reused) =====
:gw
SELECT b::text AS bind FROM (SELECT beta.journal_override_binding(101,102,:'ofr',7000311) b) q \gset
:su
\set op 00000000-0000-4e34-8000-000000000301
\ir _attest.sql
:gw
SELECT status AS st_f FROM beta.journal_decide_override(:'op',101,102,:'ofr',7000311) \gset
:su
SELECT t_e0034.eq('GD-06 override approval over a range-only overlap is active',:'st_f','active');
SELECT t_e0034.ok('GD-07 the new row is stamped with its offer and the partner is not',
 (SELECT override_offer FROM beta.occurrence WHERE rule=:'np_f')=:'ofr'::uuid
 AND (SELECT override_offer FROM beta.occurrence WHERE rule=:'pf') IS NULL);
SELECT beta.review_change(101,3400390,:'np_f','pause') AS tok \gset
SELECT beta.apply_change(101,:'tok') AS pres \gset
SELECT beta.review_change(101,3400391,:'np_f','resume') AS tok \gset
SELECT t_e0034.try(format('SELECT beta.apply_change(101,%L)',:'tok')) AS r_resume \gset
SELECT t_e0034.eq('GD-08 resuming into the still-occupied overlap fails closed (23P01)',:'r_resume','23P01');
SELECT t_e0034.ok('GD-09 after the refused resume the rule is still paused and its row disabled',
 :'pres'='paused' AND (SELECT state FROM beta.proposal WHERE id=:'np_f')='paused'
 AND NOT (SELECT enabled FROM beta.occurrence WHERE rule=:'np_f'));
SELECT beta.review_change(101,3400392,:'np_f','cancel') AS tok \gset
SELECT t_e0034.eq('GD-10 a paused rule can still be cancelled',beta.apply_change(101,:'tok'),'cancelled');

-- ===== immutability of offers and pairs =====
SELECT t_e0034.eq('GD-11 an offer digest cannot be rewritten (23000)',
 t_e0034.try(format('UPDATE beta.override_offer SET digest=repeat(%L,64) WHERE id=%L','a',:'ofr')),'23000');
SELECT t_e0034.eq('GD-12 a consumed offer cannot return to offered (23000)',
 t_e0034.try(format('UPDATE beta.override_offer SET state=%L,operation=NULL,consumed_xid=NULL WHERE id=%L','offered',:'ofr')),'23000');
SELECT t_e0034.eq('GD-13 a terminal offer cannot move to another terminal state (23000)',
 t_e0034.try(format('UPDATE beta.override_offer SET state=%L,consumed_xid=NULL WHERE id=%L','stale',:'ofr')),'23000');
SELECT t_e0034.eq('GD-14 offers cannot be deleted (P0001)',
 t_e0034.try(format('DELETE FROM beta.override_offer WHERE id=%L',:'ofr')),'P0001');
SELECT t_e0034.eq('GD-15 a disclosed pair cannot be rewritten (23000)',
 t_e0034.try(format('UPDATE beta.override_pair SET partner_starts=partner_starts+interval %L WHERE offer=%L','1 minute',:'ofr')),'23000');
SELECT t_e0034.eq('GD-16 a pair cannot be re-linked to another occurrence outside the consuming transaction (23000)',
 t_e0034.try(format('UPDATE beta.override_pair SET new_occurrence=partner_occurrence WHERE offer=%L',:'ofr')),'23000');

-- ===== no conflict => no offer; cap => P2101 and no offer row =====
\set req 3400321
\set day_off 210
\set tod '14:00'
\set dur 30
\set msg 7000321
\ir _draft.sql
\set np_free :np
:gw
SELECT count(*) AS n_free FROM beta.offer_override(101,102,:'np_free') \gset
:su
SELECT t_e0034.eq('GD-17 a series without conflicts gets no override offer',:'n_free','0');

SELECT t_e0034.rule(3400330,220,'03:00',30) AS pcap \gset
INSERT INTO beta.occurrence(rule,starts)
 SELECT :'pcap'::uuid,(t_e0034.day(g)+time '03:00') AT TIME ZONE 'Asia/Kolkata' FROM generate_series(220,270) g;
:gw
SELECT proposal AS np_cap, ticket AS tk_cap FROM beta.ui_draft_v2(101,102,3400331,'Stage1 cap fixture','daily',
  t_e0034.day(220),'03:00',ARRAY[0],30) \gset
SELECT beta.ui_finish(101,102,:'tk_cap',true,7000331) AS fin_cap \gset
SELECT t_e0034.try(format('SELECT * FROM beta.offer_override(101,102,%L)',:'np_cap')) AS r_cap \gset
:su
SELECT t_e0034.ok('GD-18 fifty-one disclosed pairs exceed the reviewable cap: P2101 and no offer row',
 :'r_cap'='P2101' AND (SELECT count(*) FROM beta.override_offer WHERE proposal=:'np_cap')=0);

-- ===== isolation =====
:gw
BEGIN ISOLATION LEVEL REPEATABLE READ;
SELECT t_e0034.try(format('SELECT * FROM beta.journal_decide_override(%L,101,102,%L,7000311)',gen_random_uuid(),gen_random_uuid())) AS r_rr \gset
ROLLBACK;
:su
SELECT t_e0034.eq('GD-19 the override decision refuses a REPEATABLE READ transaction (25000)',:'r_rr','25000');
SELECT t_e0034.rule(3400306,241,'10:00',30) AS x_rr \gset
BEGIN ISOLATION LEVEL REPEATABLE READ;
SELECT t_e0034.try(format('INSERT INTO beta.occurrence(rule,starts) VALUES(%L,%L)',:'x_rr',
  (t_e0034.day(241)+time '10:00') AT TIME ZONE 'Asia/Kolkata')) AS r_rr_guard \gset
ROLLBACK;
SELECT t_e0034.eq('GD-20 the occurrence guard refuses to enable a row under REPEATABLE READ (25000)',:'r_rr_guard','25000');
SELECT t_e0034.ok('GD-21 the same insert succeeds under READ COMMITTED (isolation was the only difference)',
 t_e0034.try(format('INSERT INTO beta.occurrence(rule,starts) VALUES(%L,%L)',:'x_rr',
  (t_e0034.day(241)+time '10:00') AT TIME ZONE 'Asia/Kolkata'))='ok');
