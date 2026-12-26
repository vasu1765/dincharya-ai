-- EXPERIMENTAL STAGE 1 CONTRACT -- NOT EXECUTED. Generic lunar re-enable: the minimum mechanism (contract/STAGE1_VS_STAGE3.md).
-- Included by run_lunar_contract.sql after the t_lr helpers. Uses t_lr.chk / chk_sqlstate. Each scenario rolls itself back.
-- What is proved (and what is not):
--   LU-01..02  the installed guard text carries the two refusals;
--   LU-03..06  with the 0012 fence trigger DISABLED the guard alone still refuses a generic/paired re-enable (the refusal no longer
--              depends on trigger name order) and issues NO new generation;
--   LU-07..09  the 0012 fence still refuses by itself (unchanged behaviour), the generation is unchanged;
--   LU-10..12  qualification gate: an enabling write of an unqualified lunar rule is refused P2001 for a production-like session and
--              allowed for the explicit test-authority session and for a qualified profile (no regression);
--   LU-14..15  a civil occurrence re-enable is not refused and DOES get a new generation (the civil override path is unaffected);
--   LU-16      no override pair can reference a lunar occurrence (offer_override refuses lunar rules, P2105).
-- Not proved here: Stage 3 grant/approval semantics (they do not exist in Stage 1); Python, gateway.
DO $$
DECLARE def text;
BEGIN
 def:=pg_get_functiondef('beta.override_guard()'::regprocedure);
 PERFORM t_lr.chk('LU-01-guard-refuses-generic-lunar-re-enable-itself',def LIKE '%generic lunar occurrence requires a new review%'
   AND def LIKE '%lunar_generic_rule%');
 PERFORM t_lr.chk('LU-02-guard-carries-the-qualification-gate',def LIKE '%lunar_rule_allowed%' AND def LIKE '%lunar profile lacks deployment authority%');
END $$;

-- A: single-profile generic rule, qualified profile (results do not depend on test-authority membership).
DO $scn$
DECLARE rid uuid; first_id bigint; gen0 integer;
BEGIN
 PERFORM t_lr.mk_profile('LU-a',14,'monthly',NULL,1,420,ARRAY[70,100],'qualified');
 rid:=t_lr.mk_rule('LU-A','LU-a',true,time '11:10',ARRAY[0],NULL);
 PERFORM beta.project_generic_lunar(t_lr.prop('LU-A'),false);
 SELECT o.id,o.generation INTO STRICT first_id,gen0 FROM beta.occurrence o WHERE o.rule=rid ORDER BY o.starts LIMIT 1;
 UPDATE beta.occurrence SET enabled=false WHERE id=first_id;
 -- the 0012 fence is removed for this block only (the whole run rolls back): the guard alone must refuse
 ALTER TABLE beta.occurrence DISABLE TRIGGER fence_generic_enable;
 PERFORM t_lr.chk_sqlstate('LU-03-guard-alone-refuses-re-enable-of-a-generic-occurrence','P0001',
   format('UPDATE beta.occurrence SET enabled=true WHERE id=%s',first_id),'%requires a new review%');
 PERFORM t_lr.chk('LU-04-no-new-enabling-generation-was-issued',
   (SELECT o.generation=gen0 AND NOT o.enabled FROM beta.occurrence o WHERE o.id=first_id));
 PERFORM t_lr.chk_sqlstate('LU-05-guard-alone-refuses-bulk-re-enable-of-the-rule','P0001',
   format('UPDATE beta.occurrence SET enabled=true WHERE rule=%L::uuid',rid),'%requires a new review%');
 ALTER TABLE beta.occurrence ENABLE TRIGGER fence_generic_enable;
 PERFORM t_lr.chk_sqlstate('LU-07-fence-trigger-still-refuses-on-its-own','P0001',
   format('UPDATE beta.occurrence SET enabled=true WHERE id=%s',first_id),'%requires a new review%');
 PERFORM t_lr.chk('LU-08-refusal-left-generation-and-flag-unchanged',
   (SELECT o.generation=gen0 AND NOT o.enabled FROM beta.occurrence o WHERE o.id=first_id));
 PERFORM beta.project_generic_lunar(t_lr.prop('LU-A'),true);
 PERFORM t_lr.chk('LU-09-rolling-projection-does-not-re-enable-the-disabled-identity',
   (SELECT NOT o.enabled FROM beta.occurrence o WHERE o.id=first_id));
END $scn$;

-- B: paired rule (member 2 present), fence disabled, disabled occurrence inserted directly.
DO $scn$
DECLARE rid uuid; oid_new bigint;
BEGIN
 PERFORM t_lr.mk_profile('LU-p1',14,'monthly',NULL,1,420,ARRAY[70],'qualified');
 PERFORM t_lr.mk_profile('LU-p2',15,'monthly',NULL,1,420,ARRAY[71],'qualified');
 rid:=t_lr.mk_rule('LU-P','LU-p1',true,time '11:20',ARRAY[0],NULL,'LU-p2');
 oid_new:=t_lr.put_occ(rid,(SELECT (r.starts+r.at_time) AT TIME ZONE 'Asia/Kolkata' FROM beta.proposal r WHERE r.id=rid),false);
 ALTER TABLE beta.occurrence DISABLE TRIGGER fence_generic_enable;
 PERFORM t_lr.chk_sqlstate('LU-06-guard-alone-refuses-re-enable-of-a-paired-occurrence','P0001',
   format('UPDATE beta.occurrence SET enabled=true WHERE id=%s',oid_new),'%requires a new review%');
 ALTER TABLE beta.occurrence ENABLE TRIGGER fence_generic_enable;
END $scn$;

-- C: qualification gate (enabling INSERT of a lunar occurrence), three sessions.
DO $scn$
DECLARE d date:=t_lr.ist_today();
BEGIN
 PERFORM t_lr.mk_profile('LU-u',14,'monthly',NULL,1,420,ARRAY[72],'synthetic');
 PERFORM t_lr.mk_profile('LU-q',15,'monthly',NULL,1,420,ARRAY[73],'qualified');
 PERFORM t_lr.mk_rule('LU-U','LU-u',true,time '11:30',ARRAY[0],NULL);
 PERFORM t_lr.mk_rule('LU-Q','LU-q',true,time '11:40',ARRAY[0],NULL);
END $scn$;
SET SESSION AUTHORIZATION t_lr_actor;
SELECT t_lr.probe('LU-10p','SELECT t_lr.put_occ(t_lr.fid(''LU-U''),(SELECT (r.starts+r.at_time) AT TIME ZONE ''Asia/Kolkata'' FROM beta.proposal r WHERE r.id=t_lr.fid(''LU-U'')),true)');
SELECT t_lr.probe('LU-12p','SELECT t_lr.put_occ(t_lr.fid(''LU-Q''),(SELECT (r.starts+r.at_time) AT TIME ZONE ''Asia/Kolkata'' FROM beta.proposal r WHERE r.id=t_lr.fid(''LU-Q'')),true)');
SET SESSION AUTHORIZATION t_lr_auth;
SELECT t_lr.probe('LU-11p','SELECT t_lr.put_occ(t_lr.fid(''LU-U''),(SELECT (r.starts+r.at_time) AT TIME ZONE ''Asia/Kolkata'' FROM beta.proposal r WHERE r.id=t_lr.fid(''LU-U'')),true)');
RESET SESSION AUTHORIZATION;
DO $$ BEGIN
 PERFORM t_lr.expect('LU-10-unqualified-lunar-occurrence-enabling-write-refused-P2001-for-a-production-like-session','LU-10p','P2001','%lacks deployment authority%');
 PERFORM t_lr.expect('LU-11-same-write-allowed-for-the-explicit-test-authority-session','LU-11p','none');
 PERFORM t_lr.expect('LU-12-qualified-lunar-profile-is-not-refused-no-regression','LU-12p','none');
END $$;

-- D: civil control: a civil occurrence re-enable is not fenced and issues generation + 1; civil is offerable, lunar is not.
DO $scn$
DECLARE c beta.proposal; oid_new bigint; g integer;
BEGIN
 c:=t_lr.civil('LU-C','once',t_lr.ist_today()+20,time '09:00',ARRAY[0],NULL);
 oid_new:=t_lr.put_occ(c.id,(c.starts+c.at_time) AT TIME ZONE 'Asia/Kolkata',false);
 PERFORM t_lr.chk_sqlstate('LU-14-control-civil-re-enable-is-not-refused','none',format('UPDATE beta.occurrence SET enabled=true WHERE id=%s',oid_new));
 SELECT o.generation INTO g FROM beta.occurrence o WHERE o.id=oid_new;
 PERFORM t_lr.chk('LU-15-control-civil-re-enable-issues-a-new-enabling-generation',g=1);
 PERFORM t_lr.chk('LU-16a-control-civil-proposal-is-offerable',beta.override_offerable(t_lr.cur(c.id)));
 PERFORM t_lr.chk('LU-16b-generic-lunar-proposal-is-never-offerable',NOT beta.override_offerable(t_lr.prop('LU-A')));
 PERFORM t_lr.chk('LU-16c-paired-lunar-proposal-is-never-offerable',NOT beta.override_offerable(t_lr.prop('LU-P')));
END $scn$;
