-- EXPERIMENTAL / NON-AUTHORITATIVE / NOT EXECUTED. Never place in database/personal/. No PostgreSQL parser has run on this file.
-- e0034 migration sequence, file 09 of 09: the ONE set of privileges, and a self-check that fails the migration if it is wrong.
-- Apply AFTER e0034_08_ordinary_decision.sql (it was file 06 before the lock-order, offer-lifecycle and ordinary-decision files were inserted;
-- it stays last so one rule set covers every function of the sequence).
--
-- This is the only file in the sequence that contains GRANT or REVOKE statements (files 00-05 rely on personal_executor's
-- default ACL, 0001:18, and assert it in file 00; they create no grant).
-- SUPERSEDES: no historical privilege. It RE-STATES (idempotent) the 0025:46-47 grant of beta.journal_replay_decision and the
-- 0019:150-151 grant of beta.journal_decide to personal_gateway because those functions are replaced (e0034_04, e0034_08). The
-- functions replaced in e0034_06 keep their historical ACL (CREATE OR REPLACE); this file only ASSERTS it (self-check).
-- No other historical ACL is touched.
--
-- Rules applied:
--   * every function created or replaced by this sequence: REVOKE ALL FROM PUBLIC first;
--   * EXECUTE only to personal_gateway, only for the override entry points (offer, reoffer, binding, decide, replay), the offer
--     lifecycle API (ui_conflicts_v1, ui_conflicts_count_v1, record_inspection, cancel_offer, recover_override_intent),
--     journal_replay_decision and journal_decide;
--   * planner, enumerator, digests, materializer, guard, trigger functions and the whole e0034_restore package: EXECUTE for nobody
--     (owner personal_executor, superusers and the SECURITY DEFINER wrappers reach them);
--   * every SECURITY DEFINER function pins search_path (asserted below);
--   * personal_backup: SELECT on the new tables, USAGE on schema e0034_restore and SELECT on its evidence table and sequence, so
--     a pg_dump as the backup role still succeeds (0005:61-62 style); nothing else, never write.
-- LOCK ORDER: privilege DDL only; takes 18890421 first for uniformity with the rest of the sequence.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
 IF to_regprocedure('beta.override_guard()') IS NULL OR to_regprocedure('beta.cancel_offer(bigint,bigint,uuid)') IS NULL
    OR to_regprocedure('beta.recover_override_intent(uuid,bigint,bigint)') IS NULL
 THEN RAISE EXCEPTION 'e0034_05, e0034_07 and e0034_08 must be applied first'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

REVOKE ALL ON FUNCTION
 beta.override_offer_transition(), beta.override_pair_fill(), beta.override_guard(),
 beta.civil_enumerate(beta.proposal,uuid,timestamptz), beta.civil_plan_digest_of(beta.civil_plan_row[]),
 beta.civil_plan_digest(beta.proposal,uuid,timestamptz), beta.civil_materialize(beta.proposal,boolean,uuid),
 beta.project_candidates(beta.proposal,boolean),
 beta.override_request_digest(beta.proposal), beta.override_pairs_of(beta.proposal,beta.civil_plan_row[]),
 beta.override_snapshot(beta.proposal),
 beta.override_binding_for(beta.override_offer,beta.proposal,beta.ui_call),
 beta.offer_override(bigint,bigint,uuid), beta.reoffer_override(bigint,bigint,uuid,bigint),
 beta.journal_override_binding(bigint,bigint,uuid,bigint),
 beta.journal_decide_override(uuid,bigint,bigint,uuid,bigint),
 beta.journal_replay_override(bigint,bigint,uuid,bigint,boolean),
 beta.journal_replay_decision(bigint,bigint,uuid,bigint,boolean),
 beta.journal_decide(uuid,bigint,bigint,uuid,bigint,boolean),
 beta.override_offerable(beta.proposal), beta.override_offer_for_intent(uuid),
 beta.ui_conflicts_v1(bigint,bigint,uuid,integer,timestamptz,timestamptz),
 beta.ui_conflicts_count_v1(bigint,bigint,uuid,integer,timestamptz,timestamptz),
 beta.override_delivery_ready(uuid,bigint),
 beta.ui_override_disclosure(bigint,bigint,uuid), beta.ui_override_delivery(bigint,bigint,uuid),
 beta.ui_save_override_delivery(bigint,bigint,uuid,bigint,jsonb,bigint),
 beta.record_inspection(bigint,bigint,uuid,integer), beta.cancel_offer(bigint,bigint,uuid),
 beta.recover_override_intent(uuid,bigint,bigint), beta.recover_approval_intent(uuid,bigint,bigint),
 beta.decide(bigint,uuid,boolean), beta.review_change(bigint,bigint,uuid,text),
 beta.ui_change_draft_v2(bigint,bigint,bigint,uuid,text,text,text,date,time,integer[],integer,integer),
 beta.check_activation_plan(uuid,jsonb)
 FROM PUBLIC;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA e0034_restore FROM PUBLIC;
REVOKE ALL ON TABLE beta.override_offer,beta.override_pair,beta.override_retry,beta.override_inspection,beta.override_disclosure_delivery,
 beta.override_intent_state,e0034_restore.validation_run,e0034_restore.fence_validation FROM PUBLIC;
REVOKE ALL ON SCHEMA e0034_restore FROM PUBLIC;

GRANT EXECUTE ON FUNCTION
 beta.offer_override(bigint,bigint,uuid), beta.reoffer_override(bigint,bigint,uuid,bigint),
 beta.journal_override_binding(bigint,bigint,uuid,bigint),
 beta.journal_decide_override(uuid,bigint,bigint,uuid,bigint),
 beta.journal_replay_override(bigint,bigint,uuid,bigint,boolean),
 beta.journal_replay_decision(bigint,bigint,uuid,bigint,boolean),
 beta.journal_decide(uuid,bigint,bigint,uuid,bigint,boolean),
 beta.ui_conflicts_v1(bigint,bigint,uuid,integer,timestamptz,timestamptz),
 beta.ui_conflicts_count_v1(bigint,bigint,uuid,integer,timestamptz,timestamptz),
 beta.ui_override_disclosure(bigint,bigint,uuid), beta.ui_override_delivery(bigint,bigint,uuid),
 beta.ui_save_override_delivery(bigint,bigint,uuid,bigint,jsonb,bigint),
 beta.record_inspection(bigint,bigint,uuid,integer), beta.cancel_offer(bigint,bigint,uuid),
 beta.recover_override_intent(uuid,bigint,bigint), beta.recover_approval_intent(uuid,bigint,bigint)
 TO personal_gateway;

GRANT SELECT ON beta.override_offer,beta.override_pair,beta.override_retry,beta.override_inspection,beta.override_disclosure_delivery TO personal_backup;
GRANT USAGE ON SCHEMA e0034_restore TO personal_backup;
GRANT SELECT ON e0034_restore.validation_run,e0034_restore.fence_validation TO personal_backup;
GRANT SELECT ON SEQUENCE e0034_restore.validation_run_id_seq TO personal_backup;

-- Self-check (also run natively by tests/experimental_stage1/contract/journal). Fails the migration if any function of this sequence is PUBLIC-executable, has a grantee outside the intended
-- set, is missing, or is SECURITY DEFINER without a pinned search_path.
DO $$
DECLARE rec record; p pg_proc; actual name[]; problems text:='';
BEGIN
 FOR rec IN SELECT v.sig,v.expect FROM (VALUES
  ('beta.override_offer_transition()',ARRAY[]::name[]),('beta.override_pair_fill()',ARRAY[]::name[]),
  ('beta.override_guard()',ARRAY[]::name[]),
  ('beta.civil_enumerate(beta.proposal,uuid,timestamptz)',ARRAY[]::name[]),
  ('beta.civil_plan_digest_of(beta.civil_plan_row[])',ARRAY[]::name[]),
  ('beta.civil_plan_digest(beta.proposal,uuid,timestamptz)',ARRAY[]::name[]),
  ('beta.civil_materialize(beta.proposal,boolean,uuid)',ARRAY[]::name[]),
  ('beta.project_candidates(beta.proposal,boolean)',ARRAY[]::name[]),
  ('beta.override_request_digest(beta.proposal)',ARRAY[]::name[]),
  ('beta.override_pairs_of(beta.proposal,beta.civil_plan_row[])',ARRAY[]::name[]),
  ('beta.override_snapshot(beta.proposal)',ARRAY[]::name[]),
  ('beta.override_binding_for(beta.override_offer,beta.proposal,beta.ui_call)',ARRAY[]::name[]),
  ('beta.offer_override(bigint,bigint,uuid)',ARRAY['personal_gateway']::name[]),
  ('beta.reoffer_override(bigint,bigint,uuid,bigint)',ARRAY['personal_gateway']::name[]),
  ('beta.journal_override_binding(bigint,bigint,uuid,bigint)',ARRAY['personal_gateway']::name[]),
  ('beta.journal_decide_override(uuid,bigint,bigint,uuid,bigint)',ARRAY['personal_gateway']::name[]),
  ('beta.journal_replay_override(bigint,bigint,uuid,bigint,boolean)',ARRAY['personal_gateway']::name[]),
  ('beta.journal_replay_decision(bigint,bigint,uuid,bigint,boolean)',ARRAY['personal_gateway']::name[]),
  ('beta.journal_decide(uuid,bigint,bigint,uuid,bigint,boolean)',ARRAY['personal_gateway']::name[]),
  ('beta.override_offerable(beta.proposal)',ARRAY[]::name[]),('beta.override_offer_for_intent(uuid)',ARRAY[]::name[]),
  ('beta.ui_conflicts_v1(bigint,bigint,uuid,integer,timestamptz,timestamptz)',ARRAY['personal_gateway']::name[]),
  ('beta.ui_conflicts_count_v1(bigint,bigint,uuid,integer,timestamptz,timestamptz)',ARRAY['personal_gateway']::name[]),
  ('beta.ui_override_disclosure(bigint,bigint,uuid)',ARRAY['personal_gateway']::name[]),
  ('beta.override_delivery_ready(uuid,bigint)',ARRAY[]::name[]),
  ('beta.ui_override_delivery(bigint,bigint,uuid)',ARRAY['personal_gateway']::name[]),
  ('beta.ui_save_override_delivery(bigint,bigint,uuid,bigint,jsonb,bigint)',ARRAY['personal_gateway']::name[]),
  ('beta.record_inspection(bigint,bigint,uuid,integer)',ARRAY['personal_gateway']::name[]),
  ('beta.cancel_offer(bigint,bigint,uuid)',ARRAY['personal_gateway']::name[]),
  ('beta.recover_override_intent(uuid,bigint,bigint)',ARRAY['personal_gateway']::name[]),
  ('beta.recover_approval_intent(uuid,bigint,bigint)',ARRAY['personal_gateway']::name[]),
  -- replaced in e0034_06: the historical ACL must be intact (0001:271-274, 0002:145, 0008:65, 0011:380-381)
  ('beta.decide(bigint,uuid,boolean)',ARRAY[]::name[]),('beta.review_change(bigint,bigint,uuid,text)',ARRAY[]::name[]),
  ('beta.ui_change_draft_v2(bigint,bigint,bigint,uuid,text,text,text,date,time,integer[],integer,integer)',ARRAY[]::name[]),
  ('beta.ui_change_draft(bigint,bigint,bigint,uuid,text,text,text,date,time,integer[])',ARRAY['personal_gateway']::name[]),
  ('beta.ui_change_revision_v2(bigint,bigint,bigint,uuid,integer,text,text,text,date,time,integer[],integer)',ARRAY['personal_gateway']::name[]),
  ('beta.ui_change_revision(bigint,bigint,bigint,uuid,integer,text,text,text,date,time,integer[])',ARRAY['personal_gateway']::name[]),
  ('beta.check_activation_plan(uuid,jsonb)',ARRAY[]::name[]),
  ('e0034_restore.accepting_outcomes()',ARRAY[]::name[]),
  ('e0034_restore.pair_canon(integer,uuid,timestamptz,timestamptz,integer,integer[],bigint,integer,uuid,integer,text,timestamptz,timestamptz,integer,integer[])',ARRAY[]::name[]),
  ('e0034_restore.pair_set_digest_of(text[])',ARRAY[]::name[]),
  ('e0034_restore.offer_digest(text,text,text)',ARRAY[]::name[]),
  ('e0034_restore.override_receipt(uuid,bigint,bigint,uuid,text)',ARRAY[]::name[]),
  ('e0034_restore.has_rel(name,name)',ARRAY[]::name[]),('e0034_restore.has_col(name,name,name)',ARRAY[]::name[]),
  ('e0034_restore.stamp_layout(name)',ARRAY[]::name[]),('e0034_restore.layout(name)',ARRAY[]::name[]),
  ('e0034_restore.occurrence_digest(name)',ARRAY[]::name[]),('e0034_restore.violations(name)',ARRAY[]::name[]),
  ('e0034_restore.evidence_immutable()',ARRAY[]::name[]),('e0034_restore.record_validation(name,text,text,uuid,name)',ARRAY[]::name[]),
  ('e0034_restore.fence_with_validation(name,text,uuid,name)',ARRAY[]::name[]),('e0034_restore.require_prefence_evidence()',ARRAY[]::name[]),
  ('e0034_restore.require_review_archive()',ARRAY[]::name[]),('e0034_restore.install_fence_precondition(name)',ARRAY[]::name[]),('e0034_restore.activation_guard(name)',ARRAY[]::name[]),
  ('e0034_restore.grant_backup_read(name,name[])',ARRAY[]::name[]),('e0034_restore.backup_gaps(name,name)',ARRAY[]::name[])
 ) AS v(sig,expect) LOOP
  IF to_regprocedure(rec.sig) IS NULL THEN problems:=problems||E'\n missing '||rec.sig; CONTINUE; END IF;
  SELECT * INTO p FROM pg_proc WHERE oid=to_regprocedure(rec.sig);
  IF EXISTS(SELECT 1 FROM aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a
            WHERE a.grantee=0 AND a.privilege_type='EXECUTE')
  THEN problems:=problems||E'\n PUBLIC can execute '||rec.sig; END IF;
  SELECT coalesce(array_agg(pg_get_userbyid(a.grantee)::name ORDER BY pg_get_userbyid(a.grantee)),'{}'::name[]) INTO actual
  FROM aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a
  WHERE a.privilege_type='EXECUTE' AND a.grantee<>0 AND a.grantee<>p.proowner;
  IF actual IS DISTINCT FROM rec.expect THEN
    problems:=problems||E'\n unexpected EXECUTE set '||actual::text||' on '||rec.sig; END IF;
  IF p.prosecdef AND NOT EXISTS(SELECT 1 FROM unnest(coalesce(p.proconfig,'{}'::text[])) c WHERE c LIKE 'search_path=%')
  THEN problems:=problems||E'\n SECURITY DEFINER without search_path '||rec.sig; END IF;
 END LOOP;
 IF problems<>'' THEN RAISE EXCEPTION 'privilege self-check failed:%',problems; END IF;
END $$;
COMMIT;
