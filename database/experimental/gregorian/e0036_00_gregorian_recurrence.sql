-- Candidate-only migration after the unchanged 53-migration release prefix.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int / 10000<>17
    OR to_regprocedure('beta.finish_occurrence_dismissal_prompt(bigint,bigint,uuid,bigint)') IS NULL
 THEN RAISE EXCEPTION 'e0035_09 PG17 candidate required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

CREATE FUNCTION beta.gregorian_spec_valid(spec jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,pg_temp AS $$
DECLARE anchor_date date; end_date date; unit text; step integer; needs_policy boolean; selectors boolean;
BEGIN
 IF spec IS NULL OR NOT beta.lunar_json_fields(spec,ARRAY['version','anchor','unit','interval','weekdays','month_days',
      'ordinal_weekdays','last_day','invalid_date','until','count'])
    OR spec->'version'<>'1'::jsonb OR jsonb_typeof(spec->'anchor')<>'string'
    OR jsonb_typeof(spec->'unit')<>'string' OR jsonb_typeof(spec->'interval')<>'number'
    OR jsonb_typeof(spec->'weekdays')<>'array' OR jsonb_typeof(spec->'month_days')<>'array'
    OR jsonb_typeof(spec->'ordinal_weekdays')<>'array' OR jsonb_typeof(spec->'last_day')<>'boolean'
    OR jsonb_typeof(spec->'invalid_date') NOT IN ('string','null')
    OR jsonb_typeof(spec->'until') NOT IN ('string','null') OR jsonb_typeof(spec->'count') NOT IN ('number','null')
 THEN RETURN false; END IF;
 IF spec->>'anchor' !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' OR spec->>'interval' !~ '^[1-9][0-9]{0,3}$'
    OR jsonb_array_length(spec->'weekdays')>7 OR jsonb_array_length(spec->'month_days')>31
    OR jsonb_array_length(spec->'ordinal_weekdays')>42 THEN RETURN false; END IF;
 anchor_date:=(spec->>'anchor')::date;
 unit:=spec->>'unit'; step:=(spec->>'interval')::integer;
 IF step>(CASE unit WHEN 'day' THEN 3660 WHEN 'week' THEN 520 WHEN 'month' THEN 120 WHEN 'year' THEN 100 ELSE 0 END)
 THEN RETURN false; END IF;
 IF spec->>'until' IS NOT NULL THEN
   IF spec->>'until' !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' OR spec->>'count' IS NOT NULL THEN RETURN false; END IF;
   end_date:=(spec->>'until')::date;
   IF end_date<anchor_date THEN RETURN false; END IF;
 END IF;
 IF spec->>'count' IS NOT NULL AND (spec->>'count' !~ '^[1-9][0-9]{0,4}$' OR (spec->>'count')::integer>10000)
 THEN RETURN false; END IF;
 IF EXISTS(SELECT FROM jsonb_array_elements(spec->'weekdays') v WHERE v::text !~ '^[0-6]$')
    OR EXISTS(SELECT FROM jsonb_array_elements(spec->'month_days') v WHERE v::text !~ '^([1-9]|[12][0-9]|3[01])$')
    OR EXISTS(SELECT FROM jsonb_array_elements(spec->'ordinal_weekdays') v WHERE v::text !~ '^\[(-1|[1-5]), [0-6]\]$')
 THEN RETURN false; END IF;
 -- Canonical selectors are sorted and deduplicated; the same dates yield the same payload and digest.
 IF spec->'weekdays'<>coalesce((SELECT jsonb_agg(DISTINCT v ORDER BY v) FROM jsonb_array_elements(spec->'weekdays') v),'[]')
    OR spec->'month_days'<>coalesce((SELECT jsonb_agg(DISTINCT v ORDER BY v) FROM jsonb_array_elements(spec->'month_days') v),'[]')
    OR spec->'ordinal_weekdays'<>coalesce((SELECT jsonb_agg(DISTINCT v ORDER BY v) FROM jsonb_array_elements(spec->'ordinal_weekdays') v),'[]')
 THEN RETURN false; END IF;
 selectors:=spec->'month_days'<>'[]' OR spec->'ordinal_weekdays'<>'[]' OR spec->'last_day'='true';
 IF (unit<>'month' AND selectors) OR (unit<>'week' AND spec->'weekdays'<>'[]') THEN RETURN false; END IF;
 needs_policy:=(unit='month' AND ((NOT selectors AND extract(day FROM anchor_date)>=29) OR EXISTS(
   SELECT FROM jsonb_array_elements(spec->'month_days') v WHERE v::text::integer>=29)))
   OR (unit='year' AND extract(month FROM anchor_date)=2 AND extract(day FROM anchor_date)=29);
 IF needs_policy THEN RETURN coalesce(spec->>'invalid_date' IN ('clamp','skip'),false); END IF;
 RETURN spec->>'invalid_date' IS NULL;
EXCEPTION WHEN invalid_datetime_format OR datetime_field_overflow OR numeric_value_out_of_range THEN RETURN false;
END $$;

-- Internal enumerator in local calendar dates. With a count, every eligible identity from the anchor consumes one ordinal.
-- Without a count, jump directly to the first relevant period. The optional result bound is used only to find the first date.
CREATE FUNCTION beta.gregorian_dates(spec jsonb,first_day date,last_day date,result_limit integer DEFAULT NULL)
RETURNS SETOF date LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,pg_temp AS $$
DECLARE anchor_date date:=(spec->>'anchor')::date; unit text:=spec->>'unit'; step integer:=(spec->>'interval')::integer;
 cutoff date:=least(last_day,coalesce((spec->>'until')::date,last_day)); want integer:=(spec->>'count')::integer;
 emitted integer:=0; ordinal integer:=0; position integer; last_position integer; offset_n integer;
 anchor_dow integer:=extract(isodow FROM anchor_date)::integer-1; base_day integer:=extract(day FROM anchor_date)::integer;
 anchor_year integer:=extract(year FROM anchor_date)::integer; anchor_month integer:=extract(month FROM anchor_date)::integer;
 week_days integer[]; month_days integer[]; ordinal_weekdays jsonb[]; dates date[]; day_value date;
 month_start date; month_end date; last_num integer; month_dow integer; nth integer; weekday integer; chosen integer;
 day_values integer[]; selector jsonb; include_last boolean:=spec->'last_day'='true'; clamp boolean:=spec->>'invalid_date'='clamp';
BEGIN
 IF spec IS NULL THEN RETURN; END IF;
 IF NOT beta.gregorian_spec_valid(spec) OR first_day IS NULL OR last_day IS NULL
    OR NOT isfinite(first_day) OR NOT isfinite(last_day)
    OR first_day<DATE '0001-01-01' OR last_day>DATE '9999-12-31' OR first_day>last_day
    OR (result_limit IS NOT NULL AND result_limit<>1)
 THEN RAISE EXCEPTION 'invalid Gregorian enumeration' USING ERRCODE='22023'; END IF;
 first_day:=greatest(first_day,anchor_date);
 IF first_day>cutoff THEN RETURN; END IF;
 SELECT ARRAY(SELECT v::integer FROM jsonb_array_elements_text(spec->'weekdays') t(v)),
        ARRAY(SELECT v::integer FROM jsonb_array_elements_text(spec->'month_days') t(v)),
        ARRAY(SELECT v FROM jsonb_array_elements(spec->'ordinal_weekdays') t(v))
 INTO week_days,month_days,ordinal_weekdays;
 IF cardinality(week_days)=0 THEN week_days:=ARRAY[anchor_dow]; END IF;
 IF cardinality(month_days)=0 AND cardinality(ordinal_weekdays)=0 AND NOT include_last THEN month_days:=ARRAY[base_day]; END IF;
 IF unit='day' THEN
   position:=(first_day-anchor_date)/step; last_position:=(cutoff-anchor_date)/step;
 ELSIF unit='week' THEN
   position:=(first_day-anchor_date+anchor_dow)/(7*step); last_position:=(cutoff-anchor_date+anchor_dow)/(7*step);
 ELSIF unit='month' THEN
   position:=((extract(year FROM first_day)::integer-anchor_year)*12+extract(month FROM first_day)::integer-anchor_month)/step;
   last_position:=((extract(year FROM cutoff)::integer-anchor_year)*12+extract(month FROM cutoff)::integer-anchor_month)/step;
 ELSE
   position:=(extract(year FROM first_day)::integer-anchor_year)/step;
   last_position:=(extract(year FROM cutoff)::integer-anchor_year)/step;
 END IF;
 IF want IS NOT NULL THEN position:=0; END IF;
 FOR i IN position..last_position LOOP
   offset_n:=i*step;
   IF unit='day' THEN dates:=ARRAY[anchor_date+offset_n];
   ELSIF unit='week' THEN
     SELECT ARRAY(SELECT anchor_date+(offset_n*7-anchor_dow+w) FROM unnest(week_days) w ORDER BY w) INTO dates;
   ELSE
     month_start:=CASE WHEN unit='month' THEN
        (make_date(anchor_year,anchor_month,1)+make_interval(months=>offset_n))::date
        ELSE make_date(anchor_year+offset_n,anchor_month,1) END;
     month_end:=(month_start+interval '1 month')::date-1;
     last_num:=month_end-month_start+1;
     month_dow:=extract(isodow FROM month_start)::integer-1;
     day_values:=month_days;
     IF include_last THEN day_values:=array_append(day_values,last_num); END IF;
     FOREACH selector IN ARRAY ordinal_weekdays LOOP
       nth:=(selector->>0)::integer; weekday:=(selector->>1)::integer;
       chosen:=CASE WHEN nth=-1 THEN last_num-(month_dow+last_num-1-weekday+7)%7
         ELSE 1+(weekday-month_dow+7)%7+(nth-1)*7 END;
       IF chosen<=last_num THEN day_values:=array_append(day_values,chosen); END IF;
     END LOOP;
     SELECT ARRAY(SELECT DISTINCT month_start+(CASE WHEN clamp THEN least(v,last_num) ELSE v END)-1
       FROM unnest(day_values) v WHERE clamp OR v<=last_num ORDER BY 1) INTO dates;
   END IF;
   FOREACH day_value IN ARRAY dates LOOP
     IF day_value<anchor_date OR day_value>cutoff THEN CONTINUE; END IF;
     ordinal:=ordinal+1;
     IF day_value>=first_day THEN
       RETURN NEXT day_value;
       emitted:=emitted+1;
       IF emitted=result_limit THEN RETURN; END IF;
     END IF;
     IF ordinal=want THEN RETURN; END IF;
   END LOOP;
 END LOOP;
END $$;

ALTER TABLE beta.proposal ADD COLUMN gregorian jsonb;
ALTER TABLE beta.proposal DROP CONSTRAINT proposal_frequency_check;
ALTER TABLE beta.proposal ADD CONSTRAINT proposal_frequency_check CHECK (frequency IN ('once','daily','weekly','yearly','gregorian'));
ALTER TABLE beta.proposal ADD CONSTRAINT proposal_gregorian_check CHECK (
 (frequency='gregorian')=(gregorian IS NOT NULL) AND (gregorian IS NULL OR beta.gregorian_spec_valid(gregorian)));

CREATE FUNCTION beta.immutable_gregorian_proposal() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF (OLD.gregorian IS NOT NULL OR NEW.gregorian IS NOT NULL) AND
   (OLD.gregorian,OLD.frequency,OLD.starts,OLD.at_time) IS DISTINCT FROM
   (NEW.gregorian,NEW.frequency,NEW.starts,NEW.at_time)
 THEN RAISE EXCEPTION 'Gregorian anchor and timing are immutable'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER immutable_gregorian_proposal BEFORE UPDATE ON beta.proposal
 FOR EACH ROW EXECUTE FUNCTION beta.immutable_gregorian_proposal();

CREATE FUNCTION beta.reserve_gregorian(actor bigint,bot_id bigint,req bigint,title_arg text,
 day date,tod time,offs integer[],duration integer,spec jsonb,is_change boolean)
RETURNS TABLE(proposal uuid,ticket uuid) LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE p beta.proposal; ep uuid; preview_ticket uuid; local_now timestamp:=clock_timestamp() AT TIME ZONE 'Asia/Kolkata';
 anchor_search date;
BEGIN
 ep:=beta.ui_owner(actor,bot_id);
 IF NOT beta.gregorian_spec_valid(spec) OR day IS NULL OR tod IS NULL OR tod>='24:00'::time
    OR offs IS NULL OR cardinality(offs)>9 OR (cardinality(offs)>0 AND array_ndims(offs) IS DISTINCT FROM 1)
    OR EXISTS(SELECT FROM unnest(offs) x WHERE x IS NULL OR x NOT BETWEEN 0 AND 10080)
    OR cardinality(offs)<>(SELECT count(DISTINCT x) FROM unnest(offs) x)
 THEN RAISE EXCEPTION 'invalid Gregorian draft' USING ERRCODE='22023'; END IF;
 SELECT * INTO p FROM beta.proposal x WHERE x.request_id=req;
 IF NOT FOUND THEN
   anchor_search:=local_now::date+CASE WHEN tod<=local_now::time THEN 1 ELSE 0 END;
   IF day<anchor_search THEN RAISE EXCEPTION 'first Gregorian occurrence changed' USING ERRCODE='P2001'; END IF;
   IF day IS DISTINCT FROM (SELECT beta.gregorian_dates(spec,anchor_search,day,1))
   THEN RAISE EXCEPTION 'first Gregorian occurrence changed' USING ERRCODE='P2001'; END IF;
   INSERT INTO beta.proposal(request_id,epoch,expires,title,frequency,starts,at_time,offsets,duration_minutes,gregorian)
   VALUES(req,ep,now()+interval '15 minutes',title_arg,'gregorian',day,tod,offs,duration,spec) RETURNING * INTO p;
 END IF;
 IF (p.epoch,p.title,p.frequency,p.starts,p.at_time,p.offsets,p.duration_minutes,p.gregorian) IS DISTINCT FROM
    (ep,title_arg,'gregorian',day,tod,offs,duration,spec) THEN RAISE EXCEPTION 'request mismatch'; END IF;
 INSERT INTO beta.ui_call(epoch,proposal,method) VALUES(ep,p.id,'sendMessage') ON CONFLICT DO NOTHING RETURNING id INTO preview_ticket;
 IF preview_ticket IS NULL AND is_change IS DISTINCT FROM EXISTS(SELECT FROM beta.ui_change c WHERE c.proposal=p.id)
 THEN RAISE EXCEPTION 'request action mismatch'; END IF;
 RETURN QUERY SELECT p.id,preview_ticket;
END $$;

CREATE FUNCTION beta.ui_gregorian_draft(actor bigint,bot_id bigint,req bigint,title_arg text,
 day date,tod time,offs integer[],duration integer,spec jsonb)
RETURNS TABLE(proposal uuid,ticket uuid) LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 RETURN QUERY SELECT * FROM beta.reserve_gregorian(actor,bot_id,req,title_arg,day,tod,offs,duration,spec,false);
END $$;

CREATE FUNCTION beta.ui_gregorian_replace(actor bigint,bot_id bigint,req bigint,target_arg uuid,expected integer,
 title_arg text,day date,tod time,offs integer[],duration integer,spec jsonb)
RETURNS TABLE(proposal uuid,ticket uuid,label text) LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE target beta.proposal; ep uuid; draft record;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO target FROM beta.proposal x WHERE x.id=target_arg AND x.epoch=ep AND x.state='active' AND x.revision=expected FOR UPDATE;
 IF NOT FOUND OR beta.rule_is_lunar(target_arg) OR (duration IS NULL AND target.duration_minutes IS NOT NULL) THEN RETURN; END IF;
 SELECT * INTO STRICT draft FROM beta.reserve_gregorian(actor,bot_id,req,title_arg,day,tod,offs,duration,spec,true);
 IF draft.ticket IS NOT NULL THEN
   INSERT INTO beta.ui_change VALUES(draft.proposal,target.id,target.revision,'replace',NULL);
 ELSIF NOT EXISTS(SELECT FROM beta.ui_change c WHERE c.proposal=draft.proposal AND c.target=target.id
                      AND c.revision=expected AND c.action='replace') THEN RAISE EXCEPTION 'request action mismatch'; END IF;
 RETURN QUERY SELECT draft.proposal,draft.ticket,target.title;
END $$;

CREATE FUNCTION beta.ui_gregorian_spec(actor bigint,bot_id bigint,rule_arg uuid) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 ep:=beta.ui_owner(actor,bot_id);
 RETURN (SELECT p.gregorian FROM beta.proposal p WHERE p.id=rule_arg AND p.epoch=ep AND p.state IN ('pending','active','paused'));
END $$;

-- Existing planner and transition snapshot, with the Gregorian date source added.
CREATE OR REPLACE FUNCTION beta.civil_enumerate(p beta.proposal, replaced_rule uuid DEFAULT NULL,
  as_of timestamptz DEFAULT now())
RETURNS SETOF beta.civil_plan_row
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
DECLARE target beta.proposal; ist_today date;
BEGIN
 IF p.id IS NULL OR as_of IS NULL OR NOT isfinite(as_of)
    OR p.frequency IS NULL OR p.frequency NOT IN ('once','daily','weekly','yearly','gregorian')
    OR p.starts IS NULL OR p.at_time IS NULL
 THEN RAISE EXCEPTION 'civil enumeration requires a complete civil proposal and a finite instant'
      USING ERRCODE='22023'; END IF;
 IF replaced_rule IS NOT NULL THEN
   IF replaced_rule=p.id THEN RAISE EXCEPTION 'a schedule cannot replace itself' USING ERRCODE='22023'; END IF;
   SELECT * INTO target FROM beta.proposal x WHERE x.id=replaced_rule;
   IF NOT FOUND OR target.epoch IS DISTINCT FROM p.epoch
   THEN RAISE EXCEPTION 'replaced schedule is unknown or belongs to another epoch' USING ERRCODE='22023'; END IF;
   IF beta.modification_unsupported(replaced_rule,p.id,p.epoch) IS NOT NULL
   THEN RAISE EXCEPTION 'replaced schedule is not a supported civil source' USING ERRCODE='22023'; END IF;
 END IF;
 ist_today:=(as_of AT TIME ZONE 'Asia/Kolkata')::date;
 RETURN QUERY
 WITH eligible AS (
   SELECT (g.d::date+p.at_time) AT TIME ZONE 'Asia/Kolkata' AS s
   FROM generate_series(greatest(p.starts,ist_today)::timestamp,(ist_today+400)::timestamp,interval '1 day') AS g(d)
   WHERE p.gregorian IS NULL AND (p.frequency='daily' OR g.d::date=p.starts
      OR (p.frequency='weekly' AND (g.d::date-p.starts)%7=0)
      OR (p.frequency='yearly' AND to_char(g.d,'MM-DD')=to_char(p.starts,'MM-DD')))
   UNION ALL
   SELECT (day+p.at_time) AT TIME ZONE 'Asia/Kolkata'
   FROM (SELECT p.gregorian AS spec WHERE p.gregorian IS NOT NULL) model
   CROSS JOIN LATERAL beta.gregorian_dates(model.spec,ist_today,least(ist_today+400,DATE '9999-12-31')) day
 ), cand AS (
   SELECT e.s FROM eligible e
   WHERE e.s>as_of
     AND NOT EXISTS (SELECT 1 FROM beta.occurrence o WHERE o.rule=p.id AND o.starts=e.s)
     AND NOT beta.occurrence_skipped(p.id,e.s)
 )
 SELECT * FROM beta.plan_occurrence_starts_by_id(p, ARRAY(SELECT c.s FROM cand c ORDER BY c.s),
   CASE WHEN replaced_rule IS NULL THEN '{}'::bigint[] ELSE beta.source_occurrence_ids(replaced_rule,as_of) END, as_of);
END $$;

-- Transition snapshot: what an owner reviewed. VOLATILE (clock); callers hold the lock for any decisive use.
CREATE OR REPLACE FUNCTION beta.rule_transition_snapshot(rule_arg uuid,action_arg text)
RETURNS TABLE(rule_revision integer,rule_state text,generation_digest text,conflict_digest text,conflict_count integer)
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
DECLARE p beta.proposal; now_ts timestamptz:=clock_timestamp(); missing_count integer:=0; missing_digest text;
BEGIN
 SELECT * INTO p FROM beta.proposal x WHERE x.id=rule_arg;
 IF NOT FOUND THEN RETURN; END IF;
 rule_revision:=p.revision; rule_state:=p.state;
 SELECT encode(sha256(convert_to(coalesce(string_agg(concat_ws('|',o.id,o.generation,o.enabled::text,
   (extract(epoch FROM o.starts)*1000000)::bigint),';' ORDER BY o.id),''),'UTF8')),'hex')
 INTO generation_digest FROM beta.occurrence o WHERE o.rule=p.id AND o.starts>now_ts;
 conflict_count:=0;
 conflict_digest:=encode(sha256(convert_to('','UTF8')),'hex');
 IF action_arg='resume' THEN
   SELECT count(*)::integer,encode(sha256(convert_to(coalesce(string_agg(concat_ws('|',x.mine,x.partner,x.partner_generation),
     ';' ORDER BY x.mine,x.partner),''),'UTF8')),'hex')
   INTO conflict_count,conflict_digest
   FROM (SELECT o.id AS mine,q.id AS partner,q.generation AS partner_generation
         FROM beta.occurrence o JOIN beta.occurrence q ON q.enabled AND q.id<>o.id AND q.rule<>o.rule
           AND (q.starts=o.starts OR (o.ends IS NOT NULL AND q.ends IS NOT NULL
                AND tstzrange(q.starts,q.ends,'[)') && tstzrange(o.starts,o.ends,'[)')))
         WHERE o.rule=p.id AND NOT o.enabled AND o.starts>now_ts) x;
   -- Resume also projects, in strict mode (civil_materialize), every future civil start that has no row yet, including a
   -- start withheld before the pause. Each such start that would meet an enabled occurrence is a conflict too, so the
   -- preview refuses instead of the apply raising 23505/23P01. The digest is unchanged when no such start exists.
   IF p.frequency IN ('once','daily','weekly','yearly','gregorian') AND p.starts IS NOT NULL AND p.at_time IS NOT NULL THEN
     SELECT count(*)::integer,encode(sha256(convert_to(coalesce(string_agg(concat_ws('|',
         (extract(epoch FROM y.starts)*1000000)::bigint,y.partner,y.partner_generation),';' ORDER BY y.starts,y.partner),''),
         'UTF8')),'hex')
     INTO missing_count,missing_digest
     FROM (SELECT e.cand_starts AS starts,q.id AS partner,q.generation AS partner_generation
           FROM beta.civil_enumerate(p,NULL,now_ts) e
           CROSS JOIN LATERAL unnest(e.conflict_with) AS w(partner_id)
           JOIN beta.occurrence q ON q.id=w.partner_id) y;
     IF missing_count>0 THEN
       conflict_count:=conflict_count+missing_count;
       conflict_digest:=encode(sha256(convert_to(conflict_digest||'|missing|'||missing_digest,'UTF8')),'hex');
     END IF;
   END IF;
 END IF;
 RETURN NEXT;
END $$;


-- Versioned offer binding. NULL is omitted from concat_ws, preserving all historical digest bytes.
CREATE OR REPLACE FUNCTION beta.override_request_digest(prop beta.proposal) RETURNS text
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT encode(sha256(convert_to(concat_ws('|','override-v2-request',prop.id,prop.revision,prop.epoch,prop.frequency,
   encode(sha256(convert_to(prop.title,'UTF8')),'hex'),
   to_char(prop.starts,'YYYY-MM-DD'),to_char(prop.at_time,'HH24:MI:SS'),coalesce(prop.duration_minutes::text,'-'),
   array_to_string(prop.offsets,','),
   coalesce((SELECT b.revision::text FROM beta.proposal_preference b WHERE b.proposal=prop.id),'-'),
   (SELECT concat_ws('|',x.action,x.target,x.revision) FROM beta.ui_change x WHERE x.proposal=prop.id),
   CASE WHEN prop.gregorian IS NOT NULL THEN 'gregorian-v1:'||prop.gregorian::text END),'UTF8')),'hex')
$$;


-- A cancellation preview is a control record; it does not need a second copy of the recurring rule.
CREATE OR REPLACE FUNCTION beta.ui_change_draft_v2(actor bigint,bot_id bigint,req bigint,target_id uuid,op text,
 title_arg text,freq text,day date,tod time,offs integer[], expected integer, duration integer) RETURNS TABLE(proposal uuid,ticket uuid,label text)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE target beta.proposal; p uuid; t uuid; ep uuid; binding beta.ui_change;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO target FROM beta.proposal WHERE id=target_id AND epoch=ep AND state='active' FOR UPDATE;
 IF NOT FOUND OR op IS NULL OR op NOT IN ('cancel','replace') THEN RETURN; END IF;
 IF target.revision IS DISTINCT FROM expected OR (op='replace' AND EXISTS(
    SELECT FROM beta.lunar_schedule WHERE rule=target_id UNION ALL
    SELECT FROM beta.monthly_dashami_rule WHERE rule=target_id)) THEN RETURN; END IF;
 IF op='replace' AND duration IS NULL AND target.duration_minutes IS NOT NULL THEN RETURN; END IF;
 IF op='cancel' THEN
   duration:=target.duration_minutes;
   title_arg:=target.title; freq:=CASE WHEN target.gregorian IS NOT NULL THEN 'once' ELSE target.frequency END; day:=target.starts; tod:=target.at_time; offs:=target.offsets;
 END IF;
 SELECT d.proposal,d.ticket INTO STRICT p,t FROM beta.reserve_duration_draft(actor,bot_id,req,title_arg,freq,day,tod,offs,duration,true) d;
 IF t IS NOT NULL THEN
   INSERT INTO beta.ui_change VALUES(p,target.id,target.revision,op,NULL);
 ELSE
   SELECT * INTO STRICT binding FROM beta.ui_change WHERE ui_change.proposal=p AND ui_change.target=target_id AND action=op AND revision=expected;
 END IF;
 RETURN QUERY SELECT p,t,target.title;
END $$;

REVOKE ALL ON FUNCTION beta.gregorian_spec_valid(jsonb),beta.gregorian_dates(jsonb,date,date,integer),
 beta.immutable_gregorian_proposal(),beta.reserve_gregorian(bigint,bigint,bigint,text,date,time,integer[],integer,jsonb,boolean),
 beta.ui_gregorian_draft(bigint,bigint,bigint,text,date,time,integer[],integer,jsonb),
 beta.ui_gregorian_replace(bigint,bigint,bigint,uuid,integer,text,date,time,integer[],integer,jsonb),
 beta.ui_gregorian_spec(bigint,bigint,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.ui_gregorian_draft(bigint,bigint,bigint,text,date,time,integer[],integer,jsonb),
 beta.ui_gregorian_replace(bigint,bigint,bigint,uuid,integer,text,date,time,integer[],integer,jsonb),
 beta.ui_gregorian_spec(bigint,bigint,uuid) TO personal_gateway;
COMMIT;
