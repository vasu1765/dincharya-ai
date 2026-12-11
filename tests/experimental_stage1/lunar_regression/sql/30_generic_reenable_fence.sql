-- EXPERIMENTAL / NOT EXECUTED. Stage 1 lunar regression: GENERIC RE-ENABLE FENCING (native SQL).
-- LAYER: SQL. Fence under test: trigger fence_generic_enable on beta.occurrence (database/personal/0012_generic_lunar.sql:421-430):
--   BEFORE UPDATE OF enabled, per row: if NEW.enabled and not OLD.enabled and the occurrence's rule is in
--   beta.lunar_generic_rule (single-profile and paired rules both are, 0015) then RAISE EXCEPTION
--   'generic lunar occurrence requires a new review' (default SQLSTATE P0001). Civil rules are not fenced.
-- STAMP / GRANT MODEL: the journal stream (database/experimental/stage1/journal, e0034_journal_override_*.sql) stamps
--   and re-enables ONLY civil occurrences under a consumed override offer; it refuses lunar and paired proposals
--   (P2105, journal README line 153) and its guard never admits a lunar re-enable. The generic lunar path therefore
--   has NO stamp or grant model. The fence of 0012 is the control in force, and the journal objects are not required
--   (and not applied) for these tests. Immutable withdrawal markers (lunar_immutable, 0012) complete the fence.
-- WITHDRAWAL is fixture-simulated here: the production function (0019 beta.journal_withdraw_lunar ->
--   beta.withdraw_lunar_unbound) needs an attested journal intent and the publisher session. The statements run here
--   are exactly its effects (marker row, pending slots cancelled, future occurrences disabled, 0012:150-158 / 0015:274-285).
-- Profiles are 'qualified' so the results do not depend on test-authority membership. Each scenario is rolled back.
--
-- @@BEGIN-GENERATED-HEADER
-- EXPECTED LABELS (19):
--   RF-01-fence-trigger-installed-enabled-before-update-of-enabled
--   RF-02-generic-projection-created-two-enabled-occurrences
--   RF-03-disabling-a-generic-occurrence-is-allowed
--   RF-04-re-enabling-a-generic-occurrence-is-rejected-P0001
--   RF-05-rejected-re-enable-left-the-row-disabled
--   RF-06-bulk-re-enable-of-the-rule-is-rejected-P0001
--   RF-07-enabled-to-enabled-update-is-not-a-transition-and-is-allowed
--   RF-08-rolling-projection-neither-recreates-nor-re-enables-the-disabled-identity
--   RF-09-paired-projection-created-one-enabled-occurrence-per-member
--   RF-10-re-enabling-a-paired-member-occurrence-is-rejected-P0001
--   RF-11-control-civil-occurrence-re-enable-is-not-fenced
--   RF-12-control-civil-occurrence-is-enabled-again
--   RF-13-before-withdrawal-two-enabled-occurrences-and-four-pending-reminders
--   RF-14-withdrawal-effects-disabled-every-future-occurrence-and-cancelled-its-reminders
--   RF-15-re-enabling-after-withdrawal-is-rejected-P0001
--   RF-16-rolling-projection-after-withdrawal-writes-and-enables-nothing
--   RF-17-strict-projection-after-withdrawal-is-rejected-P2001
--   RF-18-withdrawal-marker-cannot-be-deleted-P0001
--   RF-19-withdrawal-marker-survived-the-attempt
-- EXPECTED REJECTIONS (label -> SQLSTATE):
--   RF-04-re-enabling-a-generic-occurrence-is-rejected-P0001 -> P0001
--   RF-06-bulk-re-enable-of-the-rule-is-rejected-P0001 -> P0001
--   RF-10-re-enabling-a-paired-member-occurrence-is-rejected-P0001 -> P0001
--   RF-15-re-enabling-after-withdrawal-is-rejected-P0001 -> P0001
--   RF-17-strict-projection-after-withdrawal-is-rejected-P2001 -> P2001
--   RF-18-withdrawal-marker-cannot-be-deleted-P0001 -> P0001
-- @@END-GENERATED-HEADER

DO $$
DECLARE trg record;
BEGIN
 SELECT t.tgenabled, pg_get_triggerdef(t.oid) AS def INTO STRICT trg FROM pg_trigger t
  WHERE t.tgrelid='beta.occurrence'::regclass AND t.tgname='fence_generic_enable' AND NOT t.tgisinternal;
 PERFORM t_lr.chk('RF-01-fence-trigger-installed-enabled-before-update-of-enabled',
   trg.tgenabled='O' AND trg.def LIKE '%BEFORE UPDATE OF enabled ON %occurrence%FOR EACH ROW%');
END $$;

-- A: single-profile generic rule (automatic: two occurrences).
DO $scn$
DECLARE rid uuid; first_id bigint;
BEGIN BEGIN
 PERFORM t_lr.mk_profile('RF-a',14,'monthly',NULL,1,420,ARRAY[70,100],'qualified');
 rid:=t_lr.mk_rule('RF-A','RF-a',true,time '11:10',ARRAY[0],NULL);
 PERFORM beta.project_generic_lunar(t_lr.prop('RF-A'),false);
 PERFORM t_lr.chk('RF-02-generic-projection-created-two-enabled-occurrences',t_lr.enabled_count(rid)=2);
 SELECT o.id INTO STRICT first_id FROM beta.occurrence o WHERE o.rule=rid ORDER BY o.starts LIMIT 1;
 UPDATE beta.occurrence SET enabled=false WHERE id=first_id;
 PERFORM t_lr.chk('RF-03-disabling-a-generic-occurrence-is-allowed',t_lr.enabled_count(rid)=1);
 PERFORM t_lr.chk_sqlstate('RF-04-re-enabling-a-generic-occurrence-is-rejected-P0001','P0001',
   format('UPDATE beta.occurrence SET enabled=true WHERE id=%s',first_id),'%requires a new review%');
 PERFORM t_lr.chk('RF-05-rejected-re-enable-left-the-row-disabled',
   (SELECT NOT o.enabled FROM beta.occurrence o WHERE o.id=first_id));
 PERFORM t_lr.chk_sqlstate('RF-06-bulk-re-enable-of-the-rule-is-rejected-P0001','P0001',
   format('UPDATE beta.occurrence SET enabled=true WHERE rule=%L::uuid',rid),'%requires a new review%');
 PERFORM t_lr.chk_sqlstate('RF-07-enabled-to-enabled-update-is-not-a-transition-and-is-allowed','none',
   format('UPDATE beta.occurrence SET enabled=true WHERE rule=%L::uuid AND id<>%s',rid,first_id));
 PERFORM beta.project_generic_lunar(t_lr.prop('RF-A'),true);
 PERFORM t_lr.chk('RF-08-rolling-projection-neither-recreates-nor-re-enables-the-disabled-identity',
   t_lr.occ_count(rid)=2 AND t_lr.enabled_count(rid)=1
   AND (SELECT NOT o.enabled FROM beta.occurrence o WHERE o.id=first_id));
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- B: paired rule (0015). The pair anchor rule is in lunar_generic_rule, so each member occurrence is fenced.
DO $scn$
DECLARE rid uuid; victim bigint;
BEGIN BEGIN
 PERFORM t_lr.mk_profile('RF-b1',11,'monthly',NULL,1,420,ARRAY[71],'qualified');
 PERFORM t_lr.mk_profile('RF-b2',26,'monthly',NULL,1,420,ARRAY[72],'qualified');
 rid:=t_lr.mk_rule('RF-B','RF-b1',false,time '11:20',ARRAY[0],NULL,'RF-b2');
 PERFORM beta.project_generic_lunar(t_lr.prop('RF-B'),false);
 PERFORM t_lr.chk('RF-09-paired-projection-created-one-enabled-occurrence-per-member',
   t_lr.enabled_count(rid)=2 AND t_lr.gen_count(rid,'materialized')=2);
 SELECT o.id INTO STRICT victim FROM beta.occurrence o WHERE o.rule=rid ORDER BY o.starts DESC LIMIT 1;
 UPDATE beta.occurrence SET enabled=false WHERE id=victim;
 PERFORM t_lr.chk_sqlstate('RF-10-re-enabling-a-paired-member-occurrence-is-rejected-P0001','P0001',
   format('UPDATE beta.occurrence SET enabled=true WHERE id=%s',victim),'%requires a new review%');
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- C: control. A civil (non-lunar) occurrence is not fenced: disable then re-enable is still allowed.
DO $scn$
DECLARE p beta.proposal; oid_civil bigint;
BEGIN BEGIN
 p:=t_lr.civil('RF-C','once',t_lr.ist_today()+75,time '11:30',ARRAY[0],NULL);
 PERFORM beta.project_candidates(p,false);
 SELECT o.id INTO STRICT oid_civil FROM beta.occurrence o WHERE o.rule=p.id;
 UPDATE beta.occurrence SET enabled=false WHERE id=oid_civil;
 PERFORM t_lr.chk_sqlstate('RF-11-control-civil-occurrence-re-enable-is-not-fenced','none',
   format('UPDATE beta.occurrence SET enabled=true WHERE id=%s',oid_civil));
 PERFORM t_lr.chk('RF-12-control-civil-occurrence-is-enabled-again',
   (SELECT o.enabled FROM beta.occurrence o WHERE o.id=oid_civil));
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- D: withdrawal (fixture-simulated effects, see header), then every route back to enabled stays closed.
DO $scn$
DECLARE rid uuid; dg text; victim bigint; before_digest text;
BEGIN BEGIN
 dg:=t_lr.mk_profile('RF-d',14,'monthly',NULL,1,420,ARRAY[80,110],'qualified');
 rid:=t_lr.mk_rule('RF-D','RF-d',true,time '11:40',ARRAY[0,10],NULL);
 PERFORM beta.project_generic_lunar(t_lr.prop('RF-D'),false);
 PERFORM t_lr.chk('RF-13-before-withdrawal-two-enabled-occurrences-and-four-pending-reminders',
   t_lr.enabled_count(rid)=2 AND t_lr.slot_count(rid,'pending')=4);
 INSERT INTO beta.lunar_profile_withdrawal(profile) VALUES(dg);
 UPDATE beta.slot s SET state='cancelled' FROM beta.occurrence o JOIN beta.lunar_rule_member g ON g.rule=o.rule
   WHERE s.occurrence=o.id AND g.profile=dg AND s.state='pending';
 UPDATE beta.occurrence o SET enabled=false FROM beta.lunar_rule_member g
   WHERE g.rule=o.rule AND g.profile=dg AND o.enabled AND o.starts>clock_timestamp();
 PERFORM t_lr.chk('RF-14-withdrawal-effects-disabled-every-future-occurrence-and-cancelled-its-reminders',
   t_lr.enabled_count(rid)=0 AND t_lr.slot_count(rid,'pending')=0 AND t_lr.slot_count(rid,'cancelled')=4);
 SELECT o.id INTO STRICT victim FROM beta.occurrence o WHERE o.rule=rid ORDER BY o.starts LIMIT 1;
 PERFORM t_lr.chk_sqlstate('RF-15-re-enabling-after-withdrawal-is-rejected-P0001','P0001',
   format('UPDATE beta.occurrence SET enabled=true WHERE id=%s',victim),'%requires a new review%');
 before_digest:=t_lr.rule_digest(rid);
 PERFORM beta.project_generic_lunar(t_lr.prop('RF-D'),true);
 PERFORM t_lr.chk('RF-16-rolling-projection-after-withdrawal-writes-and-enables-nothing',
   t_lr.rule_digest(rid)=before_digest AND t_lr.enabled_count(rid)=0);
 PERFORM t_lr.chk_sqlstate('RF-17-strict-projection-after-withdrawal-is-rejected-P2001','P2001',
   t_lr.proj_sql('RF-D',false),'%lunar profile withdrawn%');
 PERFORM t_lr.chk_sqlstate('RF-18-withdrawal-marker-cannot-be-deleted-P0001','P0001',
   format('DELETE FROM beta.lunar_profile_withdrawal WHERE profile=%L',dg),'%immutable lunar evidence%');
 PERFORM t_lr.chk('RF-19-withdrawal-marker-survived-the-attempt',
   EXISTS(SELECT 1 FROM beta.lunar_profile_withdrawal w WHERE w.profile=dg));
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;
