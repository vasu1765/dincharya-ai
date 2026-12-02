-- Duration snapshots and conflicts for the personal PostgreSQL 17 candidate.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
SET LOCAL ROLE personal_executor;

ALTER TABLE beta.proposal ADD COLUMN duration_minutes integer CHECK(duration_minutes BETWEEN 1 AND 1440);
ALTER TABLE beta.occurrence
 ADD COLUMN duration_minutes integer CHECK(duration_minutes BETWEEN 1 AND 1440),
 ADD COLUMN ends timestamptz,
 ADD CHECK ((ends IS NULL)=(duration_minutes IS NULL)),
 ADD CHECK (ends IS NULL OR (isfinite(starts) AND isfinite(ends) AND ends=starts+duration_minutes*interval '1 minute')),
 ADD CONSTRAINT beta_active_duration EXCLUDE USING gist (tstzrange(starts,ends,'[)') WITH &&)
 WHERE (enabled AND ends IS NOT NULL);

CREATE FUNCTION beta.snapshot_duration() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF TG_OP='INSERT' THEN
   SELECT p.duration_minutes INTO STRICT NEW.duration_minutes FROM beta.proposal p WHERE p.id=NEW.rule;
   NEW.ends:=NEW.starts+NEW.duration_minutes*interval '1 minute';
 ELSIF (NEW.rule,NEW.starts,NEW.duration_minutes,NEW.ends) IS DISTINCT FROM
       (OLD.rule,OLD.starts,OLD.duration_minutes,OLD.ends) THEN
   RAISE EXCEPTION 'immutable occurrence timing';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER snapshot_duration BEFORE INSERT OR UPDATE ON beta.occurrence
 FOR EACH ROW EXECUTE FUNCTION beta.snapshot_duration();

CREATE TABLE beta.projection_conflict (
 rule uuid REFERENCES beta.proposal NOT NULL, starts timestamptz NOT NULL,
 revision integer NOT NULL, PRIMARY KEY(rule,starts)
);

CREATE FUNCTION beta.draft_v2(actor bigint, req bigint, title_arg text, freq text, day date, tod time, offs integer[], duration integer)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE p beta.proposal; a beta.authority;
BEGIN
 SELECT * INTO STRICT a FROM beta.authority FOR SHARE;
 IF actor IS DISTINCT FROM a.recipient OR offs IS NULL OR cardinality(offs)>9
    OR (cardinality(offs)>0 AND array_ndims(offs) IS DISTINCT FROM 1)
    OR EXISTS(SELECT 1 FROM unnest(offs) x WHERE x IS NULL OR x NOT BETWEEN 0 AND 10080)
    OR cardinality(offs)<>(SELECT count(DISTINCT x) FROM unnest(offs) x)
 THEN RAISE EXCEPTION 'invalid owner or offsets'; END IF;
 IF duration IS NOT NULL AND (duration NOT BETWEEN 1 AND 1440
    OR day>(now() AT TIME ZONE 'Asia/Kolkata')::date+400)
 THEN RAISE EXCEPTION 'invalid duration or projection horizon'; END IF;
 INSERT INTO beta.proposal(request_id,epoch,expires,title,frequency,starts,at_time,offsets,duration_minutes)
 VALUES(req,a.epoch,now()+interval '15 minutes',title_arg,freq,day,tod,offs,duration)
 ON CONFLICT(request_id) DO NOTHING;
 SELECT * INTO STRICT p FROM beta.proposal WHERE request_id=req;
 IF (p.epoch,p.title,p.frequency,p.starts,p.at_time,p.offsets,p.duration_minutes) IS DISTINCT FROM
    (a.epoch,title_arg,freq,day,tod,offs,duration) THEN RAISE EXCEPTION 'request mismatch'; END IF;
 RETURN p.id;
END $$;

CREATE OR REPLACE FUNCTION beta.draft(actor bigint, req bigint, title_arg text, freq text, day date, tod time, offs integer[])
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 RETURN beta.draft_v2(actor,req,title_arg,freq,day,tod,offs,NULL);
END $$;

CREATE FUNCTION beta.reserve_duration_draft(actor bigint,bot_id bigint,req bigint,title_arg text,freq text,
 day date,tod time,offs integer[], duration integer, is_change boolean) RETURNS TABLE(proposal uuid,ticket uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE p uuid; t uuid; epoch_id uuid;
BEGIN
 epoch_id:=beta.ui_owner(actor,bot_id);
 p:=beta.draft_v2(actor,req,title_arg,freq,day,tod,offs,duration);
 INSERT INTO beta.ui_call(epoch,proposal,method) VALUES(epoch_id,p,'sendMessage') ON CONFLICT DO NOTHING RETURNING id INTO t;
 IF t IS NULL AND is_change IS DISTINCT FROM
     EXISTS(SELECT FROM beta.ui_change c WHERE c.proposal=p) THEN
   RAISE EXCEPTION 'request action mismatch';
 END IF;
 RETURN QUERY SELECT p,t;
END $$;

CREATE FUNCTION beta.ui_draft_v2(actor bigint,bot_id bigint,req bigint,title_arg text,freq text,
 day date,tod time,offs integer[],duration integer) RETURNS TABLE(proposal uuid,ticket uuid)
LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT * FROM beta.reserve_duration_draft(actor,bot_id,req,title_arg,freq,day,tod,offs,duration,false)
$$;

CREATE OR REPLACE FUNCTION beta.ui_draft(actor bigint,bot_id bigint,req bigint,title_arg text,freq text,
 day date,tod time,offs integer[]) RETURNS TABLE(proposal uuid,ticket uuid)
LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT * FROM beta.reserve_duration_draft(actor,bot_id,req,title_arg,freq,day,tod,offs,NULL,false)
$$;

CREATE FUNCTION beta.ui_change_draft_v2(actor bigint,bot_id bigint,req bigint,target_id uuid,op text,
 title_arg text,freq text,day date,tod time,offs integer[], expected integer, duration integer) RETURNS TABLE(proposal uuid,ticket uuid,label text)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE target beta.proposal; p uuid; t uuid; ep uuid; binding beta.ui_change;
BEGIN
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO target FROM beta.proposal WHERE id=target_id AND epoch=ep AND state='active' FOR UPDATE;
 IF NOT FOUND OR op IS NULL OR op NOT IN ('cancel','replace') THEN RETURN; END IF;
 IF target.revision IS DISTINCT FROM expected OR (op='replace' AND EXISTS(
    SELECT FROM beta.lunar_schedule WHERE rule=target_id UNION ALL
    SELECT FROM beta.monthly_dashami_rule WHERE rule=target_id)) THEN RETURN; END IF;
 IF op='replace' AND duration IS NULL AND target.duration_minutes IS NOT NULL THEN RETURN; END IF;
 IF op='cancel' THEN
   duration:=target.duration_minutes;
   title_arg:=target.title; freq:=target.frequency; day:=target.starts; tod:=target.at_time; offs:=target.offsets;
 END IF;
 SELECT d.proposal,d.ticket INTO STRICT p,t FROM beta.reserve_duration_draft(actor,bot_id,req,title_arg,freq,day,tod,offs,duration,true) d;
 IF t IS NOT NULL THEN
   INSERT INTO beta.ui_change VALUES(p,target.id,target.revision,op,NULL);
 ELSE
   SELECT * INTO STRICT binding FROM beta.ui_change WHERE ui_change.proposal=p AND ui_change.target=target_id AND action=op AND revision=expected;
 END IF;
 RETURN QUERY SELECT p,t,target.title;
END $$;

CREATE OR REPLACE FUNCTION beta.ui_change_draft(actor bigint,bot_id bigint,req bigint,target_id uuid,op text,
 title_arg text,freq text,day date,tod time,offs integer[]) RETURNS TABLE(proposal uuid,ticket uuid,label text)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE current_revision integer;
BEGIN
 PERFORM beta.ui_owner(actor,bot_id);
 SELECT p.revision INTO current_revision FROM beta.proposal p WHERE p.id=target_id;
 RETURN QUERY SELECT * FROM beta.ui_change_draft_v2(
   actor,bot_id,req,target_id,op,title_arg,freq,day,tod,offs,current_revision,NULL);
END $$;

-- Shared with qualified lunar projection and future reviewed profiles.
CREATE FUNCTION beta.materialize_candidate(p beta.proposal,candidate timestamptz,rolling boolean)
RETURNS void LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE occurrence_id bigint; constraint_name text;
BEGIN
  INSERT INTO beta.occurrence(rule,starts) VALUES(p.id,candidate)
  ON CONFLICT(rule,starts) DO NOTHING RETURNING id INTO occurrence_id;
  IF occurrence_id IS NOT NULL THEN
    INSERT INTO beta.slot(occurrence,minutes,due)
    SELECT occurrence_id,x,candidate-x*interval '1 minute' FROM unnest(p.offsets) x
    WHERE candidate-x*interval '1 minute'>now();
  END IF;
  IF rolling THEN DELETE FROM beta.projection_conflict WHERE rule=p.id AND starts=candidate; END IF;
EXCEPTION WHEN unique_violation OR exclusion_violation THEN
  GET STACKED DIAGNOSTICS constraint_name=CONSTRAINT_NAME;
  IF NOT rolling OR constraint_name NOT IN ('beta_active_start','beta_active_duration') THEN RAISE; END IF;
  INSERT INTO beta.projection_conflict VALUES(p.id,candidate,p.revision)
  ON CONFLICT(rule,starts) DO UPDATE SET revision=excluded.revision;
END $$;

-- Strict for owner approval. Rolling projection isolates a conflict to one occurrence.
CREATE FUNCTION beta.project_candidates(p beta.proposal, rolling boolean) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE candidate timestamptz;
BEGIN
 FOR candidate IN
   SELECT (d::date+p.at_time) AT TIME ZONE 'Asia/Kolkata'
   FROM generate_series(greatest(p.starts,(now() AT TIME ZONE 'Asia/Kolkata')::date)::timestamp,
     ((now() AT TIME ZONE 'Asia/Kolkata')::date+400)::timestamp,interval '1 day') d
   WHERE NOT EXISTS (SELECT FROM beta.occurrence o WHERE o.rule=p.id
      AND o.starts=(d::date+p.at_time) AT TIME ZONE 'Asia/Kolkata')
     AND (d::date+p.at_time) AT TIME ZONE 'Asia/Kolkata'>now()
     AND (p.frequency='daily' OR d::date=p.starts
       OR (p.frequency='weekly' AND (d::date-p.starts)%7=0)
       OR (p.frequency='yearly' AND to_char(d,'MM-DD')=to_char(p.starts,'MM-DD')))
 LOOP
   PERFORM beta.materialize_candidate(p,candidate,rolling);
 END LOOP;
END $$;
CREATE OR REPLACE FUNCTION beta.project(p beta.proposal) RETURNS void LANGUAGE sql
SET search_path=pg_catalog,pg_temp AS $$
 SELECT beta.project_candidates(p,false);
$$;

CREATE OR REPLACE FUNCTION beta.ui_decide(actor bigint,bot_id bigint,p uuid,origin bigint,accept boolean)
RETURNS TABLE(status text,method text,ticket uuid,title text,day date,tod time)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
<<decision>>
DECLARE r beta.proposal; epoch_id uuid; m text; t uuid; outcome text; ch beta.ui_change; target beta.proposal; change_token uuid; violated text;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 epoch_id:=beta.ui_owner(actor,bot_id);
 SELECT * INTO r FROM beta.proposal WHERE id=p AND epoch=epoch_id FOR UPDATE;
 IF NOT FOUND OR accept IS NULL OR NOT EXISTS(SELECT FROM beta.ui_call c WHERE c.proposal=p
 AND c.method='sendMessage' AND c.state='received' AND c.chat=actor AND c.message=origin)
 THEN RETURN; END IF;
 SELECT * INTO ch FROM beta.ui_change WHERE ui_change.proposal=p;
 IF r.state='pending' AND ch.proposal IS NOT NULL THEN
   SELECT * INTO STRICT target FROM beta.proposal WHERE id=ch.target FOR UPDATE;
   outcome:='expired';
   IF r.expires>clock_timestamp() AND target.epoch=epoch_id AND target.revision=ch.revision AND target.state='active' THEN
     IF NOT accept THEN outcome:='kept';
     ELSIF ch.action='cancel' OR (r.starts+r.at_time) AT TIME ZONE 'Asia/Kolkata'>clock_timestamp() THEN
       BEGIN
         change_token:=beta.review_change(actor,r.request_id,target.id,'cancel');
         PERFORM beta.apply_change(actor,change_token);
         outcome:=CASE WHEN ch.action='replace' THEN beta.decide(actor,p,true) ELSE 'cancelled' END;
         IF ch.action='replace' AND outcome<>'active' THEN RAISE EXCEPTION 'stale replacement' USING ERRCODE='P2001'; END IF;
       EXCEPTION WHEN unique_violation OR exclusion_violation THEN
         GET STACKED DIAGNOSTICS violated=CONSTRAINT_NAME;
         IF violated NOT IN ('beta_active_start','beta_active_duration') THEN RAISE; END IF;
         outcome:='conflict';
       WHEN SQLSTATE 'P2001' THEN outcome:='expired';
       END;
     END IF;
   END IF;
   IF outcome<>'active' THEN UPDATE beta.proposal SET state=CASE WHEN outcome='cancelled' THEN 'cancelled' ELSE 'expired' END WHERE id=p; END IF;
   outcome:=CASE outcome WHEN 'active' THEN 'replaced' WHEN 'cancelled' THEN 'removed' ELSE outcome END;
   UPDATE beta.ui_change SET outcome=decision.outcome WHERE ui_change.proposal=p;
   m:='editMessageText';
 ELSIF r.state='pending' THEN
   IF r.expires<=clock_timestamp() OR (r.starts+r.at_time) AT TIME ZONE 'Asia/Kolkata'<=clock_timestamp() THEN
     UPDATE beta.proposal SET state='expired' WHERE id=p;
     outcome:='expired';
   ELSE
     BEGIN
       outcome:=beta.decide(actor,p,accept);
     EXCEPTION WHEN unique_violation OR exclusion_violation THEN
       GET STACKED DIAGNOSTICS violated=CONSTRAINT_NAME;
       IF violated NOT IN ('beta_active_start','beta_active_duration') THEN RAISE; END IF;
       UPDATE beta.proposal SET state='expired' WHERE id=p;
       outcome:='conflict';
     END;
   END IF;
   m:='editMessageText';
 ELSE
   outcome:=coalesce(ch.outcome,r.state);
   m:='answerCallbackQuery';
 END IF;
 INSERT INTO beta.ui_call(epoch,proposal,method) VALUES(epoch_id,p,m) ON CONFLICT DO NOTHING RETURNING id INTO t;
 RETURN QUERY SELECT outcome,m,t,r.title,r.starts,r.at_time;
END $$;

CREATE FUNCTION beta.ui_decide_v2(actor bigint,bot_id bigint,p uuid,origin bigint,accept boolean)
RETURNS TABLE(status text,method text,ticket uuid,title text,day date,tod time,duration_minutes integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 RETURN QUERY SELECT d.status,d.method,d.ticket,d.title,d.day,d.tod,r.duration_minutes
 FROM beta.ui_decide(actor,bot_id,p,origin,accept) d JOIN beta.proposal r ON r.id=p;
END $$;

CREATE OR REPLACE FUNCTION beta.project_lunar(p beta.proposal) RETURNS void LANGUAGE plpgsql
SET search_path=pg_catalog,pg_temp AS $$
DECLARE candidate timestamptz;
BEGIN
 FOR candidate IN
 WITH days AS (
  SELECT r.day
  FROM beta.lunar_schedule l JOIN beta.lunar_reference r USING(lunar_key,month_kind)
  WHERE l.rule=p.id AND l.annual AND (r.selection='single' OR r.selection=l.repeated)
  UNION ALL
  SELECT c.day FROM beta.monthly_dashami_rule m
  JOIN beta.monthly_dashami_calendar c ON c.convention=m.convention WHERE m.rule=p.id
 ), eligible AS (
  SELECT (day+p.at_time) AT TIME ZONE 'Asia/Kolkata' AS starts FROM days
  WHERE p.state='active' AND day>p.starts
  AND day<=(now() AT TIME ZONE 'Asia/Kolkata')::date+400
 )
 SELECT DISTINCT e.starts FROM eligible e WHERE e.starts>now()
   AND NOT EXISTS(SELECT FROM beta.occurrence o WHERE o.rule=p.id AND o.starts=e.starts)
 ORDER BY e.starts
 LOOP
   PERFORM beta.materialize_candidate(p,candidate,true);
 END LOOP;
END $$;

CREATE OR REPLACE FUNCTION beta.roll_forward() RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE p beta.proposal;
BEGIN
 IF NOT beta.owned('personal_worker') THEN RAISE EXCEPTION 'worker fenced'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 IF NOT EXISTS(SELECT FROM beta.authority WHERE enabled FOR SHARE)
 THEN RAISE EXCEPTION 'worker fenced'; END IF;
 DELETE FROM beta.projection_conflict WHERE starts<=now();
 FOR p IN SELECT r.* FROM beta.proposal r JOIN beta.authority a ON a.epoch=r.epoch
          WHERE r.state='active' ORDER BY r.id FOR UPDATE OF r LOOP
   PERFORM beta.project_candidates(p,true);
   PERFORM beta.project_lunar(p);
 END LOOP;
END $$;

CREATE OR REPLACE FUNCTION beta.claim() RETURNS TABLE(slot_id bigint,token uuid,recipient bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE a beta.authority;
BEGIN
 IF NOT beta.owned('personal_worker') THEN RAISE EXCEPTION 'worker fenced'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 SELECT * INTO STRICT a FROM beta.authority WHERE enabled FOR SHARE;
 UPDATE beta.slot SET state='uncertain',lease=NULL,deadline=NULL WHERE state='sending' AND deadline<=clock_timestamp();
 UPDATE beta.slot SET state='cancelled' WHERE state='pending' AND due<now()-a.lookback;
 IF EXISTS(SELECT 1 FROM beta.slot WHERE state='sending') THEN RETURN; END IF;
 RETURN QUERY WITH picked AS (
 SELECT s.id FROM beta.slot s WHERE s.state='pending' AND s.due<=now() AND (s.retry_after IS NULL OR s.retry_after<=now()) ORDER BY s.due,s.id
 LIMIT 1 FOR UPDATE SKIP LOCKED)
 UPDATE beta.slot s SET state='sending',attempts=attempts+1,lease=gen_random_uuid(),deadline=clock_timestamp()+interval '2 minutes'
 FROM picked WHERE s.id=picked.id RETURNING s.id,s.lease,a.recipient;
END $$;

CREATE FUNCTION beta.ui_agenda_v2(actor bigint,bot_id bigint,first_day date,last_day date,include_elapsed boolean)
RETURNS TABLE(title text,starts timestamptz,ends timestamptz,duration_minutes integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 ep:=beta.ui_owner(actor,bot_id);
 IF first_day IS NULL OR last_day IS NULL OR last_day-first_day NOT BETWEEN 0 AND 6
    OR include_elapsed IS NULL OR (include_elapsed AND (first_day<>last_day
        OR first_day<>(now() AT TIME ZONE 'Asia/Kolkata')::date))
 THEN RAISE EXCEPTION 'invalid agenda window'; END IF;
 RETURN QUERY SELECT p.title,o.starts,o.ends,o.duration_minutes FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule
 WHERE p.epoch=ep AND p.state='active' AND o.enabled
 AND (o.starts >= first_day::timestamp AT TIME ZONE 'Asia/Kolkata'
      OR o.ends > first_day::timestamp AT TIME ZONE 'Asia/Kolkata')
 AND o.starts < (last_day+1)::timestamp AT TIME ZONE 'Asia/Kolkata'
 AND (include_elapsed OR coalesce(o.ends,o.starts)>now())
 ORDER BY o.starts,o.id LIMIT 16;
END $$;

CREATE FUNCTION beta.ui_change_revision_v2(actor bigint,bot_id bigint,req bigint,target_id uuid,expected integer,op text,
 title_arg text,freq text,day date,tod time,offs integer[],duration integer) RETURNS TABLE(proposal uuid,ticket uuid,label text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 ep:=beta.ui_owner(actor,bot_id);
 PERFORM FROM beta.proposal p WHERE p.id=target_id AND p.epoch=ep AND p.state='active'
 AND p.revision=expected FOR UPDATE OF p;
 IF NOT FOUND OR (op='replace' AND EXISTS(SELECT FROM beta.lunar_schedule WHERE rule=target_id UNION ALL
    SELECT FROM beta.monthly_dashami_rule WHERE rule=target_id)) THEN RETURN; END IF;
 RETURN QUERY SELECT d.proposal,d.ticket,d.label FROM beta.ui_change_draft_v2(
   actor,bot_id,req,target_id,op,title_arg,freq,day,tod,offs,expected,duration) d;
END $$;

CREATE FUNCTION beta.ui_rule_page_v2(actor bigint,bot_id bigint,page integer)
RETURNS TABLE(id uuid,revision integer,title text,frequency text,starts date,at_time time,
              offsets integer[],next_start timestamptz,duration_minutes integer,total bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 ep:=beta.ui_owner(actor,bot_id);
 IF page IS NULL OR page NOT BETWEEN 1 AND 17 THEN RAISE EXCEPTION 'invalid rule page'; END IF;
 RETURN QUERY WITH rules AS (
   SELECT p.* FROM beta.proposal p WHERE p.epoch=ep AND p.state='active'
   AND (p.frequency<>'once' OR EXISTS(SELECT FROM beta.lunar_schedule l WHERE l.rule=p.id AND l.annual)
        OR EXISTS(SELECT FROM beta.monthly_dashami_rule m WHERE m.rule=p.id)
        OR EXISTS(SELECT FROM beta.occurrence o WHERE o.rule=p.id AND o.enabled AND o.starts>now()))
   ORDER BY p.starts,p.at_time,p.id LIMIT 100
 ), visible AS (
   SELECT p.*,count(*) OVER () AS total FROM rules p ORDER BY p.starts,p.at_time,p.id
   OFFSET ((page-1)*6) LIMIT (CASE WHEN page=17 THEN 4 ELSE 6 END)
 )
 SELECT p.id,p.revision,p.title,CASE WHEN m.rule IS NOT NULL THEN 'lunar monthly'
      WHEN l.annual THEN 'lunar annual' WHEN l.rule IS NOT NULL THEN 'lunar once'
      ELSE p.frequency END,p.starts,p.at_time,p.offsets,
      (SELECT min(o.starts) FROM beta.occurrence o WHERE o.rule=p.id AND o.enabled AND o.starts>now()),p.duration_minutes,p.total
 FROM visible p LEFT JOIN beta.lunar_schedule l ON l.rule=p.id
 LEFT JOIN beta.monthly_dashami_rule m ON m.rule=p.id ORDER BY p.starts,p.at_time,p.id;
END $$;

CREATE FUNCTION beta.ui_availability_v2(actor bigint,bot_id bigint,window_start timestamptz,window_end timestamptz)
RETURNS TABLE(starts timestamptz,ends timestamptz,unknown_duration boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 ep:=beta.ui_owner(actor,bot_id);
 IF window_start IS NULL OR window_end IS NULL OR NOT isfinite(window_start) OR NOT isfinite(window_end)
 OR window_end<=window_start OR window_end-window_start>interval '7 days'
 THEN RAISE EXCEPTION 'invalid availability window'; END IF;
 RETURN QUERY SELECT o.starts,o.ends,o.ends IS NULL FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule
 WHERE p.epoch=ep AND p.state='active' AND o.enabled AND o.starts<window_end
 AND (o.ends>window_start OR (o.ends IS NULL AND o.starts>=window_start))
 ORDER BY o.starts,o.id;
END $$;

CREATE FUNCTION beta.ui_projection_conflicts(actor bigint,bot_id bigint) RETURNS bigint
LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT count(*) FROM beta.projection_conflict c JOIN beta.proposal p ON p.id=c.rule
 WHERE p.epoch=beta.ui_owner(actor,bot_id) AND p.state='active'
 AND p.revision=c.revision AND c.starts>now();
$$;
GRANT SELECT ON beta.projection_conflict TO personal_backup;
GRANT EXECUTE ON FUNCTION beta.ui_draft_v2(bigint,bigint,bigint,text,text,date,time,integer[],integer),
 beta.ui_change_revision_v2(bigint,bigint,bigint,uuid,integer,text,text,text,date,time,integer[],integer),
 beta.ui_decide_v2(bigint,bigint,uuid,bigint,boolean),
 beta.ui_rule_page_v2(bigint,bigint,integer), beta.ui_availability_v2(bigint,bigint,timestamptz,timestamptz),
 beta.ui_agenda_v2(bigint,bigint,date,date,boolean), beta.ui_projection_conflicts(bigint,bigint)
 TO personal_gateway;
COMMIT;
