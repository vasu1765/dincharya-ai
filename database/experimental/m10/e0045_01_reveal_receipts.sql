-- A13 delivery confirmation. Owner-written questions only. Self-ratings never change progress or the schedule.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR to_regclass('beta.reflection_question') IS NULL OR to_regclass('adhyayan.topic') IS NULL
 THEN RAISE EXCEPTION 'e0044 PG17 candidate required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

DO $$ BEGIN
 IF to_regclass('adhyayan.card_attempt') IS NULL THEN RAISE EXCEPTION 'card attempts must exist'; END IF;
END $$;

CREATE OR REPLACE FUNCTION adhyayan.turn_card(actor bigint,bot_id bigint,req bigint,token_arg uuid,origin bigint,action_arg text)
RETURNS TABLE(result text,value text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid:=beta.ui_owner(actor,bot_id); attempt adhyayan.card_attempt;
BEGIN
 IF action_arg IS NULL OR action_arg NOT IN ('reveal','again','recalled')
    OR NOT EXISTS(SELECT FROM beta.ui_preferences(actor,bot_id,NULL) p WHERE p.settings->'enabled_domains' ? 'adhyayan')
 THEN RETURN; END IF;
 SELECT a.* INTO attempt FROM adhyayan.card_attempt a JOIN adhyayan.card c ON a.card=c.id
  JOIN adhyayan.goal g ON g.id=c.goal
  WHERE a.id=token_arg AND a.epoch=ep AND c.owner_scope=actor::text AND g.state<>'archived' FOR UPDATE OF a;
 IF NOT FOUND OR NOT EXISTS(SELECT FROM beta.ui_call u WHERE u.epoch=ep AND u.chat=actor AND u.state='received'
    AND u.message=origin AND u.method='sendMessage' AND u.reply_update=CASE WHEN action_arg='reveal' THEN attempt.front ELSE attempt.back END)
 THEN RETURN; END IF;
 IF action_arg='reveal' THEN
   -- The same update again, after a crash: the same answer. beta.ui_reply gives an update one ticket, so it is never sent twice.
   IF attempt.back=req THEN
     RETURN QUERY SELECT 'answer'::text,c.answer FROM adhyayan.card c WHERE c.id=attempt.card;
     RETURN;
   END IF;
   IF attempt.back IS NOT NULL THEN
     IF EXISTS(SELECT FROM beta.ui_call u WHERE u.epoch=ep AND u.chat=actor AND u.state='received'
        AND u.message IS NOT NULL AND u.method='sendMessage' AND u.reply_update=attempt.back)
     THEN RETURN QUERY SELECT 'shown'::text,attempt.rating;
     ELSE RETURN QUERY SELECT 'unconfirmed'::text,NULL::text;
     END IF;
     RETURN;
   END IF;
   UPDATE adhyayan.card_attempt SET back=req WHERE id=token_arg;
   RETURN QUERY SELECT 'answer'::text,c.answer FROM adhyayan.card c WHERE c.id=attempt.card;
 ELSIF attempt.rating IS NULL THEN
   UPDATE adhyayan.card_attempt SET rating=action_arg,rated_at=clock_timestamp() WHERE id=token_arg;
   RETURN QUERY SELECT 'rated'::text,action_arg;
 ELSE
   RETURN QUERY SELECT 'repeat'::text,attempt.rating;
 END IF;
END $$;
COMMIT;
