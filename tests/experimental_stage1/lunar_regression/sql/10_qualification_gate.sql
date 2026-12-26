-- EXPERIMENTAL / NOT EXECUTED. Stage 1 lunar regression: CALENDAR QUALIFICATION GATE (native SQL).
-- LAYER: SQL. The gate is installed by database/personal/0017_lunar_scope_hardening.sql:
--   beta.lunar_profile_scope (scope 'synthetic' | 'qualified', bound by trigger from the artifact text),
--   beta.lunar_test_authority()  = pg_has_role(session_user,'personal_lunar_test_authority','MEMBER'),
--   beta.lunar_profile_allowed(profile)  = qualified, OR synthetic with test authority,
--   beta.lunar_rule_allowed(rule)        = NO member of the rule is disallowed (a pair needs BOTH members allowed),
--   beta.project_generic_lunar(p,rolling): not allowed -> strict: RAISE 'lunar profile lacks deployment authority'
--       USING ERRCODE='P2001'; rolling: cancel pending slots, disable future occurrences, RETURN (never raises);
--       allowed -> the unchanged 0015 projector. The same predicate filters beta.claim() (0017), the journal reminder
--       body (0026) and beta.ui_matching_lunar_profiles / ui_draft_generic_lunar / ui_draft_lunar_pair (0017).
-- Only the SQL gate is tested here. How a profile EARNS the 'qualified' scope (reviewer grant, publisher, journal
-- intent, engine/kernel pins) is exercised by the existing tests/lunar_qualification_acceptance.sql and the Python
-- tests/test_lunar_qualification.py; it is not duplicated. The two gateway-only functions (ui_draft_*, ui_matching_*)
-- need a gateway advisory-lock session and are asserted structurally (catalog text), not behaviourally.
-- Fixtures are written directly (mk_profile / mk_rule); the scope row is created by the real 0017 trigger.
-- Sessions: t_lr_actor = production-like (no synthetic authority); t_lr_auth = disposable harness with explicit
-- membership of personal_lunar_test_authority. Both are throwaway roles created and rolled back by this run.
-- Rejections below that carry SQLSTATE P2001 are raised by beta.project_generic_lunar (strict mode, 0017:131).
--
-- @@BEGIN-GENERATED-HEADER
-- EXPECTED LABELS (30):
--   QG-01-scope-is-bound-by-the-0017-trigger-from-the-artifact
--   QG-02-throwaway-actor-has-no-test-authority-membership
--   QG-03-actor-is-not-a-test-authority
--   QG-04-non-authority-synthetic-profile-not-allowed
--   QG-05-non-authority-qualified-profile-allowed
--   QG-06-rule-allowed-false-for-a-synthetic-rule
--   QG-07-rule-allowed-true-for-a-qualified-rule
--   QG-08-rule-allowed-false-when-one-pair-member-is-synthetic
--   QG-09-rule-allowed-true-when-both-pair-members-are-qualified
--   QG-10-strict-synthetic-rule-without-authority-rejected-P2001
--   QG-11-strict-rejection-wrote-no-occurrence-slot-or-binding
--   QG-12-strict-mixed-pair-without-authority-rejected-P2001
--   QG-13-mixed-pair-rejection-wrote-nothing-for-either-member
--   QG-14-strict-qualified-rule-without-authority-accepted
--   QG-15-qualified-rule-wrote-its-first-occurrence-and-both-reminders
--   QG-16-strict-fully-qualified-pair-without-authority-accepted
--   QG-17-qualified-pair-wrote-one-occurrence-per-member
--   QG-18-explicit-test-authority-session-is-recognised
--   QG-19-rule-allowed-true-for-synthetic-rule-under-test-authority
--   QG-20-strict-synthetic-rule-under-test-authority-accepted
--   QG-21-synthetic-rule-wrote-first-occurrence-and-pending-reminders-under-test-authority
--   QG-22-rolling-synthetic-rule-without-authority-does-not-raise
--   QG-23-rolling-without-authority-cancelled-pending-reminders-and-disabled-future-occurrence
--   QG-24-rolling-without-authority-created-no-new-occurrence
--   QG-25-disabled-synthetic-occurrence-cannot-be-re-enabled-P0001
--   QG-26-worker-claim-filters-slots-by-lunar-rule-allowed
--   QG-27-journal-reminder-body-filters-by-lunar-rule-allowed
--   QG-28-profile-lookup-filters-by-lunar-profile-allowed
--   QG-29-generic-draft-refuses-disallowed-profile-and-rule-members
--   QG-30-pair-draft-refuses-disallowed-rule-members
-- EXPECTED REJECTIONS (label -> SQLSTATE):
--   QG-10-strict-synthetic-rule-without-authority-rejected-P2001 -> P2001
--   QG-12-strict-mixed-pair-without-authority-rejected-P2001 -> P2001
--   QG-25-disabled-synthetic-occurrence-cannot-be-re-enabled-P0001 -> P0001
-- @@END-GENERATED-HEADER

-- Setup. Distinct days (12..47) and minutes keep every enabled start unique for the rest of the run.
DO $$ BEGIN
 PERFORM t_lr.mk_profile('QG-synth',14,'monthly',NULL,1,420,ARRAY[12,42],'synthetic');
 PERFORM t_lr.mk_profile('QG-qual',15,'monthly',NULL,1,420,ARRAY[13,43],'qualified');
 PERFORM t_lr.mk_profile('QG-pm1',11,'monthly',NULL,1,420,ARRAY[14,44],'qualified');
 PERFORM t_lr.mk_profile('QG-pm2',26,'monthly',NULL,1,420,ARRAY[15,45],'synthetic');
 PERFORM t_lr.mk_profile('QG-pq1',11,'monthly',NULL,1,420,ARRAY[16,46],'qualified');
 PERFORM t_lr.mk_profile('QG-pq2',26,'monthly',NULL,1,420,ARRAY[17,47],'qualified');
 PERFORM t_lr.mk_rule('QG-RS','QG-synth',false,time '10:01',ARRAY[0,15],NULL);
 PERFORM t_lr.mk_rule('QG-RQ','QG-qual',false,time '10:02',ARRAY[0,15],NULL);
 PERFORM t_lr.mk_rule('QG-RPM','QG-pm1',false,time '10:03',ARRAY[0],NULL,'QG-pm2');
 PERFORM t_lr.mk_rule('QG-RPQ','QG-pq1',false,time '10:04',ARRAY[0],NULL,'QG-pq2');
END $$;

DO $$ BEGIN
 PERFORM t_lr.chk('QG-01-scope-is-bound-by-the-0017-trigger-from-the-artifact',
   (SELECT s.scope FROM beta.lunar_profile_scope s WHERE s.profile=t_lr.dg('QG-synth'))='synthetic'
   AND (SELECT s.scope FROM beta.lunar_profile_scope s WHERE s.profile=t_lr.dg('QG-qual'))='qualified'
   AND (SELECT count(*) FROM beta.lunar_profile_scope s WHERE s.profile IN
        (SELECT p.digest FROM t_lr.prof p WHERE p.tag LIKE 'QG-%'))=6);
 PERFORM t_lr.chk('QG-02-throwaway-actor-has-no-test-authority-membership',
   NOT pg_has_role('t_lr_actor','personal_lunar_test_authority','MEMBER')
   AND pg_has_role('t_lr_auth','personal_lunar_test_authority','MEMBER'));
END $$;

-- Group A: the production-like session. Gate predicates, then every strict projector outcome.
SET SESSION AUTHORIZATION t_lr_actor;
DO $$ BEGIN
 PERFORM t_lr.probe_val('QG-pa-authority','beta.lunar_test_authority()');
 PERFORM t_lr.probe_val('QG-pa-profile-synth',format('beta.lunar_profile_allowed(%L)',t_lr.dg('QG-synth')));
 PERFORM t_lr.probe_val('QG-pa-profile-qual',format('beta.lunar_profile_allowed(%L)',t_lr.dg('QG-qual')));
 PERFORM t_lr.probe_val('QG-pa-rule-synth',format('beta.lunar_rule_allowed(%L::uuid)',t_lr.fid('QG-RS')));
 PERFORM t_lr.probe_val('QG-pa-rule-qual',format('beta.lunar_rule_allowed(%L::uuid)',t_lr.fid('QG-RQ')));
 PERFORM t_lr.probe_val('QG-pa-rule-pair-mixed',format('beta.lunar_rule_allowed(%L::uuid)',t_lr.fid('QG-RPM')));
 PERFORM t_lr.probe_val('QG-pa-rule-pair-qualified',format('beta.lunar_rule_allowed(%L::uuid)',t_lr.fid('QG-RPQ')));
 PERFORM t_lr.probe('QG-pa-strict-synth',t_lr.proj_sql('QG-RS',false));
 PERFORM t_lr.probe('QG-pa-strict-pair-mixed',t_lr.proj_sql('QG-RPM',false));
 PERFORM t_lr.probe('QG-pa-strict-qual',t_lr.proj_sql('QG-RQ',false));
 PERFORM t_lr.probe('QG-pa-strict-pair-qualified',t_lr.proj_sql('QG-RPQ',false));
END $$;
RESET SESSION AUTHORIZATION;

DO $$ BEGIN
 PERFORM t_lr.expect_val('QG-03-actor-is-not-a-test-authority','QG-pa-authority','false');
 PERFORM t_lr.expect_val('QG-04-non-authority-synthetic-profile-not-allowed','QG-pa-profile-synth','false');
 PERFORM t_lr.expect_val('QG-05-non-authority-qualified-profile-allowed','QG-pa-profile-qual','true');
 PERFORM t_lr.expect_val('QG-06-rule-allowed-false-for-a-synthetic-rule','QG-pa-rule-synth','false');
 PERFORM t_lr.expect_val('QG-07-rule-allowed-true-for-a-qualified-rule','QG-pa-rule-qual','true');
 PERFORM t_lr.expect_val('QG-08-rule-allowed-false-when-one-pair-member-is-synthetic','QG-pa-rule-pair-mixed','false');
 PERFORM t_lr.expect_val('QG-09-rule-allowed-true-when-both-pair-members-are-qualified','QG-pa-rule-pair-qualified','true');
 PERFORM t_lr.expect('QG-10-strict-synthetic-rule-without-authority-rejected-P2001','QG-pa-strict-synth','P2001',
   '%lunar profile lacks deployment authority%');
 PERFORM t_lr.chk('QG-11-strict-rejection-wrote-no-occurrence-slot-or-binding',
   t_lr.occ_count(t_lr.fid('QG-RS'))=0 AND t_lr.slot_count(t_lr.fid('QG-RS'))=0 AND t_lr.gen_count(t_lr.fid('QG-RS'))=0);
 PERFORM t_lr.expect('QG-12-strict-mixed-pair-without-authority-rejected-P2001','QG-pa-strict-pair-mixed','P2001',
   '%lunar profile lacks deployment authority%');
 PERFORM t_lr.chk('QG-13-mixed-pair-rejection-wrote-nothing-for-either-member',
   t_lr.occ_count(t_lr.fid('QG-RPM'))=0 AND t_lr.gen_count(t_lr.fid('QG-RPM'))=0);
 PERFORM t_lr.expect('QG-14-strict-qualified-rule-without-authority-accepted','QG-pa-strict-qual','none');
 PERFORM t_lr.chk('QG-15-qualified-rule-wrote-its-first-occurrence-and-both-reminders',
   t_lr.occ_count(t_lr.fid('QG-RQ'))=1 AND t_lr.gen_count(t_lr.fid('QG-RQ'),'materialized')=1
   AND t_lr.slot_count(t_lr.fid('QG-RQ'),'pending')=2);
 PERFORM t_lr.expect('QG-16-strict-fully-qualified-pair-without-authority-accepted','QG-pa-strict-pair-qualified','none');
 PERFORM t_lr.chk('QG-17-qualified-pair-wrote-one-occurrence-per-member',
   t_lr.occ_count(t_lr.fid('QG-RPQ'))=2 AND t_lr.gen_count(t_lr.fid('QG-RPQ'),'materialized')=2
   AND (SELECT count(DISTINCT g.profile) FROM beta.lunar_generic_occurrence g WHERE g.rule=t_lr.fid('QG-RPQ'))=2);
END $$;

-- Group B: the disposable harness session with explicit test authority accepts the synthetic rule.
SET SESSION AUTHORIZATION t_lr_auth;
DO $$ BEGIN
 PERFORM t_lr.probe_val('QG-pb-authority','beta.lunar_test_authority()');
 PERFORM t_lr.probe_val('QG-pb-rule-synth',format('beta.lunar_rule_allowed(%L::uuid)',t_lr.fid('QG-RS')));
 PERFORM t_lr.probe('QG-pb-strict-synth',t_lr.proj_sql('QG-RS',false));
END $$;
RESET SESSION AUTHORIZATION;

DO $$ BEGIN
 PERFORM t_lr.expect_val('QG-18-explicit-test-authority-session-is-recognised','QG-pb-authority','true');
 PERFORM t_lr.expect_val('QG-19-rule-allowed-true-for-synthetic-rule-under-test-authority','QG-pb-rule-synth','true');
 PERFORM t_lr.expect('QG-20-strict-synthetic-rule-under-test-authority-accepted','QG-pb-strict-synth','none');
 PERFORM t_lr.chk('QG-21-synthetic-rule-wrote-first-occurrence-and-pending-reminders-under-test-authority',
   t_lr.occ_count(t_lr.fid('QG-RS'))=1 AND t_lr.enabled_count(t_lr.fid('QG-RS'))=1
   AND t_lr.slot_count(t_lr.fid('QG-RS'),'pending')=2);
END $$;

-- Group C: the same synthetic rule, now holding occurrences, is rolled by a session WITHOUT authority.
SET SESSION AUTHORIZATION t_lr_actor;
DO $$ BEGIN
 PERFORM t_lr.probe('QG-pc-rolling-synth',t_lr.proj_sql('QG-RS',true));
END $$;
RESET SESSION AUTHORIZATION;

DO $$ BEGIN
 PERFORM t_lr.expect('QG-22-rolling-synthetic-rule-without-authority-does-not-raise','QG-pc-rolling-synth','none');
 PERFORM t_lr.chk('QG-23-rolling-without-authority-cancelled-pending-reminders-and-disabled-future-occurrence',
   t_lr.slot_count(t_lr.fid('QG-RS'),'pending')=0 AND t_lr.slot_count(t_lr.fid('QG-RS'),'cancelled')=2
   AND t_lr.enabled_count(t_lr.fid('QG-RS'))=0);
 PERFORM t_lr.chk('QG-24-rolling-without-authority-created-no-new-occurrence',
   t_lr.occ_count(t_lr.fid('QG-RS'))=1 AND t_lr.gen_count(t_lr.fid('QG-RS'))=1);
 PERFORM t_lr.chk_sqlstate('QG-25-disabled-synthetic-occurrence-cannot-be-re-enabled-P0001','P0001',
   format('UPDATE beta.occurrence SET enabled=true WHERE rule=%L::uuid',t_lr.fid('QG-RS')),
   '%requires a new review%');
END $$;

-- Structural facts for the paths that need a gateway or worker session (not behavioural; see header).
DO $$
DECLARE def text;
BEGIN
 def:=pg_get_functiondef('beta.claim()'::regprocedure);
 PERFORM t_lr.chk('QG-26-worker-claim-filters-slots-by-lunar-rule-allowed',position('beta.lunar_rule_allowed(o.rule)' IN def)>0);
 def:=pg_get_functiondef('beta.journal_reminder_body(uuid,uuid,timestamptz,integer,uuid)'::regprocedure);
 PERFORM t_lr.chk('QG-27-journal-reminder-body-filters-by-lunar-rule-allowed',position('beta.lunar_rule_allowed(p.id)' IN def)>0);
 def:=pg_get_functiondef('beta.ui_matching_lunar_profiles(bigint,bigint,text,integer,text,text,text,text,text,time)'::regprocedure);
 PERFORM t_lr.chk('QG-28-profile-lookup-filters-by-lunar-profile-allowed',position('beta.lunar_profile_allowed(p.digest)' IN def)>0);
 def:=pg_get_functiondef('beta.ui_draft_generic_lunar(bigint,bigint,bigint,text,text,boolean,time,integer[],integer)'::regprocedure);
 PERFORM t_lr.chk('QG-29-generic-draft-refuses-disallowed-profile-and-rule-members',
   position('beta.lunar_profile_allowed(profile_arg)' IN def)>0 AND position('beta.lunar_profile_allowed(m.profile)' IN def)>0);
 def:=pg_get_functiondef('beta.ui_draft_lunar_pair(bigint,bigint,bigint,text,text,integer,text,text,text,text,text,boolean,time,integer[],integer)'::regprocedure);
 PERFORM t_lr.chk('QG-30-pair-draft-refuses-disallowed-rule-members',position('beta.lunar_profile_allowed(m.profile)' IN def)>0);
END $$;
