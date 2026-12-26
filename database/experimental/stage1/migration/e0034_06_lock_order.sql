-- EXPERIMENTAL / NON-AUTHORITATIVE / NOT EXECUTED. Never place in database/personal/. No PostgreSQL parser has run on this file.
-- e0034 migration sequence, file 06 of 09: LOCK ORDER. Every mutating path takes pg_advisory_xact_lock(18890421) BEFORE any
-- proposal, change_review, occurrence, slot or authority row lock.
-- Apply AFTER e0034_05_guard_and_activation.sql.
--
-- WHY: e0034_05 puts the occurrence guard (which takes 18890421 inside the row write) under every writer. A writer that already
-- holds a proposal or authority row lock and then reaches the guard would wait for 18890421 while the lock holder waits for that
-- row: a cycle (40P01). Authoritative writers (ui_decide 0012:255, roll_forward 0012:316, apply_change 0001:138) already take the
-- lock first. The functions below do not. Full per-function table with before/after sequences: contract/LOCK_ORDER.md.
--
-- SUPERSEDES (CREATE OR REPLACE only; same signature, same grants (ACL is kept by CREATE OR REPLACE), same decision semantics;
-- the historical files are NOT edited). The ONLY change in each body is the lock-first prologue:
--   * beta.decide(bigint,uuid,boolean)                       database/personal/0001_civil.sql:98-113   (row FOR UPDATE, no advisory)
--   * beta.review_change(bigint,bigint,uuid,text)            database/personal/0001_civil.sql:119-132  (proposal FOR SHARE, no advisory)
--   * beta.ui_change_draft(bigint,bigint,bigint,uuid,text,text,text,date,time,integer[])
--                                                            database/personal/0011_duration.sql:118-127 (authority FOR SHARE via ui_owner first)
--   * beta.ui_change_draft_v2(...)                           database/personal/0011_duration.sql:93-116 (ui_owner, then proposal FOR UPDATE)
--   * beta.ui_change_revision_v2(...)                        database/personal/0011_duration.sql:318-330 (proposal FOR UPDATE first)
--   * beta.ui_change_revision(...)                           database/personal/0008_agenda_and_rules.sql:50-62 (proposal FOR UPDATE first)
-- NOT replaced (already lock-first, verified in contract/LOCK_ORDER.md): ui_decide 0012:248, roll_forward 0012:311,
--   apply_change 0001:134, claim 0017:144, fence_restore 0020:28, journal_replay_decision (e0034_04); journal_decide 0019:132 is replaced in e0034_08 (routing), not here.
-- NOT replaced (no 18890421 anywhere in the call tree, so no inversion is possible): beta.finish 0001:199, beta.reconcile 0001:253
--   (revoked from the operator by 0026:131), the ui_draft/draft_v2/reserve_duration_draft drafting chain (authority FOR SHARE only).
--
-- A non-owning gateway session previously failed inside ui_owner (NO_DATA_FOUND under STRICT); now the same session is refused
-- with 42501 BEFORE the global lock is requested, so a fenced second process cannot queue on 18890421. Both are refusals.
--
-- ERROR STATES: the replacements raise the same errors as their historical bodies after the prologue.
-- PRIVILEGES: none here (CREATE OR REPLACE keeps the historical ACL; see e0034_09_privileges.sql self-check).
BEGIN;
DO $$
DECLARE def text;
BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
 IF to_regprocedure('beta.override_guard()') IS NULL
 THEN RAISE EXCEPTION 'e0034_05 and authoritative migrations 0001..0033 must be applied first'; END IF;
 IF to_regprocedure('beta.roll_forward()') IS NULL THEN RAISE EXCEPTION 'beta.roll_forward() is missing'; END IF;
 -- A database where scripts/daily-feedback-compat.sql redefined roll_forward (no advisory call) is NOT an authoritative target.
 -- Refuse; never repair silently (the repair is a decision for the operator). Comments are blanked so a commented call does not count.
 def:=regexp_replace(pg_get_functiondef('beta.roll_forward()'::regprocedure),'--[^\n]*','','g');
 IF def NOT LIKE '%pg_advisory_xact_lock(18890421)%' OR def ~* 'perform\s+beta\.project\s*\(\s*p\s*\)'
 THEN RAISE EXCEPTION 'installed beta.roll_forward() is the compatibility-script definition (no advisory lock); refusing'
      USING ERRCODE='55000'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

-- beta.decide: advisory first, then the unchanged 0001:98-113 body. Owner-role only (no grantee); reached from ui_decide
-- (re-entrant) and directly by the owner role.
-- LOCK ORDER: BEFORE authority FOR SHARE, proposal FOR UPDATE (0001:100-101). AFTER: advisory 18890421 -> authority share -> proposal update.
CREATE OR REPLACE FUNCTION beta.decide(actor bigint, token uuid, confirm boolean) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE a beta.authority; p beta.proposal;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 SELECT * INTO STRICT a FROM beta.authority FOR SHARE;
 SELECT * INTO STRICT p FROM beta.proposal WHERE id=token FOR UPDATE;
 IF actor IS DISTINCT FROM a.recipient OR a.epoch<>p.epoch OR confirm IS NULL THEN RAISE EXCEPTION 'invalid review'; END IF;
 IF p.state<>'pending' THEN RETURN p.state; END IF;
 IF p.expires<=clock_timestamp() THEN p.state:='expired';
 ELSIF confirm THEN
   IF (p.starts+p.at_time) AT TIME ZONE 'Asia/Kolkata' <= now() THEN RAISE EXCEPTION 'stale preview'; END IF;
   PERFORM beta.project(p); p.state:='active';
 ELSE p.state:='cancelled'; END IF;
 UPDATE beta.proposal SET state=p.state WHERE id=p.id;
 RETURN p.state;
END $$;

-- beta.review_change: advisory first, then the unchanged 0001:119-132 body (apply_change, its consumer, is already lock-first).
-- LOCK ORDER: BEFORE authority share, proposal share. AFTER: advisory -> authority share -> proposal share -> change_review insert.
CREATE OR REPLACE FUNCTION beta.review_change(actor bigint, req bigint, target uuid, action_arg text) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE a beta.authority; p beta.proposal; receipt uuid;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 SELECT * INTO STRICT a FROM beta.authority FOR SHARE;
 SELECT * INTO STRICT p FROM beta.proposal WHERE id=target FOR SHARE;
 IF actor IS DISTINCT FROM a.recipient OR p.epoch<>a.epoch OR
    NOT ((p.state='active' AND action_arg IN ('pause','cancel')) OR
         (p.state='paused' AND action_arg IN ('resume','cancel'))) THEN RAISE EXCEPTION 'invalid change'; END IF;
 INSERT INTO beta.change_review(request_id,rule,revision,epoch,expires,action)
 VALUES(req,target,p.revision,a.epoch,now()+interval '15 minutes',action_arg) ON CONFLICT(request_id) DO NOTHING;
 SELECT id INTO STRICT receipt FROM beta.change_review WHERE request_id=req AND rule=target
 AND revision=p.revision AND epoch=a.epoch AND action=action_arg;
 RETURN receipt;
END $$;

-- beta.ui_change_draft_v2 (0011:93-116): owned check, advisory, THEN ui_owner (authority FOR SHARE) and the target FOR UPDATE.
-- Without the prologue the authority share lock preceded 18890421 (fence_restore takes 18890421 then authority FOR UPDATE).
-- LOCK ORDER: BEFORE authority share (ui_owner), proposal FOR UPDATE. AFTER: owned() -> advisory -> authority share -> proposal update.
CREATE OR REPLACE FUNCTION beta.ui_change_draft_v2(actor bigint,bot_id bigint,req bigint,target_id uuid,op text,
 title_arg text,freq text,day date,tod time,offs integer[], expected integer, duration integer) RETURNS TABLE(proposal uuid,ticket uuid,label text)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE target beta.proposal; p uuid; t uuid; ep uuid; binding beta.ui_change;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO target FROM beta.proposal WHERE id=target_id AND epoch=ep AND state='active' FOR UPDATE;
 IF NOT FOUND OR op IS NULL OR op NOT IN ('cancel','replace') THEN RETURN; END IF;
 IF target.revision IS DISTINCT FROM expected OR (op='replace' AND EXISTS(
    SELECT FROM beta.lunar_schedule WHERE rule=target_id UNION ALL
    SELECT FROM beta.monthly_dashami_rule WHERE rule=target_id)) THEN RETURN; END IF;
 IF op='replace' AND duration IS NULL AND target.duration_minutes IS NOT NULL THEN RETURN; END IF;
 IF op='cancel' THEN
   duration:=target.duration_minutes;
   title_arg:=target.title; freq:=target.frequency; day:=target.starts; tod:=target.at_time; offs:=target.offsets;
 END IF;
 SELECT d.proposal,d.ticket INTO STRICT p,t FROM beta.reserve_duration_draft(actor,bot_id,req,title_arg,freq,day,tod,offs,duration,true) d;
 IF t IS NOT NULL THEN
   INSERT INTO beta.ui_change VALUES(p,target.id,target.revision,op,NULL);
 ELSE
   SELECT * INTO STRICT binding FROM beta.ui_change WHERE ui_change.proposal=p AND ui_change.target=target_id AND action=op AND revision=expected;
 END IF;
 RETURN QUERY SELECT p,t,target.title;
END $$;

-- beta.ui_change_draft (0011:118-127): thin wrapper. ui_owner (authority FOR SHARE) ran BEFORE the callee; with the callee now
-- lock-first the wrapper must be lock-first too, or it would hold an authority share lock while waiting for 18890421.
-- LOCK ORDER: BEFORE authority share (ui_owner). AFTER: owned() -> advisory -> authority share -> plain read of the target.
CREATE OR REPLACE FUNCTION beta.ui_change_draft(actor bigint,bot_id bigint,req bigint,target_id uuid,op text,
 title_arg text,freq text,day date,tod time,offs integer[]) RETURNS TABLE(proposal uuid,ticket uuid,label text)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE current_revision integer;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 PERFORM beta.ui_owner(actor,bot_id);
 SELECT p.revision INTO current_revision FROM beta.proposal p WHERE p.id=target_id;
 RETURN QUERY SELECT * FROM beta.ui_change_draft_v2(
   actor,bot_id,req,target_id,op,title_arg,freq,day,tod,offs,current_revision,NULL);
END $$;

-- beta.ui_change_revision_v2 (0011:318-330): the target FOR UPDATE preceded the callee's first lock.
-- LOCK ORDER: BEFORE authority share, proposal FOR UPDATE. AFTER: owned() -> advisory -> authority share -> proposal update -> callee.
CREATE OR REPLACE FUNCTION beta.ui_change_revision_v2(actor bigint,bot_id bigint,req bigint,target_id uuid,expected integer,op text,
 title_arg text,freq text,day date,tod time,offs integer[],duration integer) RETURNS TABLE(proposal uuid,ticket uuid,label text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 PERFORM FROM beta.proposal p WHERE p.id=target_id AND p.epoch=ep AND p.state='active'
 AND p.revision=expected FOR UPDATE OF p;
 IF NOT FOUND OR (op='replace' AND EXISTS(SELECT FROM beta.lunar_schedule WHERE rule=target_id UNION ALL
    SELECT FROM beta.monthly_dashami_rule WHERE rule=target_id)) THEN RETURN; END IF;
 RETURN QUERY SELECT d.proposal,d.ticket,d.label FROM beta.ui_change_draft_v2(
   actor,bot_id,req,target_id,op,title_arg,freq,day,tod,offs,expected,duration) d;
END $$;

-- beta.ui_change_revision (0008:50-62): the v1 entry point, still granted to the gateway (0008:63-66), calls ui_change_draft.
-- LOCK ORDER: BEFORE authority share, proposal FOR UPDATE. AFTER: owned() -> advisory -> authority share -> proposal update -> callee.
CREATE OR REPLACE FUNCTION beta.ui_change_revision(actor bigint,bot_id bigint,req bigint,target_id uuid,expected integer,op text,
 title_arg text,freq text,day date,tod time,offs integer[]) RETURNS TABLE(proposal uuid,ticket uuid,label text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 PERFORM FROM beta.proposal p WHERE p.id=target_id AND p.epoch=ep AND p.state='active'
 AND p.revision=expected FOR UPDATE OF p;
 IF NOT FOUND OR (op='replace' AND EXISTS(SELECT FROM beta.lunar_schedule WHERE rule=target_id)) THEN RETURN; END IF;
 RETURN QUERY SELECT d.proposal,d.ticket,d.label FROM beta.ui_change_draft(
   actor,bot_id,req,target_id,op,title_arg,freq,day,tod,offs) d;
END $$;
COMMIT;
