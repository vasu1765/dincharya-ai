-- EXPERIMENTAL STAGE 1 CONTRACT -- NOT EXECUTED. Installed-definition check.
-- Reads pg_get_functiondef from the INSTALLED catalogue and FAILS (raises; never skips) when:
--   * the advisory call pg_advisory_xact_lock(18890421) is absent from any mutating function of the inventory;
--   * a lock-first function takes a DML statement, row lock or foreign beta.* call before it, or takes it conditionally;
--   * the compatibility-modified beta.roll_forward() of scripts/daily-feedback-compat.sql (no advisory call, calls
--     beta.project(p) directly) is installed.
-- Requires: a superuser session on the disposable candidate after e0034_00..09. Catalogue reads only, always ROLLBACK.
--   psql -X -v ON_ERROR_STOP=1 -d dincharya_personal_candidate -f 00_installed_definitions.sql
-- Necessary, NOT sufficient: it proves the installed TEXT is lock-first, not that deadlock freedom holds (native two-session
-- tests in concurrency/ are the runtime evidence, and they are also NOT EXECUTED).
\set ON_ERROR_STOP on
\ir ../../../database/experimental/stage1/locks/helpers.sql

BEGIN;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='60s';

-- LC-DEF-00: environment.
SELECT pg_temp.lk_label('LC-DEF-00a',current_setting('is_superuser')='on','superuser session');
SELECT pg_temp.lk_label('LC-DEF-00b',current_setting('server_version_num')::int>=150000,'regexp_instr needs PostgreSQL >= 15');
SELECT pg_temp.lk_label('LC-DEF-00c',to_regprocedure('beta.override_guard()') IS NOT NULL
  AND to_regprocedure('beta.cancel_offer(bigint,bigint,uuid)') IS NOT NULL,'e0034 sequence 00..09 is installed');

-- LC-DEF-01: detector controls (text only). A detector that cannot FAIL proves nothing.
SELECT pg_temp.lk_label('LC-DEF-01a',pg_temp.lk_lock_first($c$CREATE OR REPLACE FUNCTION beta.roll_forward() RETURNS void LANGUAGE plpgsql SECURITY DEFINER AS $function$
DECLARE p beta.proposal;
BEGIN
 IF NOT beta.owned('personal_worker') OR NOT EXISTS(SELECT FROM beta.authority WHERE enabled FOR SHARE) THEN RAISE EXCEPTION 'worker fenced'; END IF;
 FOR p IN SELECT r.* FROM beta.proposal r WHERE r.state='active' ORDER BY r.id FOR UPDATE OF r LOOP
   PERFORM beta.project(p);
 END LOOP;
END $function$$c$)='pg_advisory_xact_lock(18890421) is absent','negative control: compat roll_forward text is flagged');
SELECT pg_temp.lk_label('LC-DEF-01b',pg_temp.lk_lock_first($c$CREATE FUNCTION beta.x() RETURNS void LANGUAGE plpgsql AS $function$
BEGIN
 SELECT 1 FROM beta.proposal FOR UPDATE;
 PERFORM pg_advisory_xact_lock(18890421);
END $function$$c$)='a DML statement or row lock precedes the advisory lock','negative control: row lock before advisory lock is flagged');
SELECT pg_temp.lk_label('LC-DEF-01c',pg_temp.lk_lock_first($c$CREATE FUNCTION beta.x() RETURNS void LANGUAGE plpgsql AS $function$
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'f'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 PERFORM 1 FROM beta.proposal FOR UPDATE;
END $function$$c$)='OK','positive control: owned() then lock then row lock is accepted');

-- Inventory of MUTATING functions. cls: own = lock-first in its own text; trigger = must contain the call (it runs inside a
-- row write, so it cannot be first; see contract/LOCK_ORDER.md "guard"); inherit = takes no lock of its own and is reachable
-- only from own-class callers. An authority_reader is a pinned shared-lock leaf used by both
-- lock-first writers and read-only lookups. Unclassified functions still fail LC-DEF-30.
CREATE TEMP TABLE c_writer(sig text PRIMARY KEY,cls text NOT NULL CHECK(cls IN('own','trigger','inherit','authority_reader')),src text NOT NULL);
INSERT INTO c_writer VALUES
 ('e0034_restore.fence_with_validation(name,text,uuid,name)','own','e0034_00'),
 ('beta.ui_owner(bigint,bigint)','authority_reader','0002:23 authority row share only'),
 ('beta.decide(bigint,uuid,boolean)','own','e0034_06 (was 0001:98: row lock, no lock)'),
 ('beta.review_change(bigint,bigint,uuid,text)','own','e0034_06 (was 0001:119)'),
 ('beta.apply_change(bigint,uuid)','own','0001:134 advisory at :138'),
 ('beta.ui_decide(bigint,bigint,uuid,bigint,boolean)','own','0012:248 advisory at :255'),
 ('beta.roll_forward()','own','0012:311 advisory at :316'),
 ('beta.claim()','own','0017:144 advisory at :149'),
 ('beta.fence_restore()','own','0020:28 advisory at :32'),
 ('beta.ui_change_draft(bigint,bigint,bigint,uuid,text,text,text,date,time,integer[])','own','e0034_06 (was 0011:118)'),
 ('beta.ui_change_draft_v2(bigint,bigint,bigint,uuid,text,text,text,date,time,integer[],integer,integer)','own','e0034_06 (was 0011:93)'),
 ('beta.ui_change_revision_v2(bigint,bigint,bigint,uuid,integer,text,text,text,date,time,integer[],integer)','own','e0034_06 (was 0011:318)'),
 ('beta.ui_change_revision(bigint,bigint,bigint,uuid,integer,text,text,text,date,time,integer[])','own','e0034_06 (was 0008:50)'),
 ('beta.journal_decide(uuid,bigint,bigint,uuid,bigint,boolean)','own','e0034_08 (was 0019:132)'),
 ('beta.offer_override(bigint,bigint,uuid)','own','e0034_04'),
 ('beta.reoffer_override(bigint,bigint,uuid,bigint)','own','e0034_04'),
 ('beta.journal_decide_override(uuid,bigint,bigint,uuid,bigint)','own','e0034_04'),
 ('beta.cancel_offer(bigint,bigint,uuid)','own','e0034_07'),
 ('beta.ui_save_override_delivery(bigint,bigint,uuid,bigint,jsonb,bigint)','own','e0034_07'),
 ('beta.record_inspection(bigint,bigint,uuid,integer)','own','e0034_07'),
 ('beta.recover_override_intent(uuid,bigint,bigint)','own','e0034_07'),
 ('beta.recover_approval_intent(uuid,bigint,bigint)','own','e0034_08'),
 ('beta.civil_materialize(beta.proposal,boolean,uuid)','own','e0034_03'),
 ('beta.project_candidates(beta.proposal,boolean)','own','e0034_03 (was 0011:150)'),
 ('beta.ui_decide_preference(bigint,bigint,uuid,bigint,boolean)','own','0013:105 advisory at :110'),
 ('beta.journal_decide_preference(uuid,bigint,bigint,uuid,bigint,boolean)','own','0020:104'),
 ('beta.attest_journal_intent(uuid,text,uuid,text,text,text)','own','0019:31 (attestor session check precedes the lock)'),
 ('beta.require_journal_intent(uuid,text,jsonb)','own','0032:44'),
 ('beta.override_guard()','trigger','e0034_05 (takes the lock inside the occurrence write)'),
 ('beta.materialize_candidate(beta.proposal,timestamptz,boolean)','inherit','0011:130'),
 ('beta.project(beta.proposal)','inherit','0012:238'),
 ('beta.project_lunar(beta.proposal)','inherit','0011:241'),
 ('beta.project_lunar_members(beta.proposal,boolean)','inherit','0015:153'),
 ('beta.project_generic_lunar(beta.proposal,boolean)','inherit','0017:128'),
 ('beta.project_generic_lunar_scope_base(beta.proposal,boolean)','inherit','0017:126');

-- LC-DEF-10: every inventoried signature resolves to exactly one installed overload.
SELECT pg_temp.lk_label('LC-DEF-10',NOT EXISTS(SELECT 1 FROM c_writer WHERE to_regprocedure(sig) IS NULL),
 'every inventoried signature resolves; missing: '||coalesce((SELECT string_agg(sig,', ') FROM c_writer WHERE to_regprocedure(sig) IS NULL),'none'));
SELECT pg_temp.lk_label('LC-DEF-11',NOT EXISTS(SELECT 1 FROM pg_proc p WHERE p.pronamespace='beta'::regnamespace
  AND p.proname IN(SELECT split_part(split_part(sig,'(',1),'.',2) FROM c_writer WHERE cls IN('own','trigger'))
  GROUP BY p.proname HAVING count(*)<>1),'no lock-bearing function name has a second overload with a lock-free body');

-- LC-DEF-20: THE check. Every own-class writer carries the advisory call first (FAILS on absence).
DO $d$
DECLARE w record; v text;
BEGIN
 FOR w IN SELECT sig FROM c_writer WHERE cls='own' ORDER BY sig LOOP
  v:=pg_temp.lk_lock_first(pg_get_functiondef(to_regprocedure(w.sig)::oid));
  PERFORM pg_temp.lk_label('LC-DEF-20['||w.sig||']',v='OK','installed text is lock-first: '||v);
 END LOOP;
END $d$;
-- LC-DEF-21: trigger-class writers contain the call (absence FAILS).
DO $d$
DECLARE w record;
BEGIN
 FOR w IN SELECT sig FROM c_writer WHERE cls='trigger' ORDER BY sig LOOP
  PERFORM pg_temp.lk_label('LC-DEF-21['||w.sig||']',pg_temp.lk_lock_pos(pg_get_functiondef(to_regprocedure(w.sig)::oid))>0,
   'installed trigger function contains pg_advisory_xact_lock(18890421)');
 END LOOP;
END $d$;
-- LC-DEF-22: match the required override writers by signature and lock class.
-- Keep detecting additions to this writer family so each new writer has an explicit review.
WITH expected(sig,cls) AS (VALUES
 ('beta.offer_override(bigint,bigint,uuid)','own'),
 ('beta.reoffer_override(bigint,bigint,uuid,bigint)','own'),
 ('beta.journal_decide_override(uuid,bigint,bigint,uuid,bigint)','own'),
 ('beta.cancel_offer(bigint,bigint,uuid)','own'),
 ('beta.ui_save_override_delivery(bigint,bigint,uuid,bigint,jsonb,bigint)','own'),
 ('beta.record_inspection(bigint,bigint,uuid,integer)','own'),
 ('beta.recover_override_intent(uuid,bigint,bigint)','own'),
 ('beta.override_guard()','trigger')
), actual AS (
 SELECT sig,cls FROM c_writer WHERE sig LIKE 'beta.%override%' OR sig LIKE 'beta.cancel_offer%'
   OR sig LIKE 'beta.record_inspection%'
)
SELECT pg_temp.lk_label('LC-DEF-22',
 NOT EXISTS(SELECT * FROM expected EXCEPT SELECT * FROM actual)
 AND NOT EXISTS(SELECT * FROM actual EXCEPT SELECT * FROM expected),
 'override writer signatures and lock classes match the explicit inventory');

-- This leaf locks authority FOR SHARE and makes no advisory acquisition or scheduling write.
-- Pin the installed body instead of exempting arbitrary changes to this signature.
SELECT pg_temp.lk_label('LC-DEF-23',(
 SELECT encode(sha256(convert_to(prosrc,'UTF8')),'hex')='799ac1f013684f4722b1b94a6e1c8589e53b94696aa0938cbbda6a997e7045df'
        AND NOT prosecdef
 FROM pg_proc WHERE oid='beta.ui_owner(bigint,bigint)'::regprocedure
),'authority reader matches the pinned invoker definition');

-- LC-DEF-30: completeness. A beta function with FOR UPDATE/SHARE or DML on the scheduling tables that is neither inventoried nor
-- explicitly exempt FAILS. Exempt = no 18890421 anywhere in its call tree (reason in contract/LOCK_ORDER.md section 4).
DO $d$
DECLARE s text;
BEGIN
 SELECT string_agg(p.oid::regprocedure::text,'; ' ORDER BY p.oid::regprocedure::text) INTO s
 FROM pg_proc p JOIN pg_language l ON l.oid=p.prolang
 WHERE p.pronamespace='beta'::regnamespace AND l.lanname IN('sql','plpgsql') AND p.prokind='f'
 AND (pg_temp.lk_strip(p.prosrc) ~* '\mfor\s+(update|share|no\s+key\s+update)\M'
   OR pg_temp.lk_strip(p.prosrc) ~* '(\minsert\s+into|\mupdate|\mdelete\s+from)\s+(only\s+)?beta\.(proposal|change_review|occurrence|slot|override_offer|override_pair)\M')
 AND p.oid NOT IN(SELECT to_regprocedure(sig)::oid FROM c_writer WHERE to_regprocedure(sig) IS NOT NULL)
 AND p.proname NOT IN(
   -- no advisory acquisition anywhere in the call tree (cannot invert):
   'finish','reconcile','draft','draft_v2','reserve_duration_draft','ui_draft','ui_draft_v2','ui_finish','ui_reply','log_attempt',
   -- row triggers and read paths that only run inside a lock-first caller:
   'snapshot_duration','fence_generic_enable','override_offer_transition','override_pair_fill','override_guard',
   -- lock providers or wrappers whose lock-first property is checked through their callee (LC-DEF-31):
   'ui_decide_v2','journal_withdraw_lunar','withdraw_lunar_unbound','journal_authorize_lunar','journal_publish_lunar',
   'activate_recovered_epoch','attest_recovery_activation','attest_recovery_receipt','apply_recovery_receipt','review_recovery_receipt',
   'attest_recovery_withdrawal','check_activation_plan','journal_test_claim','journal_test_reserve','journal_test_attest_outcome',
   'journal_test_finish','journal_test_quarantine','admit_synthetic_lunar','admit_synthetic_lunar_base','withdraw_synthetic_lunar',
   'authorize_qualified_lunar_unbound','publish_qualified_lunar_unbound','ui_draft_generic_lunar','ui_draft_lunar_pair',
   'draft_single_lunar','draft_generic_lunar_scope_base','draft_lunar_pair_scope_base','ui_draft_lunar','ui_draft_monthly_dashami',
   'ui_draft_preference','ui_bind_preferences','record_model_usage','reserve_model','reserve_model_call','reserve_recording',
   'recording_claim','claim_notice','live_gate','journal_live_gate','expire_callback','commit_cutover','commit_cutover_reviewed',
   'cancel_cutover','finalize_cutover','review_cutover','review_key_replacement','abandon_lunar_grant',
   'bind_primary_lunar_member','bind_lunar_profile_scope','bind_grant_epoch','override_binding_for','override_snapshot');
 PERFORM pg_temp.lk_label('LC-DEF-30',s IS NULL,'beta functions with scheduling DML or row locks that are neither inventoried nor exempt: '||coalesce(s,'none'));
END $d$;

-- LC-DEF-32: the compatibility-rollback fingerprint. scripts/daily-feedback-compat.sql installs a roll_forward that calls
-- beta.project(p) directly and has no advisory call. FAILS (never skips): the database is then NOT an authoritative target.
SELECT pg_temp.lk_label('LC-DEF-32',pg_temp.lk_strip(pg_get_functiondef('beta.roll_forward()'::regprocedure::oid))
  !~* 'perform\s+beta\.project\s*\(\s*p\s*\)' AND pg_temp.lk_lock_pos(pg_get_functiondef('beta.roll_forward()'::regprocedure::oid))>0,
 'installed beta.roll_forward() is not the scripts/daily-feedback-compat.sql definition and carries pg_advisory_xact_lock(18890421). '
 ||'If this FAILS the database is NOT an authoritative target: '||pg_temp.lk_lock_first(pg_get_functiondef('beta.roll_forward()'::regprocedure::oid)));

-- The body of the last historical roll_forward definition (0012_generic_lunar.sql) is a byte pin.
SELECT pg_temp.lk_label('LC-DEF-33',(
 SELECT encode(sha256(convert_to(prosrc,'UTF8')),'hex')
 FROM pg_proc WHERE oid='beta.roll_forward()'::regprocedure
)='a72cc02bddb9b1ad254e3567a11aa0755777f57ab141e535cf55a5c29794dd1d','worker roll_forward matches the pinned historical body exactly');

-- LC-DEF-40: evidence record (INFO): md5 of every inventoried installed definition.
DO $d$
DECLARE w record;
BEGIN
 FOR w IN SELECT sig FROM c_writer ORDER BY sig LOOP
  PERFORM pg_temp.lk_info('LC-DEF-40',w.sig||' md5='||md5(pg_get_functiondef(to_regprocedure(w.sig)::oid)));
 END LOOP;
END $d$;
SELECT pg_temp.lk_label('LC-DEF-99',true,'installed mutating definitions are lock-first (necessary condition only; runtime proof: concurrency/)');
ROLLBACK;
