-- EXPERIMENTAL / NON-AUTHORITATIVE / NOT EXECUTED. Never place in database/personal/. No PostgreSQL parser has run on this file.
-- e0034 migration sequence, file 08 of 09: ordinary confirmation versus override, and preview drift.
-- Apply AFTER e0034_07_offer_lifecycle.sql.
--
-- SUPERSEDES (CREATE OR REPLACE; the historical file is NOT edited):
--   * beta.journal_decide(uuid,bigint,bigint,uuid,bigint,boolean)   database/personal/0019_journal_operations.sql:132-141
--       Same signature, same result shape, same grant (gateway; CREATE OR REPLACE keeps the ACL). It is the function
--       dincharya/journal_operations.py:10 dispatches for EVERY approval_consumption intent, so it is also the one entry point an
--       override approval reaches through the unchanged Python layer.
--
-- WHAT CHANGES, AND WHAT DOES NOT.
--   1. ROUTING (new). If the authenticated intent's receipt is the override receipt of an offer
--      (beta.override_offer_for_intent, e0034_04) the call is handed to beta.journal_decide_override, which revalidates the frozen
--      digest at consume time. Routing is decided only by the attested intent's content, never by the caller's arguments, and an
--      override intent with accept<>true is refused. An ordinary intent (receipt = preview-v1) can never reach the override path, and
--      the occurrence guard (e0034_05) additionally refuses every overlap that no offer consumed in THIS transaction covers.
--      So an ordinary confirmation cannot silently become a conflict override.
--   2. DRIFT WITHHOLD (new, minimal, no new digest infrastructure). An ordinary ACCEPT for a proposal that has an OPEN override
--      offer is withheld: the owner was shown (or is being shown) a conflict disclosure, which a plain confirmation does not carry.
--      Effects, all in the decision transaction: no occurrence, slot, stamp or pair is written; the offer becomes 'stale'
--      (terminal for that offer only); the proposal expires; the journal marker outcome is 'withheld'; the response status is
--      'expired' (the existing status the gateway already renders as "Preview expired · request a fresh one"). The fresh-review
--      lifecycle is the existing one: reoffer_override(stale offer, new request id) -> new proposal, new preview, new offer.
--      The approval key ("approval",(proposal,revision)) is burned by the withheld attempt, which is why the offer cannot stay open.
--   3. ORDINARY REJECT with an open offer: the offer becomes 'cancelled' (nothing to approve any more); the decision is unchanged.
--   4. EVERYTHING ELSE IS UNCHANGED: an ordinary accept without an open offer runs ui_decide_v2 exactly as 0019:132-141 did. A
--      conflict that appears after a conflict-free preview still ends in the existing outcome 'conflict' (guard refusal caught by
--      ui_decide, proposal expired; the owner is told to choose another time and a new draft opens a new review). No digest is
--      computed on the ordinary path: an ordinary preview freezes none, so there is nothing to revalidate; revalidation exists only
--      where a frozen digest exists (journal_decide_override). Documented in contract/CONTRACT.md "Ordinary versus override".
--
-- ERROR STATES: 42501 gateway fenced / override intent with accept<>true; the historical 'fresh exact journal intent required'
-- (42501) from require_journal_intent when the intent does not match the live binding (unchanged).
-- LOCK ORDER: owned() check, pg_advisory_xact_lock(18890421) FIRST, then (override_offer_for_intent reads only the immutable
-- journal and the offer table), ui_owner (authority share), require_journal_intent (re-entrant lock), proposal FOR UPDATE, offer
-- FOR UPDATE, then writes through ui_decide_v2 -> ui_decide (proposal FOR UPDATE again, re-entrant for this transaction).
-- PRIVILEGES: SECURITY DEFINER, search_path pinned; EXECUTE stays with personal_gateway (e0034_09 re-states and asserts it).
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
 IF to_regprocedure('beta.override_offer_for_intent(uuid)') IS NULL
    OR to_regprocedure('beta.recover_override_intent(uuid,bigint,bigint)') IS NULL
    OR to_regprocedure('beta.journal_decide(uuid,bigint,bigint,uuid,bigint,boolean)') IS NULL
 THEN RAISE EXCEPTION 'e0034_07 and authoritative migrations 0001..0033 must be applied first'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

CREATE OR REPLACE FUNCTION beta.journal_decide(op uuid,actor bigint,bot_id bigint,p uuid,origin bigint,accept boolean)
RETURNS TABLE(status text,method text,ticket uuid,title text,day date,tod time,duration_minutes integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE response record; oid uuid; ep uuid; r beta.proposal; o beta.override_offer; t uuid;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 IF current_setting('transaction_isolation')<>'read committed'
 THEN RAISE EXCEPTION 'journal decision requires READ COMMITTED' USING ERRCODE='25000'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 oid:=beta.override_offer_for_intent(op);
 IF oid IS NOT NULL THEN
   IF NOT EXISTS(SELECT FROM beta.override_offer WHERE id=oid AND proposal=p)
   THEN RAISE EXCEPTION 'override proposal mismatch' USING ERRCODE='42501'; END IF;
   IF accept IS NOT TRUE THEN RAISE EXCEPTION 'override intent requires accept' USING ERRCODE='42501'; END IF;
   RETURN QUERY SELECT * FROM beta.journal_decide_override(op,actor,bot_id,oid,origin);
   RETURN;
 END IF;
 PERFORM beta.require_journal_intent(op,'approval_consumption',beta.journal_approval_binding(actor,bot_id,p,origin,accept));
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO r FROM beta.proposal x WHERE x.id=p AND x.epoch=ep FOR UPDATE;
 SELECT * INTO o FROM beta.override_offer x WHERE x.proposal=p AND x.state='offered' FOR UPDATE;
 IF FOUND AND accept IS TRUE THEN
   -- DRIFT WITHHOLD: an ordinary accept never decides a proposal that carries an open conflict disclosure. The callback origin must
   -- still be the received preview message (the check ui_decide_v2 makes on the decided path; repeated, not weakened).
   IF NOT EXISTS(SELECT FROM beta.ui_call c WHERE c.proposal=p AND c.method='sendMessage' AND c.state='received'
        AND c.chat=actor AND c.message=origin)
   THEN RAISE EXCEPTION 'approval origin is not the received preview' USING ERRCODE='42501'; END IF;
   UPDATE beta.override_offer SET state='stale' WHERE id=o.id;
   UPDATE beta.proposal SET state='expired' WHERE id=p AND state='pending';
   INSERT INTO beta.journal_operation VALUES(op,'withheld');
   INSERT INTO beta.ui_call(epoch,proposal,method) VALUES(ep,p,'editMessageText') ON CONFLICT DO NOTHING RETURNING id INTO t;
   RETURN QUERY SELECT 'expired'::text,CASE WHEN t IS NULL THEN 'answerCallbackQuery' ELSE 'editMessageText' END,
     t,r.title,r.starts,r.at_time,r.duration_minutes;
   RETURN;
 END IF;
 SELECT * INTO STRICT response FROM beta.ui_decide_v2(actor,bot_id,p,origin,accept);
 IF o.id IS NOT NULL THEN UPDATE beta.override_offer SET state='cancelled' WHERE id=o.id AND state='offered'; END IF;
 INSERT INTO beta.journal_operation VALUES(op,response.status);
 RETURN QUERY SELECT response.status,response.method,response.ticket,response.title,response.day,response.tod,response.duration_minutes;
END $$;

-- Resolve a stranded approval without invoking any decision or projection function.
-- A still-actionable approval is left pending for explicit same-operation resume.
CREATE FUNCTION beta.recover_approval_intent(op uuid,actor bigint,bot_id bigint) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; j beta.journal_intent; r beta.proposal; proof jsonb; result text; decision text;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO j FROM beta.journal_intent WHERE operation=op AND event='approval_consumption' AND epoch=ep;
 IF NOT FOUND THEN RAISE EXCEPTION 'approval intent unavailable' USING ERRCODE='42501'; END IF;
 IF beta.override_offer_for_intent(op) IS NOT NULL THEN
   SELECT out_status INTO STRICT result FROM beta.recover_override_intent(op,actor,bot_id);
   RETURN result;
 END IF;
 proof:=j.binding_text::jsonb;
 decision:=proof->'object'->>'decision';
 SELECT * INTO r FROM beta.proposal WHERE id::text=proof->'object'->>'proposal_id' AND epoch=ep FOR UPDATE;
 IF NOT FOUND OR decision IS NULL OR decision NOT IN ('accept','reject')
    OR r.request_id::text IS DISTINCT FROM proof->'evidence'->>'request_id'
    OR NOT EXISTS(SELECT FROM beta.ui_call c WHERE c.proposal=r.id AND c.epoch=ep AND c.chat=actor
       AND c.method='sendMessage' AND c.state='received'
       AND proof->'evidence'->>'receipt_sha256'=encode(sha256(
         convert_to(concat_ws(':','preview-v1',c.id,c.chat,c.message),'UTF8')),'hex'))
 THEN RAISE EXCEPTION 'approval intent does not bind a received preview' USING ERRCODE='42501'; END IF;
 SELECT outcome INTO result FROM beta.journal_operation WHERE operation=op;
 IF FOUND THEN RETURN result; END IF;
 IF r.state='pending' AND r.expires>clock_timestamp() AND r.revision::text=proof->'object'->>'revision'
 THEN RAISE EXCEPTION 'approval intent is still actionable' USING ERRCODE='P2111'; END IF;
 INSERT INTO beta.journal_operation VALUES(op,'orphaned');
 RETURN 'orphaned';
END $$;
COMMIT;
