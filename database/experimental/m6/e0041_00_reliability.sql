-- One unconfirmed message no longer stops the bot; missed reminders and messages from a gap are named once.
-- Design: docs/engineering/M6-RELIABILITY.md. Two new tables and two replaced functions; no stored row changes.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR to_regprocedure('beta.press_reminder(bigint,bigint,bigint,text)') IS NULL
 THEN RAISE EXCEPTION 'e0040 PG17 candidate required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

-- What the owner is told once: a reminder (`held`) or reply that Telegram did not confirm, and a reminder that was too late to send.
-- A `late` row is written when the reminder is cancelled. `ticket` is stored before the message goes to Telegram; a row that has it is
-- never told again.
CREATE TABLE beta.trouble (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 epoch uuid NOT NULL,
 kind text NOT NULL CHECK(kind IN ('held','reply','late')),
 slot bigint UNIQUE REFERENCES beta.slot,
 call uuid UNIQUE REFERENCES beta.ui_call,
 noted_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 ticket uuid,
 CHECK((kind='reply')=(call IS NOT NULL) AND (kind<>'reply')=(slot IS NOT NULL)),
 CHECK(kind='late' OR ticket IS NOT NULL)
);
-- The last look at Telegram's queue, and whether the present gap was already answered.
CREATE TABLE beta.last_look (
 singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
 at timestamptz,
 answered boolean NOT NULL DEFAULT false
);
REVOKE ALL ON beta.trouble,beta.last_look FROM PUBLIC;
GRANT SELECT ON beta.trouble,beta.last_look TO personal_backup;
CREATE TRIGGER journal_sync BEFORE INSERT OR UPDATE OR DELETE ON beta.trouble
 FOR EACH STATEMENT EXECUTE FUNCTION beta.journal_force_sync();

-- As in 0004, without the two counts: a held reminder or an unconfirmed reply holds back nothing else.
CREATE OR REPLACE FUNCTION beta.recording_ready() RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT beta.owned('personal_worker') AND h.enabled AND h.poller AND h.worker FROM beta.health() h;
$$;

-- As in 0017. A reminder that is cancelled because it is too late is noted in the same statement.
CREATE OR REPLACE FUNCTION beta.claim() RETURNS TABLE(slot_id bigint,token uuid,recipient bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE a beta.authority;
BEGIN
 IF NOT beta.owned('personal_worker') THEN RAISE EXCEPTION 'worker fenced'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 SELECT * INTO STRICT a FROM beta.authority WHERE enabled FOR SHARE;
 UPDATE beta.slot SET state='uncertain',lease=NULL,deadline=NULL WHERE state='sending' AND deadline<=clock_timestamp();
 WITH late AS (UPDATE beta.slot SET state='cancelled' WHERE state='pending' AND due<now()-a.lookback RETURNING id)
 INSERT INTO beta.trouble(epoch,kind,slot) SELECT a.epoch,'late',late.id FROM late ON CONFLICT DO NOTHING;
 IF EXISTS(SELECT 1 FROM beta.slot WHERE state='sending') THEN RETURN; END IF;
 RETURN QUERY WITH picked AS (
 SELECT s.id FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence
 WHERE s.state='pending' AND s.due<=now() AND (s.retry_after IS NULL OR s.retry_after<=now())
 AND beta.lunar_rule_allowed(o.rule)
 ORDER BY s.due,s.id LIMIT 1 FOR UPDATE OF s SKIP LOCKED)
 UPDATE beta.slot s SET state='sending',attempts=attempts+1,lease=gen_random_uuid(),deadline=clock_timestamp()+interval '2 minutes'
 FROM picked WHERE s.id=picked.id RETURNING s.id,s.lease,a.recipient;
END $$;

-- At the start of a runtime that owns both locks nothing can be under way: what a crash left open has an unknown outcome.
CREATE FUNCTION beta.settle_interrupted() RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF NOT beta.owned('personal_worker') THEN RAISE EXCEPTION 'worker fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 UPDATE beta.slot SET state='uncertain',lease=NULL,deadline=NULL WHERE state='sending';
 UPDATE beta.ui_call SET state='uncertain' WHERE state='reserved';
END $$;

-- Everything to tell now, marked as told. No row while an ordinary reminder is due: those come first. The answer to a button press
-- is only a short notice on the screen, so a lost one is not told.
CREATE FUNCTION beta.take_trouble(actor bigint,bot_id bigint)
RETURNS TABLE(ticket uuid,kind text,title text,at timestamptz)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; mark uuid:=gen_random_uuid();
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 IF EXISTS(SELECT FROM beta.slot s WHERE s.state='sending' OR s.state='pending' AND s.due<=clock_timestamp()) THEN RETURN; END IF;
 INSERT INTO beta.trouble(epoch,kind,slot,ticket) SELECT ep,'held',s.id,mark
  FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence JOIN beta.proposal p ON p.id=o.rule
  WHERE s.state='uncertain' AND p.epoch=ep ON CONFLICT DO NOTHING;
 INSERT INTO beta.trouble(epoch,kind,call,ticket) SELECT ep,'reply',c.id,mark
  FROM beta.ui_call c WHERE c.state='uncertain' AND c.epoch=ep AND c.method<>'answerCallbackQuery' ON CONFLICT DO NOTHING;
 UPDATE beta.trouble t SET ticket=mark WHERE t.epoch=ep AND t.kind='late' AND t.ticket IS NULL;
 RETURN QUERY SELECT mark,t.kind,p.title,coalesce(o.starts,c.reserved_at) FROM beta.trouble t
  LEFT JOIN beta.slot s ON s.id=t.slot LEFT JOIN beta.occurrence o ON o.id=s.occurrence LEFT JOIN beta.proposal p ON p.id=o.rule
  LEFT JOIN beta.ui_call c ON c.id=t.call WHERE t.ticket=mark;
END $$;

-- Telegram certainly got nothing: it is due again.
CREATE FUNCTION beta.untake_trouble(actor bigint,bot_id bigint,ticket_arg uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 PERFORM beta.ui_owner(actor,bot_id);
 DELETE FROM beta.trouble t WHERE t.ticket=ticket_arg AND t.kind<>'late';
 UPDATE beta.trouble t SET ticket=NULL WHERE t.ticket=ticket_arg;
END $$;

-- For /status: the last seven days.
CREATE FUNCTION beta.recent_trouble(actor bigint,bot_id bigint) RETURNS TABLE(kind text,title text,at timestamptz)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid:=beta.ui_owner(actor,bot_id);
BEGIN
 RETURN QUERY SELECT CASE s.state WHEN 'uncertain' THEN 'held' ELSE 'late' END,p.title,o.starts
  FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence JOIN beta.proposal p ON p.id=o.rule
  WHERE p.epoch=ep AND s.due>clock_timestamp()-interval '7 days'
   AND (s.state='uncertain' OR s.state='cancelled' AND EXISTS(SELECT FROM beta.trouble t WHERE t.slot=s.id AND t.kind='late'))
  UNION ALL SELECT 'reply',NULL,c.reserved_at FROM beta.ui_call c
  WHERE c.epoch=ep AND c.state='uncertain' AND c.reserved_at>clock_timestamp()-interval '7 days' ORDER BY 3;
END $$;

-- Called after every look at the queue. True while a gap of more than a minute lasts, which ends when `caught_up`: the queue is
-- empty or its next message is fresh. A crash in between does not begin a new gap.
CREATE FUNCTION beta.looked(actor bigint,bot_id bigint,caught_up boolean) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE last timestamptz; moment timestamptz:=clock_timestamp();
BEGIN
 PERFORM beta.ui_owner(actor,bot_id);
 INSERT INTO beta.last_look DEFAULT VALUES ON CONFLICT DO NOTHING;
 SELECT l.at INTO last FROM beta.last_look l;
 IF NOT caught_up AND (last IS NULL OR last<moment-interval '60 seconds') THEN RETURN true; END IF;
 UPDATE beta.last_look l SET at=moment,answered=false WHERE l.at IS NULL OR l.at<moment-interval '15 seconds' OR l.at>moment;
 RETURN false;
END $$;

-- The ticket for the one answer of a gap, or NULL: already answered, or this update was handled before a crash.
CREATE FUNCTION beta.off_answer(actor bigint,bot_id bigint,req bigint) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; given uuid;
BEGIN
 ep:=beta.ui_owner(actor,bot_id);
 IF EXISTS(SELECT FROM beta.last_look WHERE answered) OR EXISTS(SELECT FROM beta.proposal p WHERE p.request_id=req) THEN RETURN NULL; END IF;
 INSERT INTO beta.ui_call(epoch,reply_update,method) VALUES(ep,req,'sendMessage') ON CONFLICT DO NOTHING RETURNING id INTO given;
 IF given IS NOT NULL THEN UPDATE beta.last_look SET answered=true; END IF;
 RETURN given;
END $$;

REVOKE ALL ON FUNCTION beta.settle_interrupted(),beta.take_trouble(bigint,bigint),beta.untake_trouble(bigint,bigint,uuid),
 beta.recent_trouble(bigint,bigint),beta.looked(bigint,bigint,boolean),beta.off_answer(bigint,bigint,bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.settle_interrupted() TO personal_worker;
GRANT EXECUTE ON FUNCTION beta.take_trouble(bigint,bigint),beta.untake_trouble(bigint,bigint,uuid),beta.recent_trouble(bigint,bigint),
 beta.looked(bigint,bigint,boolean),beta.off_answer(bigint,bigint,bigint) TO personal_gateway;
COMMIT;
