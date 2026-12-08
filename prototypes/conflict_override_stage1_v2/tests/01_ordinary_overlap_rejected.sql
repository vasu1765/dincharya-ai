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
-- v2: the statement first proves the guard trigger is disabled (tgenabled='D') and the partner is an enabled, unstamped,
-- ranged row (the only kind the narrowed exclusion constrains); XX001/XX002 there would fail the 23P01 expectation.
-- The message must name the native constraint: the guard's own error carries it only in CONSTRAINT, not in the message.
SELECT t_expect_msg('T01e-native-exclusion-backstop',
 $q$DO $d$ BEGIN
  IF (SELECT tgenabled FROM pg_trigger WHERE tgrelid='cd_proto.occurrence'::regclass AND tgname='occ_before') IS DISTINCT FROM 'D'
   THEN RAISE EXCEPTION 'guard trigger not disabled' USING ERRCODE='XX001'; END IF;
  IF NOT EXISTS (SELECT 1 FROM occurrence WHERE rule=t_rid('ra') AND starts=t_ts(10) AND ends=t_ts(11) AND enabled AND override_offer IS NULL)
   THEN RAISE EXCEPTION 'partner not an enabled unstamped ranged row' USING ERRCODE='XX002'; END IF;
  INSERT INTO occurrence(rule,starts,duration_minutes,ends) VALUES(t_rid('rb'),t_ts(10,20),60,t_ts(11,20));
 END $d$$q$,'23P01','%violates exclusion constraint "proto_active_duration"%');
ALTER TABLE occurrence ENABLE TRIGGER occ_before;
