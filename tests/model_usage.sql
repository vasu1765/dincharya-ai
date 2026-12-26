-- Invented scope. Ordinary tests never instantiate a provider network transport.
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR EXISTS(SELECT FROM beta.authority)
 THEN RAISE EXCEPTION 'fresh metering fixture required'; END IF;
 IF has_function_privilege('personal_worker','beta.record_model_usage(bigint,bigint,text,integer,integer,integer,integer)','EXECUTE')
 OR has_table_privilege('personal_gateway','beta.llm_usage','INSERT')
 OR has_table_privilege('personal_observer','beta.llm_usage','SELECT')
 THEN RAISE EXCEPTION 'unexpected metering privilege'; END IF;
END $$;
INSERT INTO beta.authority(singleton,recipient,bot,enabled,lookback)
 VALUES(true,901,902,true,interval '5 minutes');
INSERT INTO beta.live_release(epoch,digest,profile,opens,closes,started)
 SELECT epoch,repeat('a',64),'daily',now()-interval '1 minute',now()+interval '1 hour',true FROM beta.authority;
SET SESSION AUTHORIZATION personal_gateway;
DO $$
DECLARE pin text:=repeat('a',64);
BEGIN
 IF NOT beta.acquire() THEN RAISE EXCEPTION 'gateway not fenced'; END IF;
 IF beta.reserve_model_call(901,902,pin,3,300,100) IS DISTINCT FROM 1
 OR NOT beta.record_model_usage(901,902,pin,1,420,42,75)
 OR beta.record_model_usage(901,902,pin,1,420,42,75)
 THEN RAISE EXCEPTION 'first model receipt failed or replay accepted'; END IF;
 IF beta.reserve_model_call(901,902,pin,3,300,100) IS DISTINCT FROM 2
 OR beta.record_model_usage(901,902,repeat('b',64),2,100,20,25)
 OR beta.record_model_usage(901,902,pin,2,100,20,999)
 THEN RAISE EXCEPTION 'invalid cost or scope accepted'; END IF;
 -- Call two has unknown usage. Call three cannot overwrite or refund it.
 IF beta.reserve_model_call(901,902,pin,3,300,100) IS DISTINCT FROM 3
 OR beta.record_model_usage(901,902,pin,2,100,20,25)
 OR NOT beta.record_model_usage(901,902,pin,3,180,9,25)
 OR beta.reserve_model_call(901,902,pin,3,300,100) IS NOT NULL
 THEN RAISE EXCEPTION 'metering or exhausted budget mismatch'; END IF;
 PERFORM pg_advisory_unlock(943821,1);
END $$;
RESET SESSION AUTHORIZATION;
DO $$ BEGIN
 IF NOT EXISTS(SELECT FROM beta.llm_spend s JOIN beta.llm_usage u USING(epoch) WHERE s.calls=3
       AND s.reserved=300 AND u.last_metered_call=3 AND u.metered_calls=2 AND u.input_tokens=600
       AND u.output_tokens=51 AND u.estimated_micro_usd=100)
 THEN RAISE EXCEPTION 'aggregate ledger mismatch'; END IF;
END $$;
