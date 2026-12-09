-- EXPERIMENTAL e0035_07. NOT EXECUTED. No PostgreSQL parser has run on this file.
-- Read-only frozen disclosure of an occurrence offer for the gateway inspect action. Apply after e0035_06.
-- Returns the exact partner set frozen with the offer (beta.occurrence_offer_pair) in the column order the existing Stage 1
-- disclosure renderer (dincharya/conflict_disclosure_receipt.py SQL_FROZEN_DISCLOSURE) consumes. STABLE, no locks, no writes;
-- owner, bot and authority epoch are checked against the offer row.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR to_regprocedure('beta.apply_rule_transition(bigint,bigint,uuid,text,bigint,integer,text,text)') IS NULL
 THEN RAISE EXCEPTION 'e0035_06 and Stage 1 e0034 candidate required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

CREATE FUNCTION beta.occurrence_offer_disclosure(actor bigint,bot_id bigint,offer_arg uuid)
RETURNS TABLE(proposed_start timestamptz,proposed_end timestamptz,existing_id text,existing_revision integer,
 existing_title text,existing_start timestamptz,existing_end timestamptz,existing_offsets integer[],proposed_offsets integer[])
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 SELECT a.epoch INTO ep FROM beta.authority a WHERE a.recipient=actor AND a.bot=bot_id AND a.enabled;
 IF ep IS NULL THEN RETURN; END IF;
 RETURN QUERY SELECT z.new_starts,coalesce(z.new_ends,z.new_starts),z.partner_rule::text,z.partner_revision,q.title,
   z.partner_starts,coalesce(z.partner_ends,z.partner_starts),z.partner_offsets,z.new_offsets
 FROM beta.occurrence_offer o JOIN beta.occurrence_offer_pair z ON z.offer=o.id JOIN beta.proposal q ON q.id=z.partner_rule
 WHERE o.id=offer_arg AND o.epoch=ep AND o.chat=actor AND o.bot=bot_id
 ORDER BY z.ord;
END $$;

REVOKE ALL ON FUNCTION beta.occurrence_offer_disclosure(bigint,bigint,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.occurrence_offer_disclosure(bigint,bigint,uuid) TO personal_gateway;
COMMIT;
