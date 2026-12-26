-- EXPERIMENTAL / NOT EXECUTED. Stage 1 lunar regression: BATCH-ATOMIC PAIRED ROLLBACK (native SQL).
-- LAYER: SQL. Path under test: beta.project_generic_lunar -> beta.project_lunar_members(p, rolling)
-- (database/personal/0015_lunar_members.sql:153-215), reached through the 0017 gate wrapper.
--   Materialization of the whole member batch runs inside ONE exception block. Strict mode (rolling=false) re-raises
--   a unique_violation / exclusion_violation (23505 beta_active_start, 23P01 beta_active_duration), so the surrounding
--   transaction undoes the already-written first member and every reminder slot. Rolling mode converts a conflict
--   into a sticky marker (projection_conflict + lunar_generic_occurrence disposition 'conflict', occurrence NULL)
--   and withholds the WHOLE new batch. Before any write, strict mode raises P2001 if a member has no usable
--   forecast ('lunar member preview expired') or is withdrawn ('lunar member withdrawn').
-- "One member fails" is injected the way the existing schema fails: a partner schedule already holds the second
-- member's start (23505) or overlaps its duration (23P01); a member's only forecast is in the past; a member is
-- withdrawn. The members are ordinal 11 (Shukla) and 26 (Krishna) of the same Tithi, as ui_draft_lunar_pair requires.
-- Fixture note: the rule and member rows are inserted directly (ui_draft_lunar_pair needs a gateway session), the same
-- fixture technique as tests/lunar_members_acceptance.sql. All profiles are 'qualified'. Each scenario is rolled back.
--
-- @@BEGIN-GENERATED-HEADER
-- EXPECTED LABELS (21):
--   PA-01-control-strict-pair-writes-both-members-with-their-reminders
--   PA-02-control-each-member-profile-is-bound-to-exactly-one-occurrence
--   PA-03-strict-pair-with-second-member-start-taken-is-rejected-23505
--   PA-04-neither-member-occurrence-was-written
--   PA-05-no-member-binding-and-no-reminder-slot-was-written
--   PA-06-partner-schedule-and-reminders-unchanged
--   PA-07-whole-schema-state-byte-identical-after-the-failure
--   PA-08-strict-pair-with-second-member-duration-overlap-is-rejected-23P01
--   PA-09-neither-member-written-after-the-duration-overlap
--   PA-10-rolling-pair-conflict-does-not-raise
--   PA-11-rolling-conflict-withheld-the-whole-batch-neither-member-written
--   PA-12-sticky-conflict-marker-recorded-exactly-once
--   PA-13-rolling-rerun-stays-withheld-by-the-marker
--   PA-14-rolling-rerun-wrote-nothing-and-kept-the-marker
--   PA-15-strict-projection-after-the-marker-is-rejected-P2001
--   PA-16-strict-pair-with-an-expired-member-is-rejected-P2001
--   PA-17-first-member-is-not-written-when-the-second-member-has-expired
--   PA-18-strict-pair-with-a-withdrawn-member-is-rejected-P2001
--   PA-19-nothing-written-for-either-member-when-one-is-withdrawn
--   PA-20-rolling-pair-with-a-withdrawn-member-returns-silently
--   PA-21-rolling-with-a-withdrawn-member-wrote-nothing
-- EXPECTED REJECTIONS (label -> SQLSTATE):
--   PA-03-strict-pair-with-second-member-start-taken-is-rejected-23505 -> 23505
--   PA-08-strict-pair-with-second-member-duration-overlap-is-rejected-23P01 -> 23P01
--   PA-15-strict-projection-after-the-marker-is-rejected-P2001 -> P2001
--   PA-16-strict-pair-with-an-expired-member-is-rejected-P2001 -> P2001
--   PA-18-strict-pair-with-a-withdrawn-member-is-rejected-P2001 -> P2001
-- @@END-GENERATED-HEADER

-- S1 control: with no failure the strict projection writes both members (so the later "wrote nothing" labels are not vacuous).
DO $scn$
DECLARE rid uuid;
BEGIN BEGIN
 PERFORM t_lr.mk_profile('PA1-a',11,'monthly',NULL,1,420,ARRAY[100,130],'qualified');
 PERFORM t_lr.mk_profile('PA1-b',26,'monthly',NULL,1,420,ARRAY[101,131],'qualified');
 rid:=t_lr.mk_rule('PA1','PA1-a',false,time '12:01',ARRAY[0,10],NULL,'PA1-b');
 PERFORM beta.project_generic_lunar(t_lr.prop('PA1'),false);
 PERFORM t_lr.chk('PA-01-control-strict-pair-writes-both-members-with-their-reminders',
   t_lr.occ_count(rid)=2 AND t_lr.gen_count(rid,'materialized')=2 AND t_lr.slot_count(rid)=4);
 PERFORM t_lr.chk('PA-02-control-each-member-profile-is-bound-to-exactly-one-occurrence',
   (SELECT count(DISTINCT g.profile) FROM beta.lunar_generic_occurrence g WHERE g.rule=rid)=2
   AND (SELECT count(*) FROM beta.lunar_generic_occurrence g WHERE g.rule=rid AND g.occurrence IS NULL)=0);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- S2 strict: the second member's start is already taken by a partner schedule (23505).
DO $scn$
DECLARE rid uuid; partner beta.proposal; d0 text; pd text; today date:=t_lr.ist_today();
BEGIN BEGIN
 PERFORM t_lr.mk_profile('PA2-a',11,'monthly',NULL,1,420,ARRAY[140,170],'qualified');
 PERFORM t_lr.mk_profile('PA2-b',26,'monthly',NULL,1,420,ARRAY[141,171],'qualified');
 rid:=t_lr.mk_rule('PA2','PA2-a',false,time '12:02',ARRAY[0,10],NULL,'PA2-b');
 partner:=t_lr.civil('PA2-partner','once',today+141,time '12:02',ARRAY[0],NULL);
 PERFORM t_lr.put_occ(partner.id,((today+141)+time '12:02') AT TIME ZONE 'Asia/Kolkata',true,ARRAY[0]);
 d0:=t_lr.state_digest(); pd:=t_lr.rule_digest(partner.id);
 PERFORM t_lr.chk_sqlstate('PA-03-strict-pair-with-second-member-start-taken-is-rejected-23505','23505',t_lr.proj_sql('PA2',false));
 PERFORM t_lr.chk('PA-04-neither-member-occurrence-was-written',t_lr.occ_count(rid)=0);
 PERFORM t_lr.chk('PA-05-no-member-binding-and-no-reminder-slot-was-written',
   t_lr.gen_count(rid)=0 AND t_lr.slot_count(rid)=0 AND t_lr.conflict_count(rid)=0);
 PERFORM t_lr.chk('PA-06-partner-schedule-and-reminders-unchanged',t_lr.rule_digest(partner.id)=pd);
 PERFORM t_lr.chk('PA-07-whole-schema-state-byte-identical-after-the-failure',t_lr.state_digest()=d0);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- S3 strict: the second member's candidate range overlaps a partner's duration range (23P01).
DO $scn$
DECLARE rid uuid; partner beta.proposal; d0 text; today date:=t_lr.ist_today();
BEGIN BEGIN
 PERFORM t_lr.mk_profile('PA3-a',11,'monthly',NULL,1,420,ARRAY[142,172],'qualified');
 PERFORM t_lr.mk_profile('PA3-b',26,'monthly',NULL,1,420,ARRAY[143,173],'qualified');
 rid:=t_lr.mk_rule('PA3','PA3-a',false,time '13:00',ARRAY[0],60,'PA3-b');
 partner:=t_lr.civil('PA3-partner','once',today+143,time '13:30',ARRAY[0],60);
 PERFORM t_lr.put_occ(partner.id,((today+143)+time '13:30') AT TIME ZONE 'Asia/Kolkata',true,ARRAY[0]);
 d0:=t_lr.state_digest();
 PERFORM t_lr.chk_sqlstate('PA-08-strict-pair-with-second-member-duration-overlap-is-rejected-23P01','23P01',
   t_lr.proj_sql('PA3',false));
 PERFORM t_lr.chk('PA-09-neither-member-written-after-the-duration-overlap',
   t_lr.occ_count(rid)=0 AND t_lr.gen_count(rid)=0 AND t_lr.state_digest()=d0);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- S4 rolling (automatic pair): the same conflict withholds the whole new batch behind a sticky marker; no raise.
DO $scn$
DECLARE rid uuid; partner beta.proposal; today date:=t_lr.ist_today(); marker text;
BEGIN BEGIN
 PERFORM t_lr.mk_profile('PA4-a',11,'monthly',NULL,1,420,ARRAY[150,180],'qualified');
 PERFORM t_lr.mk_profile('PA4-b',26,'monthly',NULL,1,420,ARRAY[151,181],'qualified');
 rid:=t_lr.mk_rule('PA4','PA4-a',true,time '14:01',ARRAY[0],NULL,'PA4-b');
 partner:=t_lr.civil('PA4-partner','once',today+151,time '14:01',ARRAY[0],NULL);
 PERFORM t_lr.put_occ(partner.id,((today+151)+time '14:01') AT TIME ZONE 'Asia/Kolkata',true,ARRAY[0]);
 PERFORM t_lr.chk_sqlstate('PA-10-rolling-pair-conflict-does-not-raise','none',t_lr.proj_sql('PA4',true));
 PERFORM t_lr.chk('PA-11-rolling-conflict-withheld-the-whole-batch-neither-member-written',
   t_lr.occ_count(rid)=0 AND t_lr.gen_count(rid,'materialized')=0 AND t_lr.slot_count(rid)=0);
 PERFORM t_lr.chk('PA-12-sticky-conflict-marker-recorded-exactly-once',
   t_lr.gen_count(rid,'conflict')=1 AND t_lr.conflict_count(rid)=1
   AND (SELECT g.profile FROM beta.lunar_generic_occurrence g WHERE g.rule=rid)=t_lr.dg('PA4-b'));
 marker:=t_lr.rule_digest(rid);
 PERFORM t_lr.chk_sqlstate('PA-13-rolling-rerun-stays-withheld-by-the-marker','none',t_lr.proj_sql('PA4',true));
 PERFORM t_lr.chk('PA-14-rolling-rerun-wrote-nothing-and-kept-the-marker',
   t_lr.rule_digest(rid)=marker AND t_lr.occ_count(rid)=0);
 PERFORM t_lr.chk_sqlstate('PA-15-strict-projection-after-the-marker-is-rejected-P2001','P2001',
   t_lr.proj_sql('PA4',false),'%lunar recurrence needs review%');
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- S5 strict: the second member has no usable forecast left (its only forecast is in the past). The first member
-- would have been writable, yet nothing is written (the guard runs before any write).
DO $scn$
DECLARE rid uuid; d0 text;
BEGIN BEGIN
 PERFORM t_lr.mk_profile('PA5-a',11,'monthly',NULL,1,420,ARRAY[160,190],'qualified');
 PERFORM t_lr.mk_profile('PA5-b',26,'monthly',NULL,-5,420,ARRAY[-2],'qualified');
 rid:=t_lr.mk_rule('PA5','PA5-a',false,time '15:01',ARRAY[0],NULL,'PA5-b');
 d0:=t_lr.state_digest();
 PERFORM t_lr.chk_sqlstate('PA-16-strict-pair-with-an-expired-member-is-rejected-P2001','P2001',t_lr.proj_sql('PA5',false),
   '%lunar member preview expired%');
 PERFORM t_lr.chk('PA-17-first-member-is-not-written-when-the-second-member-has-expired',
   t_lr.occ_count(rid)=0 AND t_lr.gen_count(rid)=0 AND t_lr.state_digest()=d0);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- S6: a withdrawn member (marker inserted directly; see 30_generic_reenable_fence.sql for the withdrawal note).
DO $scn$
DECLARE rid uuid; d0 text;
BEGIN BEGIN
 PERFORM t_lr.mk_profile('PA6-a',11,'monthly',NULL,1,420,ARRAY[161,191],'qualified');
 PERFORM t_lr.mk_profile('PA6-b',26,'monthly',NULL,1,420,ARRAY[162,192],'qualified');
 rid:=t_lr.mk_rule('PA6','PA6-a',false,time '15:11',ARRAY[0],NULL,'PA6-b');
 INSERT INTO beta.lunar_profile_withdrawal(profile) VALUES(t_lr.dg('PA6-b'));
 d0:=t_lr.state_digest();
 PERFORM t_lr.chk_sqlstate('PA-18-strict-pair-with-a-withdrawn-member-is-rejected-P2001','P2001',t_lr.proj_sql('PA6',false),
   '%lunar member withdrawn%');
 PERFORM t_lr.chk('PA-19-nothing-written-for-either-member-when-one-is-withdrawn',
   t_lr.occ_count(rid)=0 AND t_lr.state_digest()=d0);
 PERFORM t_lr.chk_sqlstate('PA-20-rolling-pair-with-a-withdrawn-member-returns-silently','none',t_lr.proj_sql('PA6',true));
 PERFORM t_lr.chk('PA-21-rolling-with-a-withdrawn-member-wrote-nothing',t_lr.occ_count(rid)=0 AND t_lr.state_digest()=d0);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;
