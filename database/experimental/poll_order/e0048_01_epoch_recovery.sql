-- A25 independent development migration over M9. Keep prior receipts and the cutover cursor monotone.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR to_regclass('beta.poll_receipt') IS NULL
 THEN RAISE EXCEPTION 'poll receipts required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

-- Keep the recovery fence across a quick restart. Only a confirmed empty queue ends it.
CREATE FUNCTION beta.poll_drained(actor bigint,bot_id bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 PERFORM beta.ui_owner(actor,bot_id);
 UPDATE beta.poll_receipt SET recovering=false WHERE request=(SELECT max(request) FROM beta.poll_receipt)
  AND recovering AND completed;
END $$;

CREATE FUNCTION beta.poll_reserve_v2(actor bigint,bot_id bigint,floor_arg bigint,number_arg bigint,key_arg bytea,stamp_arg bigint)
RETURNS TABLE(request_id bigint,done boolean,recovery boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE prior beta.poll_receipt; saved beta.poll_receipt; next_request bigint; consumed boolean:=false;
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
 -- Before the ledger existed the previous worker could have used exactly the gate floor and died before ack.
 -- Do not allocate that key to an unrelated lower event. A repeated old request is already handled when its
 -- timestamp precedes the owner reply ticket. An old callback carries no press time and must stay fenced.
 next_request:=greatest(1,floor_arg,number_arg,coalesce(prior.request,floor_arg)+1);
 IF prior IS NULL AND number_arg=floor_arg AND stamp_arg IS NOT NULL THEN
   SELECT EXISTS(SELECT FROM beta.ui_call u WHERE u.reply_update=floor_arg
                 AND u.reserved_at>=to_timestamp(stamp_arg::double precision)) INTO consumed;
 END IF;
 INSERT INTO beta.poll_receipt(request,transport,event_key,recovering,completed)
 VALUES(next_request,number_arg,key_arg,coalesce(prior.recovering,false)
        OR number_arg<=coalesce(prior.transport,floor_arg-1),consumed) RETURNING * INTO saved;
 RETURN QUERY SELECT saved.request,saved.completed,saved.recovering;
END $$;


REVOKE ALL ON FUNCTION beta.poll_reserve(bigint,bigint,bigint,bigint,bytea) FROM personal_gateway;
REVOKE ALL ON FUNCTION beta.poll_reserve_v2(bigint,bigint,bigint,bigint,bytea,bigint),beta.poll_drained(bigint,bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.poll_reserve_v2(bigint,bigint,bigint,bigint,bytea,bigint),beta.poll_drained(bigint,bigint) TO personal_gateway;
COMMIT;
