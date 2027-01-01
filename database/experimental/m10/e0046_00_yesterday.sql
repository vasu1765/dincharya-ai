-- A14. Read one retained calendar day. A Telegram receipt says nothing about completion.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR to_regclass('adhyayan.card') IS NULL OR to_regclass('beta.trouble') IS NULL
 THEN RAISE EXCEPTION 'e0045 PG17 candidate required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

CREATE FUNCTION beta.yesterday(actor bigint,bot_id bigint)
RETURNS TABLE(title text,starts timestamptz,statuses text[])
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid:=beta.ui_owner(actor,bot_id);
 today date:=(now() AT TIME ZONE 'Asia/Kolkata')::date;
BEGIN
 RETURN QUERY
 SELECT p.title,o.starts,ARRAY(
   SELECT CASE
    WHEN s.state='sent' THEN 'sent'
    WHEN s.state='uncertain' THEN 'unconfirmed'
    WHEN s.state='dead' THEN 'failed'
    WHEN EXISTS(SELECT FROM beta.trouble t WHERE t.slot=s.id AND t.kind='late' AND t.epoch=ep) THEN 'missed'
    WHEN s.state='cancelled' THEN 'cancelled'
    ELSE 'unsettled' END
   FROM beta.slot s WHERE s.occurrence=o.id ORDER BY s.due,s.id)
 FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule
 WHERE p.epoch=ep AND o.starts >= (today-1)::timestamp AT TIME ZONE 'Asia/Kolkata'
   AND o.starts < today::timestamp AT TIME ZONE 'Asia/Kolkata'
   AND (o.enabled OR EXISTS(SELECT FROM beta.slot s WHERE s.occurrence=o.id AND
          (s.state IN ('sent','uncertain','dead') OR EXISTS(SELECT FROM beta.trouble t WHERE t.epoch=ep AND t.slot=s.id AND t.kind='late'))))
 ORDER BY o.starts,o.id LIMIT 16;
END $$;
REVOKE ALL ON FUNCTION beta.yesterday(bigint,bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.yesterday(bigint,bigint) TO personal_gateway;
COMMIT;
