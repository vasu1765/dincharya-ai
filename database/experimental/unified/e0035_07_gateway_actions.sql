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
 AND encode(sha256(convert_to(q.title,'UTF8')),'hex')=z.partner_title_sha
 ORDER BY z.ord;
END $$;

-- Resume callback handling from the receipt persisted in the database. A
-- review lookup returns only its open offer; an exact offer lookup also
-- permits read-only replay of a terminal outcome.
CREATE FUNCTION beta.occurrence_offer_lookup(actor bigint,bot_id bigint,offer_arg uuid,review_arg uuid)
RETURNS TABLE(id uuid,review uuid,epoch uuid,rule uuid,rule_revision integer,conflict_start timestamptz,
 chat bigint,bot bigint,origin bigint,candidate_digest text,pair_set_digest text,digest text,
 pair_count integer,state text,live boolean)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 IF (offer_arg IS NULL)=(review_arg IS NULL) THEN RETURN; END IF;
 SELECT a.epoch INTO ep FROM beta.authority a WHERE a.recipient=actor AND a.bot=bot_id AND a.enabled;
 IF ep IS NULL THEN RETURN; END IF;
 RETURN QUERY SELECT o.id,o.review,o.epoch,o.rule,o.rule_revision,o.conflict_start,o.chat,o.bot,o.origin,
   o.candidate_digest,o.pair_set_digest,o.digest,o.pair_count,o.state,
   o.state='offered' AND o.expires>statement_timestamp()
 FROM beta.occurrence_offer o WHERE o.epoch=ep AND o.chat=actor AND o.bot=bot_id
 AND (o.id=offer_arg OR (o.review=review_arg AND o.state='offered'));
END $$;

CREATE FUNCTION beta.occurrence_notice_origin(actor bigint,bot_id bigint,review_arg uuid)
RETURNS bigint LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT n.message FROM beta.occurrence_review_notice n JOIN beta.occurrence_review r ON r.id=n.review
 JOIN beta.authority a ON a.epoch=r.epoch
 JOIN beta.proposal p ON p.id=r.rule AND p.epoch=r.epoch AND p.revision=r.rule_revision
 WHERE n.review=review_arg AND n.chat=actor AND a.recipient=actor AND a.bot=bot_id AND a.enabled
 AND p.state='active' AND beta.owned('personal_gateway')
$$;

CREATE FUNCTION beta.ui_paused_conflict_rules(actor bigint,bot_id bigint,page_arg integer)
RETURNS TABLE(rule uuid,revision integer,title text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT p.id,p.revision,p.title FROM beta.proposal p JOIN beta.authority a ON a.epoch=p.epoch
 WHERE a.recipient=actor AND a.bot=bot_id AND a.enabled AND p.state='paused'
   AND beta.owned('personal_gateway') AND NOT beta.rule_is_lunar(p.id)
   AND page_arg BETWEEN 1 AND 17
 ORDER BY p.id LIMIT 6 OFFSET ((greatest(1,least(page_arg,17))-1)*6)
$$;

CREATE FUNCTION beta.series_override_revision(actor bigint,bot_id bigint,offer_arg uuid)
RETURNS integer LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT o.proposal_revision FROM beta.override_offer o JOIN beta.authority a ON a.epoch=o.epoch
 WHERE o.id=offer_arg AND a.enabled AND a.recipient=actor AND a.bot=bot_id
   AND beta.owned('personal_gateway')
$$;

REVOKE ALL ON FUNCTION beta.occurrence_offer_disclosure(bigint,bigint,uuid),
 beta.occurrence_offer_lookup(bigint,bigint,uuid,uuid),beta.occurrence_notice_origin(bigint,bigint,uuid),
 beta.ui_paused_conflict_rules(bigint,bigint,integer),
 beta.series_override_revision(bigint,bigint,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.occurrence_offer_disclosure(bigint,bigint,uuid),
 beta.occurrence_offer_lookup(bigint,bigint,uuid,uuid),beta.occurrence_notice_origin(bigint,bigint,uuid),
 beta.ui_paused_conflict_rules(bigint,bigint,integer),
 beta.series_override_revision(bigint,bigint,uuid) TO personal_gateway;
COMMIT;
