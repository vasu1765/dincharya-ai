-- "Skip yoga tomorrow" also for plain daily, weekly and yearly schedules. e0036_01 did this for extended rules only.
-- Lunar and one-time schedules stay excluded; every function keeps its owner and grants.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR to_regprocedure('beta.valid_learning(jsonb)') IS NULL
 THEN RAISE EXCEPTION 'e0038 candidate required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;
CREATE FUNCTION beta.has_single_dates(p beta.proposal) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT p.gregorian IS NOT NULL OR (p.frequency IN ('daily','weekly','yearly') AND NOT beta.rule_is_lunar(p.id))
$$;
REVOKE ALL ON FUNCTION beta.has_single_dates(beta.proposal) FROM PUBLIC;
-- The reminders of a moved date: before the decision, whether each time has passed; after it, whether it was saved.
CREATE FUNCTION beta.ui_move_reminders(actor bigint,bot_id bigint,p uuid) RETURNS TABLE(minutes integer,elapsed boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 ep:=beta.ui_owner(actor,bot_id);
 RETURN QUERY SELECT x.minute,CASE WHEN e.replacement IS NULL THEN e.destination-x.minute*interval '1 minute'<=clock_timestamp()
    ELSE NOT EXISTS(SELECT FROM beta.slot s WHERE s.occurrence=e.replacement AND s.minutes=x.minute) END
 FROM beta.gregorian_occurrence_edit e JOIN beta.proposal r ON r.id=e.proposal
 CROSS JOIN LATERAL unnest(r.offsets) WITH ORDINALITY AS x(minute,position)
 WHERE e.proposal=p AND r.epoch=ep AND e.destination IS NOT NULL ORDER BY x.position;
END $$;
REVOKE ALL ON FUNCTION beta.ui_move_reminders(bigint,bigint,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.ui_move_reminders(bigint,bigint,uuid) TO personal_gateway;
DO $$
DECLARE edit record; body text;
BEGIN
 FOR edit IN SELECT * FROM (VALUES
   ('beta.ui_gregorian_occurrence_draft(bigint,bigint,bigint,uuid,date,time,date,time)',
    'q.gregorian IS NOT NULL','beta.has_single_dates(q)'),
   ('beta.decide_gregorian_occurrence(uuid,bigint,bigint,uuid,beta.proposal,boolean)','p.gregorian IS NOT NULL','beta.has_single_dates(p)'),
   ('beta.gregorian_move_status(beta.proposal,bigint,timestamptz,timestamptz)',
    ' OR EXISTS(SELECT FROM beta.gregorian_dates(',
    ' OR (p.gregorian IS NULL AND local_day>=p.starts AND destination=(local_day+p.at_time) AT TIME ZONE ''Asia/Kolkata''
     AND (p.frequency=''daily'' OR (p.frequency=''weekly'' AND (local_day-p.starts)%7=0)
          OR (p.frequency=''yearly'' AND to_char(local_day,''MM-DD'')=to_char(p.starts,''MM-DD''))))
 OR EXISTS(SELECT FROM beta.gregorian_dates('),
   ('e0035_restore.gregorian_exception_violations(name)','OR p.gregorian IS NULL OR',
    'OR (p.gregorian IS NULL AND coalesce(p.frequency,'''') NOT IN (''daily'',''weekly'',''yearly'')) OR')
 ) x(name,old,new) LOOP
   body:=pg_get_functiondef(edit.name::regprocedure);
   IF length(body)-length(replace(body,edit.old,''))<>length(edit.old) THEN RAISE EXCEPTION 'unexpected %',edit.name; END IF;
   EXECUTE replace(body,edit.old,edit.new);
 END LOOP;
END $$;
COMMIT;
