-- REM-01: report a confirmed civil one-off's committed reminder status.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
SET LOCAL ROLE personal_executor;

CREATE FUNCTION beta.ui_decision_reminders(actor bigint,bot_id bigint,p uuid)
RETURNS TABLE(minutes integer,reminder_status text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE epoch_id uuid;
BEGIN
 epoch_id:=beta.ui_owner(actor,bot_id);
 RETURN QUERY SELECT x.minute,CASE
   WHEN o.id IS NULL THEN 'beyond_horizon'
   WHEN EXISTS(SELECT FROM beta.slot s WHERE s.occurrence=o.id AND s.minutes=x.minute) THEN 'saved'
   ELSE 'elapsed' END
 FROM beta.proposal r
 JOIN beta.ui_call c ON c.proposal=r.id AND c.epoch=r.epoch AND c.method='editMessageText'
 LEFT JOIN beta.occurrence o ON o.rule=r.id AND o.starts=(r.starts+r.at_time) AT TIME ZONE 'Asia/Kolkata'
 CROSS JOIN LATERAL unnest(r.offsets) WITH ORDINALITY AS x(minute,position)
 WHERE r.id=p AND r.epoch=epoch_id AND r.state='active' AND r.frequency='once'
 AND NOT EXISTS (SELECT FROM beta.lunar_schedule WHERE rule=r.id)
 AND NOT EXISTS (SELECT FROM beta.monthly_dashami_rule WHERE rule=r.id)
 AND NOT EXISTS (SELECT FROM beta.lunar_generic_rule WHERE rule=r.id)
 AND (o.id IS NOT NULL OR r.starts>(c.reserved_at AT TIME ZONE 'Asia/Kolkata')::date+400)
 ORDER BY x.position;
END $$;
REVOKE ALL ON FUNCTION beta.ui_decision_reminders(bigint,bigint,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.ui_decision_reminders(bigint,bigint,uuid) TO personal_gateway;
COMMIT;
