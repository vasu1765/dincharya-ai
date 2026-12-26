-- T08 stale, expired, replay and incomplete disclosure: no mutation, no burned proposal retry. PROTOTYPE / UNEXECUTED.
\set ON_ERROR_STOP on
\o /dev/null
SET search_path=cd_proto,pg_catalog;
SELECT t_reset();
SELECT t_rule('rx',60); SELECT t_rule('rn',60); SELECT t_rule('rz',30);
INSERT INTO occurrence(rule,starts) VALUES(t_rid('rx'),t_ts(10));
SELECT make_offer(1,t_rid('rn'),ARRAY[t_ts(10,30)]) AS f1 \gset
SELECT t_serve(:'f1'::uuid);
-- A new partner (11:10-11:40) appears after the owner saw the offer; it overlaps the candidate but not X.
INSERT INTO occurrence(rule,starts) VALUES(t_rid('rz'),t_ts(11,10));
SELECT consume('op-t08-1',1,:'f1','accept_override','rcpt-1') AS out1 \gset
SELECT t_assert('T08a-stale-outcome',:'out1'='stale');
SELECT t_assert('T08b-stale-wrote-no-occurrence',NOT EXISTS(SELECT 1 FROM occurrence WHERE rule=t_rid('rn')));
SELECT t_assert('T08c-offer-attempt-burned-proposal-retry-not',(SELECT attempts FROM offer WHERE id=:'f1')=1 AND (SELECT retries FROM rule WHERE id=t_rid('rn'))=0
  AND (SELECT state FROM offer WHERE id=:'f1')='stale');
SELECT consume('op-t08-1',1,:'f1','accept_override','rcpt-1') AS out1b \gset
SELECT t_assert('T08d-exact-replay-returns-stored-outcome-no-writes',:'out1b'='stale' AND (SELECT count(*) FROM marker)=1 AND (SELECT attempts FROM offer WHERE id=:'f1')=1);
SELECT t_expect('T08e-replay-with-wrong-receipt-refused',format('SELECT consume(%L,1,%L,%L,%L)','op-t08-1',:'f1','accept_override','rcpt-OTHER'),'22023');
SELECT t_expect('T08f-replay-with-other-decision-refused',format('SELECT consume(%L,1,%L,%L,%L)','op-t08-1',:'f1','reject','rcpt-1'),'22023');
SELECT t_expect('T08g-new-operation-on-terminal-offer-refused',format('SELECT consume(%L,1,%L,%L,%L)','op-t08-2',:'f1','accept_override','rcpt-2'),'55000');
SELECT t_override(t_rid('rn'),ARRAY[t_ts(10,30)]) AS out2 \gset
SELECT t_assert('T08h-fresh-offer-after-stale-accepted',:'out2'='accepted' AND (SELECT count(*) FROM pair p JOIN offer o ON o.id=p.offer WHERE o.state='consumed')=2);
-- Expiry (wall clock, checked after the lock).
SELECT t_rule('rx3',60); SELECT t_rule('rm',60);
INSERT INTO occurrence(rule,starts) VALUES(t_rid('rx3'),t_ts(13));
SELECT make_offer(1,t_rid('rm'),ARRAY[t_ts(13,30)]) AS fe \gset
SELECT t_serve(:'fe'::uuid);
UPDATE offer SET expires=clock_timestamp()-interval '1 second' WHERE id=:'fe';
SELECT consume('op-t08-exp',1,:'fe','accept_override','rcpt-e') AS oute \gset
SELECT t_assert('T08i-expired-outcome-no-mutation',:'oute'='expired' AND NOT EXISTS(SELECT 1 FROM occurrence WHERE rule=t_rid('rm')));
SELECT t_override(t_rid('rm'),ARRAY[t_ts(13,30)]) AS outf \gset
SELECT t_assert('T08j-fresh-offer-after-expiry-accepted',:'outf'='accepted');
-- Incomplete disclosure aborts without burning anything.
SELECT t_rule('ru',60);
INSERT INTO occurrence(rule,starts) VALUES(t_rid('ru'),t_ts(16));
SELECT t_rule('rw',60);
SELECT make_offer(1,t_rid('rw'),ARRAY[t_ts(16,30)]) AS fu \gset
SELECT t_expect('T08k-unserved-pages-refused',format('SELECT consume(%L,1,%L,%L,%L)','op-t08-u',:'fu','accept_override','rcpt-u'),'55000');
SELECT t_assert('T08l-refusal-left-offer-open-and-no-marker',(SELECT state FROM offer WHERE id=:'fu')='offered' AND NOT EXISTS(SELECT 1 FROM marker WHERE operation='op-t08-u'));
SELECT t_expect('T08m-page-out-of-bounds-refused',format('SELECT * FROM details(1,%L,99)',:'fu'),'22003');
-- Replay of an accepted outcome.
SELECT t_serve(:'fu'::uuid);
SELECT consume('op-t08-acc',1,:'fu','accept_override','rcpt-a') AS outa \gset
SELECT count(*) AS occ_n FROM occurrence \gset
SELECT consume('op-t08-acc',1,:'fu','accept_override','rcpt-a') AS outa2 \gset
SELECT t_assert('T08n-accepted-replay-no-writes',:'outa'='accepted' AND :'outa2'='accepted' AND (SELECT count(*) FROM occurrence)=:occ_n);
UPDATE authority SET epoch=2;
SELECT t_expect('T08o-replay-after-epoch-change-refused',format('SELECT consume(%L,1,%L,%L,%L)','op-t08-acc',:'fu','accept_override','rcpt-a'),'22023');
