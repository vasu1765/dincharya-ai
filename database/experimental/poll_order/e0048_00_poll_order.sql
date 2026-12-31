-- A25 independent development migration over M9. Keep prior receipts and the cutover cursor monotone.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR to_regclass('beta.reflection_question') IS NULL
 THEN RAISE EXCEPTION 'e0044 PG17 candidate required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

-- Deduplicate by message or press identity, independently of the number used for Telegram queue confirmation.
CREATE TABLE beta.poll_receipt (
 request bigint PRIMARY KEY CHECK(request BETWEEN 1 AND 9223372036854775806),
 transport bigint NOT NULL CHECK(transport BETWEEN 1 AND 9223372036854775806),
 event_key bytea NOT NULL UNIQUE CHECK(octet_length(event_key)=32),
 recovering boolean NOT NULL, completed boolean NOT NULL DEFAULT false
);
REVOKE ALL ON beta.poll_receipt FROM PUBLIC;
GRANT SELECT ON beta.poll_receipt TO personal_backup;
CREATE TRIGGER journal_sync BEFORE INSERT OR UPDATE OR DELETE ON beta.poll_receipt
 FOR EACH STATEMENT EXECUTE FUNCTION beta.journal_force_sync();

CREATE FUNCTION beta.poll_reserve(actor bigint,bot_id bigint,floor_arg bigint,number_arg bigint,key_arg bytea)
RETURNS TABLE(request_id bigint,done boolean,recovery boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE prior beta.poll_receipt; saved beta.poll_receipt; next_request bigint;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 PERFORM beta.ui_owner(actor,bot_id);
 IF floor_arg IS NULL OR floor_arg<0 OR key_arg IS NULL OR number_arg IS NULL OR number_arg<=0
 THEN RAISE EXCEPTION 'invalid queue input'; END IF;
 SELECT x.* INTO saved FROM beta.poll_receipt x WHERE x.event_key=key_arg;
 IF FOUND THEN
   RETURN QUERY SELECT saved.request,saved.completed,saved.recovering;
   RETURN;
 END IF;
 SELECT x.* INTO prior FROM beta.poll_receipt x ORDER BY x.request DESC LIMIT 1;
 next_request:=greatest(1,floor_arg,number_arg,prior.request+1);
 INSERT INTO beta.poll_receipt(request,transport,event_key,recovering)
 VALUES(next_request,number_arg,key_arg,number_arg<=coalesce(prior.transport,floor_arg-1)) RETURNING * INTO saved;
 RETURN QUERY SELECT saved.request,false,saved.recovering;
END $$;

CREATE FUNCTION beta.poll_finish(actor bigint,bot_id bigint,request_arg bigint)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM beta.ui_owner(actor,bot_id);
 UPDATE beta.poll_receipt SET completed=true WHERE request=request_arg AND NOT completed;
 IF NOT FOUND THEN RAISE EXCEPTION 'unknown or settled update'; END IF;
END $$;
REVOKE ALL ON FUNCTION beta.poll_reserve(bigint,bigint,bigint,bigint,bytea),beta.poll_finish(bigint,bigint,bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.poll_reserve(bigint,bigint,bigint,bigint,bytea),beta.poll_finish(bigint,bigint,bigint) TO personal_gateway;
COMMIT;
