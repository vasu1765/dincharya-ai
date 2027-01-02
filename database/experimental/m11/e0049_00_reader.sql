-- M11 over Milestone 10. The app's service reads as `personal_observer`, beside the running bot. No table and no row changes.
-- Contract: docs/engineering/m11/API.md, section 2. It needs Milestone 10; it works with and without R1 (e0048).
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR to_regclass('beta.routine_step_list') IS NULL
 THEN RAISE EXCEPTION 'e0047 PG17 candidate required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

CREATE FUNCTION beta.reading() RETURNS boolean LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT session_user='personal_observer'
$$;

-- The bot needs its lock, as before. The reader has no lock, and FOR SHARE is not allowed in its read-only transaction.
-- This is safe only because the observer may execute no function that writes: see the list at the end.
CREATE OR REPLACE FUNCTION beta.ui_owner(actor bigint, bot_id bigint) RETURNS uuid
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE epoch_id uuid;
BEGIN
 IF beta.reading() THEN
  SELECT a.epoch INTO STRICT epoch_id FROM beta.authority a WHERE a.recipient=actor AND a.bot=bot_id AND a.enabled;
  RETURN epoch_id;
 END IF;
 SELECT a.epoch INTO STRICT epoch_id FROM beta.authority a
 WHERE a.recipient=actor AND a.bot=bot_id AND a.enabled AND beta.owned('personal_gateway') FOR SHARE OF a;
 RETURN epoch_id;
END $$;

-- Three reads check the lock themselves.
DO $$
DECLARE target text; body text; old constant text:='beta.owned(''personal_gateway'')';
BEGIN
 FOREACH target IN ARRAY ARRAY['beta.ui_gregorian_spec(bigint,bigint,uuid)','beta.ui_paused_conflict_rules(bigint,bigint,integer)',
                               'beta.ui_lunar_dates(bigint,bigint,integer[])'] LOOP
   body:=pg_get_functiondef(target::regprocedure);
   IF length(body)-length(replace(body,old,''))<>length(old) THEN RAISE EXCEPTION 'unexpected %',target; END IF;
   EXECUTE replace(body,old,'('||old||' OR beta.reading())');
 END LOOP;
END $$;

-- Whose data it is, so the service stores no Telegram number. No row: another login, or switched off after a restore.
CREATE FUNCTION beta.reader_scope() RETURNS TABLE(actor bigint,bot_id bigint)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT a.recipient,a.bot FROM beta.authority a WHERE a.enabled AND beta.reading()
$$;

-- The dates of at most 42 days; row 501 only says that there are more. From today on it is the rule of beta.ui_agenda_v2, before today
-- that of beta.yesterday; `l2test --suite api` compares them. What runs over midnight into `first_day` belongs to it as well.
-- `title` is the plain title. `enabled` is false for a past date that was cancelled after one of its reminders. `done` is the Done button.
-- `reminders` is a list of {minutes_before, due, state}, with `due` as text with an offset.
CREATE FUNCTION beta.calendar(actor bigint,bot_id bigint,first_day date,last_day date)
RETURNS TABLE(id bigint,rule uuid,title text,lunar boolean,starts timestamptz,ends timestamptz,
              duration_minutes integer,enabled boolean,done boolean,reminders jsonb)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid:=beta.ui_owner(actor,bot_id);
 opening timestamptz:=first_day::timestamp AT TIME ZONE 'Asia/Kolkata';
 closing timestamptz:=(last_day+1)::timestamp AT TIME ZONE 'Asia/Kolkata';
 today timestamptz:=(now() AT TIME ZONE 'Asia/Kolkata')::date::timestamp AT TIME ZONE 'Asia/Kolkata';
BEGIN
 IF first_day IS NULL OR last_day IS NULL OR last_day-first_day NOT BETWEEN 0 AND 41 THEN RAISE EXCEPTION 'invalid calendar window'; END IF;
 RETURN QUERY
 SELECT o.id,p.id,p.title,(EXISTS(SELECT FROM beta.lunar_generic_rule g WHERE g.rule=p.id) OR EXISTS(SELECT FROM beta.lunar_schedule l WHERE l.rule=p.id)),
  o.starts,o.ends,o.duration_minutes,o.enabled,
  EXISTS(SELECT FROM beta.slot s JOIN beta.daily_notice n ON n.slot=s.id WHERE s.occurrence=o.id AND n.epoch=ep AND n.closed='done'),
  (SELECT coalesce(jsonb_agg(jsonb_build_object('minutes_before',s.minutes,'due',s.due,'state',CASE
    WHEN s.state='sent' THEN 'sent'
    WHEN s.state='uncertain' THEN 'unconfirmed'
    WHEN s.state='dead' THEN 'failed'
    WHEN EXISTS(SELECT FROM beta.trouble t WHERE t.slot=s.id AND t.kind='late' AND t.epoch=ep) THEN 'missed'
    WHEN s.state='cancelled' THEN 'cancelled'
    WHEN s.state='pending' AND s.due>now() THEN 'planned'
    ELSE 'unsettled' END) ORDER BY s.due,s.id),'[]') FROM beta.slot s WHERE s.occurrence=o.id)
 FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule
 WHERE p.epoch=ep AND (o.starts>=opening OR o.ends>opening) AND o.starts<closing
  AND CASE WHEN greatest(o.starts,opening)>=today THEN p.state='active' AND o.enabled
   ELSE o.enabled OR EXISTS(SELECT FROM beta.slot s WHERE s.occurrence=o.id AND
          (s.state IN ('sent','uncertain','dead') OR EXISTS(SELECT FROM beta.trouble t WHERE t.epoch=ep AND t.slot=s.id AND t.kind='late'))) END
 ORDER BY o.starts,o.id LIMIT 501;
END $$;
REVOKE ALL ON FUNCTION beta.reading(),beta.reader_scope(),beta.calendar(bigint,bigint,date,date) FROM PUBLIC;

-- Everything the service may execute, besides beta.health(). Never add a function that writes.
GRANT USAGE ON SCHEMA adhyayan TO personal_observer;
GRANT EXECUTE ON FUNCTION beta.reader_scope(),beta.calendar(bigint,bigint,date,date),beta.yesterday(bigint,bigint),
 beta.ui_rule_page_v2(bigint,bigint,integer),beta.ui_paused_conflict_rules(bigint,bigint,integer),beta.ui_gregorian_spec(bigint,bigint,uuid),
 beta.ui_agenda_v2(bigint,bigint,date,date,boolean),beta.ui_status(bigint,bigint),beta.ui_lunar_dates(bigint,bigint,integer[]),
 beta.ui_projection_conflicts(bigint,bigint),beta.recent_trouble(bigint,bigint),beta.unconfirmed_daily_notices(bigint,bigint),
 beta.ui_preferences(bigint,bigint,bigint),adhyayan.load(bigint,bigint),adhyayan.history(bigint,bigint,uuid,integer),
 beta.routines(bigint,bigint),beta.routine_days(bigint,bigint,date,date),beta.routine_steps(bigint,bigint,uuid),
 beta.bills(bigint,bigint),beta.bill_dues(bigint,bigint,date),beta.bill_totals(bigint,bigint,integer),beta.reflection_status(bigint,bigint)
 TO personal_observer;
COMMIT;
