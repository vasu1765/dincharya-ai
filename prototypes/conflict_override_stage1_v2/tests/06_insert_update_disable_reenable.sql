-- T06 insert, update, disable, re-enable; a re-enable is a new enabling episode. PROTOTYPE / UNEXECUTED.
\set ON_ERROR_STOP on
\o /dev/null
SET search_path=cd_proto,pg_catalog;
SELECT t_reset();
SELECT t_rule('rx',60); SELECT t_rule('rn',60);
INSERT INTO occurrence(rule,starts) VALUES(t_rid('rx'),t_ts(10));
SELECT t_override(t_rid('rn'),ARRAY[t_ts(10,30)]) AS outcome \gset
SELECT t_assert('T06a-insert-authorized',:'outcome'='accepted');
SELECT override_offer AS stamp1 FROM occurrence WHERE rule=t_rid('rn') \gset
SELECT t_expect_ok('T06b-update-leaving-enabled-unchanged-allowed','UPDATE occurrence SET delivered=true WHERE enabled');
SELECT t_assert('T06c-stamp-and-generation-unchanged',EXISTS(SELECT 1 FROM occurrence WHERE rule=t_rid('rn') AND override_offer=:'stamp1' AND generation=1));
SELECT t_expect('T06d-time-change-in-place-rejected',format('UPDATE occurrence SET starts=starts+interval ''5 minutes'' WHERE rule=%L',t_rid('rn')),'P0001');
SELECT t_expect_ok('T06e-forged-stamp-update-is-ignored',format('UPDATE occurrence SET override_offer=%L WHERE rule=%L',:'stamp1',t_rid('rx')));
SELECT t_assert('T06f-forged-stamp-did-not-stick',(SELECT override_offer FROM occurrence WHERE rule=t_rid('rx')) IS NULL);
-- v2: the disable must succeed on exactly the one authorized (enabled, stamped, generation 1) row, clear its stamp, keep
-- generation, and leave the partner row byte-for-byte as it was. Any failed check raises and fails the label.
SELECT t_expect_ok('T06g-disable-always-allowed',
 $q$DO $d$ DECLARE before_p record; after_p record; n int; BEGIN
  IF NOT EXISTS (SELECT 1 FROM occurrence WHERE rule=t_rid('rn') AND enabled AND override_offer IS NOT NULL AND generation=1)
   THEN RAISE EXCEPTION 'authorized row not enabled+stamped before disable'; END IF;
  SELECT * INTO before_p FROM occurrence WHERE rule=t_rid('rx');
  UPDATE occurrence SET enabled=false WHERE rule=t_rid('rn');
  GET DIAGNOSTICS n=ROW_COUNT;
  IF n<>1 THEN RAISE EXCEPTION 'expected exactly one row disabled'; END IF;
  IF NOT EXISTS (SELECT 1 FROM occurrence WHERE rule=t_rid('rn') AND NOT enabled AND override_offer IS NULL AND generation=1)
   THEN RAISE EXCEPTION 'stamp not cleared or row not disabled'; END IF;
  SELECT * INTO after_p FROM occurrence WHERE rule=t_rid('rx');
  IF before_p IS DISTINCT FROM after_p OR NOT after_p.enabled OR after_p.override_offer IS NOT NULL
   THEN RAISE EXCEPTION 'partner row changed'; END IF;
 END $d$$q$);
SELECT t_assert('T06h-disable-ends-episode-stamp-cleared',EXISTS(SELECT 1 FROM occurrence WHERE rule=t_rid('rn') AND NOT enabled AND override_offer IS NULL AND generation=1));
SELECT t_expect('T06i-plain-reenable-into-still-enabled-pair-rejected',format('UPDATE occurrence SET enabled=true WHERE rule=%L',t_rid('rn')),'23P01');
SELECT t_override(t_rid('rn'),ARRAY[t_ts(10,30)]) AS outcome2 \gset
SELECT t_assert('T06j-reenable-with-fresh-offer-accepted',:'outcome2'='accepted');
SELECT t_assert('T06k-new-generation-new-stamp-same-row-id',EXISTS(SELECT 1 FROM occurrence WHERE rule=t_rid('rn') AND enabled AND generation=2
  AND override_offer IS NOT NULL AND override_offer<>:'stamp1'));
SELECT t_assert('T06l-prior-episode-grant-keeps-generation-1',EXISTS(SELECT 1 FROM pair WHERE offer=:'stamp1' AND new_gen=1));
SELECT t_assert('T06m-invariant-clean',NOT EXISTS(SELECT 1 FROM violations()));
SELECT t_expect_ok('T06n-second-disable',format('UPDATE occurrence SET enabled=false WHERE rule=%L',t_rid('rn')));
SELECT t_expect('T06o-neither-prior-grant-admits-plain-reenable',format('UPDATE occurrence SET enabled=true WHERE rule=%L',t_rid('rn')),'23P01');
