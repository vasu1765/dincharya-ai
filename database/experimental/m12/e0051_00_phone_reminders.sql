-- M12, package N: the phone rings from its own alarms and sends a receipt. Contract: docs/engineering/m12/NOTIFY.md.
-- Two new tables, one optional column, ten functions with one more condition. Without a row in beta.phone_choice nothing behaves differently.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR to_regprocedure('beta.app_call(beta.ui_call)') IS NULL
 THEN RAISE EXCEPTION 'e0050 PG17 candidate required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

-- The owner's choice and the one phone it is for. `armed`: the reminders for which this phone confirmed an alarm. After a restore the
-- epoch is another one, so the choice no longer counts.
CREATE TABLE beta.phone_choice (
 singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
 epoch uuid NOT NULL,
 channel text NOT NULL CHECK(channel IN ('telegram','phone_first','both')),
 phone uuid NOT NULL,
 chosen_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 armed bigint[] NOT NULL DEFAULT '{}' CHECK(cardinality(armed)<=200),
 armed_at timestamptz,
 CHECK(armed_at IS NOT NULL OR armed='{}')
);
-- One row for each action of the phone. `at` is the time of the phone's clock.
CREATE TABLE beta.phone_receipt (
 action uuid PRIMARY KEY,
 epoch uuid NOT NULL,
 phone uuid NOT NULL,
 slot bigint NOT NULL REFERENCES beta.slot,
 what text NOT NULL CHECK(what IN ('shown','done','later')),
 at timestamptz NOT NULL CHECK(isfinite(at)),
 minutes integer CHECK(minutes IN (10,60)),
 repeat uuid,                                            -- shown: the Later that rang again
 outcome text NOT NULL CHECK(outcome IN ('stored','closed','gone')),
 stored_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 CHECK((what='later')=(minutes IS NOT NULL)), CHECK(repeat IS NULL OR what='shown')
);
CREATE INDEX phone_receipt_slot ON beta.phone_receipt(slot);
REVOKE ALL ON beta.phone_choice,beta.phone_receipt FROM PUBLIC;
GRANT SELECT ON beta.phone_choice,beta.phone_receipt TO personal_backup;
CREATE TRIGGER journal_sync BEFORE INSERT OR UPDATE OR DELETE ON beta.phone_receipt
 FOR EACH STATEMENT EXECUTE FUNCTION beta.journal_force_sync();

-- Done and Later of the phone are rows of the same table as those of Telegram's buttons, so Done counts once and Later has one backup.
ALTER TABLE beta.daily_notice ADD COLUMN phone_action uuid UNIQUE REFERENCES beta.phone_receipt;
DO $$
DECLARE old text;
BEGIN
 SELECT conname INTO STRICT old FROM pg_constraint WHERE conrelid='beta.daily_notice'::regclass AND contype='c'
  AND pg_get_constraintdef(oid) LIKE '%source_message IS NOT NULL%';
 EXECUTE format('ALTER TABLE beta.daily_notice DROP CONSTRAINT %I',old);
END $$;
ALTER TABLE beta.daily_notice ADD CONSTRAINT daily_notice_origin CHECK(CASE kind
 WHEN 'morning' THEN day IS NOT NULL AND slot IS NULL AND source_message IS NULL AND phone_action IS NULL
 WHEN 'later' THEN day IS NULL AND slot IS NOT NULL AND (source_message IS NULL)<>(phone_action IS NULL) AND pressed_at IS NOT NULL
 ELSE day IS NULL AND slot IS NULL AND source_message IS NULL AND phone_action IS NULL AND pressed_at IS NULL END);

-- This phone confirmed an alarm for this reminder, however long ago: it rings also while the laptop is off.
CREATE FUNCTION beta.phone_rings(slot_arg bigint) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT EXISTS(SELECT FROM beta.phone_choice c JOIN beta.authority a ON a.epoch=c.epoch WHERE c.channel<>'telegram' AND slot_arg=ANY(c.armed))
$$;
-- And it did so within the last day, so Telegram may wait for it.
CREATE FUNCTION beta.phone_armed(slot_arg bigint) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT beta.phone_rings(slot_arg) AND EXISTS(SELECT FROM beta.phone_choice c WHERE c.armed_at>clock_timestamp()-interval '24 hours')
$$;
CREATE FUNCTION beta.phone_wait() RETURNS interval LANGUAGE sql IMMUTABLE AS $$ SELECT interval '90 seconds' $$;
-- "Phone first": Telegram leaves this reminder to the phone for now.
CREATE FUNCTION beta.phone_waits(slot_arg bigint,due_arg timestamptz) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT due_arg>clock_timestamp()-beta.phone_wait() AND EXISTS(SELECT FROM beta.phone_choice c WHERE c.channel='phone_first')
  AND beta.phone_armed(slot_arg)
$$;
CREATE FUNCTION beta.phone_showed(slot_arg bigint) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$ SELECT EXISTS(SELECT FROM beta.phone_receipt r WHERE r.slot=slot_arg) $$;
-- After Later was pressed. A receipt can be old when it arrives, so the time of the phone's clock counts, but never one in the future.
CREATE FUNCTION beta.phone_showed_after(n beta.daily_notice,occurrence_arg bigint) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT EXISTS(SELECT FROM beta.phone_receipt r JOIN beta.slot s ON s.id=r.slot WHERE s.occurrence=occurrence_arg AND r.what='shown'
  AND least(r.at,r.stored_at)>coalesce((SELECT least(p.at,p.stored_at) FROM beta.phone_receipt p WHERE p.action=n.phone_action),n.pressed_at))
$$;

-- For the worker's text: this message comes because the phone was asked first and did not confirm.
CREATE FUNCTION beta.phone_backup(lease_arg uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF NOT beta.owned('personal_worker') THEN RAISE EXCEPTION 'worker fenced' USING ERRCODE='42501'; END IF;
 RETURN EXISTS(SELECT FROM beta.slot s CROSS JOIN beta.phone_choice c
  WHERE s.lease=lease_arg AND c.channel='phone_first' AND beta.phone_armed(s.id));
END $$;

-- One condition more in functions that stay as they are otherwise.
DO $$
DECLARE change text[]; body text;
BEGIN
 FOREACH change SLICE 1 IN ARRAY ARRAY[
  ['beta.claim()','AND beta.lunar_rule_allowed(o.rule)','AND beta.lunar_rule_allowed(o.rule) AND NOT beta.phone_waits(s.id,s.due)'],
  -- The laptop was off. The phone may well have rung, and its receipt is still on the way.
  ['beta.take_trouble(bigint,bigint)','t.kind=''late'' AND t.ticket IS NULL',
   't.kind=''late'' AND t.ticket IS NULL AND NOT beta.phone_showed(t.slot) AND (t.noted_at<clock_timestamp()-interval ''2 hours'' OR NOT beta.phone_rings(t.slot))'],
  ['beta.recent_trouble(bigint,bigint)','s.state=''cancelled'' AND EXISTS(','s.state=''cancelled'' AND NOT beta.phone_showed(s.id) AND EXISTS('],
  -- The answer to a change from the app (e0050) never goes to Telegram.
  ['beta.take_trouble(bigint,bigint)','c.state=''uncertain'' AND c.epoch=ep',
   'c.state=''uncertain'' AND c.epoch=ep AND NOT beta.app_call(c)'],
  -- Done was pressed on the phone, and the message still has its buttons.
  ['beta.press_reminder(bigint,bigint,bigint,text)','SELECT * INTO n FROM beta.daily_notice l WHERE l.epoch=ep AND l.source_message=message_arg;',
   'SELECT * INTO n FROM beta.daily_notice l WHERE l.epoch=ep AND l.source_message=message_arg;
 IF EXISTS(SELECT FROM beta.daily_notice l WHERE l.slot=reminder AND l.phone_action IS NOT NULL AND l.closed=''done'') THEN outcome:=''closed''; RETURN NEXT; RETURN; END IF;'],
  -- A Later ends when another reminder of the event was shown after it: on the phone as in Telegram.
  ['beta.reserve_daily_notice(bigint,bigint,uuid[])','AND a.outcome=''sent'' AND a.at>n.pressed_at) THEN',
   'AND a.outcome=''sent'' AND a.at>n.pressed_at) OR beta.phone_showed_after(n,event.occurrence) THEN'],
  -- A date whose reminder the phone showed cannot be skipped, moved or put back any more, as if Telegram had sent it.
  ['beta.ui_gregorian_occurrence_draft(bigint,bigint,bigint,uuid,date,time,date,time)','(s.attempts<>0 OR','(s.attempts<>0 OR beta.phone_showed(s.id) OR'],
  ['beta.decide_gregorian_occurrence(uuid,bigint,bigint,uuid,beta.proposal,boolean)','(s.attempts<>0 OR','(s.attempts<>0 OR beta.phone_showed(s.id) OR'],
  ['beta.date_restore_status(beta.proposal,bigint,bigint,timestamptz)','(s.attempts<>0 OR','(s.attempts<>0 OR beta.phone_showed(s.id) OR'],
  ['beta.calendar(bigint,bigint,date,date)','WHEN s.state=''sent'' THEN ''sent''','WHEN s.state=''sent'' OR s.state<>''pending'' AND beta.phone_showed(s.id) THEN ''sent'''],
  ['beta.calendar(bigint,bigint,date,date)','(s.state IN (''sent'',''uncertain'',''dead'') OR','(s.state IN (''sent'',''uncertain'',''dead'') OR beta.phone_showed(s.id) OR'],
  ['beta.yesterday(bigint,bigint)','WHEN s.state=''sent'' THEN ''sent''','WHEN s.state=''sent'' OR s.state<>''pending'' AND beta.phone_showed(s.id) THEN ''sent'''],
  ['beta.yesterday(bigint,bigint)','(s.state IN (''sent'',''uncertain'',''dead'') OR','(s.state IN (''sent'',''uncertain'',''dead'') OR beta.phone_showed(s.id) OR']
 ] LOOP
  body:=pg_get_functiondef(change[1]::regprocedure);
  IF length(body)-length(replace(body,change[2],''))<>length(change[2]) THEN RAISE EXCEPTION 'unexpected %',change[1]; END IF;
  EXECUTE replace(body,change[2],change[3]);
 END LOOP;
END $$;

-- What the phone needs, for the service: the choice, the reminders of 14 days, and those that must not ring or stay on the screen.
CREATE FUNCTION beta.phone_feed(actor bigint,bot_id bigint,phone_arg uuid) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid:=beta.ui_owner(actor,bot_id); c beta.phone_choice; mine boolean; coming jsonb; settled jsonb; moment timestamptz:=clock_timestamp();
BEGIN
 SELECT * INTO c FROM beta.phone_choice x WHERE x.epoch=ep;
 mine:=coalesce(c.phone=phone_arg,false);
 IF mine AND c.channel<>'telegram' THEN
  SELECT jsonb_agg(to_jsonb(r)) INTO coming FROM (
   SELECT s.id,o.id AS event,p.title,o.starts,s.due,adhyayan.goal_of(p.id) IS NOT NULL AS study
   FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence JOIN beta.proposal p ON p.id=o.rule
   WHERE p.epoch=ep AND p.state='active' AND o.enabled AND s.state='pending' AND beta.lunar_rule_allowed(p.id)
    AND s.due BETWEEN moment-(SELECT a.lookback FROM beta.authority a) AND moment+interval '14 days'
   ORDER BY s.due,s.id LIMIT 201) r;
 END IF;
 SELECT jsonb_agg(s.id ORDER BY s.id) INTO settled
  FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence JOIN beta.proposal p ON p.id=o.rule
  WHERE p.epoch=ep AND s.due BETWEEN moment-interval '48 hours' AND moment+interval '10 minutes'
   AND (NOT (p.state='active' AND o.enabled AND beta.lunar_rule_allowed(p.id))
    OR EXISTS(SELECT FROM beta.daily_notice n WHERE n.slot=s.id AND n.closed='done')
    OR (SELECT n.source_message IS NOT NULL FROM beta.daily_notice n WHERE n.slot=s.id ORDER BY n.pressed_at DESC,n.id LIMIT 1));
 RETURN jsonb_build_object('channel',coalesce(c.channel,'telegram'),'mine',mine,'armed_at',c.armed_at,'armed',coalesce(cardinality(c.armed),0),
  'wait',extract(epoch FROM beta.phone_wait())::integer,'until',moment+interval '14 days','reminders',coalesce(coming,'[]'),'settled',coalesce(settled,'[]'));
END $$;

-- The same phone again keeps what it has armed. Another phone begins without.
CREATE FUNCTION beta.choose_phone(actor bigint,bot_id bigint,channel_arg text,phone_arg uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 DELETE FROM beta.phone_choice c WHERE c.epoch<>ep OR c.phone<>phone_arg;
 INSERT INTO beta.phone_choice(epoch,channel,phone) VALUES(ep,channel_arg,phone_arg)
 ON CONFLICT(singleton) DO UPDATE SET channel=EXCLUDED.channel,chosen_at=EXCLUDED.chosen_at;
END $$;

-- False: another phone was chosen, or none. An unknown number is left out.
CREATE FUNCTION beta.arm_phone(actor bigint,bot_id bigint,phone_arg uuid,ids bigint[]) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 UPDATE beta.phone_choice c SET armed_at=clock_timestamp(),armed=ARRAY(
   SELECT s.id FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence JOIN beta.proposal p ON p.id=o.rule
   WHERE s.id=ANY(ids) AND p.epoch=ep ORDER BY s.id)
  WHERE c.epoch=ep AND c.phone=phone_arg;
 RETURN FOUND;
END $$;

-- One receipt. The same action again changes nothing and gives the same answer, so an edit in Telegram that a crash prevented is made up for.
-- `messages`: what Telegram shows of this reminder. `replaced`: its messages of this event whose waiting Later ended here.
CREATE FUNCTION beta.phone_press(actor bigint,bot_id bigint,action_arg uuid,phone_arg uuid,slot_arg bigint,what_arg text,at_arg timestamptz,
 minutes_arg integer,repeat_arg uuid)
RETURNS TABLE(outcome text,title text,starts timestamptz,again timestamptz,messages bigint[],replaced bigint[])
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; event record; r beta.phone_receipt; moment timestamptz:=clock_timestamp();
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO event FROM beta.reminder_event(ep,slot_arg);
 IF NOT FOUND THEN outcome:='unknown'; RETURN NEXT; RETURN; END IF;
 title:=event.title; starts:=event.starts;
 SELECT array_agg(m.message ORDER BY m.message) INTO messages FROM (
  SELECT s.message FROM beta.slot s WHERE s.id=slot_arg UNION SELECT n.message FROM beta.daily_notice n WHERE n.slot=slot_arg) m WHERE m.message IS NOT NULL;
 SELECT * INTO r FROM beta.phone_receipt x WHERE x.action=action_arg;
 IF FOUND THEN
  outcome:=r.outcome; again:=(SELECT least(r.at,r.stored_at)+r.minutes*interval '1 minute' FROM beta.daily_notice n WHERE n.phone_action=action_arg AND n.closed IS NULL);
  RETURN NEXT; RETURN;
 END IF;
 outcome:=CASE WHEN what_arg<>'shown' AND EXISTS(SELECT FROM beta.daily_notice n WHERE n.slot=slot_arg AND n.closed='done') THEN 'closed'
  WHEN what_arg='later' AND NOT event.stands THEN 'gone'
  -- A delayed offline Later must not replace a newer Telegram press for the same event.
  WHEN what_arg='later' AND EXISTS(SELECT FROM beta.daily_notice n JOIN beta.slot s ON s.id=n.slot
    WHERE n.epoch=ep AND s.occurrence=event.occurrence AND n.source_message IS NOT NULL
     AND n.pressed_at>=least(at_arg,moment)) THEN 'closed'
  ELSE 'stored' END;
 INSERT INTO beta.phone_receipt(action,epoch,phone,slot,what,at,minutes,repeat,outcome)
  VALUES(action_arg,ep,phone_arg,slot_arg,what_arg,at_arg,minutes_arg,repeat_arg,outcome);
 -- The reminder reached the owner. With "both", Telegram still sends its own, unless the owner already pressed a button.
 UPDATE beta.slot s SET state='cancelled' WHERE s.id=slot_arg AND s.state='pending' AND s.due<=moment+interval '5 minutes'
  AND (what_arg<>'shown' OR EXISTS(SELECT FROM beta.phone_choice c WHERE c.epoch=ep AND c.phone=phone_arg AND c.channel='phone_first'));
 DELETE FROM beta.trouble t WHERE t.slot=slot_arg AND t.kind='late';
 IF what_arg='shown' THEN
  UPDATE beta.daily_notice n SET closed='covered' WHERE n.phone_action=repeat_arg AND n.slot=slot_arg AND n.closed IS NULL AND n.started_at IS NULL;
 ELSIF outcome='stored' THEN
  WITH ended AS (UPDATE beta.daily_notice n SET closed=CASE what_arg WHEN 'done' THEN 'done' ELSE 'covered' END FROM beta.slot s
    WHERE s.id=n.slot AND s.occurrence=event.occurrence AND n.epoch=ep AND n.closed IS NULL AND n.started_at IS NULL RETURNING n.source_message)
  SELECT array_agg(e.source_message) INTO replaced FROM ended e WHERE e.source_message IS NOT NULL;
  again:=CASE what_arg WHEN 'later' THEN least(at_arg,moment)+minutes_arg*interval '1 minute' END;
  -- A Later that was long on its way: the receipt of its second ringing comes right after it, so the wait begins now.
  INSERT INTO beta.daily_notice(epoch,kind,slot,phone_action,due,pressed_at,closed)
   VALUES(ep,'later',slot_arg,action_arg,CASE what_arg WHEN 'later' THEN greatest(again,moment)+beta.phone_wait() ELSE moment END,moment,CASE what_arg WHEN 'done' THEN 'done' END);
 END IF;
 RETURN NEXT;
END $$;

REVOKE ALL ON FUNCTION beta.phone_rings(bigint),beta.phone_armed(bigint),beta.phone_showed_after(beta.daily_notice,bigint),beta.phone_wait(),beta.phone_waits(bigint,timestamptz),beta.phone_showed(bigint),beta.phone_backup(uuid),
 beta.phone_feed(bigint,bigint,uuid),beta.choose_phone(bigint,bigint,text,uuid),beta.arm_phone(bigint,bigint,uuid,bigint[]),
 beta.phone_press(bigint,bigint,uuid,uuid,bigint,text,timestamptz,integer,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.phone_backup(uuid) TO personal_worker;
GRANT EXECUTE ON FUNCTION beta.choose_phone(bigint,bigint,text,uuid),beta.arm_phone(bigint,bigint,uuid,bigint[]),
 beta.phone_press(bigint,bigint,uuid,uuid,bigint,text,timestamptz,integer,uuid) TO personal_gateway;
GRANT EXECUTE ON FUNCTION beta.phone_feed(bigint,bigint,uuid) TO personal_observer;
COMMIT;
