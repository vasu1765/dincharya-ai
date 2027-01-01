-- R1 over Milestone 10. Telegram may start its update numbers lower after a week without updates. So a message or a button press is
-- recognized by itself, and Telegram's number only confirms the queue. Every input gets a request number that always rises.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR to_regclass('beta.routine_step_list') IS NULL
 THEN RAISE EXCEPTION 'e0047 PG17 candidate required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

CREATE TABLE beta.poll_receipt (
 request bigint PRIMARY KEY CHECK(request>0),               -- what proposals, payments, records and replies are saved under
 transport bigint NOT NULL CHECK(transport>0),              -- Telegram's update number
 event_key bytea NOT NULL UNIQUE CHECK(octet_length(event_key)=32),     -- a digest of the message's or the press's own id
 completed boolean NOT NULL DEFAULT false
);
REVOKE ALL ON beta.poll_receipt FROM PUBLIC;
GRANT SELECT ON beta.poll_receipt TO personal_backup;
CREATE TRIGGER journal_sync BEFORE INSERT OR UPDATE OR DELETE ON beta.poll_receipt
 FOR EACH STATEMENT EXECUTE FUNCTION beta.journal_force_sync();

-- `floor_arg` is the release cursor, the first request number that is not finished. As long as the numbers rise, the request is
-- Telegram's number, as before.
CREATE FUNCTION beta.poll_reserve(actor bigint,bot_id bigint,floor_arg bigint,number_arg bigint,key_arg bytea)
RETURNS TABLE(request_id bigint,done boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE saved beta.poll_receipt; latest bigint; given bigint; handled boolean:=false;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 PERFORM beta.ui_owner(actor,bot_id);
 IF floor_arg IS NULL OR floor_arg<0 THEN RAISE EXCEPTION 'invalid queue input'; END IF;
 SELECT x.* INTO saved FROM beta.poll_receipt x WHERE x.event_key=key_arg;
 IF FOUND THEN RETURN QUERY SELECT saved.request,saved.completed; RETURN; END IF;
 SELECT max(x.request) INTO latest FROM beta.poll_receipt x;
 given:=greatest(1,floor_arg,number_arg,latest+1);
 IF latest IS NULL THEN
  -- The first look after the upgrade. The program before confirmed every number below its cursor to Telegram except the last, which it
  -- had finished. The cursor itself it may have begun: that keeps its number, so it is not saved or answered twice. Another lower
  -- number is a new message and must not take that number. No clock decides this.
  IF number_arg=floor_arg-1 THEN given:=number_arg; handled:=true;
  ELSIF number_arg<floor_arg THEN given:=floor_arg+1; END IF;
 END IF;
 INSERT INTO beta.poll_receipt(request,transport,event_key,completed) VALUES(given,number_arg,key_arg,handled);
 RETURN QUERY SELECT given,handled;
END $$;

CREATE FUNCTION beta.poll_finish(actor bigint,bot_id bigint,request_arg bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM beta.ui_owner(actor,bot_id);
 UPDATE beta.poll_receipt SET completed=true WHERE request=request_arg AND NOT completed;
 IF NOT FOUND THEN RAISE EXCEPTION 'unknown or finished update'; END IF;
END $$;
REVOKE ALL ON FUNCTION beta.poll_reserve(bigint,bigint,bigint,bigint,bytea),beta.poll_finish(bigint,bigint,bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.poll_reserve(bigint,bigint,bigint,bigint,bytea),beta.poll_finish(bigint,bigint,bigint) TO personal_gateway;
COMMIT;
