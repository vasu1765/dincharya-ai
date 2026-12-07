-- REM-01: report a confirmed one-off rule's reminders from the committed slot rows.
-- Read-only. Elapsed offsets are reported as not saved; nothing is projected or sent.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
SET LOCAL ROLE personal_executor;

CREATE FUNCTION beta.ui_decision_reminders(actor bigint,bot_id bigint,p uuid)
RETURNS TABLE(minutes integer,saved boolean)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE epoch_id uuid;
BEGIN
 epoch_id:=beta.ui_owner(actor,bot_id);
 RETURN QUERY SELECT x.minute,EXISTS(SELECT FROM beta.slot s WHERE s.occurrence=o.id AND s.minutes=x.minute)
 FROM beta.proposal r JOIN beta.occurrence o ON o.rule=r.id
 CROSS JOIN LATERAL unnest(r.offsets) WITH ORDINALITY AS x(minute,position)
 WHERE r.id=p AND r.epoch=epoch_id AND r.state='active' AND r.frequency='once'
 AND o.starts=(r.starts+r.at_time) AT TIME ZONE 'Asia/Kolkata'
 ORDER BY x.position;
END $$;
REVOKE ALL ON FUNCTION beta.ui_decision_reminders(bigint,bigint,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.ui_decision_reminders(bigint,bigint,uuid) TO personal_gateway;
COMMIT;
