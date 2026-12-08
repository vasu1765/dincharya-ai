-- T04 session B: an ordinary writer started while A holds the lock. Its statement snapshot predates A's commit.
-- After the lock wait, the guard's partner scan takes a fresh READ COMMITTED snapshot and must see A's stamped row.
\set ON_ERROR_STOP on
\o /dev/null
SET search_path=cd_proto,pg_catalog;
SELECT t_rule('cb',60);
SELECT t_expect('T04e-queued-writer-overlapping-only-new-stamped-row-rejected',t_ins('cb',t_ts(11,10)),'23P01');
SELECT t_assert('T04f-no-unauthorized-overlap-persisted',NOT EXISTS(SELECT 1 FROM occurrence WHERE rule=t_rid('cb')) AND NOT EXISTS(SELECT 1 FROM violations()));
