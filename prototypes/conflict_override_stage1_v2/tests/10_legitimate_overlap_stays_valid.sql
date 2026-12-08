-- T10 an approved overlap remains valid under every allowed update. PROTOTYPE / UNEXECUTED.
\set ON_ERROR_STOP on
\o /dev/null
SET search_path=cd_proto,pg_catalog;
SELECT t_reset();
SELECT t_rule('rx',60); SELECT t_rule('rn',60); SELECT t_rule('rz',60);
INSERT INTO occurrence(rule,starts) VALUES(t_rid('rx'),t_ts(10));
SELECT t_override(t_rid('rn'),ARRAY[t_ts(10,30)]) AS outcome \gset
SELECT t_assert('T10a-setup-accepted',:'outcome'='accepted');
SELECT override_offer AS s0 FROM occurrence WHERE rule=t_rid('rn') \gset
INSERT INTO occurrence(rule,starts) VALUES(t_rid('rz'),t_ts(14));
SELECT t_expect_ok('T10b-non-scheduling-update-on-both-sides','UPDATE occurrence SET delivered=true');
SELECT t_expect_ok('T10c-noop-enable-update',format('UPDATE occurrence SET enabled=true WHERE rule=%L',t_rid('rn')));
SELECT t_expect_ok('T10d-stamp-null-update-ignored',format('UPDATE occurrence SET override_offer=NULL WHERE rule=%L',t_rid('rn')));
SELECT t_assert('T10e-stamp-and-generation-preserved',EXISTS(SELECT 1 FROM occurrence WHERE rule=t_rid('rn') AND override_offer=:'s0' AND generation=1));
SELECT t_expect_ok('T10f-unrelated-disable-reenable-without-overlap',format('UPDATE occurrence SET enabled=false WHERE rule=%L',t_rid('rz')));
SELECT t_expect_ok('T10g-unrelated-reenable',format('UPDATE occurrence SET enabled=true WHERE rule=%L',t_rid('rz')));
SELECT t_assert('T10h-unrelated-row-is-generation-2-unstamped',EXISTS(SELECT 1 FROM occurrence WHERE rule=t_rid('rz') AND generation=2 AND override_offer IS NULL));
SELECT t_assert('T10i-invariant-still-clean',NOT EXISTS(SELECT 1 FROM violations()));
-- v2: capture, before the partner is disabled, that both exact rows (partner 10:00, stamped 10:30) are enabled with the grant intact.
SELECT (EXISTS(SELECT 1 FROM occurrence WHERE rule=t_rid('rx') AND starts=t_ts(10) AND enabled)
 AND EXISTS(SELECT 1 FROM occurrence WHERE rule=t_rid('rn') AND starts=t_ts(10,30) AND enabled AND override_offer=:'s0' AND generation=1)) AS pair_enabled_before \gset
SELECT t_expect_ok('T10j-disabling-the-partner-allowed',format('UPDATE occurrence SET enabled=false WHERE rule=%L',t_rid('rx')));
SELECT t_assert('T10k-invariant-clean-after-partner-disable',
 :'pair_enabled_before'::boolean
 AND EXISTS(SELECT 1 FROM occurrence WHERE rule=t_rid('rx') AND starts=t_ts(10) AND NOT enabled)
 AND EXISTS(SELECT 1 FROM occurrence WHERE rule=t_rid('rn') AND starts=t_ts(10,30) AND enabled AND override_offer=:'s0' AND generation=1)
 AND NOT EXISTS(SELECT 1 FROM violations())
 AND (SELECT override_offer FROM occurrence WHERE rule=t_rid('rn'))=:'s0');
