-- Qualify agenda parameters where the joined profile also has first_day.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
CREATE ROLE personal_lunar_publisher NOLOGIN;
GRANT CONNECT ON DATABASE dincharya_personal_candidate TO personal_lunar_publisher;
GRANT USAGE ON SCHEMA beta TO personal_lunar_publisher;
SET LOCAL ROLE personal_executor;

CREATE OR REPLACE FUNCTION beta.ui_agenda_v2(actor bigint,bot_id bigint,first_day date,last_day date,include_elapsed boolean)
RETURNS TABLE(title text,starts timestamptz,ends timestamptz,duration_minutes integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 ep:=beta.ui_owner(actor,bot_id);
 IF first_day IS NULL OR last_day IS NULL OR last_day-first_day NOT BETWEEN 0 AND 6
    OR include_elapsed IS NULL OR (include_elapsed AND (first_day<>last_day
        OR first_day<>(now() AT TIME ZONE 'Asia/Kolkata')::date))
 THEN RAISE EXCEPTION 'invalid agenda window'; END IF;
 RETURN QUERY SELECT CASE WHEN q.digest IS NULL THEN p.title ELSE p.title||' · lunar '||q.frequency END,
        o.starts,o.ends,o.duration_minutes
 FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule
 LEFT JOIN beta.lunar_generic_rule g ON g.rule=p.id
 LEFT JOIN beta.lunar_profile q ON q.digest=g.profile
 WHERE p.epoch=ep AND p.state='active' AND o.enabled
 AND (o.starts >= ui_agenda_v2.first_day::timestamp AT TIME ZONE 'Asia/Kolkata'
      OR o.ends > ui_agenda_v2.first_day::timestamp AT TIME ZONE 'Asia/Kolkata')
 AND o.starts < (ui_agenda_v2.last_day+1)::timestamp AT TIME ZONE 'Asia/Kolkata'
 AND (include_elapsed OR coalesce(o.ends,o.starts)>now())
 ORDER BY o.starts,o.id LIMIT 16;
END $$;
COMMIT;
