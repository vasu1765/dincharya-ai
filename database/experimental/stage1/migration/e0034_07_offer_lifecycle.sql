-- EXPERIMENTAL / NON-AUTHORITATIVE / NOT EXECUTED. Never place in database/personal/. No PostgreSQL parser has run on this file.
-- e0034 migration sequence, file 07 of 09: the offer lifecycle API the gateway and the archive harness depend on, and the intent
-- state machine of the override path.
-- Apply AFTER e0034_06_lock_order.sql.
--
-- NEW objects only (nothing historical is superseded here; nothing in this file is defined elsewhere in the sequence):
--   beta.ui_conflicts_v1 / beta.ui_conflicts_count_v1   disclosure retrieval (no LIMIT, full titles), read-only
--   beta.record_inspection                              inspection evidence for one page of an open offer
--   beta.cancel_offer                                   owner declines THIS offer (terminal for this offer only)
--   beta.override_intent_state (view)                   DERIVED state machine of every override approval intent
--   beta.recover_override_intent                        closes an orphaned intent with a marker; never discards the intent
-- Contract text: contract/CONTRACT.md (signatures), contract/JOURNAL_RECOVERY.md (state machine, crash boundaries).
--
-- INTENT STATE MACHINE (derived from rows; there is no separate state column that could diverge from the journal):
--   (intent attested, no marker)  state 'attested'   the offer is open and the proposal is still the pending, unexpired revision that
--                                                    was offered: the decision may still run (replay) -- ONE predicate, shared with
--                                                    recover_override_intent, so the view and the recovery never disagree;
--                                 state 'orphaned'   the offer is no longer decidable (expired, retired, cancelled) and nothing
--                                                    closed the intent;
--                                 state 'fenced'     the intent belongs to an earlier authority epoch (restore): inert, never closed
--                                                    here (the unchanged reader refuses non-current-epoch operations);
--   (marker written)              'applied' (marker 'active') | 'stale' | 'expired' | 'duplicate' | 'cancelled' (by
--                                 journal_decide_override) | 'recovered' (marker 'orphaned', by recover_override_intent).
-- Transitions: attested -> applied|stale|expired|duplicate|cancelled (journal_decide_override, one transaction with its marker);
--              attested -> orphaned (the offer's lifetime ends: time passes, cancel_offer, a retiring decision for another operation);
--              orphaned -> recovered (recover_override_intent). Every marker is final (journal_operation is immutable).
-- A stale or expired offer is terminal for that offer only: the proposal expires and reoffer_override (e0034_04) opens a NEW
-- proposal, request identity and offer over the CURRENT conflict set (the fresh-review path). A cancelled offer on a still-pending
-- proposal is replaced by a fresh offer_override. Recovery never applies a decision: no schedule row is written by this file.
--
-- ERROR STATES: P2105 not offerable/unknown offer; P2109 an approval intent is pending for the offer (cancel refused: close it with
-- recover_override_intent); P2110 the intent is not an override intent; P2111 the intent is still decidable (replay it instead);
-- 22023 invalid argument; 42501 fenced or foreign.
--
-- LOCK ORDER (mutating functions here): owned() check, pg_advisory_xact_lock(18890421), THEN authority share (ui_owner), then
-- proposal FOR UPDATE, then offer FOR UPDATE, then writes. Read-only functions take no advisory lock (ui_conflicts_v1 reads
-- under a fresh READ COMMITTED snapshot per statement; the offer, created under the lock, is the authority).
-- PRIVILEGES: SECURITY DEFINER with pinned search_path where the caller needs to write; EXECUTE to personal_gateway for the five
-- API functions only (e0034_09); the view and nothing else here has no grantee.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
 IF to_regprocedure('beta.override_offer_for_intent(uuid)') IS NULL
    OR to_regprocedure('beta.override_snapshot(beta.proposal)') IS NULL
    OR to_regprocedure('beta.decide(bigint,uuid,boolean)') IS NULL
 THEN RAISE EXCEPTION 'e0034_04 and e0034_06 must be applied first'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

-- DISCLOSURE: every pair the offer would freeze for ONE proposed occurrence span, in the shape of
-- dincharya/conflict_disclosure_receipt.py (SQL_CONFLICTS, nine columns, in this order). NO LIMIT, FULL titles.
-- It is recomputed LIVE by the SAME derivation (override_snapshot -> civil_enumerate -> override_pairs_of) that built the offer and
-- the digest (it is not read back from the frozen override_pair rows). If a conflict appears after the offer, the disclosure shows it
-- and the approval fails closed as 'stale' at consume time. The disclosed set, the offered set and the enforced set use one derivation; it intentionally does NOT use the looser agenda filter
-- (state active, current epoch, point-in-duration) that the gateway docstring suggests, because a row that SQL would block must be
-- disclosed (non-active and other-epoch rows count, 0001:48 / 0011:15) and a point strictly inside a duration is not a conflict.
--   proposed_start/_end   local-instant of the candidate (end = start for a point activity)
--   existing_id           the REAL occurrence id as text (the pair's partner identity)
--   existing_revision     the partner rule's revision at disclosure time
--   existing_title        the partner rule's COMPLETE title
--   existing_start/_end   the partner occurrence (end = start for a point row); duration = end - start
--   existing_offsets / proposed_offsets   the reminder minutes of the partner rule / of the proposal
-- Span rule: a pair belongs to the span when proposed_start >= span_start and (proposed_start < span_end or proposed_start =
-- span_start), so back-to-back spans never duplicate a pair. Raises P2105 (never returns zero rows) when the proposal is not
-- offerable, not the owner's, or its revision differs: an empty result always means "no conflict".
-- LOCK ORDER: advisory lock first, then authority share via ui_owner. No proposal, occurrence or slot row locks.
CREATE FUNCTION beta.ui_conflicts_v1(actor bigint,bot_id bigint,proposal_arg uuid,revision_arg integer,
 span_start timestamptz,span_end timestamptz)
RETURNS TABLE(proposed_start timestamptz,proposed_end timestamptz,existing_id text,existing_revision integer,
 existing_title text,existing_start timestamptz,existing_end timestamptz,existing_offsets integer[],proposed_offsets integer[])
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; r beta.proposal; s record;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 IF current_setting('transaction_isolation')<>'read committed'
 THEN RAISE EXCEPTION 'override disclosure requires READ COMMITTED' USING ERRCODE='25000'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 IF span_start IS NULL OR span_end IS NULL OR span_end<span_start
 THEN RAISE EXCEPTION 'invalid disclosure span' USING ERRCODE='22023'; END IF;
 SELECT * INTO r FROM beta.proposal x WHERE x.id=proposal_arg AND x.epoch=ep;
 IF NOT FOUND OR r.revision IS DISTINCT FROM revision_arg OR NOT beta.override_offerable(r)
 THEN RAISE EXCEPTION 'override disclosure unavailable' USING ERRCODE='P2105'; END IF;
 SELECT * INTO s FROM beta.override_snapshot(r);
 RETURN QUERY SELECT x.new_starts,coalesce(x.new_ends,x.new_starts),x.partner_occurrence::text,x.partner_revision,q.title,
   x.partner_starts,coalesce(x.partner_ends,x.partner_starts),x.partner_offsets,x.new_offsets
 FROM unnest(s.pairs) AS x JOIN beta.proposal q ON q.id=x.partner_rule
 WHERE x.new_starts>=span_start AND (x.new_starts<span_end OR x.new_starts=span_start)
 ORDER BY x.new_starts,x.partner_occurrence;
END $$;

-- The declared count for the same span (the gateway's optional count_conflicts hook, SQL half).
-- LOCK ORDER: read-only, as ui_conflicts_v1 (invoker SQL wrapper; the callee checks gateway ownership).
CREATE FUNCTION beta.ui_conflicts_count_v1(actor bigint,bot_id bigint,proposal_arg uuid,revision_arg integer,
 span_start timestamptz,span_end timestamptz) RETURNS integer
LANGUAGE sql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
 SELECT count(*)::integer FROM beta.ui_conflicts_v1(actor,bot_id,proposal_arg,revision_arg,span_start,span_end)
$$;

-- Read every frozen pair and verify the current title against the disclosed title hash.
-- The gateway can recompute the pair and offer digests before it sends any disclosure.
CREATE FUNCTION beta.ui_override_disclosure(actor bigint,bot_id bigint,offer_arg uuid)
RETURNS TABLE(pair_count integer,request_digest text,plan_digest text,offer_digest text,
 ordinal integer,proposal uuid,new_start timestamptz,new_end timestamptz,new_duration integer,new_offsets integer[],
 partner_occurrence bigint,partner_generation integer,partner_rule uuid,partner_revision integer,partner_title text,
 partner_start timestamptz,partner_end timestamptz,partner_duration integer,partner_offsets integer[])
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE o beta.override_offer; ep uuid;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO o FROM beta.override_offer x
 WHERE x.id=offer_arg AND x.epoch=ep AND x.state='offered' AND x.expires>clock_timestamp();
 IF NOT FOUND THEN RAISE EXCEPTION 'override disclosure unavailable' USING ERRCODE='P2105'; END IF;
 RETURN QUERY SELECT o.pair_count,o.request_digest,o.plan_digest,o.digest,f.ord,o.proposal,f.new_starts,f.new_ends,
    f.new_duration_minutes,f.new_offsets,f.partner_occurrence,f.partner_generation,f.partner_rule,f.partner_revision,q.title,
    f.partner_starts,f.partner_ends,f.partner_duration_minutes,f.partner_offsets
 FROM beta.override_pair f JOIN beta.proposal q ON q.id=f.partner_rule
 WHERE f.offer=o.id AND encode(sha256(convert_to(q.title,'UTF8')),'hex')=f.partner_title_sha
 ORDER BY f.ord;
 IF NOT FOUND THEN RAISE EXCEPTION 'override disclosure no longer available' USING ERRCODE='P2105'; END IF;
END $$;

-- Read versioned disclosure receipts through the existing owned gateway authority.
CREATE FUNCTION beta.ui_override_delivery(actor bigint,bot_id bigint,offer_arg uuid)
RETURNS TABLE(version bigint,state jsonb,offer_state text,preview_call uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 ep:=beta.ui_owner(actor,bot_id);
 RETURN QUERY SELECT d.version,d.state,o.state,o.preview_call FROM beta.override_offer o
 JOIN beta.override_disclosure_delivery d ON d.offer=o.id
 WHERE o.id=offer_arg AND o.epoch=ep;
END $$;

-- CAS and (only for the final page) the existing preview receipt are one transaction.
-- This wrapper never accepts a receipt on a stale offer, foreign target or different epoch.
CREATE FUNCTION beta.ui_save_override_delivery(actor bigint,bot_id bigint,offer_arg uuid,
 expected_version bigint,delivery_state jsonb,final_message bigint DEFAULT NULL) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; o beta.override_offer; c beta.ui_call; new_version bigint;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO o FROM beta.override_offer x WHERE x.id=offer_arg AND x.epoch=ep AND x.state='offered'
  AND x.expires>clock_timestamp();
 IF NOT FOUND OR expected_version IS NULL OR expected_version<0
   OR delivery_state->>'offer_id' IS DISTINCT FROM o.id::text
   OR delivery_state->>'epoch' IS DISTINCT FROM o.epoch::text
   OR delivery_state->>'proposal_id' IS DISTINCT FROM o.proposal::text
   OR delivery_state->>'proposal_revision' IS DISTINCT FROM o.proposal_revision::text
   OR delivery_state->>'conflict_count' IS DISTINCT FROM o.pair_count::text
   OR delivery_state->>'digest' IS DISTINCT FROM o.digest
   OR delivery_state->>'owner_id' IS DISTINCT FROM actor::text
   OR delivery_state->>'bot_id' IS DISTINCT FROM bot_id::text
   OR delivery_state->>'origin' IS DISTINCT FROM 'chat:'||actor::text
   OR (delivery_state->>'expires_at')::timestamptz IS DISTINCT FROM o.expires
 THEN RAISE EXCEPTION 'override delivery identity mismatch' USING ERRCODE='42501'; END IF;
 IF expected_version=0 THEN
   INSERT INTO beta.override_disclosure_delivery(offer,version,state) VALUES(offer_arg,1,delivery_state)
    ON CONFLICT DO NOTHING RETURNING version INTO new_version;
 ELSE
   UPDATE beta.override_disclosure_delivery d SET version=d.version+1,state=delivery_state
    WHERE d.offer=offer_arg AND d.version=expected_version RETURNING d.version INTO new_version;
 END IF;
 IF new_version IS NULL THEN RETURN false; END IF;
 IF final_message IS NOT NULL THEN
   IF final_message<=0 OR delivery_state->'page_message_ids'->>(delivery_state->>'page_count')
       IS DISTINCT FROM final_message::text
   THEN RAISE EXCEPTION 'invalid final disclosure receipt' USING ERRCODE='42501'; END IF;
   SELECT * INTO STRICT c FROM beta.ui_call WHERE id=o.preview_call AND proposal=o.proposal AND epoch=ep;
   IF ((c.state='received' AND c.chat=actor AND c.message=final_message)
       OR (c.state='reserved' AND beta.ui_finish(actor,bot_id,c.id,true,final_message))) IS NOT TRUE
   THEN RAISE EXCEPTION 'final disclosure receipt disagrees with the preview' USING ERRCODE='42501'; END IF;
 END IF;
 RETURN true;
END $$;

-- Runtime approvals require acknowledgement of every final send attempt, the exact final
-- message and persisted inspection for any page whose title was shortened.
CREATE FUNCTION beta.override_delivery_ready(offer_arg uuid,origin bigint) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT EXISTS(
   SELECT FROM beta.override_disclosure_delivery d WHERE d.offer=offer_arg
     AND (d.state->>'page_count')::integer BETWEEN 1 AND 50
     AND d.state->'page_message_ids'->>(d.state->>'page_count')=origin::text
     AND NOT EXISTS(SELECT FROM generate_series(1,(d.state->>'page_count')::integer) n(page)
       WHERE coalesce((d.state->'page_message_ids'->>n.page::text)::bigint,0)<=0
          OR coalesce((d.state->'page_attempts'->>n.page::text)::integer,0)<=0
          OR d.state->'page_ack_attempts'->>n.page::text IS DISTINCT FROM d.state->'page_attempts'->>n.page::text)
     AND NOT EXISTS(SELECT FROM jsonb_array_elements_text(d.state->'truncated_pages') a(page)
       WHERE NOT EXISTS(SELECT FROM beta.override_inspection i WHERE i.offer=offer_arg AND i.page=a.page::integer))
 )
$$;

-- Inspection evidence. Idempotent. Raises P2105 unless the offer is the owner's, open and unexpired (so "recorded" is never
-- claimed for an offer that can no longer be approved). The database stores the evidence; whether an approval requires it is a
-- gateway rule (page sizes and truncation are gateway-defined) and is recorded in contract/CONTRACT.md as not DB-enforced.
-- LOCK ORDER: owned(), advisory, authority share (ui_owner), offer read, insert (the FK takes a key-share lock on the offer row).
CREATE FUNCTION beta.record_inspection(actor bigint,bot_id bigint,offer_arg uuid,page_arg integer) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; o beta.override_offer;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 IF page_arg IS NULL OR page_arg NOT BETWEEN 1 AND 50
 THEN RAISE EXCEPTION 'invalid inspection page' USING ERRCODE='22023'; END IF;
 SELECT * INTO o FROM beta.override_offer x WHERE x.id=offer_arg AND x.epoch=ep;
 IF NOT FOUND OR o.state<>'offered' OR o.expires<=clock_timestamp()
 THEN RAISE EXCEPTION 'override offer unavailable' USING ERRCODE='P2105'; END IF;
 INSERT INTO beta.override_inspection(offer,page) VALUES(offer_arg,page_arg) ON CONFLICT DO NOTHING;
 RETURN true;
END $$;

-- Owner declines this offer. Returns true when the offer is (now or already) cancelled, false when it is already terminal for
-- another reason (consumed, stale, expired: nothing to cancel). The proposal is NOT changed: the owner may be offered again
-- (offer_override) or cancel the proposal through the ordinary path. An attested approval intent that has no marker is never
-- discarded by a cancel: P2109, close it with recover_override_intent first.
-- LOCK ORDER: owned(), advisory, authority share, proposal FOR UPDATE, offer FOR UPDATE, update.
CREATE FUNCTION beta.cancel_offer(actor bigint,bot_id bigint,offer_arg uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; pid uuid; o beta.override_offer;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT x.proposal INTO pid FROM beta.override_offer x WHERE x.id=offer_arg AND x.epoch=ep;
 IF NOT FOUND THEN RAISE EXCEPTION 'override offer unavailable' USING ERRCODE='P2105'; END IF;
 PERFORM 1 FROM beta.proposal x WHERE x.id=pid FOR UPDATE;
 SELECT * INTO STRICT o FROM beta.override_offer x WHERE x.id=offer_arg FOR UPDATE;
 IF o.state='cancelled' THEN RETURN true; END IF;
 IF o.state<>'offered' THEN RETURN false; END IF;
 IF EXISTS(SELECT FROM beta.journal_intent j WHERE j.event='approval_consumption' AND j.epoch=ep
    AND j.binding_text::jsonb->'object'->>'proposal_id'=o.proposal::text
    AND beta.override_offer_for_intent(j.operation)=o.id
    AND NOT EXISTS(SELECT FROM beta.journal_operation m WHERE m.operation=j.operation))
 THEN RAISE EXCEPTION 'approval intent pending for this offer; recovery required' USING ERRCODE='P2109'; END IF;
 UPDATE beta.override_offer SET state='cancelled' WHERE id=o.id;
 RETURN true;
END $$;

-- The derived intent state machine (see the header). Owner-only; used by recover_override_intent, the restore tooling and the tests.
-- Only approval_consumption intents whose receipt names an override offer appear (ordinary intents are not override intents).
CREATE VIEW beta.override_intent_state AS
 SELECT j.operation,j.epoch,o.proposal,o.id AS offer,o.state AS offer_state,m.outcome AS marker,
  CASE WHEN m.operation IS NOT NULL THEN
         CASE m.outcome WHEN 'active' THEN 'applied' WHEN 'replaced' THEN 'applied' WHEN 'orphaned' THEN 'recovered' ELSE m.outcome END
       WHEN j.epoch IS DISTINCT FROM (SELECT a.epoch FROM beta.authority a) THEN 'fenced'
       WHEN o.state='offered' AND o.expires>clock_timestamp() AND r.revision=o.proposal_revision
            AND beta.override_offerable(r) THEN 'attested'
       ELSE 'orphaned' END AS state
 FROM beta.journal_intent j
 JOIN LATERAL (SELECT beta.override_offer_for_intent(j.operation) AS oid) f ON f.oid IS NOT NULL
 JOIN beta.override_offer o ON o.id=f.oid
 JOIN beta.proposal r ON r.id=o.proposal
 LEFT JOIN beta.journal_operation m ON m.operation=j.operation
 WHERE j.event='approval_consumption';

-- RECOVERY. Closes ONE orphaned override intent of the CURRENT epoch with a marker. The authenticated intent is never changed or
-- discarded (journal_intent is immutable); the marker is what the unchanged journal layer reads to finish its own record
-- (journal_operations.py reconcile_committed: any marker -> commit). It never applies a decision: no occurrence, slot, stamp or pair
-- is written, and no ui_decide / project / materialize path is entered.
--   marker exists                          -> returns the stored outcome; writes nothing (idempotent)
--   offer open, not expired, proposal still the one offered -> P2111 (the decision may still run: replay the approval)
--   offer open but not decidable           -> offer retired (stale, or expired by time) with this operation, proposal expired,
--                                             marker 'orphaned'   (fresh review: reoffer_override)
--   offer terminal without operation       -> marker 'orphaned' (offer untouched)
--   offer terminal with ANOTHER operation  -> marker 'duplicate' (the offer was already decided by that operation)
-- LOCK ORDER: owned(), advisory, authority share, proposal FOR UPDATE, offer FOR UPDATE, offer update, proposal update, marker.
CREATE FUNCTION beta.recover_override_intent(op uuid,actor bigint,bot_id bigint)
RETURNS TABLE(out_status text,out_offer uuid,out_proposal uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; j beta.journal_intent; oid uuid; pid uuid; o beta.override_offer; r beta.proposal; m beta.journal_operation; verdict text;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO j FROM beta.journal_intent x WHERE x.operation=op AND x.event='approval_consumption';
 IF NOT FOUND OR j.epoch<>ep THEN RAISE EXCEPTION 'override intent unavailable' USING ERRCODE='42501'; END IF;
 oid:=beta.override_offer_for_intent(op);
 IF oid IS NULL THEN RAISE EXCEPTION 'not an override intent' USING ERRCODE='P2110'; END IF;
 SELECT x.proposal INTO STRICT pid FROM beta.override_offer x WHERE x.id=oid;
 SELECT * INTO STRICT r FROM beta.proposal x WHERE x.id=pid FOR UPDATE;
 SELECT * INTO STRICT o FROM beta.override_offer x WHERE x.id=oid FOR UPDATE;
 SELECT * INTO m FROM beta.journal_operation x WHERE x.operation=op;
 IF FOUND THEN RETURN QUERY SELECT m.outcome,o.id,o.proposal; RETURN; END IF;
 IF o.state='offered' THEN
   IF o.expires>clock_timestamp() AND r.revision=o.proposal_revision AND beta.override_offerable(r)
   THEN RAISE EXCEPTION 'override intent is still decidable; replay the approval' USING ERRCODE='P2111'; END IF;
   UPDATE beta.override_offer SET state=CASE WHEN o.expires<=clock_timestamp() THEN 'expired' ELSE 'stale' END,operation=op
    WHERE id=o.id;
   UPDATE beta.proposal SET state='expired' WHERE id=r.id AND state='pending';
   verdict:='orphaned';
 ELSIF o.state='consumed' THEN
   verdict:='duplicate';   -- another operation consumed it; this intent changes nothing
 ELSIF o.operation IS NOT NULL AND o.operation<>op THEN
   verdict:='duplicate';
 ELSE
   verdict:='orphaned';
 END IF;
 INSERT INTO beta.journal_operation VALUES(op,verdict);
 RETURN QUERY SELECT verdict,o.id,o.proposal;
END $$;
COMMIT;
