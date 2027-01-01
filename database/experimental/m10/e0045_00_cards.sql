-- Optional A13. Owner-written questions only. Self-ratings never change progress or the schedule.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR to_regclass('beta.reflection_question') IS NULL OR to_regclass('adhyayan.topic') IS NULL
 THEN RAISE EXCEPTION 'e0044 PG17 candidate required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

CREATE TABLE adhyayan.card (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_scope text NOT NULL,
 goal uuid NOT NULL,
 topic uuid NOT NULL,
 question text NOT NULL CHECK(length(btrim(question)) BETWEEN 1 AND 240 AND question !~ '[[:cntrl:]]'),
 answer text NOT NULL CHECK(length(btrim(answer)) BETWEEN 1 AND 500 AND answer !~ '[[:cntrl:]]'),
 created timestamptz NOT NULL DEFAULT clock_timestamp(),
 FOREIGN KEY(topic,goal,owner_scope) REFERENCES adhyayan.topic(id,goal,owner_scope),
 UNIQUE(topic,question)
);

CREATE TABLE adhyayan.card_attempt (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 card uuid NOT NULL REFERENCES adhyayan.card,
 epoch uuid NOT NULL,
 front bigint NOT NULL UNIQUE CHECK(front>0),
 back bigint UNIQUE CHECK(back>0),
 started timestamptz NOT NULL DEFAULT clock_timestamp(),
 rating text CHECK(rating IN ('recalled','again')),
 rated_at timestamptz,
 CHECK((rating IS NULL)=(rated_at IS NULL) AND (rating IS NULL OR back IS NOT NULL))
);
CREATE INDEX card_last_rating ON adhyayan.card_attempt(card,rated_at DESC) WHERE rated_at IS NOT NULL;
CREATE TRIGGER journal_sync BEFORE INSERT OR UPDATE OR DELETE ON adhyayan.card
 FOR EACH STATEMENT EXECUTE FUNCTION beta.journal_force_sync();
CREATE TRIGGER journal_sync BEFORE INSERT OR UPDATE OR DELETE ON adhyayan.card_attempt
 FOR EACH STATEMENT EXECUTE FUNCTION beta.journal_force_sync();
REVOKE ALL ON adhyayan.card,adhyayan.card_attempt FROM PUBLIC;
GRANT SELECT ON adhyayan.card,adhyayan.card_attempt TO personal_backup;

-- The preview lives in the current owner chat only. Re-check the topic, goal version and learning switch when Save is pressed.
CREATE FUNCTION adhyayan.save_card(actor bigint,bot_id bigint,topic_arg uuid,version_arg integer,question_arg text,answer_arg text)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE who text:=adhyayan.scope(actor,bot_id);
BEGIN
 IF NOT EXISTS(SELECT FROM beta.ui_preferences(actor,bot_id,NULL) p WHERE p.settings->'enabled_domains' ? 'adhyayan')
 THEN RETURN 'off'; END IF;
 INSERT INTO adhyayan.card(owner_scope,goal,topic,question,answer)
 SELECT who,g.id,t.id,question_arg,answer_arg FROM adhyayan.goal g JOIN adhyayan.topic t ON t.goal=g.id
 WHERE g.owner_scope=who AND g.state<>'archived' AND g.version=version_arg AND t.id=topic_arg
 ON CONFLICT(topic,question) DO NOTHING;
 IF FOUND THEN RETURN 'saved'; END IF;
 RETURN CASE WHEN EXISTS(SELECT FROM adhyayan.card c WHERE c.owner_scope=who AND c.topic=topic_arg AND c.question=question_arg)
    THEN 'duplicate' ELSE 'stale' END;
END $$;

-- Unseen cards first, then Again, then Recalled. Within each group, rotate by last rating and creation order.
CREATE FUNCTION adhyayan.draw_card(actor bigint,bot_id bigint,req bigint,topic_arg uuid)
RETURNS TABLE(token uuid,question text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid:=beta.ui_owner(actor,bot_id);
BEGIN
 IF NOT EXISTS(SELECT FROM beta.ui_preferences(actor,bot_id,NULL) p WHERE p.settings->'enabled_domains' ? 'adhyayan')
 THEN RETURN; END IF;
 INSERT INTO adhyayan.card_attempt(card,epoch,front)
 SELECT c.id,ep,req FROM adhyayan.card c JOIN adhyayan.goal g ON g.id=c.goal
 LEFT JOIN LATERAL (SELECT a.rating,a.rated_at FROM adhyayan.card_attempt a
    WHERE a.card=c.id AND a.rated_at IS NOT NULL ORDER BY a.rated_at DESC,a.id LIMIT 1) last_try ON true
 WHERE c.owner_scope=actor::text AND c.topic=topic_arg AND g.state<>'archived'
 ORDER BY CASE last_try.rating WHEN 'again' THEN 1 WHEN 'recalled' THEN 2 ELSE 0 END,last_try.rated_at,c.created,c.id
 LIMIT 1 ON CONFLICT(front) DO NOTHING;
 RETURN QUERY SELECT a.id,c.question FROM adhyayan.card_attempt a JOIN adhyayan.card c ON c.id=a.card
  WHERE a.front=req AND a.epoch=ep AND c.topic=topic_arg AND c.owner_scope=actor::text;
END $$;

-- Only buttons from a delivered question may reveal. Only the delivered answer may accept a mark.
-- Serialize both presses on one attempt. On replay return the first choice, including after a restart.
CREATE FUNCTION adhyayan.turn_card(actor bigint,bot_id bigint,req bigint,token_arg uuid,origin bigint,action_arg text)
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
   IF attempt.back IS NOT NULL THEN RETURN; END IF;
   UPDATE adhyayan.card_attempt SET back=req WHERE id=token_arg;
   RETURN QUERY SELECT 'answer'::text,c.answer FROM adhyayan.card c WHERE c.id=attempt.card;
 ELSIF attempt.rating IS NULL THEN
   UPDATE adhyayan.card_attempt SET rating=action_arg,rated_at=clock_timestamp() WHERE id=token_arg;
   RETURN QUERY SELECT 'rated'::text,action_arg;
 ELSE
   RETURN QUERY SELECT 'repeat'::text,attempt.rating;
 END IF;
END $$;

REVOKE ALL ON FUNCTION adhyayan.save_card(bigint,bigint,uuid,integer,text,text),adhyayan.draw_card(bigint,bigint,bigint,uuid),
 adhyayan.turn_card(bigint,bigint,bigint,uuid,bigint,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION adhyayan.save_card(bigint,bigint,uuid,integer,text,text),adhyayan.draw_card(bigint,bigint,bigint,uuid),
 adhyayan.turn_card(bigint,bigint,bigint,uuid,bigint,text) TO personal_gateway;
COMMIT;
