-- EXPERIMENTAL, NON-AUTHORITATIVE, NOT EXECUTED. Never place this file in database/personal/.
-- e0034 part 2 of 2: journal-bound conflict override decision, stale handling, retry and replay (Blocker 1).
-- Apply AFTER database/personal/0001..0033 and e0034_journal_override_objects.sql.
--
-- SUPERSEDES (CREATE OR REPLACE on top of the authoritative history; the historical file is not edited):
--   * beta.journal_replay_decision(bigint,bigint,uuid,bigint,boolean)  <- database/personal/0025_journal_callback_replay.sql:14-32
--       Same signature, same result shape, same write behaviour for historical operations. Only change: the stored
--       binding's decision must equal the replayed decision (0025 ignored it, so accept=false replayed an accept).
-- NEW functions (nothing else is replaced; these historical functions are deliberately UNCHANGED and are the
-- compatibility baseline): beta.journal_decide (0019:132), beta.journal_approval_binding (0019:116),
-- beta.ui_decide (0012:248), beta.ui_decide_v2 (0011:233), beta.require_journal_intent (0032:44),
-- beta.attest_journal_intent / beta.journal_operation_outcome (0019:31-47), beta.decide / project / materialize_candidate.
--
-- JOURNAL SHAPE (requirement f): an override approval is an ordinary 'approval_consumption' intent with decision 'accept',
-- object {proposal_id,revision,decision} and evidence {request_id,receipt_sha256} -- exactly the key set the unchanged
-- reader accepts (dincharya/authority_journal.py:212-217) and dedupes on ("approval",(proposal,revision)) and
-- ("request",id) (:552-558). The offer identity and the disclosed conflict digest enter ONLY through receipt_sha256:
--   sha256('override-v1:'||preview_call:chat:message:offer_id:offer_digest)
-- so no historical reader or recovery tool needs a change. A retry is a NEW proposal with a NEW request id, hence a new
-- (proposal,revision) and ("request") key; the burned keys of the stale attempt are never reused.
--
-- Custom SQLSTATE: P2101 disclosure over the reviewable cap; P2102 conflict set changed while offering; P2103 internal
-- (override not realized, rolled back); P2104 fresh request identity required; P2105 proposal not offerable;
-- P2106 an approval intent is already journaled for the proposal; P2107 offer already re-previewed under another
-- request; P2108 offer is not terminal for retry; 25000 not READ COMMITTED; 42501 fenced / unattested / foreign.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
SET LOCAL ROLE personal_executor;

-- Read-only conflict enumeration for a civil series. Candidate expression is copied from project_candidates
-- (0011:150-166); partners are every ENABLED occurrence of any other rule under exactly the two SQL predicates:
-- identical start, or both durations with overlapping [). VOLATILE on purpose: each statement takes a fresh snapshot
-- after the advisory lock under READ COMMITTED.
CREATE FUNCTION beta.override_plan(prop beta.proposal)
RETURNS TABLE(ord integer,new_starts timestamptz,new_ends timestamptz,partner_occurrence bigint,partner_rule uuid,
 partner_revision integer,partner_starts timestamptz,partner_ends timestamptz)
LANGUAGE sql SET search_path=pg_catalog,pg_temp AS $$
 WITH cand AS (
  SELECT (d::date+prop.at_time) AT TIME ZONE 'Asia/Kolkata' AS starts
  FROM generate_series(greatest(prop.starts,(now() AT TIME ZONE 'Asia/Kolkata')::date)::timestamp,
    ((now() AT TIME ZONE 'Asia/Kolkata')::date+400)::timestamp,interval '1 day') d
  WHERE (d::date+prop.at_time) AT TIME ZONE 'Asia/Kolkata'>now()
    AND (prop.frequency='daily' OR d::date=prop.starts
      OR (prop.frequency='weekly' AND (d::date-prop.starts)%7=0)
      OR (prop.frequency='yearly' AND to_char(d,'MM-DD')=to_char(prop.starts,'MM-DD')))
 ), span AS (
  SELECT c.starts,c.starts+prop.duration_minutes*interval '1 minute' AS ends FROM cand c
 )
 SELECT (row_number() OVER (ORDER BY s.starts,o.id))::integer,s.starts,s.ends,o.id,o.rule,q.revision,o.starts,o.ends
 FROM span s
 JOIN beta.occurrence o ON o.enabled AND o.rule<>prop.id
  AND (o.starts=s.starts OR (s.ends IS NOT NULL AND o.ends IS NOT NULL
       AND tstzrange(o.starts,o.ends,'[)') && tstzrange(s.starts,s.ends,'[)')))
 JOIN beta.proposal q ON q.id=o.rule
 ORDER BY 1
$$;

-- Canonical digest of what the owner is shown: the request, every candidate, and every partner row identity
-- (row id, rule, rule revision, times). A partner replaced by another rule at the same time has a new row id => new digest.
CREATE FUNCTION beta.override_digest(prop beta.proposal) RETURNS text
LANGUAGE sql SET search_path=pg_catalog,pg_temp AS $$
 SELECT encode(sha256(convert_to(concat_ws('|','override-v1',prop.id,prop.revision,prop.epoch,prop.frequency,
  to_char(prop.starts,'YYYY-MM-DD'),to_char(prop.at_time,'HH24:MI:SS'),coalesce(prop.duration_minutes::text,'-'),
  array_to_string(prop.offsets,','),
  coalesce((SELECT b.revision::text FROM beta.proposal_preference b WHERE b.proposal=prop.id),'-'),
  coalesce((SELECT string_agg(concat_ws(':',x.ord,extract(epoch FROM x.new_starts),
     coalesce(extract(epoch FROM x.new_ends)::text,'-'),x.partner_occurrence,x.partner_rule,x.partner_revision,
     extract(epoch FROM x.partner_starts),coalesce(extract(epoch FROM x.partner_ends)::text,'-')),';' ORDER BY x.ord)
   FROM beta.override_plan(prop) x),'')),'UTF8')),'hex')
$$;

-- Journal binding for an override approval. Uses the STORED revision and digest, never live values, so it stays
-- reproducible after the rule is paused, cancelled or its revision bumped (replay depends on this).
CREATE FUNCTION beta.override_binding_for(o beta.override_offer,r beta.proposal,c beta.ui_call) RETURNS jsonb
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT jsonb_build_object('object',jsonb_build_object('proposal_id',r.id,'revision',o.proposal_revision,'decision','accept'),
  'evidence',jsonb_build_object('request_id',r.request_id,'receipt_sha256',
    encode(sha256(convert_to(concat_ws(':','override-v1',c.id,c.chat,c.message,o.id,o.digest),'UTF8')),'hex')))
$$;

-- Offer creation. Returns no row when the series has no conflict (plain confirmation applies). Idempotent while the
-- open offer still matches the live conflict set; otherwise the open offer is retired and a NEW offer identity is made.
CREATE FUNCTION beta.offer_override(actor bigint,bot_id bigint,p uuid)
RETURNS TABLE(out_offer uuid,out_pairs integer,out_digest text,out_expires timestamptz)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; r beta.proposal; c beta.ui_call; o beta.override_offer; n integer; d text; fresh uuid; copied integer;
 had_open boolean;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO r FROM beta.proposal x WHERE x.id=p AND x.epoch=ep FOR UPDATE;
 IF NOT FOUND OR r.state<>'pending' OR r.expires<=clock_timestamp()
 OR (r.starts+r.at_time) AT TIME ZONE 'Asia/Kolkata'<=clock_timestamp()
 OR EXISTS(SELECT FROM beta.ui_change x WHERE x.proposal=p)
 OR EXISTS(SELECT FROM beta.lunar_generic_rule x WHERE x.rule=p)
 OR EXISTS(SELECT FROM beta.lunar_schedule x WHERE x.rule=p)
 OR EXISTS(SELECT FROM beta.monthly_dashami_rule x WHERE x.rule=p)
 OR EXISTS(SELECT FROM beta.lunar_rule_member x WHERE x.rule=p)
 THEN RAISE EXCEPTION 'override offer unavailable' USING ERRCODE='P2105'; END IF;
 SELECT * INTO c FROM beta.ui_call x WHERE x.proposal=p AND x.method='sendMessage' AND x.epoch=ep;
 IF NOT FOUND THEN RAISE EXCEPTION 'override offer requires a reserved preview' USING ERRCODE='P2105'; END IF;
 SELECT count(*) INTO n FROM beta.override_plan(r);
 IF n=0 THEN RETURN; END IF;
 IF n>50 THEN RAISE EXCEPTION 'override disclosure exceeds the reviewable limit' USING ERRCODE='P2101'; END IF;
 d:=beta.override_digest(r);
 SELECT * INTO o FROM beta.override_offer x WHERE x.proposal=p AND x.state='offered' FOR UPDATE;
 had_open:=FOUND;
 IF had_open AND o.digest=d AND o.proposal_revision=r.revision AND o.expires>clock_timestamp() THEN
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
 INSERT INTO beta.override_offer(epoch,proposal,proposal_revision,preview_call,digest,pair_count,expires)
 VALUES(ep,p,r.revision,c.id,d,n,r.expires) RETURNING id INTO fresh;
 INSERT INTO beta.override_pair(offer,ord,new_rule,new_starts,new_ends,partner_occurrence,partner_rule,partner_revision,
   partner_starts,partner_ends)
 SELECT fresh,x.ord,r.id,x.new_starts,x.new_ends,x.partner_occurrence,x.partner_rule,x.partner_revision,
   x.partner_starts,x.partner_ends FROM beta.override_plan(r) x;
 GET DIAGNOSTICS copied=ROW_COUNT;
 IF copied<>n THEN RAISE EXCEPTION 'conflict set changed while offering' USING ERRCODE='P2102'; END IF;
 RETURN QUERY SELECT fresh,n,d,r.expires;
END $$;

-- Retry after an offer became stale or expired. Creates a NEW proposal (new request id, new preview reservation) and a
-- NEW offer over the CURRENT conflict set; out_offer is NULL when no conflict remains (plain confirmation then applies).
-- Idempotent for the same new request id; a different request id for an already re-previewed offer is refused.
CREATE FUNCTION beta.reoffer_override(actor bigint,bot_id bigint,stale_offer uuid,new_req bigint)
RETURNS TABLE(out_proposal uuid,out_ticket uuid,out_offer uuid,out_pairs integer,out_digest text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; o beta.override_offer; q beta.proposal; np uuid; t uuid;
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
   SELECT d.proposal,d.ticket INTO STRICT np,t
   FROM beta.reserve_duration_draft(actor,bot_id,new_req,q.title,q.frequency,q.starts,q.at_time,q.offsets,
        q.duration_minutes,false) d;
   INSERT INTO beta.override_retry VALUES(stale_offer,np);
 END IF;
 RETURN QUERY SELECT np,t,f.out_offer,f.out_pairs,f.out_digest
 FROM (SELECT 1) s LEFT JOIN beta.offer_override(actor,bot_id,np) f ON true;
END $$;

-- Binding the gateway attests BEFORE the decision. Only an open offer with a received preview matching the origin.
CREATE FUNCTION beta.journal_override_binding(actor bigint,bot_id bigint,offer_arg uuid,origin bigint)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; o beta.override_offer; r beta.proposal; c beta.ui_call;
BEGIN
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO STRICT o FROM beta.override_offer x WHERE x.id=offer_arg AND x.epoch=ep AND x.state='offered';
 SELECT * INTO STRICT r FROM beta.proposal x WHERE x.id=o.proposal AND x.epoch=ep AND x.state='pending';
 SELECT * INTO STRICT c FROM beta.ui_call x WHERE x.id=o.preview_call AND x.method='sendMessage'
  AND x.state='received' AND x.chat=actor AND x.message=origin;
 RETURN beta.override_binding_for(o,r,c);
END $$;

-- The decision. Every non-raising path writes exactly one journal marker, so an attested intent never strands:
--   active    exact offer, exact conflict digest: occurrences+slots created once, stamped to this offer.
--   stale     conflict set differs from what was offered (grown, shrunk, or a partner replaced by another row): NO
--             occurrence, NO slot, NO partner change; offer terminal for this offer only; proposal expired.
--   expired   offer/proposal expired, no longer pending, or revision changed: same no-mutation effect.
--   duplicate the offer was already terminal (second attested operation): no-mutation marker only.
-- Anything unexpected RAISEs, rolling everything back; the unresolved intent is then an explicit operator item.
CREATE FUNCTION beta.journal_decide_override(op uuid,actor bigint,bot_id bigint,offer_arg uuid,origin bigint)
RETURNS TABLE(status text,method text,ticket uuid,title text,day date,tod time,duration_minutes integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; pid uuid; o beta.override_offer; r beta.proposal; c beta.ui_call; response record;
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
 PERFORM beta.require_journal_intent(op,'approval_consumption',beta.override_binding_for(o,r,c));

 IF o.state<>'offered' THEN
   verdict:=CASE WHEN o.operation IS NOT NULL THEN 'duplicate' ELSE o.state END;
 ELSIF o.expires<=clock_timestamp() OR r.state<>'pending' OR r.revision<>o.proposal_revision
    OR r.expires<=clock_timestamp() OR (r.starts+r.at_time) AT TIME ZONE 'Asia/Kolkata'<=clock_timestamp() THEN
   verdict:='expired';
 ELSIF beta.override_digest(r)<>o.digest THEN
   verdict:='stale';
 ELSE
   BEGIN
     UPDATE beta.override_offer SET state='consumed',operation=op,consumed_xid=pg_current_xact_id() WHERE id=o.id;
     SELECT * INTO STRICT response FROM beta.ui_decide_v2(actor,bot_id,r.id,origin,true);
     IF response.status<>'active' THEN RAISE EXCEPTION 'override not applied' USING ERRCODE='P2103'; END IF;
     UPDATE beta.override_pair f SET new_occurrence=occ.id FROM beta.occurrence occ
      WHERE f.offer=o.id AND occ.rule=r.id AND occ.starts=f.new_starts;
     IF EXISTS(SELECT FROM beta.override_pair f WHERE f.offer=o.id AND f.new_occurrence IS NULL)
     OR (SELECT count(*) FROM beta.occurrence occ WHERE occ.rule=r.id AND occ.override_offer=o.id)
        <>(SELECT count(DISTINCT f.new_starts) FROM beta.override_pair f WHERE f.offer=o.id)
     OR EXISTS(SELECT FROM beta.occurrence occ WHERE occ.rule=r.id AND occ.override_offer IS NOT NULL
               AND occ.override_offer<>o.id)
     THEN RAISE EXCEPTION 'override not realized' USING ERRCODE='P2103'; END IF;
     verdict:='active';
   EXCEPTION WHEN SQLSTATE 'P2103' THEN
     verdict:='stale';
   END;
 END IF;

 IF verdict IN ('stale','expired') AND o.state='offered' THEN
   UPDATE beta.override_offer SET state=verdict,operation=op WHERE id=o.id;
   UPDATE beta.proposal SET state='expired' WHERE id=r.id AND state='pending';
 END IF;
 INSERT INTO beta.journal_operation VALUES(op,verdict);
 IF verdict='active' THEN
   RETURN QUERY SELECT response.status,response.method,response.ticket,response.title,response.day,response.tod,
     response.duration_minutes;
   RETURN;
 END IF;
 m:=CASE WHEN o.state='offered' THEN 'editMessageText' ELSE 'answerCallbackQuery' END;
 INSERT INTO beta.ui_call(epoch,proposal,method) VALUES(ep,r.id,m) ON CONFLICT DO NOTHING RETURNING id INTO t;
 RETURN QUERY SELECT verdict,m,t,r.title,r.starts,r.at_time,r.duration_minutes;
END $$;

-- Replay of an already committed override outcome. STABLE: it cannot write. It returns the STORED marker outcome and
-- only when the exact attested operation, epoch, decision, receipt (preview call, chat, message, offer id, digest)
-- and origin all match. It never consults the rule's live state, so a later pause/cancel changes nothing.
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
 JOIN beta.journal_intent j ON j.operation=o.operation JOIN beta.journal_operation m ON m.operation=j.operation
 WHERE o.id=offer_arg AND o.epoch=ep AND o.state<>'offered'
 AND j.event='approval_consumption' AND j.epoch=ep
 AND c.method='sendMessage' AND c.state='received' AND c.chat=actor AND c.message=origin
 AND j.binding_text::jsonb=beta.override_binding_for(o,r,c);
END $$;

-- Historical replay, unchanged except that the stored decision must equal the replayed decision.
CREATE OR REPLACE FUNCTION beta.journal_replay_decision(actor bigint,bot_id bigint,p uuid,origin bigint,accept boolean)
RETURNS TABLE(status text,method text,ticket uuid,title text,day date,tod time,duration_minutes integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 IF NOT EXISTS(SELECT FROM beta.proposal r JOIN beta.ui_call c ON c.proposal=r.id AND c.epoch=r.epoch
 JOIN beta.journal_intent j ON j.epoch=r.epoch JOIN beta.journal_operation m USING(operation)
 WHERE r.id=p AND r.epoch=ep AND r.state<>'pending' AND accept IS NOT NULL
 AND j.event='approval_consumption' AND j.binding_text::jsonb->'object'->>'proposal_id'=r.id::text
 AND j.binding_text::jsonb->'object'->>'decision'=CASE WHEN accept THEN 'accept' ELSE 'reject' END
 AND c.method='sendMessage' AND c.state='received' AND c.chat=actor AND c.message=origin
 AND j.binding_text::jsonb->'evidence'->>'receipt_sha256'=encode(sha256(
   convert_to(concat_ws(':','preview-v1',c.id,c.chat,c.message),'UTF8')),'hex'))
 THEN RETURN; END IF;
 RETURN QUERY SELECT * FROM beta.ui_decide_v2(actor,bot_id,p,origin,accept);
END $$;

REVOKE ALL ON FUNCTION beta.override_plan(beta.proposal),beta.override_digest(beta.proposal),
 beta.override_binding_for(beta.override_offer,beta.proposal,beta.ui_call),
 beta.offer_override(bigint,bigint,uuid),beta.reoffer_override(bigint,bigint,uuid,bigint),
 beta.journal_override_binding(bigint,bigint,uuid,bigint),
 beta.journal_decide_override(uuid,bigint,bigint,uuid,bigint),
 beta.journal_replay_override(bigint,bigint,uuid,bigint,boolean) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.offer_override(bigint,bigint,uuid),beta.reoffer_override(bigint,bigint,uuid,bigint),
 beta.journal_override_binding(bigint,bigint,uuid,bigint),
 beta.journal_decide_override(uuid,bigint,bigint,uuid,bigint),
 beta.journal_replay_override(bigint,bigint,uuid,bigint,boolean) TO personal_gateway;
COMMIT;
