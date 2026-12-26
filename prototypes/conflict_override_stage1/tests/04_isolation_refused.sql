-- T04 single-session part: every non-READ COMMITTED scheduling writer is refused. PROTOTYPE / UNEXECUTED.
\set ON_ERROR_STOP on
\o /dev/null
SET search_path=cd_proto,pg_catalog;
SELECT t_reset();
SELECT t_rule('rx',60); SELECT t_rule('rb',60);
INSERT INTO occurrence(rule,starts) VALUES(t_rid('rx'),t_ts(10));
BEGIN ISOLATION LEVEL REPEATABLE READ;
SELECT count(*) FROM occurrence;
SELECT t_expect('T04a-repeatable-read-insert-refused',t_ins('rb',t_ts(14)),'25000');
SELECT t_expect('T04b-repeatable-read-offer-refused',format('SELECT make_offer(1,%L,ARRAY[%L::timestamptz])',t_rid('rb'),t_ts(10,30)),'25000');
COMMIT;
BEGIN ISOLATION LEVEL SERIALIZABLE;
SELECT count(*) FROM occurrence;
SELECT t_expect('T04c-serializable-insert-refused',t_ins('rb',t_ts(14)),'25000');
COMMIT;
SELECT t_expect_ok('T04g-read-committed-insert-accepted',t_ins('rb',t_ts(14)));
