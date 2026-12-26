-- T09 the validator must run BEFORE fence_restore; the fence can erase future evidence. PROTOTYPE / UNEXECUTED.
\set ON_ERROR_STOP on
\o /dev/null
SET search_path=cd_proto,pg_catalog;
SELECT t_reset();
SELECT t_rule('rx',60); SELECT t_rule('rn',60); SELECT t_rule('rf',60); SELECT t_rule('rg',60); SELECT t_rule('rh',60);
INSERT INTO occurrence(rule,starts) VALUES(t_rid('rx'),t_ts(10));
SELECT t_override(t_rid('rn'),ARRAY[t_ts(10,30)]) AS outcome \gset
SELECT t_assert('T09a-legitimate-approved-pair-yields-no-violation',:'outcome'='accepted' AND NOT EXISTS(SELECT 1 FROM violations()));
-- Simulate a full restore: rows loaded while the guard is absent. The stamp points at an offer that was never consumed.
SELECT make_offer(1,t_rid('rf'),ARRAY[t_ts(10,40)]) AS bad \gset
ALTER TABLE occurrence DISABLE TRIGGER occ_before;
INSERT INTO occurrence(rule,starts,duration_minutes,ends,generation,override_offer) VALUES(t_rid('rf'),t_ts(10,40),60,t_ts(11,40),1,:'bad');
INSERT INTO occurrence(rule,starts,duration_minutes,ends,generation,override_offer) VALUES(t_rid('rg'),timestamptz '2020-03-01 10:00+00',60,timestamptz '2020-03-01 11:00+00',1,:'bad');
INSERT INTO occurrence(rule,starts,duration_minutes,ends,generation,override_offer) VALUES(t_rid('rh'),timestamptz '2020-03-01 10:30+00',60,timestamptz '2020-03-01 11:30+00',1,:'bad');
ALTER TABLE occurrence ENABLE TRIGGER occ_before;
SELECT id AS rf_id FROM occurrence WHERE rule=t_rid('rf') \gset
SELECT t_assert('T09b-future-invalid-pair-and-orphan-stamp-detected-before-fence',
 EXISTS(SELECT 1 FROM violations() WHERE kind='orphan_stamp' AND a=:rf_id) AND EXISTS(SELECT 1 FROM violations() WHERE kind='unbacked_pair' AND (a=:rf_id OR b=:rf_id)));
SELECT t_assert('T09c-elapsed-invalid-pair-detected',(SELECT count(*) FROM violations() WHERE kind='unbacked_pair'
  AND a IN (SELECT id FROM occurrence WHERE starts<'2021-01-01') AND b IN (SELECT id FROM occurrence WHERE starts<'2021-01-01'))=1);
SELECT id AS rx_id FROM occurrence WHERE rule=t_rid('rx') \gset
SELECT id AS rn_id FROM occurrence WHERE rule=t_rid('rn') \gset
SELECT t_assert('T09d-valid-pair-not-reported',NOT EXISTS(SELECT 1 FROM violations() WHERE kind='unbacked_pair' AND a IN (:rx_id,:rn_id) AND b IN (:rx_id,:rn_id)));
SELECT fence_restore();
SELECT t_assert('T09e-HAZARD-after-fence-future-evidence-is-gone',NOT EXISTS(SELECT 1 FROM violations() WHERE a=:rf_id OR b=:rf_id));
SELECT t_assert('T09f-elapsed-violation-survives-fence',EXISTS(SELECT 1 FROM violations() WHERE kind='unbacked_pair'));
SELECT t_expect_msg('T09g-activation-recheck-refuses-with-violations','SELECT activate(2)','42501','%invariant violations%');
-- Activation also refuses an unfenced target, and accepts a clean fenced one.
SELECT t_reset();
SELECT t_expect_msg('T09h-activation-refused-when-not-fenced','SELECT activate(1)','42501','%not fenced%');
SELECT t_rule('rx',60); SELECT t_rule('rn',60);
INSERT INTO occurrence(rule,starts) VALUES(t_rid('rx'),t_ts(10));
SELECT t_override(t_rid('rn'),ARRAY[t_ts(10,30)]) AS outcome2 \gset
SELECT fence_restore();
SELECT t_expect_ok('T09i-clean-fenced-target-activates','SELECT activate(2)');
SELECT t_assert('T09j-activation-enabled-authority',(SELECT enabled AND NOT fenced FROM authority));
