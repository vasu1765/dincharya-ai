-- EXPERIMENTAL. Reserve a single owner notification before simulated transport.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR to_regclass('beta.occurrence_review') IS NULL
 THEN RAISE EXCEPTION 'unified PG17 occurrence review inbox required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

CREATE TABLE beta.occurrence_review_notice (
 review uuid PRIMARY KEY,
 rule uuid NOT NULL,
 conflict_start timestamptz NOT NULL,
 ticket uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(),
 reserved_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 chat bigint NOT NULL CHECK(chat>0),
 message bigint CHECK(message>0),
 FOREIGN KEY(review,rule,conflict_start) REFERENCES beta.occurrence_review(id,rule,conflict_start),
 UNIQUE(rule,conflict_start),
 UNIQUE(chat,message)
);
REVOKE ALL ON beta.occurrence_review_notice FROM PUBLIC;
GRANT SELECT ON beta.occurrence_review_notice TO personal_backup;
CREATE TRIGGER journal_sync BEFORE INSERT OR UPDATE ON beta.occurrence_review_notice
 FOR EACH STATEMENT EXECUTE FUNCTION beta.journal_force_sync();

CREATE FUNCTION beta.reserve_occurrence_review_notice(actor bigint,bot_id bigint)
RETURNS TABLE(review_id uuid,notice_ticket uuid,title text,conflict_start timestamptz,candidate_count integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 RETURN QUERY WITH selected AS (
   SELECT r.id,r.rule,r.conflict_start,jsonb_array_length(r.candidates) AS count,p.title
   FROM beta.occurrence_review r JOIN beta.proposal p ON p.id=r.rule
   JOIN beta.projection_conflict c ON (c.rule,c.starts,c.revision)=(r.rule,r.conflict_start,r.rule_revision)
   WHERE r.epoch=ep AND p.epoch=ep AND p.state='active' AND p.revision=r.rule_revision
     AND r.conflict_start>clock_timestamp()
     AND NOT EXISTS(SELECT FROM beta.occurrence_review_notice old WHERE (old.rule,old.conflict_start)=(r.rule,r.conflict_start))
   ORDER BY r.conflict_start,r.id LIMIT 1
 ), reserved AS (
   INSERT INTO beta.occurrence_review_notice(review,rule,conflict_start,chat)
   SELECT s.id,s.rule,s.conflict_start,actor FROM selected s
   ON CONFLICT DO NOTHING RETURNING review,ticket
 )
 SELECT n.review,n.ticket,s.title,s.conflict_start,s.count FROM reserved n JOIN selected s ON s.id=n.review;
END $$;

-- Acknowledgement matches the original owner and authority epoch. A lost
-- response leaves the durable ticket ineligible for another push.
CREATE FUNCTION beta.finish_occurrence_review_notice(actor bigint,bot_id bigint,ticket_arg uuid,message_arg bigint)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 IF message_arg IS NULL OR message_arg<=0 THEN RETURN false; END IF;
 UPDATE beta.occurrence_review_notice n SET message=message_arg FROM beta.occurrence_review r
 WHERE n.ticket=ticket_arg AND n.review=r.id AND n.chat=actor AND r.epoch=ep AND n.message IS NULL;
 RETURN FOUND;
END $$;

REVOKE ALL ON FUNCTION beta.reserve_occurrence_review_notice(bigint,bigint),
 beta.finish_occurrence_review_notice(bigint,bigint,uuid,bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.reserve_occurrence_review_notice(bigint,bigint),
 beta.finish_occurrence_review_notice(bigint,bigint,uuid,bigint) TO personal_gateway;
COMMIT;
