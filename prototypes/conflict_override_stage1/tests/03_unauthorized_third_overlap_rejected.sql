-- T03 a third overlap with no grant of its own is rejected, including overlap with a stamped row only. PROTOTYPE / UNEXECUTED.
\set ON_ERROR_STOP on
\o /dev/null
SET search_path=cd_proto,pg_catalog;
SELECT t_reset();
SELECT t_rule('rx',60); SELECT t_rule('rn',60); SELECT t_rule('rc',60);
INSERT INTO occurrence(rule,starts) VALUES(t_rid('rx'),t_ts(10));
SELECT t_override(t_rid('rn'),ARRAY[t_ts(10,30)]) AS outcome \gset
SELECT t_assert('T03a-setup-accepted',:'outcome'='accepted');
SELECT override_offer AS stamp FROM occurrence WHERE rule=t_rid('rn') \gset
-- 11:10 overlaps only the stamped row (outside both narrowed native indexes): only the guard can stop it.
SELECT t_expect('T03b-overlap-with-stamped-row-only-rejected',t_ins('rc',t_ts(11,10)),'23P01');
SELECT t_expect('T03c-overlap-with-both-rejected',t_ins('rc',t_ts(10,20)),'23P01');
SELECT t_expect('T03d-forged-stamp-ignored-and-rejected',
 format('INSERT INTO occurrence(rule,starts,override_offer) VALUES(%L,%L,%L)',t_rid('rc'),t_ts(11,10),:'stamp'),'23P01');
SELECT t_assert('T03e-no-third-row-persisted',NOT EXISTS(SELECT 1 FROM occurrence WHERE rule=t_rid('rc')));
