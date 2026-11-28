-- Aggregate successful usage receipts without storing messages, provider IDs or per-call history.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
SET LOCAL ROLE personal_executor;
CREATE TABLE beta.llm_usage (
 epoch uuid PRIMARY KEY REFERENCES beta.llm_spend,
 last_metered_call integer NOT NULL CHECK(last_metered_call>0),
 metered_calls integer NOT NULL CHECK(metered_calls BETWEEN 1 AND last_metered_call),
 input_tokens bigint NOT NULL CHECK(input_tokens>=0),
 output_tokens bigint NOT NULL CHECK(output_tokens>=0),
 estimated_micro_usd bigint NOT NULL CHECK(estimated_micro_usd>=0)
);
GRANT SELECT ON beta.llm_usage TO personal_backup;

CREATE FUNCTION beta.reserve_model_call(actor bigint, bot_id bigint, pin text,
 call_limit integer, cost_limit integer, unit_cost integer) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 ep:=beta.ui_owner(actor,bot_id);
 IF NOT beta.reserve_model(actor,bot_id,pin,call_limit,cost_limit,unit_cost) THEN RETURN NULL; END IF;
 RETURN (SELECT calls FROM beta.llm_spend WHERE epoch=ep);
END $$;

CREATE FUNCTION beta.record_model_usage(actor bigint, bot_id bigint, pin text, seq integer,
 input_count integer, output_count integer, cost integer) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; spend beta.llm_spend;
BEGIN
 ep:=beta.ui_owner(actor,bot_id);
 IF seq IS NULL OR seq<1 OR input_count IS NULL OR input_count NOT BETWEEN 0 AND 8192
 OR output_count IS NULL OR output_count NOT BETWEEN 0 AND 256 OR cost IS NULL OR cost<0
 OR NOT EXISTS(SELECT FROM beta.live_release r WHERE r.epoch=ep AND r.digest=pin
  AND r.profile='daily' AND r.started AND clock_timestamp()>=r.opens AND clock_timestamp()<r.closes)
 THEN RETURN false; END IF;
 SELECT * INTO spend FROM beta.llm_spend WHERE epoch=ep FOR UPDATE;
 IF NOT FOUND OR seq<>spend.calls OR cost>spend.per_call THEN RETURN false; END IF;
 INSERT INTO beta.llm_usage AS u VALUES(ep,seq,1,input_count,output_count,cost)
 ON CONFLICT(epoch) DO UPDATE SET last_metered_call=excluded.last_metered_call,
 metered_calls=u.metered_calls+1, input_tokens=u.input_tokens+excluded.input_tokens,
 output_tokens=u.output_tokens+excluded.output_tokens,
 estimated_micro_usd=u.estimated_micro_usd+excluded.estimated_micro_usd
 WHERE u.last_metered_call<excluded.last_metered_call;
 RETURN FOUND;
END $$;
REVOKE ALL ON FUNCTION beta.reserve_model_call(bigint,bigint,text,integer,integer,integer),
 beta.record_model_usage(bigint,bigint,text,integer,integer,integer,integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.reserve_model_call(bigint,bigint,text,integer,integer,integer),
 beta.record_model_usage(bigint,bigint,text,integer,integer,integer,integer) TO personal_gateway;
COMMIT;
