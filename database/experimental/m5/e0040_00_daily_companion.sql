-- The morning message, and Later and Done on ordinary reminders. Design: docs/engineering/M5-COMPANION.md.
-- One new table and one new optional setting. No stored row changes; slots, claim, lookback and the journal stay as they are.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR to_regprocedure('beta.ui_single_date_changes(bigint,bigint,uuid)') IS NULL
 THEN RAISE EXCEPTION 'e0039 PG17 candidate required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

-- One row per morning message, and one per reminder message whose button was pressed. `started_at` is stored before the message goes
-- to Telegram: a row that has it is never sent again, and without `message` it is unconfirmed. Rows of another epoch never send.
CREATE TABLE beta.daily_notice (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 epoch uuid NOT NULL,
 kind text NOT NULL CHECK(kind IN ('morning','later')),
 day date,                                               -- morning: the day in India
 slot bigint REFERENCES beta.slot,                       -- later: the reminder that is repeated
 source_message bigint CHECK(source_message>0),          -- later: the message with the pressed button
 due timestamptz NOT NULL,
 pressed_at timestamptz,
 started_at timestamptz,
 message bigint CHECK(message>0),
 closed text CHECK(closed IN ('done','covered','cancelled')),
 CHECK(CASE kind WHEN 'morning' THEN day IS NOT NULL AND slot IS NULL AND source_message IS NULL
       ELSE day IS NULL AND slot IS NOT NULL AND source_message IS NOT NULL AND pressed_at IS NOT NULL END),
 CHECK(message IS NULL OR started_at IS NOT NULL),
 UNIQUE(epoch,day), UNIQUE(epoch,source_message)
);
REVOKE ALL ON beta.daily_notice FROM PUBLIC;
GRANT SELECT ON beta.daily_notice TO personal_backup;
CREATE TRIGGER journal_sync BEFORE INSERT OR UPDATE OR DELETE ON beta.daily_notice
 FOR EACH STATEMENT EXECUTE FUNCTION beta.journal_force_sync();

-- The event of one reminder, and whether its schedule and date still stand.
CREATE FUNCTION beta.reminder_event(ep uuid,slot_arg bigint)
RETURNS TABLE(title text,starts timestamptz,occurrence bigint,stands boolean)
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT p.title,o.starts,o.id,p.state='active' AND o.enabled AND beta.lunar_rule_allowed(p.id)
 FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence JOIN beta.proposal p ON p.id=o.rule
 WHERE s.id=slot_arg AND p.epoch=ep
$$;

-- A button on a reminder. The same press gives the same answer. Outcomes: set, already, sent (it was repeated already), next (another
-- reminder of this event comes first), done, closed (Done was pressed before), covered, gone (schedule cancelled, changed or paused),
-- old, unknown (no stored reminder has this message number). `again` is NULL when that time has passed: the reminder comes now.
-- `replaced` are the other messages of this event whose waiting Later this press ended.
CREATE FUNCTION beta.press_reminder(actor bigint,bot_id bigint,message_arg bigint,choice text)
RETURNS TABLE(outcome text,again timestamptz,title text,starts timestamptz,replaced bigint[])
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; reminder bigint; shown timestamptz; event record; n beta.daily_notice; other timestamptz;
 moment timestamptz:=clock_timestamp();
BEGIN
 IF choice IS NULL OR choice NOT IN ('10','60','done') THEN RAISE EXCEPTION 'invalid reminder button'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 -- `shown` is when the message was sent, which can be long after its due time.
 SELECT l.slot,l.started_at INTO reminder,shown FROM beta.daily_notice l WHERE l.epoch=ep AND l.kind='later' AND l.message=message_arg;
 IF NOT FOUND THEN
   SELECT s.id,coalesce((SELECT max(a.at) FROM beta.attempt a WHERE a.slot_id=s.id AND a.outcome='sent'),s.due) INTO reminder,shown
    FROM beta.slot s WHERE s.chat=actor AND s.message=message_arg;
 END IF;
 SELECT * INTO event FROM beta.reminder_event(ep,reminder);
 IF NOT FOUND THEN outcome:='unknown'; RETURN NEXT; RETURN; END IF;
 title:=event.title; starts:=event.starts;
 SELECT * INTO n FROM beta.daily_notice l WHERE l.epoch=ep AND l.source_message=message_arg;
 IF choice='done' THEN
   outcome:=CASE WHEN n.closed='done' THEN 'closed' ELSE 'done' END;
   IF n.id IS NULL THEN
     INSERT INTO beta.daily_notice(epoch,kind,slot,source_message,due,pressed_at,closed)
     VALUES(ep,'later',reminder,message_arg,moment,moment,'done');
   ELSE UPDATE beta.daily_notice l SET closed='done' WHERE l.id=n.id; END IF;
   WITH ended AS (UPDATE beta.daily_notice l SET closed='done' FROM beta.slot s WHERE s.id=l.slot AND s.occurrence=event.occurrence
     AND l.epoch=ep AND l.closed IS NULL AND l.started_at IS NULL RETURNING l.source_message)
   SELECT array_agg(source_message) INTO replaced FROM ended;
   RETURN NEXT; RETURN;
 END IF;
 outcome:=CASE n.closed WHEN 'done' THEN 'closed' WHEN 'cancelled' THEN 'gone' WHEN 'covered' THEN 'covered' END;
 IF outcome IS NULL AND NOT event.stands THEN outcome:='gone'; END IF;
 IF outcome IS NULL AND n.id IS NULL AND shown<moment-interval '24 hours' THEN outcome:='old'; END IF;
 IF outcome IS NOT NULL THEN RETURN NEXT; RETURN; END IF;
 outcome:='already';
 IF n.id IS NULL THEN
   outcome:='set';
   -- The newest press wins when the event has more than one reminder message.
   WITH ended AS (UPDATE beta.daily_notice l SET closed='covered' FROM beta.slot s WHERE s.id=l.slot AND s.occurrence=event.occurrence
     AND l.epoch=ep AND l.closed IS NULL AND l.started_at IS NULL RETURNING l.source_message)
   SELECT array_agg(source_message) INTO replaced FROM ended;
   INSERT INTO beta.daily_notice(epoch,kind,slot,source_message,due,pressed_at)
   VALUES(ep,'later',reminder,message_arg,moment+choice::integer*interval '1 minute',moment) RETURNING * INTO n;
 END IF;
 again:=n.due;
 IF n.started_at IS NOT NULL THEN outcome:='sent';
 ELSE
   SELECT min(s.due) INTO other FROM beta.slot s
    WHERE s.occurrence=event.occurrence AND s.state='pending' AND s.due<=n.due+interval '5 minutes'
     AND s.due>=moment-(SELECT a.lookback FROM beta.authority a WHERE a.epoch=ep);      -- an older one is dropped, not sent
   IF other IS NOT NULL THEN outcome:='next'; again:=other; END IF;
   IF again<=moment THEN again:=NULL; END IF;
 END IF;
 RETURN NEXT;
END $$;

-- The one message that is due now, or no row: `morning` with its day, `later` with the event, or `cancelled` with the message that
-- should say why no reminder comes. A Later comes before the morning message. `skip` are tickets that wait for another attempt.
-- The morning row of today is kept until its message starts; one of an earlier day that never started is dropped.
CREATE FUNCTION beta.reserve_daily_notice(actor bigint,bot_id bigint,skip uuid[])
RETURNS TABLE(ticket uuid,what text,on_day date,title text,starts timestamptz,origin bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; n beta.daily_notice; event record; chosen time; today timestamp:=clock_timestamp() AT TIME ZONE 'Asia/Kolkata';
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 DELETE FROM beta.daily_notice l WHERE l.kind='morning' AND l.started_at IS NULL AND (l.epoch<>ep OR l.day<>today::date);
 FOR n IN SELECT * FROM beta.daily_notice l WHERE l.epoch=ep AND l.kind='later' AND l.closed IS NULL AND l.started_at IS NULL
   AND l.due<=clock_timestamp() AND l.id<>ALL(skip) ORDER BY l.due LOOP
   SELECT * INTO event FROM beta.reminder_event(ep,n.slot);
   ticket:=n.id; title:=event.title; starts:=event.starts; origin:=n.source_message;
   IF event.stands IS NOT TRUE THEN
     UPDATE beta.daily_notice l SET closed='cancelled' WHERE l.id=n.id;
     what:='cancelled'; RETURN NEXT; RETURN;
   ELSIF EXISTS(SELECT FROM beta.slot s JOIN beta.attempt a ON a.slot_id=s.id WHERE s.occurrence=event.occurrence
                AND a.outcome='sent' AND a.at>n.pressed_at) THEN
     UPDATE beta.daily_notice l SET closed='covered' WHERE l.id=n.id;
   ELSIF NOT EXISTS(SELECT FROM beta.slot s WHERE s.occurrence=event.occurrence AND s.state IN ('pending','sending')
                    AND s.due<=clock_timestamp()+interval '5 minutes') THEN
     what:='later'; RETURN NEXT; RETURN;
   END IF;
 END LOOP;
 SELECT (r.settings->>'morning_message')::time INTO chosen FROM beta.preference_head h
  JOIN beta.preference_revision r USING(epoch,revision) WHERE h.epoch=ep;
 IF chosen IS NULL OR today::time<chosen OR EXISTS(SELECT FROM beta.daily_notice l WHERE l.epoch=ep AND l.day=today::date
                                                AND (l.started_at IS NOT NULL OR l.id=ANY(skip)))
    -- Its calendar lines can take up to 30 seconds, so it waits while an ordinary reminder is due.
    OR EXISTS(SELECT FROM beta.slot s WHERE s.state IN ('pending','sending') AND s.due<=clock_timestamp()+interval '45 seconds')
 THEN RETURN; END IF;
 INSERT INTO beta.daily_notice(epoch,kind,day,due) VALUES(ep,'morning',today::date,(today::date+chosen) AT TIME ZONE 'Asia/Kolkata')
 ON CONFLICT(epoch,day) DO UPDATE SET due=EXCLUDED.due RETURNING id INTO ticket;
 what:='morning'; on_day:=today::date; title:=NULL; starts:=NULL; origin:=NULL;
 RETURN NEXT;
END $$;

-- Called immediately before the message goes to Telegram. A morning message whose day is over never starts.
CREATE FUNCTION beta.start_daily_notice(actor bigint,bot_id bigint,ticket_arg uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 UPDATE beta.daily_notice l SET started_at=clock_timestamp()
  WHERE l.id=ticket_arg AND l.epoch=ep AND l.started_at IS NULL AND l.closed IS NULL
   AND (l.kind='later' OR l.day=(clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date);
 RETURN FOUND;
END $$;

-- The delivered message, or NULL when Telegram certainly got nothing: then the message is due again.
CREATE FUNCTION beta.finish_daily_notice(actor bigint,bot_id bigint,ticket_arg uuid,message_arg bigint) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 UPDATE beta.daily_notice l SET message=message_arg,started_at=CASE WHEN message_arg IS NOT NULL THEN l.started_at END
  WHERE l.id=ticket_arg AND l.epoch=ep AND l.started_at IS NOT NULL AND l.message IS NULL;
 RETURN FOUND;
END $$;

-- For /status: messages of the last seven days that Telegram did not confirm.
CREATE FUNCTION beta.unconfirmed_daily_notices(actor bigint,bot_id bigint) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid:=beta.ui_owner(actor,bot_id);
BEGIN
 RETURN (SELECT count(*) FROM beta.daily_notice l WHERE l.epoch=ep AND l.message IS NULL AND l.closed IS NULL
         AND l.started_at>clock_timestamp()-interval '7 days');
END $$;

-- The setting: a clock time in India. Absent means off. A snapshot without it keeps its version and its bytes.
CREATE OR REPLACE FUNCTION beta.valid_preferences(settings jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF jsonb_typeof(settings) IS DISTINCT FROM 'object' OR octet_length(settings::text)>8192 THEN RETURN false; END IF;
 RETURN beta.valid_preferences_v1(settings-ARRAY['learning','enabled_domains','morning_message'])
   AND (NOT settings ? 'learning' OR beta.valid_learning(settings->'learning'))
   AND (NOT settings ? 'enabled_domains' OR settings->'enabled_domains' IN ('[]'::jsonb,'["adhyayan"]'::jsonb))
   AND (NOT settings ? 'morning_message' OR (settings->'morning_message')::text ~ '^"([01][0-9]|2[0-3]):[0-5][0-9]"$');
END $$;
ALTER TABLE beta.preference_revision DROP CONSTRAINT preference_revision_schema_version_check;
ALTER TABLE beta.preference_revision ADD CONSTRAINT preference_revision_schema_version_check
 CHECK(schema_version=CASE WHEN settings ?| ARRAY['learning','enabled_domains','morning_message'] THEN 2 ELSE 1 END);
CREATE OR REPLACE FUNCTION beta.preference_version() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 NEW.schema_version:=CASE WHEN NEW.settings ?| ARRAY['learning','enabled_domains','morning_message'] THEN 2 ELSE 1 END;
 RETURN NEW;
END $$;

REVOKE ALL ON FUNCTION beta.reminder_event(uuid,bigint),beta.press_reminder(bigint,bigint,bigint,text),
 beta.reserve_daily_notice(bigint,bigint,uuid[]),beta.start_daily_notice(bigint,bigint,uuid),
 beta.finish_daily_notice(bigint,bigint,uuid,bigint),beta.unconfirmed_daily_notices(bigint,bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.press_reminder(bigint,bigint,bigint,text),beta.reserve_daily_notice(bigint,bigint,uuid[]),
 beta.start_daily_notice(bigint,bigint,uuid),beta.finish_daily_notice(bigint,bigint,uuid,bigint),
 beta.unconfirmed_daily_notices(bigint,bigint) TO personal_gateway;
COMMIT;
