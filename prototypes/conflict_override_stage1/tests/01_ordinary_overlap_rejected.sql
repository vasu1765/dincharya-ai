-- T01 ordinary overlap rejected. PROTOTYPE / UNEXECUTED.
\set ON_ERROR_STOP on
\o /dev/null
SET search_path=cd_proto,pg_catalog;
SELECT t_reset();
SELECT t_rule('ra',60); SELECT t_rule('rb',60); SELECT t_rule('rp',NULL);
INSERT INTO occurrence(rule,starts) VALUES(t_rid('ra'),t_ts(10));
SELECT t_expect('T01a-overlapping-duration-rejected',t_ins('rb',t_ts(10,30)),'23P01');
SELECT t_expect('T01b-identical-start-duration-rejected',t_ins('rb',t_ts(10)),'23505');
SELECT t_expect('T01c-point-at-same-start-rejected',t_ins('rp',t_ts(10)),'23505');
SELECT t_expect_ok('T01d-interior-point-accepted-policy-D3',t_ins('rp',t_ts(10,30)));
-- Native backstop: with the guard disabled the narrowed exclusion constraint still rejects an unstamped overlap.
ALTER TABLE occurrence DISABLE TRIGGER occ_before;
SELECT t_expect('T01e-native-exclusion-backstop',
 format('INSERT INTO occurrence(rule,starts,duration_minutes,ends) VALUES(%L,%L,60,%L)',t_rid('rb'),t_ts(10,20),t_ts(11,20)),'23P01');
ALTER TABLE occurrence ENABLE TRIGGER occ_before;
