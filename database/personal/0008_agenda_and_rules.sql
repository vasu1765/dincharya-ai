-- Read models and revision-bound rule actions. No schedule or ledger rewrite.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
SET LOCAL ROLE personal_executor;

CREATE FUNCTION beta.ui_agenda(actor bigint,bot_id bigint,first_day date,last_day date,include_elapsed boolean)
RETURNS TABLE(title text,starts timestamptz)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 ep:=beta.ui_owner(actor,bot_id);
 IF first_day IS NULL OR last_day IS NULL OR last_day-first_day NOT BETWEEN 0 AND 6
    OR include_elapsed IS NULL OR (include_elapsed AND (first_day<>last_day
        OR first_day<>(now() AT TIME ZONE 'Asia/Kolkata')::date))
 THEN RAISE EXCEPTION 'invalid agenda window'; END IF;
 RETURN QUERY SELECT p.title,o.starts FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule
 WHERE p.epoch=ep AND p.state='active' AND o.enabled
 AND o.starts >= first_day::timestamp AT TIME ZONE 'Asia/Kolkata'
 AND o.starts < (last_day+1)::timestamp AT TIME ZONE 'Asia/Kolkata'
 AND (include_elapsed OR o.starts>now())
 ORDER BY o.starts,o.id LIMIT 16;
END $$;

CREATE FUNCTION beta.ui_rule_page(actor bigint,bot_id bigint,page integer)
RETURNS TABLE(id uuid,revision integer,title text,frequency text,starts date,at_time time,
              offsets integer[],next_start timestamptz,total bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 ep:=beta.ui_owner(actor,bot_id);
 IF page IS NULL OR page NOT BETWEEN 1 AND 17 THEN RAISE EXCEPTION 'invalid rule page'; END IF;
 RETURN QUERY WITH rules AS (
   SELECT p.* FROM beta.proposal p WHERE p.epoch=ep AND p.state='active'
   AND (p.frequency<>'once' OR EXISTS(SELECT FROM beta.lunar_schedule l WHERE l.rule=p.id AND l.annual)
        OR EXISTS(SELECT FROM beta.occurrence o WHERE o.rule=p.id AND o.enabled AND o.starts>now()))
   ORDER BY p.starts,p.at_time,p.id LIMIT 100
 ), visible AS (
   SELECT p.*,count(*) OVER () AS total FROM rules p ORDER BY p.starts,p.at_time,p.id
   OFFSET ((page-1)*6) LIMIT (CASE WHEN page=17 THEN 4 ELSE 6 END)
 )
 SELECT p.id,p.revision,p.title,CASE WHEN l.annual THEN 'lunar annual'
      WHEN l.rule IS NOT NULL THEN 'lunar once' ELSE p.frequency END,p.starts,p.at_time,p.offsets,
      (SELECT min(o.starts) FROM beta.occurrence o WHERE o.rule=p.id AND o.enabled AND o.starts>now()),p.total
 FROM visible p LEFT JOIN beta.lunar_schedule l ON l.rule=p.id ORDER BY p.starts,p.at_time,p.id;
END $$;

CREATE FUNCTION beta.ui_change_revision(actor bigint,bot_id bigint,req bigint,target_id uuid,expected integer,op text,
 title_arg text,freq text,day date,tod time,offs integer[]) RETURNS TABLE(proposal uuid,ticket uuid,label text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 ep:=beta.ui_owner(actor,bot_id);
 PERFORM FROM beta.proposal p WHERE p.id=target_id AND p.epoch=ep AND p.state='active'
 AND p.revision=expected FOR UPDATE OF p;
 IF NOT FOUND OR (op='replace' AND EXISTS(SELECT FROM beta.lunar_schedule WHERE rule=target_id)) THEN RETURN; END IF;
 RETURN QUERY SELECT d.proposal,d.ticket,d.label FROM beta.ui_change_draft(
   actor,bot_id,req,target_id,op,title_arg,freq,day,tod,offs) d;
END $$;
REVOKE ALL ON FUNCTION beta.ui_agenda(bigint,bigint,date,date,boolean),beta.ui_rule_page(bigint,bigint,integer),
 beta.ui_change_revision(bigint,bigint,bigint,uuid,integer,text,text,text,date,time,integer[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.ui_agenda(bigint,bigint,date,date,boolean),beta.ui_rule_page(bigint,bigint,integer),
 beta.ui_change_revision(bigint,bigint,bigint,uuid,integer,text,text,text,date,time,integer[]) TO personal_gateway;
COMMIT;
