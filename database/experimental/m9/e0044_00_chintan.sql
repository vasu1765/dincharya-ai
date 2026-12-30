-- Atma-Chintan. Explicit prompts only. An answer is a button, never a journal entry.
-- Design: docs/engineering/M9-CHINTAN.md. One prompt per day, delivered through the daily notice worker.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR to_regclass('beta.bill') IS NULL
 THEN RAISE EXCEPTION 'e0043 PG17 candidate required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

-- A restored copy has a new epoch. It keeps the owner's questions and previous answers, but never restarts prompting on its own.
CREATE TABLE beta.reflection_setting (
 owner_scope text PRIMARY KEY,
 epoch uuid NOT NULL,
 reflection_time time CHECK(reflection_time<'24:00' AND extract(second FROM reflection_time)=0)
);
CREATE TABLE beta.reflection_question (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 owner_scope text NOT NULL,
 question text NOT NULL CHECK(length(trim(question)) BETWEEN 1 AND 200 AND question !~ '[[:cntrl:]]'),
 active boolean NOT NULL DEFAULT true,
 UNIQUE(owner_scope,question)
);
REVOKE ALL ON beta.reflection_setting,beta.reflection_question FROM PUBLIC;
GRANT SELECT ON beta.reflection_setting,beta.reflection_question TO personal_backup;
GRANT SELECT ON SEQUENCE beta.reflection_question_id_seq TO personal_backup;
CREATE TRIGGER journal_sync BEFORE INSERT OR UPDATE OR DELETE ON beta.reflection_setting
 FOR EACH STATEMENT EXECUTE FUNCTION beta.journal_force_sync();
CREATE TRIGGER journal_sync BEFORE INSERT OR UPDATE OR DELETE ON beta.reflection_question
 FOR EACH STATEMENT EXECUTE FUNCTION beta.journal_force_sync();

-- Separate day key so that morning's ON CONFLICT(epoch,day) never sees the evening row. Morning and Later rows keep all values.
ALTER TABLE beta.daily_notice DROP CONSTRAINT daily_notice_kind_check, DROP CONSTRAINT daily_notice_check,
 ADD COLUMN reflection_day date,
 ADD COLUMN question_id bigint REFERENCES beta.reflection_question,
 ADD COLUMN answer text CHECK(answer IN ('written','skip')),
 ADD UNIQUE(epoch,reflection_day),
 ADD CHECK(kind IN ('morning','later','reflection')),
 ADD CHECK(CASE kind WHEN 'morning' THEN day IS NOT NULL AND slot IS NULL AND source_message IS NULL
       WHEN 'later' THEN day IS NULL AND slot IS NOT NULL AND source_message IS NOT NULL AND pressed_at IS NOT NULL
       ELSE day IS NULL AND slot IS NULL AND source_message IS NULL AND pressed_at IS NULL END),
 ADD CHECK(CASE kind WHEN 'reflection' THEN reflection_day IS NOT NULL AND question_id IS NOT NULL
                                      AND (answer IS NULL OR message IS NOT NULL)
       ELSE reflection_day IS NULL AND question_id IS NULL AND answer IS NULL END);

CREATE FUNCTION beta.reflection_status(actor bigint,bot_id bigint)
RETURNS TABLE(chosen time,questions text[],written bigint,skipped bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid:=beta.ui_owner(actor,bot_id);
BEGIN
 SELECT s.reflection_time INTO chosen FROM beta.reflection_setting s WHERE s.owner_scope=actor::text AND s.epoch=ep;
 questions:=ARRAY(SELECT q.question FROM beta.reflection_question q WHERE q.owner_scope=actor::text AND q.active ORDER BY q.id);
 SELECT count(*) FILTER(WHERE l.answer='written'),count(*) FILTER(WHERE l.answer='skip') INTO written,skipped
  FROM beta.daily_notice l JOIN beta.reflection_question q ON q.id=l.question_id WHERE q.owner_scope=actor::text
   AND l.reflection_day BETWEEN (clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date-6 AND (clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date;
 RETURN NEXT;
END $$;

CREATE FUNCTION beta.change_reflection(actor bigint,bot_id bigint,action_arg text,value_arg text) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; total integer;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT count(*) INTO total FROM beta.reflection_question q WHERE q.owner_scope=actor::text AND q.active;
 IF action_arg='add' THEN
   IF total>=10 THEN RETURN 'full'; END IF;
   INSERT INTO beta.reflection_question(owner_scope,question) VALUES(actor::text,value_arg)
    ON CONFLICT(owner_scope,question) DO UPDATE SET active=true;
 ELSIF action_arg='remove' THEN
   UPDATE beta.reflection_question q SET active=false WHERE q.owner_scope=actor::text AND q.question=value_arg AND q.active;
   IF NOT FOUND THEN RETURN 'gone'; END IF;
   IF total=1 THEN UPDATE beta.reflection_setting SET reflection_time=NULL WHERE owner_scope=actor::text; END IF;
 ELSIF action_arg='off' OR (action_arg='time' AND value_arg ~ '^([01][0-9]|2[0-3]):[0-5][0-9]$') THEN
   IF action_arg='time' AND total=0 THEN RETURN 'empty'; END IF;
   INSERT INTO beta.reflection_setting(owner_scope,epoch,reflection_time)
    VALUES(actor::text,ep,CASE WHEN action_arg='time' THEN value_arg::time END)
    ON CONFLICT(owner_scope) DO UPDATE SET epoch=ep,reflection_time=EXCLUDED.reflection_time;
 ELSE RETURN 'invalid'; END IF;
 -- An unsent ticket may contain a removed question. Invalidate it and choose again on the next pass.
 DELETE FROM beta.daily_notice l WHERE l.kind='reflection' AND l.epoch=ep AND l.started_at IS NULL;
 -- A delivered button stays closed across off/on and remove/add. Retain both the start and the receipt
 -- to fence a second send today. A missing receipt stays uncertain in /status. Never erase an earlier mark.
 IF action_arg IN ('off','remove') THEN
   UPDATE beta.daily_notice l SET closed='cancelled' FROM beta.reflection_question q
    WHERE l.kind='reflection' AND l.epoch=ep AND l.question_id=q.id AND q.owner_scope=actor::text
      AND l.message IS NOT NULL AND l.answer IS NULL AND l.closed IS NULL
      AND (action_arg='off' OR q.question=value_arg);
 END IF;
 RETURN 'saved';
END $$;

-- Only called after the ordinary notices. Pick the least recently asked active question, in creation order on ties.
CREATE FUNCTION beta.reserve_reflection(actor bigint,bot_id bigint,skip uuid[])
RETURNS TABLE(ticket uuid,what text,on_day date,title text,starts timestamptz,origin bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; chosen time; today timestamp; prompt bigint;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 today:=clock_timestamp() AT TIME ZONE 'Asia/Kolkata';
 SELECT s.reflection_time INTO chosen FROM beta.reflection_setting s WHERE s.owner_scope=actor::text AND s.epoch=ep;
 -- A restore invalidates buttons and the chosen time. Explicitly enabling it again still respects an earlier send today.
 IF chosen IS NULL OR today::time<chosen
    OR EXISTS(SELECT FROM beta.daily_notice l JOIN beta.reflection_question q ON q.id=l.question_id
      WHERE q.owner_scope=actor::text AND l.reflection_day=today::date AND (l.started_at IS NOT NULL OR l.id=ANY(skip)))
    OR EXISTS(SELECT FROM beta.slot s WHERE s.state IN ('pending','sending') AND s.due<=clock_timestamp()+interval '45 seconds')
 THEN RETURN; END IF;
 SELECT q.id,q.question INTO prompt,title FROM beta.reflection_question q WHERE q.owner_scope=actor::text AND q.active
  ORDER BY (SELECT max(l.reflection_day) FROM beta.daily_notice l WHERE l.question_id=q.id AND l.started_at IS NOT NULL) NULLS FIRST,q.id LIMIT 1;
 IF NOT FOUND THEN RETURN; END IF;
 DELETE FROM beta.daily_notice l WHERE l.kind='reflection' AND l.started_at IS NULL AND (l.epoch<>ep OR l.reflection_day<>today::date);
 INSERT INTO beta.daily_notice(epoch,kind,reflection_day,due,question_id)
 VALUES(ep,'reflection',today::date,(today::date+chosen) AT TIME ZONE 'Asia/Kolkata',prompt)
 ON CONFLICT(epoch,reflection_day) DO UPDATE SET due=EXCLUDED.due,question_id=EXCLUDED.question_id RETURNING id INTO ticket;
 what:='reflection'; on_day:=today::date;
 RETURN NEXT;
END $$;

-- Same durable start and finish as morning. Recheck midnight, off and the active question immediately before delivery.
CREATE OR REPLACE FUNCTION beta.start_daily_notice(actor bigint,bot_id bigint,ticket_arg uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 UPDATE beta.daily_notice l SET started_at=clock_timestamp()
  WHERE l.id=ticket_arg AND l.epoch=ep AND l.started_at IS NULL AND l.closed IS NULL
   AND (l.kind='later' OR l.day=(clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date
        OR l.reflection_day=(clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date AND EXISTS(
          SELECT FROM beta.reflection_setting s JOIN beta.reflection_question q USING(owner_scope)
           WHERE s.owner_scope=actor::text AND s.epoch=ep AND s.reflection_time IS NOT NULL AND q.id=l.question_id AND q.active));
 RETURN FOUND;
END $$;

CREATE FUNCTION beta.answer_reflection(actor bigint,bot_id bigint,message_arg bigint,choice_arg text) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; result text;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 IF choice_arg IS NULL OR choice_arg NOT IN ('written','skip') THEN RETURN NULL; END IF;
 UPDATE beta.daily_notice l SET answer=coalesce(l.answer,choice_arg)
  FROM beta.reflection_question q JOIN beta.reflection_setting s USING(owner_scope)
  WHERE l.kind='reflection' AND l.epoch=ep AND l.message=message_arg AND l.closed IS NULL AND l.question_id=q.id AND q.owner_scope=actor::text
    AND s.epoch=ep AND s.reflection_time IS NOT NULL AND q.active
    AND l.reflection_day=(clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date
  RETURNING l.answer INTO result;
 RETURN result;
END $$;

REVOKE ALL ON FUNCTION beta.reflection_status(bigint,bigint),beta.change_reflection(bigint,bigint,text,text),
 beta.reserve_reflection(bigint,bigint,uuid[]),beta.answer_reflection(bigint,bigint,bigint,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.reflection_status(bigint,bigint),beta.change_reflection(bigint,bigint,text,text),
 beta.reserve_reflection(bigint,bigint,uuid[]),beta.answer_reflection(bigint,bigint,bigint,text) TO personal_gateway;
COMMIT;
