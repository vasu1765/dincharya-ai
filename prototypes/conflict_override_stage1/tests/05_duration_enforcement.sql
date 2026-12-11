-- T05 duration snapshot precedes the guard; a different-start duration is never a point. PROTOTYPE / UNEXECUTED.
\set ON_ERROR_STOP on
\o /dev/null
SET search_path=cd_proto,pg_catalog;
SELECT t_reset();
SELECT t_rule('rx',60); SELECT t_rule('rs',60); SELECT t_rule('rd',60); SELECT t_rule('rp',NULL); SELECT t_rule('rq',60);
INSERT INTO occurrence(rule,starts) VALUES(t_rid('rx'),t_ts(10));
SELECT t_override(t_rid('rs'),ARRAY[t_ts(10,30)]) AS outcome \gset
SELECT t_assert('T05a-setup-accepted',:'outcome'='accepted');
-- 11:10-12:10 overlaps only the stamped 10:30-11:30 row; native indexes ignore it, so only snapshot-then-guard stops it.
SELECT t_expect('T05b-different-start-duration-vs-stamped-rejected',t_ins('rd',t_ts(11,10)),'23P01');
SELECT t_expect('T05c-caller-supplied-short-duration-discarded',
 format('INSERT INTO occurrence(rule,starts,duration_minutes,ends) VALUES(%L,%L,1,%L)',t_rid('rd'),t_ts(11,10),t_ts(11,11)),'23P01');
SELECT t_expect_ok('T05d-interior-point-vs-stamped-accepted-policy-D3',t_ins('rp',t_ts(11,10)));
SELECT t_expect_ok('T05e-nonconflicting-duration-accepted',
 format('INSERT INTO occurrence(rule,starts,duration_minutes,ends) VALUES(%L,%L,1,%L)',t_rid('rq'),t_ts(15),t_ts(15,1)));
SELECT t_assert('T05f-duration-and-ends-come-from-rule',EXISTS(SELECT 1 FROM occurrence WHERE rule=t_rid('rq') AND duration_minutes=60 AND ends=starts+interval '60 minutes'));
SELECT t_assert('T05g-point-keeps-null-duration',EXISTS(SELECT 1 FROM occurrence WHERE rule=t_rid('rp') AND duration_minutes IS NULL AND ends IS NULL));
SELECT t_assert('T05h-exactly-one-before-insert-trigger',
 (SELECT count(*) FROM pg_trigger WHERE tgrelid='cd_proto.occurrence'::regclass AND NOT tgisinternal AND (tgtype&2)=2 AND (tgtype&4)=4)=1);
SELECT t_assert('T05i-snapshot-step-precedes-guard-step-in-function',
 (SELECT position('STEP1' in prosrc)<position('STEP2' in prosrc) FROM pg_proc WHERE proname='occ_before' AND pronamespace='cd_proto'::regnamespace));
