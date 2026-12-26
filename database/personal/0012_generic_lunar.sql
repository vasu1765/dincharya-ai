-- Synthetic-only profile admission. No reviewed production profile is seeded.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
CREATE ROLE personal_lunar_publisher NOLOGIN;
GRANT CONNECT ON DATABASE dincharya_personal_candidate TO personal_lunar_publisher;
GRANT USAGE ON SCHEMA beta TO personal_lunar_publisher;
SET LOCAL ROLE personal_executor;

CREATE TABLE beta.lunar_profile (
 digest text PRIMARY KEY CHECK(digest ~ '^[0-9a-f]{64}$'),
 artifact text NOT NULL CHECK(octet_length(artifact) BETWEEN 1 AND 65536),
 first_day date NOT NULL, end_day date NOT NULL,
 frequency text NOT NULL CHECK(frequency IN ('monthly','annual')),
 ordinal integer NOT NULL CHECK(ordinal BETWEEN 1 AND 30),
 month text, convention text NOT NULL CHECK(convention IN ('amanta','purnimanta')),
 intercalation text NOT NULL CHECK(intercalation IN ('ordinary','adhika','both')),
 repeated text NOT NULL CHECK(repeated IN ('review','first','last')),
 birth_basis text NOT NULL CHECK(birth_basis IN ('explicit_rule','instant','sunrise')),
 CHECK((month IS NULL)=(frequency='monthly')),
 CHECK(first_day>=DATE '1901-01-01' AND end_day<=DATE '2100-01-01'
       AND end_day-first_day BETWEEN 1 AND 730),
 CHECK(digest=encode(sha256(convert_to(artifact,'UTF8')),'hex'))
);
CREATE TABLE beta.lunar_forecast (
 profile text NOT NULL REFERENCES beta.lunar_profile,
 identity jsonb NOT NULL, cycle integer NOT NULL CHECK(cycle BETWEEN -1300 AND 1300),
 anchor date NOT NULL, selected_day date,
 disposition text NOT NULL CHECK(disposition IN
     ('selected','repeated_selected','skipped','repeated','guarded','unsupported')),
 margin_seconds integer,
 CHECK(CASE WHEN disposition IN ('selected','repeated_selected') THEN
   selected_day IS NOT NULL AND selected_day=anchor AND margin_seconds IS NOT NULL
      AND margin_seconds BETWEEN 301 AND 172800
 ELSE selected_day IS NULL AND margin_seconds IS NULL END),
 PRIMARY KEY(profile,identity), UNIQUE(profile,cycle), UNIQUE(profile,selected_day)
);
CREATE TABLE beta.lunar_generic_rule (
 rule uuid PRIMARY KEY REFERENCES beta.proposal,
 profile text NOT NULL REFERENCES beta.lunar_profile,
 first_identity jsonb NOT NULL, automatic boolean NOT NULL,
 FOREIGN KEY(profile,first_identity) REFERENCES beta.lunar_forecast(profile,identity),
 UNIQUE(rule,profile)
);
CREATE TABLE beta.lunar_generic_occurrence (
 rule uuid NOT NULL, profile text NOT NULL, identity jsonb NOT NULL,
 occurrence bigint UNIQUE REFERENCES beta.occurrence,
 disposition text NOT NULL CHECK(disposition IN ('materialized','conflict')),
 CHECK((occurrence IS NULL)=(disposition='conflict')),
 PRIMARY KEY(rule,identity),
 FOREIGN KEY(rule,profile) REFERENCES beta.lunar_generic_rule(rule,profile),
 FOREIGN KEY(profile,identity) REFERENCES beta.lunar_forecast(profile,identity)
);
CREATE TABLE beta.lunar_profile_withdrawal (
 profile text PRIMARY KEY REFERENCES beta.lunar_profile,
 withdrawn_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE FUNCTION beta.lunar_immutable() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 RAISE EXCEPTION 'immutable lunar evidence or occurrence binding';
END $$;
CREATE TRIGGER lunar_profile_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON beta.lunar_profile
 FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
CREATE TRIGGER lunar_forecast_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON beta.lunar_forecast
 FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
CREATE TRIGGER lunar_rule_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON beta.lunar_generic_rule
 FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
CREATE TRIGGER lunar_occurrence_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON beta.lunar_generic_occurrence
 FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
CREATE TRIGGER lunar_withdrawal_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON beta.lunar_profile_withdrawal
 FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();

CREATE FUNCTION beta.lunar_json_fields(value jsonb, fields text[]) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT CASE WHEN jsonb_typeof(value)='object' THEN value ?& fields
    AND NOT EXISTS(SELECT FROM jsonb_object_keys(value) k WHERE k<>ALL(fields)) ELSE false END
$$;

CREATE FUNCTION beta.admit_synthetic_lunar(artifact_arg text, reviewed_digest text, source_digest text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE b jsonb; r jsonb; f jsonb; p beta.lunar_profile; anchor_day date; chosen date; margin integer;
 months constant text[]:=ARRAY['chaitra','vaishakha','jyeshtha','ashadha','shravana','bhadrapada',
    'ashvina','kartika','margashirsha','pausha','magha','phalguna'];
BEGIN
 IF session_user<>'personal_lunar_publisher' THEN RAISE EXCEPTION 'publisher required' USING ERRCODE='42501'; END IF;
 IF artifact_arg IS NULL OR octet_length(artifact_arg)>65536
 OR NOT (artifact_arg IS JSON OBJECT WITH UNIQUE KEYS)
 OR reviewed_digest IS DISTINCT FROM encode(sha256(convert_to(artifact_arg,'UTF8')),'hex')
 OR source_digest IS NULL OR source_digest !~ '^[0-9a-f]{64}$'
 THEN RAISE EXCEPTION 'lunar artifact digest or encoding mismatch'; END IF;
 b:=artifact_arg::jsonb;
 r:=b->'rule';
 IF NOT beta.lunar_json_fields(b,ARRAY['version','scope','engine_sha256','source_sha256','location',
    'timezone','guard_seconds','publisher_seconds','sunrise_models','first','end','rule','forecasts'])
 OR b->'version' IS DISTINCT FROM '1'::jsonb OR b->>'scope' IS DISTINCT FROM 'synthetic'
 OR b->>'engine_sha256' IS DISTINCT FROM '5e1942e08cd5578377ac8b081b0adaac7fe74cea7073d741221f9a4a1dd16077'
 OR b->>'source_sha256' IS DISTINCT FROM source_digest
 OR b->>'location' IS DISTINCT FROM 'delhi' OR b->>'timezone' IS DISTINCT FROM 'Asia/Kolkata'
 OR b->'guard_seconds' IS DISTINCT FROM '300'::jsonb OR b->'publisher_seconds' IS DISTINCT FROM '90'::jsonb
 OR b->'sunrise_models' IS DISTINCT FROM '["upper_limb_50","pac_47_hypothesis"]'::jsonb
 OR NOT beta.lunar_json_fields(r,ARRAY['frequency','ordinal','month','convention','intercalation','repeated','birth_basis'])
 OR jsonb_typeof(r->'ordinal') IS DISTINCT FROM 'number' OR (r->>'ordinal') !~ '^[0-9]{1,2}$'
 OR (r->>'month' IS NOT NULL AND (r->>'month')<>ALL(months))
 OR jsonb_typeof(b->'forecasts') IS DISTINCT FROM 'array'
 OR (b->>'first') !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' OR (b->>'end') !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'
 THEN RAISE EXCEPTION 'unreviewed lunar profile'; END IF;
 IF jsonb_array_length(b->'forecasts') NOT BETWEEN 1 AND 64 THEN
   RAISE EXCEPTION 'invalid lunar forecast count';
 END IF;
 -- Serialize exact replays and withdrawal with approval and rolling projection.
 PERFORM pg_advisory_xact_lock(18890421);
 IF EXISTS(SELECT FROM beta.lunar_profile WHERE digest=reviewed_digest) THEN RETURN; END IF;
 INSERT INTO beta.lunar_profile VALUES(reviewed_digest,artifact_arg,(b->>'first')::date,(b->>'end')::date,
    r->>'frequency',(r->>'ordinal')::integer,r->>'month',r->>'convention',
    r->>'intercalation',r->>'repeated',r->>'birth_basis') RETURNING * INTO p;
 FOR f IN SELECT value FROM jsonb_array_elements(b->'forecasts') LOOP
   IF NOT beta.lunar_json_fields(f,ARRAY['cycle','month','intercalation','anchor','status','day','margin_seconds'])
   OR jsonb_typeof(f->'cycle') IS DISTINCT FROM 'number' OR (f->>'cycle') !~ '^-?[0-9]{1,4}$'
   OR f->>'month' IS NULL OR (f->>'month')<>ALL(months)
   OR (p.month IS NOT NULL AND f->>'month'<>p.month)
   OR f->>'intercalation' IS NULL OR f->>'intercalation' NOT IN ('ordinary','adhika')
   OR (p.intercalation<>'both' AND f->>'intercalation'<>p.intercalation)
   OR (f->>'anchor') !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'
   OR (f->>'day' IS NOT NULL AND (f->>'day') !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$')
   OR (f->>'margin_seconds' IS NOT NULL AND
       (jsonb_typeof(f->'margin_seconds')<>'number' OR (f->>'margin_seconds') !~ '^[0-9]{1,6}$'))
   OR (f->>'status'='repeated_selected' AND p.repeated='review')
   THEN RAISE EXCEPTION 'unadmitted lunar forecast'; END IF;
   anchor_day:=(f->>'anchor')::date;
   chosen:=(f->>'day')::date;
   margin:=(f->>'margin_seconds')::integer;
   IF NOT (anchor_day>=p.first_day AND anchor_day<p.end_day) THEN
     RAISE EXCEPTION 'forecast outside reviewed horizon';
   END IF;
   INSERT INTO beta.lunar_forecast VALUES(p.digest,
      jsonb_build_object('version',2,'convention',p.convention,'month',f->>'month',
        'intercalation',f->>'intercalation','lunation_cycle',(f->>'cycle')::integer,
        'paksha',CASE WHEN p.ordinal<=15 THEN 'shukla' ELSE 'krishna' END,
        'tithi',(p.ordinal-1)%15+1),
      (f->>'cycle')::integer,anchor_day,chosen,f->>'status',margin);
 END LOOP;
END $$;

CREATE FUNCTION beta.ui_draft_generic_lunar(actor bigint,bot_id bigint,req bigint,title_arg text,
 profile_arg text,automatic_arg boolean,tod time,offs integer[],duration integer)
RETURNS TABLE(proposal uuid,ticket uuid,first_day date,end_day date,description text,withheld bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; p beta.lunar_profile; old beta.proposal; bound beta.lunar_generic_rule;
 first_forecast beta.lunar_forecast; token uuid; review_ticket uuid;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 IF automatic_arg IS NULL OR tod IS NULL OR extract(second FROM tod)<>0 THEN
   RAISE EXCEPTION 'explicit lunar approval policy and minute required';
 END IF;
 SELECT * INTO p FROM beta.lunar_profile WHERE digest=profile_arg;
 IF NOT FOUND OR EXISTS(SELECT FROM beta.lunar_profile_withdrawal WHERE profile=profile_arg)
 THEN RETURN; END IF;
 SELECT * INTO old FROM beta.proposal WHERE request_id=req;
 IF FOUND THEN
   SELECT * INTO bound FROM beta.lunar_generic_rule WHERE rule=old.id;
   IF NOT FOUND OR (old.epoch,bound.profile,bound.automatic) IS DISTINCT FROM (ep,profile_arg,automatic_arg)
   THEN RAISE EXCEPTION 'generic lunar request mismatch'; END IF;
   SELECT * INTO STRICT first_forecast FROM beta.lunar_forecast
    WHERE profile=profile_arg AND identity=bound.first_identity;
 ELSE
   SELECT f.* INTO first_forecast FROM beta.lunar_forecast f
    WHERE f.profile=profile_arg AND (f.selected_day+tod) AT TIME ZONE 'Asia/Kolkata'>clock_timestamp()
      AND f.selected_day<=(now() AT TIME ZONE 'Asia/Kolkata')::date+400
    ORDER BY f.selected_day LIMIT 1;
   IF NOT FOUND THEN RETURN; END IF;
 END IF;
 token:=beta.draft_v2(actor,req,title_arg,'once',first_forecast.selected_day,tod,offs,duration);
 IF old.id IS NULL THEN
   INSERT INTO beta.lunar_generic_rule VALUES(token,profile_arg,first_forecast.identity,automatic_arg);
 END IF;
 INSERT INTO beta.ui_call(epoch,proposal,method) VALUES(ep,token,'sendMessage')
 ON CONFLICT DO NOTHING RETURNING id INTO review_ticket;
 RETURN QUERY SELECT token,review_ticket,first_forecast.selected_day,p.end_day,
   concat_ws(' · ',p.frequency,p.convention,coalesce(p.month,'any admitted month'),
      'Tithi ordinal '||p.ordinal,p.intercalation,'repeat '||p.repeated,p.birth_basis),
   (SELECT count(*) FROM beta.lunar_forecast f WHERE f.profile=profile_arg AND f.selected_day IS NULL);
END $$;

CREATE FUNCTION beta.project_generic_lunar(p beta.proposal, rolling boolean) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE bound beta.lunar_generic_rule; f beta.lunar_forecast; candidate timestamptz; occurrence_id bigint;
BEGIN
 SELECT * INTO STRICT bound FROM beta.lunar_generic_rule WHERE rule=p.id;
 IF EXISTS(SELECT FROM beta.lunar_profile_withdrawal WHERE profile=bound.profile) THEN
   IF NOT rolling THEN RAISE EXCEPTION 'lunar profile withdrawn' USING ERRCODE='P2001'; END IF;
   RETURN;
 END IF;
 IF rolling AND NOT bound.automatic THEN RETURN; END IF;
 FOR f IN SELECT forecast.* FROM beta.lunar_forecast forecast
   WHERE forecast.profile=bound.profile AND forecast.selected_day>=p.starts
   AND forecast.selected_day<=(now() AT TIME ZONE 'Asia/Kolkata')::date+400
   AND (bound.automatic OR forecast.identity=bound.first_identity)
   AND (forecast.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata'>clock_timestamp()
   AND NOT EXISTS(SELECT FROM beta.lunar_generic_occurrence m
     WHERE m.rule=p.id AND m.identity=forecast.identity)
   ORDER BY forecast.selected_day
 LOOP
   candidate:=(f.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata';
   PERFORM beta.materialize_candidate(p,candidate,rolling);
   SELECT id INTO occurrence_id FROM beta.occurrence WHERE rule=p.id AND starts=candidate;
   INSERT INTO beta.lunar_generic_occurrence VALUES(p.id,bound.profile,f.identity,occurrence_id,
     CASE WHEN occurrence_id IS NULL THEN 'conflict' ELSE 'materialized' END);
 END LOOP;
 IF NOT rolling AND NOT EXISTS(SELECT FROM beta.lunar_generic_occurrence
    WHERE rule=p.id AND identity=bound.first_identity AND occurrence IS NOT NULL)
 THEN RAISE EXCEPTION 'lunar preview expired' USING ERRCODE='P2001'; END IF;
END $$;

CREATE FUNCTION beta.withdraw_synthetic_lunar(profile_arg text) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF session_user<>'personal_lunar_publisher' THEN RAISE EXCEPTION 'publisher required' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 IF EXISTS(SELECT FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence
    JOIN beta.lunar_generic_rule g ON g.rule=o.rule WHERE g.profile=profile_arg AND s.state='sending')
 THEN RAISE EXCEPTION 'lunar delivery in flight'; END IF;
 INSERT INTO beta.lunar_profile_withdrawal(profile) VALUES(profile_arg)
 ON CONFLICT DO NOTHING;
 IF NOT FOUND THEN RETURN false; END IF;
 UPDATE beta.slot s SET state='cancelled' FROM beta.occurrence o JOIN beta.lunar_generic_rule g ON g.rule=o.rule
 WHERE s.occurrence=o.id AND g.profile=profile_arg AND s.state='pending';
 UPDATE beta.occurrence o SET enabled=false FROM beta.lunar_generic_rule g
 WHERE g.rule=o.rule AND g.profile=profile_arg AND o.enabled AND o.starts>clock_timestamp();
 RETURN true;
END $$;

CREATE OR REPLACE FUNCTION beta.project(p beta.proposal) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF EXISTS(SELECT FROM beta.lunar_generic_rule WHERE rule=p.id) THEN
   PERFORM beta.project_generic_lunar(p,false);
 ELSE
   PERFORM beta.project_candidates(p,false);
 END IF;
END $$;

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
     WHEN SQLSTATE 'P2001' THEN
       UPDATE beta.proposal SET state='expired' WHERE id=p;
       outcome:='expired';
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
   IF EXISTS(SELECT FROM beta.lunar_generic_rule WHERE rule=p.id) THEN
     PERFORM beta.project_generic_lunar(p,true);
   ELSE
     PERFORM beta.project_candidates(p,true);
     PERFORM beta.project_lunar(p);
   END IF;
 END LOOP;
END $$;

CREATE OR REPLACE FUNCTION beta.reserve_duration_draft(actor bigint,bot_id bigint,req bigint,title_arg text,freq text,
 day date,tod time,offs integer[], duration integer, is_change boolean) RETURNS TABLE(proposal uuid,ticket uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE p uuid; t uuid; epoch_id uuid;
BEGIN
 epoch_id:=beta.ui_owner(actor,bot_id);
 p:=beta.draft_v2(actor,req,title_arg,freq,day,tod,offs,duration);
 IF EXISTS(SELECT FROM beta.lunar_generic_rule g WHERE g.rule=p) THEN
   RAISE EXCEPTION 'generic lunar request requires its original profile';
 END IF;
 INSERT INTO beta.ui_call(epoch,proposal,method) VALUES(epoch_id,p,'sendMessage') ON CONFLICT DO NOTHING RETURNING id INTO t;
 IF t IS NULL AND is_change IS DISTINCT FROM
     EXISTS(SELECT FROM beta.ui_change c WHERE c.proposal=p) THEN
   RAISE EXCEPTION 'request action mismatch';
 END IF;
 RETURN QUERY SELECT p,t;
END $$;

CREATE OR REPLACE FUNCTION beta.reject_lunar_replace() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF NEW.action='replace' AND EXISTS(SELECT FROM beta.lunar_schedule WHERE rule=NEW.target
    UNION ALL SELECT FROM beta.lunar_generic_rule WHERE rule=NEW.target) THEN
    RAISE EXCEPTION 'cancel the lunar rule before creating a reviewed replacement';
 END IF;
 RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION beta.ui_is_lunar(actor bigint, bot_id bigint, key_arg uuid) RETURNS boolean
LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT EXISTS(SELECT FROM beta.proposal p WHERE p.epoch=beta.ui_owner(actor,bot_id) AND p.id=key_arg AND p.state='active'
 AND (EXISTS(SELECT FROM beta.lunar_schedule l WHERE l.rule=p.id)
   OR EXISTS(SELECT FROM beta.lunar_generic_rule g WHERE g.rule=p.id)))
$$;

CREATE OR REPLACE FUNCTION beta.ui_rule_page_v2(actor bigint,bot_id bigint,page integer)
RETURNS TABLE(id uuid,revision integer,title text,frequency text,starts date,at_time time,
              offsets integer[],next_start timestamptz,duration_minutes integer,total bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 ep:=beta.ui_owner(actor,bot_id);
 IF page IS NULL OR page NOT BETWEEN 1 AND 17 THEN RAISE EXCEPTION 'invalid rule page'; END IF;
 RETURN QUERY WITH rules AS (
   SELECT p.* FROM beta.proposal p WHERE p.epoch=ep AND p.state='active'
   AND (p.frequency<>'once' OR EXISTS(SELECT FROM beta.lunar_generic_rule g WHERE g.rule=p.id) OR EXISTS(SELECT FROM beta.lunar_schedule l WHERE l.rule=p.id AND l.annual)
        OR EXISTS(SELECT FROM beta.monthly_dashami_rule m WHERE m.rule=p.id)
        OR EXISTS(SELECT FROM beta.occurrence o WHERE o.rule=p.id AND o.enabled AND o.starts>now()))
   ORDER BY p.starts,p.at_time,p.id LIMIT 100
 ), visible AS (
   SELECT p.*,count(*) OVER () AS total FROM rules p ORDER BY p.starts,p.at_time,p.id
   OFFSET ((page-1)*6) LIMIT (CASE WHEN page=17 THEN 4 ELSE 6 END)
 )
 SELECT p.id,p.revision,p.title,CASE WHEN g.rule IS NOT NULL THEN 'lunar '||q.frequency
              ||CASE WHEN w.profile IS NOT NULL THEN ' (withdrawn)' ELSE '' END
      WHEN m.rule IS NOT NULL THEN 'lunar monthly'
      WHEN l.annual THEN 'lunar annual' WHEN l.rule IS NOT NULL THEN 'lunar once'
      ELSE p.frequency END,p.starts,p.at_time,p.offsets,
      (SELECT min(o.starts) FROM beta.occurrence o WHERE o.rule=p.id AND o.enabled AND o.starts>now()),p.duration_minutes,p.total
 FROM visible p LEFT JOIN beta.lunar_schedule l ON l.rule=p.id
 LEFT JOIN beta.lunar_generic_rule g ON g.rule=p.id
 LEFT JOIN beta.lunar_profile q ON q.digest=g.profile
 LEFT JOIN beta.lunar_profile_withdrawal w ON w.profile=g.profile
 LEFT JOIN beta.monthly_dashami_rule m ON m.rule=p.id ORDER BY p.starts,p.at_time,p.id;
END $$;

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
 AND (o.starts >= first_day::timestamp AT TIME ZONE 'Asia/Kolkata'
      OR o.ends > first_day::timestamp AT TIME ZONE 'Asia/Kolkata')
 AND o.starts < (last_day+1)::timestamp AT TIME ZONE 'Asia/Kolkata'
 AND (include_elapsed OR coalesce(o.ends,o.starts)>now())
 ORDER BY o.starts,o.id LIMIT 16;
END $$;

-- Withdrawn or cancelled generic occurrences cannot be re-enabled.
CREATE FUNCTION beta.fence_generic_enable() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF NEW.enabled AND NOT OLD.enabled AND EXISTS(
    SELECT FROM beta.lunar_generic_rule WHERE rule=NEW.rule)
 THEN RAISE EXCEPTION 'generic lunar occurrence requires a new review'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER fence_generic_enable BEFORE UPDATE OF enabled ON beta.occurrence
 FOR EACH ROW EXECUTE FUNCTION beta.fence_generic_enable();

REVOKE ALL ON FUNCTION beta.admit_synthetic_lunar(text,text,text),beta.withdraw_synthetic_lunar(text),
 beta.ui_draft_generic_lunar(bigint,bigint,bigint,text,text,boolean,time,integer[],integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.admit_synthetic_lunar(text,text,text),beta.withdraw_synthetic_lunar(text)
 TO personal_lunar_publisher;
GRANT EXECUTE ON FUNCTION beta.ui_draft_generic_lunar(bigint,bigint,bigint,text,text,boolean,time,integer[],integer)
 TO personal_gateway;
GRANT SELECT ON beta.lunar_profile,beta.lunar_forecast,beta.lunar_generic_rule,
 beta.lunar_generic_occurrence,beta.lunar_profile_withdrawal TO personal_backup;
COMMIT;
