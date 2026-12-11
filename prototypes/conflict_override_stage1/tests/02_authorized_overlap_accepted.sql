-- T02 authorized overlap accepted, bound to real row ids and generation. PROTOTYPE / UNEXECUTED.
\set ON_ERROR_STOP on
\o /dev/null
SET search_path=cd_proto,pg_catalog;
SELECT t_reset();
SELECT t_rule('rx',60); SELECT t_rule('rn',60);
INSERT INTO occurrence(rule,starts) VALUES(t_rid('rx'),t_ts(10));
SELECT t_override(t_rid('rn'),ARRAY[t_ts(10,30)]) AS outcome \gset
SELECT t_assert('T02a-override-accepted',:'outcome'='accepted');
SELECT t_assert('T02b-new-row-stamped-enabled-generation-1',EXISTS(SELECT 1 FROM occurrence WHERE rule=t_rid('rn') AND override_offer IS NOT NULL AND enabled AND generation=1));
SELECT t_assert('T02c-pair-bound-to-real-ids',EXISTS(SELECT 1 FROM pair p JOIN occurrence n ON n.id=p.new_occ AND n.rule=t_rid('rn') AND n.generation=p.new_gen
  JOIN occurrence x ON x.id=(p.body).partner_occ AND x.rule=t_rid('rx') AND x.generation=(p.body).partner_gen));
SELECT t_assert('T02d-invariant-clean',NOT EXISTS(SELECT 1 FROM violations()));
SELECT t_assert('T02e-partner-stays-unstamped',(SELECT override_offer FROM occurrence WHERE rule=t_rid('rx')) IS NULL);
SELECT t_expect('T02f-no-ambient-permit-for-same-rule',t_ins('rn',t_ts(10,45)),'23P01');
