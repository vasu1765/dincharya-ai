-- EXPERIMENTAL / NON-AUTHORITATIVE / NOT EXECUTED. Never place in database/personal/. No PostgreSQL parser has run on this file.
-- e0034 migration sequence, file 04 of 09: journal-bound conflict override: offer, retry, binding, decision, replay.
-- Apply AFTER e0034_03_materializer_and_planner.sql.
--
-- Consolidated from journal/e0034_journal_override_replay.sql. Changes against that stream (reasons in MIGRATION_DECISIONS.md):
--   * override_plan / override_digest (replay.sql:33-73) are NOT carried forward; the offer freezes ONE beta.override_snapshot
--     (e0034_03) built on the shared enumerator, and consume-time revalidation recomputes the same snapshot.
--   * the pair "fill" UPDATE after ui_decide_v2 (replay.sql:228-229) is removed: the guard (e0034_05) binds the REAL occurrence id
--     and generation inside the consuming insert; this file only verifies that every disclosed pair was bound.
--   * offer_override gains the READ COMMITTED check the decision already had (25000), because the snapshot is read after the lock.
--   * the receipt preimage is e0034_restore.override_receipt (e0034_00), shared with the restore validator.
--
-- SUPERSEDES (CREATE OR REPLACE, nothing else; the historical file is not edited):
--   * beta.journal_replay_decision(bigint,bigint,uuid,bigint,boolean)  <- database/personal/0025_journal_callback_replay.sql:14-32
--       Same signature and result shape, same write behaviour for historical operations. Only change: the stored binding's decision
--       must equal the replayed decision (0025 ignored it, so accept=false replayed an accept).
-- NEW functions. Historical functions deliberately UNCHANGED (compatibility baseline): beta.journal_decide (0019:132),
--   beta.journal_approval_binding (0019:116), beta.ui_decide (0012:248), beta.ui_decide_v2 (0011:233),
--   beta.require_journal_intent (0032:44), beta.attest_journal_intent and beta.journal_operation_outcome (0019:31-47).
--
-- JOURNAL SHAPE: an override approval is an ordinary 'approval_consumption' intent, decision 'accept', object
-- {proposal_id,revision,decision} and evidence {request_id,receipt_sha256}: exactly the key set the unchanged reader accepts
-- (dincharya/authority_journal.py:212-220) and dedupes on ("approval",(proposal,revision)) and ("request",id) (:552-558).
-- Offer id and disclosed digest enter ONLY through receipt_sha256 = e0034_restore.override_receipt(call,chat,message,offer,digest).
-- A retry is a NEW proposal with a NEW request id; burned keys of the stale attempt are never reused.
--
-- Custom SQLSTATE: P2101 disclosure over the reviewable cap; P2102 reserved (unused: one snapshot per offer); P2103 internal
-- (override not realized, rolled back); P2104 fresh request identity required; P2105 proposal not offerable; P2106 an approval
-- intent is already journaled for the proposal; P2107 offer already re-previewed under another request; P2108 offer is not
-- terminal for retry; 25000 not READ COMMITTED; 42501 fenced / unattested / foreign.
--
-- LOCK ORDER (every mutating function below): (1) pg_advisory_xact_lock(18890421) before any occurrence or proposal row lock
-- (only beta.owned() and a READ COMMITTED check may precede it); (2) FOR UPDATE on the proposal (new proposal before target);
-- (3) the offer row; (4) occurrence rows (written by the unchanged writer chain, never pre-locked).
-- PRIVILEGES: every SECURITY DEFINER function below pins search_path=pg_catalog,pg_temp. EXECUTE is revoked from PUBLIC and granted
-- ONLY to personal_gateway, and only for the override entry points, the offer-lifecycle API (e0034_07), journal_replay_decision and journal_decide, in e0034_09.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
 IF to_regprocedure('beta.override_snapshot(beta.proposal)') IS NULL
    OR to_regprocedure('beta.journal_replay_decision(bigint,bigint,uuid,bigint,boolean)') IS NULL
    OR to_regprocedure('e0034_restore.override_receipt(uuid,bigint,bigint,uuid,text)') IS NULL
 THEN RAISE EXCEPTION 'e0034_03 and authoritative migrations 0001..0033 must be applied first'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

-- Journal binding for an override approval. Uses the STORED revision and digest, never live values, so it stays reproducible
-- after the rule is paused, cancelled or its revision bumped (replay depends on this).
-- LOCK ORDER: read-only, no lock (pure function of its arguments).
CREATE FUNCTION beta.override_binding_for(o beta.override_offer,r beta.proposal,c beta.ui_call) RETURNS jsonb
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT jsonb_build_object('object',jsonb_build_object('proposal_id',r.id,'revision',o.proposal_revision,'decision','accept'),
  'evidence',jsonb_build_object('request_id',r.request_id,'receipt_sha256',
    e0034_restore.override_receipt(c.id,c.chat,c.message,o.id,o.digest)))
$$;

-- Whether a proposal may be offered an override at all (Stage 1 scope: a pending civil series with a reserved preview).
-- ONE definition shared by offer_override and ui_conflicts_v1 (e0034_07), so the disclosure and the offer can never disagree.
-- VOLATILE because it reads clock_timestamp() (a STABLE function would be allowed to reuse a stale value inside one statement).
-- LOCK ORDER: read-only, no lock.
CREATE FUNCTION beta.override_offerable(r beta.proposal) RETURNS boolean
LANGUAGE sql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
 SELECT r.id IS NOT NULL AND r.state='pending' AND r.expires>clock_timestamp()
  AND (r.starts+r.at_time) AT TIME ZONE 'Asia/Kolkata'>clock_timestamp()
  AND NOT EXISTS(SELECT FROM beta.ui_change x WHERE x.proposal=r.id AND (
      x.action<>'replace' OR NOT EXISTS(SELECT FROM beta.proposal target
        WHERE target.id=x.target AND target.epoch=r.epoch AND target.state='active' AND target.revision=x.revision)
      OR EXISTS(SELECT FROM beta.lunar_generic_rule l WHERE l.rule=x.target)
      OR EXISTS(SELECT FROM beta.lunar_schedule l WHERE l.rule=x.target)
      OR EXISTS(SELECT FROM beta.monthly_dashami_rule l WHERE l.rule=x.target)
      OR EXISTS(SELECT FROM beta.lunar_rule_member l WHERE l.rule=x.target)))
  AND NOT EXISTS(SELECT FROM beta.lunar_generic_rule x WHERE x.rule=r.id)
  AND NOT EXISTS(SELECT FROM beta.lunar_schedule x WHERE x.rule=r.id)
  AND NOT EXISTS(SELECT FROM beta.monthly_dashami_rule x WHERE x.rule=r.id)
  AND NOT EXISTS(SELECT FROM beta.lunar_rule_member x WHERE x.rule=r.id)
$$;

-- The offer an authenticated approval intent belongs to: the offer whose override receipt equals the intent's evidence receipt and
-- whose proposal and revision equal the intent's object. NULL for an ordinary or unknown intent. The ONE intent->offer link (the
-- offer row carries `operation` only once an offer is consumed or retired by a decision, not when recovery closes a terminal offer).
-- LOCK ORDER: read-only, no lock.
CREATE FUNCTION beta.override_offer_for_intent(op uuid) RETURNS uuid
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT o.id FROM beta.journal_intent j
 JOIN beta.override_offer o ON o.epoch=j.epoch AND o.proposal::text=j.binding_text::jsonb->'object'->>'proposal_id'
   AND o.proposal_revision::text=j.binding_text::jsonb->'object'->>'revision'
 JOIN beta.ui_call c ON c.id=o.preview_call
 WHERE j.operation=op AND j.event='approval_consumption'
   AND j.binding_text::jsonb->'evidence'->>'receipt_sha256'=e0034_restore.override_receipt(c.id,c.chat,c.message,o.id,o.digest)
 ORDER BY o.created,o.id LIMIT 1
$$;

-- Offer creation. Returns no row when the series has no conflict (plain confirmation applies). Idempotent while the open offer
-- still matches the live snapshot; otherwise the open offer is retired and a NEW offer identity is made.
-- LOCK ORDER: owned() check, READ COMMITTED check, pg_advisory_xact_lock(18890421), then proposal FOR UPDATE, then offer FOR UPDATE.
CREATE FUNCTION beta.offer_override(actor bigint,bot_id bigint,p uuid)
RETURNS TABLE(out_offer uuid,out_pairs integer,out_digest text,out_expires timestamptz)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; r beta.proposal; c beta.ui_call; o beta.override_offer; n integer; s record; fresh uuid; had_open boolean;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 IF current_setting('transaction_isolation')<>'read committed' THEN
   RAISE EXCEPTION 'override offer requires READ COMMITTED' USING ERRCODE='25000';
 END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO r FROM beta.proposal x WHERE x.id=p AND x.epoch=ep FOR UPDATE;
 IF NOT FOUND OR NOT beta.override_offerable(r)
 THEN RAISE EXCEPTION 'override offer unavailable' USING ERRCODE='P2105'; END IF;
 SELECT * INTO c FROM beta.ui_call x WHERE x.proposal=p AND x.method='sendMessage' AND x.epoch=ep;
 IF NOT FOUND THEN RAISE EXCEPTION 'override offer requires a reserved preview' USING ERRCODE='P2105'; END IF;
 SELECT * INTO s FROM beta.override_snapshot(r);
 n:=coalesce(cardinality(s.pairs),0);
 IF n=0 THEN RETURN; END IF;
 IF n>50 THEN RAISE EXCEPTION 'override disclosure exceeds the reviewable limit' USING ERRCODE='P2101'; END IF;
 SELECT * INTO o FROM beta.override_offer x WHERE x.proposal=p AND x.state='offered' FOR UPDATE;
 had_open:=FOUND;
 IF had_open AND o.digest=s.digest AND o.proposal_revision=r.revision AND o.expires>clock_timestamp() THEN
   RETURN QUERY SELECT o.id,o.pair_count,o.digest,o.expires;
   RETURN;
 END IF;
 -- A journaled approval attempt burned this proposal's identity keys: only reoffer_override (new proposal) may continue.
 IF EXISTS(SELECT FROM beta.journal_intent j WHERE j.event='approval_consumption'
           AND j.binding_text::jsonb->'object'->>'proposal_id'=p::text) THEN
   RAISE EXCEPTION 'approval attempt already journaled for this proposal' USING ERRCODE='P2106';
 END IF;
 IF had_open THEN
   UPDATE beta.override_offer SET state=CASE WHEN o.expires<=clock_timestamp() THEN 'expired' ELSE 'stale' END WHERE id=o.id;
 END IF;
 INSERT INTO beta.override_offer(epoch,proposal,proposal_revision,preview_call,request_digest,plan_digest,pair_set_digest,
   digest,pair_count,expires)
 VALUES(ep,p,r.revision,c.id,s.request_digest,s.plan_digest,s.pair_set_digest,s.digest,n,r.expires) RETURNING id INTO fresh;
 INSERT INTO beta.override_pair(offer,ord,new_rule,new_starts,new_ends,new_duration_minutes,new_offsets,partner_occurrence,
   partner_generation,partner_rule,partner_revision,partner_title_sha,partner_starts,partner_ends,partner_duration_minutes,
   partner_offsets)
 SELECT fresh,x.ord,r.id,x.new_starts,x.new_ends,x.new_duration_minutes,x.new_offsets,x.partner_occurrence,
   x.partner_generation,x.partner_rule,x.partner_revision,x.partner_title_sha,x.partner_starts,x.partner_ends,
   x.partner_duration_minutes,x.partner_offsets
 FROM unnest(s.pairs) AS x;
 RETURN QUERY SELECT fresh,n,s.digest,r.expires;
END $$;

-- Retry after an offer became stale or expired. Creates a NEW proposal (new request id, new preview reservation) and a NEW offer
-- over the CURRENT conflict set; out_offer is NULL when no conflict remains (plain confirmation then applies). Idempotent for
-- the same new request id; a different request id for an already re-previewed offer is refused.
-- LOCK ORDER: owned() check, pg_advisory_xact_lock(18890421), proposal FOR UPDATE (the stale offer's), offer FOR UPDATE,
-- then the new proposal row is inserted (draft_v2), then offer_override re-enters the same order (re-entrant lock).
CREATE FUNCTION beta.reoffer_override(actor bigint,bot_id bigint,stale_offer uuid,new_req bigint)
RETURNS TABLE(out_proposal uuid,out_ticket uuid,out_offer uuid,out_pairs integer,out_digest text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; o beta.override_offer; q beta.proposal; change beta.ui_change; np uuid; t uuid;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO o FROM beta.override_offer x WHERE x.id=stale_offer AND x.epoch=ep;
 IF NOT FOUND THEN RAISE EXCEPTION 'override offer unavailable' USING ERRCODE='P2105'; END IF;
 SELECT * INTO q FROM beta.proposal x WHERE x.id=o.proposal FOR UPDATE;
 SELECT * INTO o FROM beta.override_offer x WHERE x.id=stale_offer FOR UPDATE;
 IF new_req IS NULL OR new_req<=0 OR new_req=q.request_id THEN
   RAISE EXCEPTION 'fresh request identity required' USING ERRCODE='P2104';
 END IF;
 SELECT k.proposal INTO np FROM beta.override_retry k WHERE k.prior_offer=stale_offer;
 IF FOUND THEN
   IF (SELECT x.request_id FROM beta.proposal x WHERE x.id=np) IS DISTINCT FROM new_req THEN
     RAISE EXCEPTION 'offer already re-previewed under another request' USING ERRCODE='P2107';
   END IF;
 ELSE
   IF o.state='offered' AND o.expires<=clock_timestamp() THEN
     UPDATE beta.override_offer SET state='expired' WHERE id=o.id;
     o.state:='expired';
   END IF;
   IF o.state NOT IN ('stale','expired') THEN
     RAISE EXCEPTION 'offer is not terminal for retry' USING ERRCODE='P2108';
   END IF;
   SELECT * INTO change FROM beta.ui_change x WHERE x.proposal=q.id;
   IF FOUND THEN
     SELECT d.proposal,d.ticket INTO STRICT np,t
     FROM beta.ui_change_draft_v2(actor,bot_id,new_req,change.target,'replace',q.title,q.frequency,q.starts,
          q.at_time,q.offsets,change.revision,q.duration_minutes) d;
   ELSE
     SELECT d.proposal,d.ticket INTO STRICT np,t
     FROM beta.reserve_duration_draft(actor,bot_id,new_req,q.title,q.frequency,q.starts,q.at_time,q.offsets,
          q.duration_minutes,false) d;
   END IF;
   INSERT INTO beta.override_retry VALUES(stale_offer,np);
 END IF;
 RETURN QUERY SELECT np,t,f.out_offer,f.out_pairs,f.out_digest
 FROM (SELECT 1) s LEFT JOIN beta.offer_override(actor,bot_id,np) f ON true;
END $$;

-- Binding the gateway attests BEFORE the decision. Only an open offer with a received preview matching the origin.
-- READ-ONLY (no write, no row lock). owned() check added against the journal stream (consistent with every other entry point).
-- LOCK ORDER: read-only, no lock.
CREATE FUNCTION beta.journal_override_binding(actor bigint,bot_id bigint,offer_arg uuid,origin bigint)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; o beta.override_offer; r beta.proposal; c beta.ui_call;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO STRICT o FROM beta.override_offer x WHERE x.id=offer_arg AND x.epoch=ep AND x.state='offered';
 SELECT * INTO STRICT r FROM beta.proposal x WHERE x.id=o.proposal AND x.epoch=ep AND x.state='pending';
 SELECT * INTO STRICT c FROM beta.ui_call x WHERE x.id=o.preview_call AND x.method='sendMessage'
  AND x.state='received' AND x.chat=actor AND x.message=origin;
 IF pg_has_role(session_user,'personal_journal_runtime','MEMBER') AND NOT beta.override_delivery_ready(o.id,origin)
 THEN RAISE EXCEPTION 'override disclosure receipts are incomplete' USING ERRCODE='42501'; END IF;
 RETURN beta.override_binding_for(o,r,c);
END $$;

-- The decision. Every non-raising path writes exactly one journal marker, so an attested intent never strands:
--   active    exact offer, exact snapshot digest: occurrences+slots created once, stamped to this offer, every disclosed pair
--             bound by the guard to the real occurrence id and generation.
--   stale     snapshot differs from what was offered (grown, shrunk, a partner replaced, a candidate elapsed): NO occurrence,
--             NO slot, NO partner change; offer terminal for this offer only; proposal expired.
--   expired   offer/proposal expired, no longer pending, or revision changed: same no-mutation effect.
--   duplicate the offer was already terminal (second attested operation): no-mutation marker only.
-- Anything unexpected RAISEs, rolling everything back; the unresolved intent is then an explicit operator item.
-- CONSUME-TIME REVALIDATION (closes preview/decision drift for override approvals): the snapshot is recomputed here, after the
-- lock, and compared with the frozen digest before anything is written.
-- LOCK ORDER: owned() and READ COMMITTED checks, pg_advisory_xact_lock(18890421), proposal FOR UPDATE, offer FOR UPDATE, then
-- require_journal_intent (re-entrant lock), then writes through ui_decide_v2 -> ... -> materialize_candidate -> guard.
CREATE FUNCTION beta.journal_decide_override(op uuid,actor bigint,bot_id bigint,offer_arg uuid,origin bigint)
RETURNS TABLE(status text,method text,ticket uuid,title text,day date,tod time,duration_minutes integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; pid uuid; o beta.override_offer; r beta.proposal; c beta.ui_call; response record; snap record;
 verdict text; m text; t uuid;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 IF current_setting('transaction_isolation')<>'read committed' THEN
   RAISE EXCEPTION 'override decision requires READ COMMITTED' USING ERRCODE='25000';
 END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT x.proposal INTO pid FROM beta.override_offer x WHERE x.id=offer_arg AND x.epoch=ep;
 IF NOT FOUND THEN RAISE EXCEPTION 'override offer unavailable' USING ERRCODE='42501'; END IF;
 SELECT * INTO STRICT r FROM beta.proposal x WHERE x.id=pid FOR UPDATE;
 SELECT * INTO STRICT o FROM beta.override_offer x WHERE x.id=offer_arg FOR UPDATE;
 SELECT * INTO c FROM beta.ui_call x WHERE x.id=o.preview_call AND x.method='sendMessage' AND x.state='received'
  AND x.chat=actor AND x.message=origin;
 IF NOT FOUND THEN RAISE EXCEPTION 'override origin mismatch' USING ERRCODE='42501'; END IF;
 IF pg_has_role(session_user,'personal_journal_runtime','MEMBER') AND NOT beta.override_delivery_ready(o.id,origin)
 THEN RAISE EXCEPTION 'override disclosure receipts are incomplete' USING ERRCODE='42501'; END IF;
 PERFORM beta.require_journal_intent(op,'approval_consumption',beta.override_binding_for(o,r,c));

 IF o.state<>'offered' THEN
   verdict:=CASE WHEN o.operation IS NOT NULL THEN 'duplicate' ELSE o.state END;
 ELSIF o.expires<=clock_timestamp() OR r.revision<>o.proposal_revision OR NOT beta.override_offerable(r) THEN
   verdict:='expired';
 ELSE
   SELECT * INTO snap FROM beta.override_snapshot(r);
   IF snap.digest<>o.digest THEN
     verdict:='stale';
   ELSE
     BEGIN
       UPDATE beta.override_offer SET state='consumed',operation=op,consumed_xid=pg_current_xact_id() WHERE id=o.id;
       SELECT * INTO STRICT response FROM beta.ui_decide_v2(actor,bot_id,r.id,origin,true);
       IF response.status NOT IN ('active','replaced') THEN RAISE EXCEPTION 'override not applied' USING ERRCODE='P2103'; END IF;
       IF (SELECT count(*) FROM beta.override_pair f WHERE f.offer=o.id AND f.new_occurrence IS NOT NULL)<>o.pair_count
       OR (SELECT count(*) FROM beta.occurrence occ WHERE occ.rule=r.id AND occ.override_offer=o.id)
          <>(SELECT count(DISTINCT f.new_starts) FROM beta.override_pair f WHERE f.offer=o.id)
       OR EXISTS(SELECT FROM beta.occurrence occ WHERE occ.rule=r.id AND occ.override_offer IS NOT NULL
                 AND occ.override_offer<>o.id)
       OR EXISTS(SELECT FROM beta.override_pair f JOIN beta.occurrence occ ON occ.id=f.new_occurrence
                 WHERE f.offer=o.id AND (occ.rule<>f.new_rule OR occ.starts<>f.new_starts
                   OR occ.generation<>f.new_generation OR occ.override_offer IS DISTINCT FROM o.id))
       THEN RAISE EXCEPTION 'override not realized' USING ERRCODE='P2103'; END IF;
       verdict:=response.status;
     EXCEPTION WHEN SQLSTATE 'P2103' THEN
       verdict:='stale';
     END;
   END IF;
 END IF;

 IF verdict IN ('stale','expired') AND o.state='offered' THEN
   UPDATE beta.override_offer SET state=verdict,operation=op WHERE id=o.id;
   UPDATE beta.proposal SET state='expired' WHERE id=r.id AND state='pending';
 END IF;
 INSERT INTO beta.journal_operation VALUES(op,verdict);
 IF verdict IN ('active','replaced') THEN
   RETURN QUERY SELECT response.status,response.method,response.ticket,response.title,response.day,response.tod,
     response.duration_minutes;
   RETURN;
 END IF;
 m:=CASE WHEN o.state='offered' THEN 'editMessageText' ELSE 'answerCallbackQuery' END;
 INSERT INTO beta.ui_call(epoch,proposal,method) VALUES(ep,r.id,m) ON CONFLICT DO NOTHING RETURNING id INTO t;
 RETURN QUERY SELECT verdict,m,t,r.title,r.starts,r.at_time,r.duration_minutes;
END $$;

-- Replay of an already committed override outcome. STABLE: it cannot write. It returns the STORED marker outcome and only when
-- the exact attested operation, epoch, decision, receipt (preview call, chat, message, offer id, digest) and origin all match.
-- The intent is found by its binding (receipt), not by offer.operation, so an offer closed by recover_override_intent (e0034_07,
-- which cannot set operation on an already terminal offer) replays its recovery marker too.
-- It never consults the rule's live state, so a later pause/cancel changes nothing. The ONE replay model for overrides.
-- LOCK ORDER: read-only, no lock, no xid; it must never block behind or wake a writer.
CREATE FUNCTION beta.journal_replay_override(actor bigint,bot_id bigint,offer_arg uuid,origin bigint,accept boolean)
RETURNS TABLE(status text,method text,ticket uuid,title text,day date,tod time,duration_minutes integer)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 SELECT a.epoch INTO ep FROM beta.authority a WHERE a.recipient=actor AND a.bot=bot_id AND a.enabled;
 IF ep IS NULL OR accept IS NOT TRUE THEN RETURN; END IF;
 RETURN QUERY SELECT m.outcome,'answerCallbackQuery'::text,NULL::uuid,r.title,r.starts,r.at_time,r.duration_minutes
 FROM beta.override_offer o JOIN beta.proposal r ON r.id=o.proposal JOIN beta.ui_call c ON c.id=o.preview_call
 JOIN beta.journal_intent j ON j.epoch=o.epoch AND j.event='approval_consumption'
   AND j.binding_text::jsonb=beta.override_binding_for(o,r,c)
 JOIN beta.journal_operation m ON m.operation=j.operation
 WHERE o.id=offer_arg AND o.epoch=ep AND o.state<>'offered'
 AND c.method='sendMessage' AND c.state='received' AND c.chat=actor AND c.message=origin
 ORDER BY (j.operation IS NOT DISTINCT FROM o.operation) DESC,j.operation LIMIT 1;
END $$;

-- Supersedes 0025. Exact ordinary replay reads the immutable journal marker without invoking a writer.
CREATE OR REPLACE FUNCTION beta.journal_replay_decision(actor bigint,bot_id bigint,p uuid,origin bigint,accept boolean)
RETURNS TABLE(status text,method text,ticket uuid,title text,day date,tod time,duration_minutes integer)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 RETURN QUERY SELECT CASE WHEN m.outcome IN ('withheld','orphaned') THEN 'expired' ELSE m.outcome END,
   'answerCallbackQuery'::text,NULL::uuid,r.title,r.starts,r.at_time,r.duration_minutes
 FROM beta.authority a JOIN beta.proposal r ON r.epoch=a.epoch
 JOIN beta.ui_call c ON c.proposal=r.id AND c.epoch=r.epoch
 JOIN beta.journal_intent j ON j.epoch=r.epoch JOIN beta.journal_operation m USING(operation)
 WHERE a.enabled AND a.recipient=actor AND a.bot=bot_id AND r.id=p AND accept IS NOT NULL
 AND j.event='approval_consumption' AND j.binding_text::jsonb->'object'->>'proposal_id'=r.id::text
 AND j.binding_text::jsonb->'object'->>'decision'=CASE WHEN accept THEN 'accept' ELSE 'reject' END
 AND j.binding_text::jsonb->'evidence'->>'request_id'=r.request_id::text
 AND c.method='sendMessage' AND c.state='received' AND c.chat=actor AND c.message=origin
 AND j.binding_text::jsonb->'evidence'->>'receipt_sha256'=encode(
   sha256(convert_to(concat_ws(':','preview-v1',c.id,c.chat,c.message),'UTF8')),'hex')
 ORDER BY j.operation LIMIT 1;
END $$;
COMMIT;
