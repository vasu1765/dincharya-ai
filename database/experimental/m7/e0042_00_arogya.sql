-- Routines: a weekly goal in days, the schedules whose Done counts for it, and what the owner says they did.
-- Design: docs/engineering/M7-AROGYA.md. Three new tables, which start empty; one replaced function; no stored row changes.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR to_regprocedure('beta.take_trouble(bigint,bigint)') IS NULL
 THEN RAISE EXCEPTION 'e0041 PG17 candidate required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

-- `owner_scope` is the owner's Telegram id, as for learning: the data survives a restore. No reminder can come from these tables,
-- so they are not journaled.
CREATE TABLE beta.routine (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_scope text NOT NULL,
 name text NOT NULL CHECK(length(name) BETWEEN 1 AND 40),
 weekly_goal smallint NOT NULL CHECK(weekly_goal BETWEEN 1 AND 7),
 state text NOT NULL DEFAULT 'active' CHECK(state IN ('active','stopped')),
 created timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE UNIQUE INDEX routine_name ON beta.routine(owner_scope,lower(name));
CREATE TABLE beta.routine_schedule (
 rule uuid PRIMARY KEY REFERENCES beta.proposal,
 routine uuid NOT NULL REFERENCES beta.routine,
 linked timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE beta.routine_record (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_scope text NOT NULL,
 routine uuid NOT NULL REFERENCES beta.routine,
 request bigint NOT NULL CHECK(request>0),               -- the Telegram update, so that a repeated one saves once
 day date NOT NULL,
 minutes smallint CHECK(minutes BETWEEN 1 AND 1440),
 said_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 removed_at timestamptz,
 UNIQUE(owner_scope,request)
);
REVOKE ALL ON beta.routine,beta.routine_schedule,beta.routine_record FROM PUBLIC;
GRANT SELECT ON beta.routine,beta.routine_schedule,beta.routine_record TO personal_backup;

-- One schedule with everything it replaced and everything that replaced it.
CREATE FUNCTION beta.rule_versions(rule_arg uuid) RETURNS SETOF uuid
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 WITH RECURSIVE line(id) AS (SELECT rule_arg UNION
   SELECT CASE WHEN c.target=line.id THEN c.proposal ELSE c.target END
   FROM line JOIN beta.ui_change c ON line.id IN (c.target,c.proposal) AND c.action='replace' AND c.outcome='replaced')
 SELECT id FROM line
$$;

-- The active routines, each with all versions of its schedules.
CREATE FUNCTION beta.routines(actor bigint,bot_id bigint)
RETURNS TABLE(id uuid,name text,weekly_goal integer,created timestamptz,rules uuid[])
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM beta.ui_owner(actor,bot_id);
 RETURN QUERY SELECT r.id,r.name,r.weekly_goal::integer,r.created,
   ARRAY(SELECT DISTINCT v FROM beta.routine_schedule l CROSS JOIN beta.rule_versions(l.rule) v WHERE l.routine=r.id)
  FROM beta.routine r WHERE r.owner_scope=actor::text AND r.state='active' ORDER BY r.created,r.id;
END $$;

-- Start or change a routine, and link one schedule (or none). Outcomes: saved, full (10 are active), gone (the schedule is not active),
-- study (it belongs to a learning goal), taken (it belongs to another active routine). Only `saved` writes.
CREATE FUNCTION beta.save_routine(actor bigint,bot_id bigint,name_arg text,goal_arg integer,rule_arg uuid) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; r beta.routine; other uuid;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO r FROM beta.routine x WHERE x.owner_scope=actor::text AND lower(x.name)=lower(name_arg);
 IF r.state IS DISTINCT FROM 'active' AND (SELECT count(*) FROM beta.routine x WHERE x.owner_scope=actor::text AND x.state='active')>=10
 THEN RETURN 'full'; END IF;
 IF rule_arg IS NOT NULL THEN
   IF NOT EXISTS(SELECT FROM beta.proposal p WHERE p.id=rule_arg AND p.epoch=ep AND p.state='active') THEN RETURN 'gone'; END IF;
   IF adhyayan.goal_of(rule_arg) IS NOT NULL THEN RETURN 'study'; END IF;
   SELECT l.routine INTO other FROM beta.routine_schedule l JOIN beta.routine x ON x.id=l.routine
    WHERE l.rule IN (SELECT beta.rule_versions(rule_arg)) AND x.state='active' AND x.id IS DISTINCT FROM r.id;
   IF FOUND THEN RETURN 'taken'; END IF;
 END IF;
 IF r.id IS NULL THEN
   INSERT INTO beta.routine(owner_scope,name,weekly_goal) VALUES(actor::text,name_arg,goal_arg) RETURNING * INTO r;
 ELSE
   IF r.state='stopped' THEN UPDATE beta.routine_schedule l SET linked=clock_timestamp() WHERE l.routine=r.id; END IF;
   UPDATE beta.routine x SET weekly_goal=goal_arg,state='active' WHERE x.id=r.id;
 END IF;
 IF rule_arg IS NOT NULL THEN
   -- A schedule of a stopped routine moves to this one.
   DELETE FROM beta.routine_schedule l WHERE l.routine<>r.id AND l.rule IN (SELECT beta.rule_versions(rule_arg));
   IF NOT EXISTS(SELECT FROM beta.routine_schedule l WHERE l.rule IN (SELECT beta.rule_versions(rule_arg))) THEN
     INSERT INTO beta.routine_schedule(rule,routine) VALUES(rule_arg,r.id);
   END IF;
 END IF;
 RETURN 'saved';
END $$;

CREATE FUNCTION beta.stop_routine(actor bigint,bot_id bigint,routine_arg uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 PERFORM beta.ui_owner(actor,bot_id);
 UPDATE beta.routine r SET state='stopped' WHERE r.id=routine_arg AND r.owner_scope=actor::text;
 RETURN FOUND;
END $$;

-- What the owner says they did. The same Telegram update gives the same record.
CREATE FUNCTION beta.record_routine(actor bigint,bot_id bigint,req bigint,routine_arg uuid,day_arg date,minutes_arg integer) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE saved uuid;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 PERFORM beta.ui_owner(actor,bot_id);
 INSERT INTO beta.routine_record(owner_scope,routine,request,day,minutes)
  SELECT actor::text,r.id,req,day_arg,minutes_arg FROM beta.routine r
  WHERE r.id=routine_arg AND r.owner_scope=actor::text AND r.state='active' ON CONFLICT DO NOTHING;
 SELECT x.id INTO saved FROM beta.routine_record x WHERE x.owner_scope=actor::text AND x.request=req;
 RETURN saved;
END $$;

-- Undo keeps the row and marks it. A repeated press gives the same answer.
CREATE FUNCTION beta.undo_routine_record(actor bigint,bot_id bigint,record_arg uuid) RETURNS TABLE(name text,day date,minutes integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 PERFORM beta.ui_owner(actor,bot_id);
 UPDATE beta.routine_record x SET removed_at=clock_timestamp() WHERE x.id=record_arg AND x.owner_scope=actor::text AND x.removed_at IS NULL;
 RETURN QUERY SELECT r.name,x.day,x.minutes::integer FROM beta.routine_record x JOIN beta.routine r ON r.id=x.routine
  WHERE x.id=record_arg AND x.owner_scope=actor::text;
END $$;

-- The days of the active routines between two dates in India. `marked`: a Done on a reminder of that day's event, or a record that was not
-- undone. `planned`: an enabled date since the schedule was linked. The day of a Done is the day of its event, never of the press, and
-- no epoch is asked for: earlier days stay after a restore.
CREATE FUNCTION beta.routine_days(actor bigint,bot_id bigint,first date,last date)
RETURNS TABLE(routine uuid,day date,planned boolean,marked boolean,minutes integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM beta.ui_owner(actor,bot_id);
 RETURN QUERY
 WITH rules AS (
   SELECT l.routine AS id,v AS rule,min(l.linked AT TIME ZONE 'Asia/Kolkata')::date AS since
   FROM beta.routine_schedule l JOIN beta.routine r ON r.id=l.routine AND r.owner_scope=actor::text AND r.state='active'
   CROSS JOIN beta.rule_versions(l.rule) v GROUP BY l.routine,v
 ), found AS (
   SELECT u.id,(o.starts AT TIME ZONE 'Asia/Kolkata')::date AS on_day,
     o.enabled AND (o.starts AT TIME ZONE 'Asia/Kolkata')::date>=u.since AS is_planned,
     EXISTS(SELECT FROM beta.slot s JOIN beta.daily_notice n ON n.slot=s.id WHERE s.occurrence=o.id AND n.closed='done') AS is_marked,
     NULL::integer AS spent
   FROM rules u JOIN beta.occurrence o ON o.rule=u.rule
   WHERE o.starts>=first::timestamp AT TIME ZONE 'Asia/Kolkata' AND o.starts<(last+1)::timestamp AT TIME ZONE 'Asia/Kolkata'
   UNION ALL
   SELECT x.routine,x.day,false,true,x.minutes FROM beta.routine_record x JOIN beta.routine r ON r.id=x.routine AND r.state='active'
   WHERE x.owner_scope=actor::text AND x.removed_at IS NULL AND x.day BETWEEN first AND last
 )
 SELECT f.id,f.on_day,bool_or(f.is_planned),bool_or(f.is_marked),sum(f.spent)::integer FROM found f GROUP BY f.id,f.on_day ORDER BY f.id,f.on_day;
END $$;

-- As in e0040_00; routines are a second optional domain.
CREATE OR REPLACE FUNCTION beta.valid_preferences(settings jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF jsonb_typeof(settings) IS DISTINCT FROM 'object' OR octet_length(settings::text)>8192 THEN RETURN false; END IF;
 RETURN beta.valid_preferences_v1(settings-ARRAY['learning','enabled_domains','morning_message'])
   AND (NOT settings ? 'learning' OR beta.valid_learning(settings->'learning'))
   AND (NOT settings ? 'enabled_domains'
        OR settings->'enabled_domains' IN ('[]'::jsonb,'["adhyayan"]'::jsonb,'["arogya"]'::jsonb,'["adhyayan","arogya"]'::jsonb))
   AND (NOT settings ? 'morning_message' OR (settings->'morning_message')::text ~ '^"([01][0-9]|2[0-3]):[0-5][0-9]"$');
END $$;

REVOKE ALL ON FUNCTION beta.rule_versions(uuid),beta.routines(bigint,bigint),beta.save_routine(bigint,bigint,text,integer,uuid),
 beta.stop_routine(bigint,bigint,uuid),beta.record_routine(bigint,bigint,bigint,uuid,date,integer),
 beta.undo_routine_record(bigint,bigint,uuid),beta.routine_days(bigint,bigint,date,date) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.routines(bigint,bigint),beta.save_routine(bigint,bigint,text,integer,uuid),
 beta.stop_routine(bigint,bigint,uuid),beta.record_routine(bigint,bigint,bigint,uuid,date,integer),
 beta.undo_routine_record(bigint,bigint,uuid),beta.routine_days(bigint,bigint,date,date) TO personal_gateway;
COMMIT;
