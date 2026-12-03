-- Callback replay can acknowledge an existing outcome but cannot make a decision.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
SET LOCAL ROLE personal_executor;
CREATE FUNCTION beta.journal_synthetic_runtime() RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT beta.owned('personal_gateway') AND pg_has_role(session_user,'personal_journal_delivery_test','MEMBER')
 AND EXISTS(SELECT FROM beta.authority WHERE enabled)
$$;

CREATE FUNCTION beta.journal_replay_decision(actor bigint,bot_id bigint,p uuid,origin bigint,accept boolean)
RETURNS TABLE(status text,method text,ticket uuid,title text,day date,tod time,duration_minutes integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 IF NOT EXISTS(SELECT FROM beta.proposal r JOIN beta.ui_call c ON c.proposal=r.id AND c.epoch=r.epoch
 JOIN beta.journal_intent j ON j.epoch=r.epoch JOIN beta.journal_operation m USING(operation)
 WHERE r.id=p AND r.epoch=ep AND r.state<>'pending' AND accept IS NOT NULL
 AND j.event='approval_consumption' AND j.binding_text::jsonb->'object'->>'proposal_id'=r.id::text
 AND c.method='sendMessage' AND c.state='received' AND c.chat=actor AND c.message=origin
 AND j.binding_text::jsonb->'evidence'->>'receipt_sha256'=encode(sha256(
   convert_to(concat_ws(':','preview-v1',c.id,c.chat,c.message),'UTF8')),'hex'))
 THEN RETURN; END IF;
 RETURN QUERY SELECT * FROM beta.ui_decide_v2(actor,bot_id,p,origin,accept);
END $$;

CREATE FUNCTION beta.journal_replay_preference(actor bigint,bot_id bigint,p uuid,origin bigint)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; previous text;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT r.outcome INTO previous FROM beta.preference_change r JOIN beta.ui_call c ON c.id=r.preview AND c.epoch=r.epoch
 JOIN beta.journal_intent j ON j.epoch=r.epoch JOIN beta.journal_operation m USING(operation)
 WHERE r.id=p AND r.epoch=ep AND r.outcome IS NOT NULL
 AND j.event='preference_change' AND j.binding_text::jsonb->'object'->>'change_id'=r.id::text
 AND c.method='sendMessage' AND c.state='received' AND c.chat=actor AND c.message=origin
 AND j.binding_text::jsonb->'evidence'->>'receipt_sha256'=encode(sha256(
   convert_to(concat_ws(':','preview-v1',c.id,c.chat,c.message),'UTF8')),'hex');
 RETURN previous;
END $$;
GRANT EXECUTE ON FUNCTION beta.journal_synthetic_runtime(),beta.journal_replay_decision(bigint,bigint,uuid,bigint,boolean),
 beta.journal_replay_preference(bigint,bigint,uuid,bigint) TO personal_gateway;
COMMIT;
