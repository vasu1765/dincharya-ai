-- T07 recreated occurrences and re-occupied partner slots inherit nothing. PROTOTYPE / UNEXECUTED.
\set ON_ERROR_STOP on
\o /dev/null
SET search_path=cd_proto,pg_catalog;
-- Forged consumption isolates the guard's identity binding: the offer for (rn vs row X) is marked consumed in THIS
-- transaction by the test (superuser), but the partner slot or episode no longer matches the grant.
SELECT t_reset();
SELECT t_rule('rx',60); SELECT t_rule('rx2',60); SELECT t_rule('rn',60); SELECT t_rule('rn2',60);
INSERT INTO occurrence(rule,starts) VALUES(t_rid('rx'),t_ts(10));
SELECT make_offer(1,t_rid('rn'),ARRAY[t_ts(10,30)]) AS o \gset
BEGIN;
UPDATE occurrence SET enabled=false WHERE rule=t_rid('rx');
INSERT INTO occurrence(rule,starts) VALUES(t_rid('rx2'),t_ts(10));
UPDATE offer SET state='consumed',consumed_xid=pg_current_xact_id() WHERE id=:'o';
SELECT t_expect('T07b-grant-names-partner-row-id-not-slot',t_ins('rn',t_ts(10,30)),'23P01');
ROLLBACK;
BEGIN;
UPDATE occurrence SET enabled=false WHERE rule=t_rid('rx');
UPDATE occurrence SET enabled=true WHERE rule=t_rid('rx');
UPDATE offer SET state='consumed',consumed_xid=pg_current_xact_id() WHERE id=:'o';
SELECT t_expect('T07c-grant-names-enable-generation',t_ins('rn',t_ts(10,30)),'23P01');
ROLLBACK;
BEGIN;
UPDATE offer SET state='consumed',consumed_xid=pg_current_xact_id() WHERE id=:'o';
SELECT t_expect_ok('T07d-control-exact-identity-matches',t_ins('rn',t_ts(10,30)));
SELECT t_expect('T07e-recreated-rule-same-slot-gets-no-inheritance',t_ins('rn2',t_ts(10,30)),'23P01');
ROLLBACK;
-- Real flow: cancel and recreate, then replace.
SELECT t_reset();
SELECT t_rule('rx',60); SELECT t_rule('rx2',60); SELECT t_rule('rn',60); SELECT t_rule('rn2',60);
INSERT INTO occurrence(rule,starts) VALUES(t_rid('rx'),t_ts(10));
SELECT t_override(t_rid('rn'),ARRAY[t_ts(10,30)]) AS outcome1 \gset
SELECT id AS n_old FROM occurrence WHERE rule=t_rid('rn') \gset
UPDATE occurrence SET enabled=false WHERE rule=t_rid('rn');
SELECT t_expect('T07f-recreated-activity-needs-its-own-offer',t_ins('rn2',t_ts(10,30)),'23P01');
SELECT t_override(t_rid('rn2'),ARRAY[t_ts(10,30)],t_rid('rn')) AS outcome2 \gset
SELECT t_assert('T07g-replacement-with-fresh-offer-accepted',:'outcome2'='accepted');
SELECT t_assert('T07h-recreated-row-has-new-id',EXISTS(SELECT 1 FROM occurrence WHERE rule=t_rid('rn2') AND id<>:n_old AND generation=1));
SELECT t_assert('T07i-old-rule-cancelled-and-its-rows-disabled',(SELECT state FROM rule WHERE id=t_rid('rn'))='cancelled'
  AND NOT EXISTS(SELECT 1 FROM occurrence WHERE rule=t_rid('rn') AND enabled));
SELECT t_assert('T07j-old-grant-still-names-old-row',EXISTS(SELECT 1 FROM pair WHERE new_occ=:n_old));
