-- EXPERIMENTAL e0035. Unified planner/materializer foundation after accepted e0034_00–09.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR to_regprocedure('beta.civil_enumerate(beta.proposal,uuid,timestamptz)') IS NULL
    OR to_regprocedure('beta.recover_approval_intent(uuid,bigint,bigint)') IS NULL
 THEN RAISE EXCEPTION 'Stage 1 PG17 candidate required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

-- Reuse the Stage 1 plan tuple, reminder arithmetic and conflict predicates for
-- every recurrence source. Writers take the Stage 1 advisory lock before planning.
CREATE FUNCTION beta.plan_occurrence_starts(p beta.proposal,candidate_starts timestamptz[],
 replaced_rule uuid,as_of timestamptz) RETURNS SETOF beta.civil_plan_row
LANGUAGE sql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
 SELECT (row_number() OVER (ORDER BY c.s))::integer, c.s, (c.s AT TIME ZONE 'Asia/Kolkata')::date,
        CASE WHEN p.duration_minutes IS NULL THEN NULL::timestamptz
             ELSE c.s+p.duration_minutes*interval '1 minute' END,
        sl.minutes, sl.due,
        CASE WHEN cf.has_start THEN 'start' WHEN cardinality(cf.live)>0 THEN 'duration' END,
        cf.live, cf.skipped
 FROM unnest(candidate_starts) AS c(s)
 CROSS JOIN LATERAL (
   SELECT coalesce(array_agg(u.m ORDER BY u.m),'{}'::integer[]) AS minutes,
          coalesce(array_agg(c.s-u.m*interval '1 minute' ORDER BY u.m),'{}'::timestamptz[]) AS due
   FROM unnest(p.offsets) AS u(m)
   WHERE c.s-u.m*interval '1 minute'>as_of
 ) sl
 CROSS JOIN LATERAL (
   SELECT coalesce(array_agg(x.id ORDER BY x.id) FILTER (WHERE NOT x.skip),'{}'::bigint[]) AS live,
          coalesce(array_agg(x.id ORDER BY x.id) FILTER (WHERE x.skip),'{}'::bigint[]) AS skipped,
          coalesce(bool_or(x.starts=c.s) FILTER (WHERE NOT x.skip),false) AS has_start
   FROM (
     SELECT o.id, o.starts,
            (replaced_rule IS NOT NULL AND o.rule=replaced_rule AND o.starts>as_of) AS skip
     FROM beta.occurrence o
     WHERE o.enabled
       AND (o.starts=c.s
            OR (p.duration_minutes IS NOT NULL AND o.ends IS NOT NULL
                AND tstzrange(o.starts,o.ends,'[)')
                    && tstzrange(c.s,c.s+p.duration_minutes*interval '1 minute','[)')))
   ) x
 ) cf
 ORDER BY c.s
$$;

CREATE OR REPLACE FUNCTION beta.civil_enumerate(p beta.proposal, replaced_rule uuid DEFAULT NULL,
  as_of timestamptz DEFAULT now())
RETURNS SETOF beta.civil_plan_row
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
DECLARE target beta.proposal; ist_today date;
BEGIN
 IF p.id IS NULL OR as_of IS NULL OR NOT isfinite(as_of)
    OR p.frequency IS NULL OR p.frequency NOT IN ('once','daily','weekly','yearly')
    OR p.starts IS NULL OR p.at_time IS NULL
 THEN RAISE EXCEPTION 'civil enumeration requires a complete civil proposal and a finite instant'
      USING ERRCODE='22023'; END IF;
 IF replaced_rule IS NOT NULL THEN
   IF replaced_rule=p.id THEN RAISE EXCEPTION 'a schedule cannot replace itself' USING ERRCODE='22023'; END IF;
   SELECT * INTO target FROM beta.proposal x WHERE x.id=replaced_rule;
   IF NOT FOUND OR target.epoch IS DISTINCT FROM p.epoch
   THEN RAISE EXCEPTION 'replaced schedule is unknown or belongs to another epoch' USING ERRCODE='22023'; END IF;
 END IF;
 ist_today:=(as_of AT TIME ZONE 'Asia/Kolkata')::date;
 RETURN QUERY
 WITH eligible AS (
   SELECT (g.d::date+p.at_time) AT TIME ZONE 'Asia/Kolkata' AS s
   FROM generate_series(greatest(p.starts,ist_today)::timestamp,(ist_today+400)::timestamp,interval '1 day') AS g(d)
   WHERE p.frequency='daily' OR g.d::date=p.starts
      OR (p.frequency='weekly' AND (g.d::date-p.starts)%7=0)
      OR (p.frequency='yearly' AND to_char(g.d,'MM-DD')=to_char(p.starts,'MM-DD'))
 ), cand AS (
   SELECT e.s FROM eligible e
   WHERE e.s>as_of
     AND NOT EXISTS (SELECT 1 FROM beta.occurrence o WHERE o.rule=p.id AND o.starts=e.s)
 )
 SELECT * FROM beta.plan_occurrence_starts(p, ARRAY(SELECT c.s FROM cand c ORDER BY c.s), replaced_rule, as_of);
END $$;

CREATE FUNCTION beta.paired_lunar_window(p beta.proposal,rolling boolean,cutoff timestamptz)
RETURNS TABLE(common_start date,common_end date,horizon date,ready boolean)
LANGUAGE sql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
 WITH bounds AS (
   SELECT max(q.first_day) AS first_day,min(q.end_day) AS end_day,
          (cutoff AT TIME ZONE 'Asia/Kolkata')::date+400 AS last_day
   FROM beta.lunar_rule_member m JOIN beta.lunar_profile q ON q.digest=m.profile WHERE m.rule=p.id
 )
 SELECT b.first_day,b.end_day,b.last_day,NOT EXISTS(
   SELECT FROM beta.lunar_rule_member m WHERE m.rule=p.id AND NOT EXISTS(
     SELECT FROM beta.lunar_forecast a WHERE a.profile=m.profile
     AND a.selected_day>=greatest(b.first_day,p.starts) AND a.selected_day<b.end_day
     AND a.selected_day<=b.last_day AND (a.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata'>cutoff
     AND (rolling OR a.identity=m.first_identity)))
 FROM bounds b
$$;

-- The paired writer keeps its per-member readiness and atomic rollback checks.
-- Both it and future review paths use the same bounded forecast selection.
CREATE FUNCTION beta.paired_lunar_candidates(p beta.proposal,automatic boolean,
 common_start date,common_end date,horizon date,cutoff timestamptz)
RETURNS SETOF beta.lunar_forecast
LANGUAGE sql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
 SELECT a.* FROM beta.lunar_rule_member m
      JOIN beta.lunar_forecast a ON a.profile=m.profile
     WHERE m.rule=p.id AND a.selected_day>=greatest(common_start,p.starts)
       AND a.selected_day<common_end AND a.selected_day<=horizon
       AND (automatic OR a.identity=m.first_identity)
       AND (a.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata'>cutoff
       AND NOT EXISTS(SELECT FROM beta.lunar_generic_occurrence o WHERE o.rule=p.id AND o.identity=a.identity)
     ORDER BY a.selected_day,a.profile
$$;

-- Preserve historical exclusion of immutable conflict/materialization markers.
CREATE FUNCTION beta.single_lunar_candidates(p beta.proposal,bound beta.lunar_generic_rule,
 cutoff timestamptz DEFAULT clock_timestamp())
RETURNS SETOF beta.lunar_forecast
LANGUAGE sql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
 SELECT forecast.* FROM beta.lunar_forecast forecast
   WHERE forecast.profile=bound.profile AND forecast.selected_day>=p.starts
   AND forecast.selected_day<=(now() AT TIME ZONE 'Asia/Kolkata')::date+400
   AND (bound.automatic OR forecast.identity=bound.first_identity)
   AND (forecast.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata'>cutoff
   AND NOT EXISTS(SELECT FROM beta.lunar_generic_occurrence m
     WHERE m.rule=p.id AND m.identity=forecast.identity)
   ORDER BY forecast.selected_day
$$;

CREATE FUNCTION beta.legacy_lunar_candidates(p beta.proposal,cutoff timestamptz DEFAULT now())
RETURNS SETOF timestamptz
LANGUAGE sql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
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
 SELECT DISTINCT e.starts FROM eligible e WHERE e.starts>cutoff
   AND NOT EXISTS(SELECT FROM beta.occurrence o WHERE o.rule=p.id AND o.starts=e.starts)
 ORDER BY e.starts
$$;

CREATE OR REPLACE FUNCTION beta.project_lunar_members(p beta.proposal, rolling boolean) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE common_start date; common_end date; horizon date; ready boolean;
 automatic boolean; f beta.lunar_forecast; candidate timestamptz; occurrence_id bigint;
 violated text; cutoff timestamptz:=clock_timestamp();
BEGIN
 SELECT g.automatic INTO STRICT automatic FROM beta.lunar_generic_rule g WHERE g.rule=p.id;
 IF rolling AND NOT automatic THEN RETURN; END IF;
 IF EXISTS(SELECT FROM beta.lunar_rule_member m JOIN beta.lunar_profile_withdrawal w USING(profile)
           WHERE m.rule=p.id)
 THEN
   IF NOT rolling THEN RAISE EXCEPTION 'lunar member withdrawn' USING ERRCODE='P2001'; END IF;
   RETURN;
 END IF;
 IF EXISTS(SELECT FROM beta.lunar_generic_occurrence o WHERE o.rule=p.id AND o.disposition='conflict')
 THEN
   IF NOT rolling THEN RAISE EXCEPTION 'lunar recurrence needs review' USING ERRCODE='P2001'; END IF;
   RETURN;
 END IF;

 SELECT w.common_start,w.common_end,w.horizon,w.ready INTO common_start,common_end,horizon,ready
 FROM beta.paired_lunar_window(p,rolling,cutoff) w;
 IF NOT ready THEN
   IF NOT rolling THEN RAISE EXCEPTION 'lunar member preview expired' USING ERRCODE='P2001'; END IF;
   RETURN;
 END IF;

 -- This block is a subtransaction. A rolling conflict withholds the entire
 -- new batch, keeping a sticky marker instead of retrying a subset later.
 BEGIN
   FOR f IN SELECT * FROM beta.paired_lunar_candidates(p,automatic,common_start,common_end,horizon,cutoff)
      ORDER BY selected_day,profile
   LOOP
     candidate:=(f.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata';
     PERFORM beta.materialize_candidate(p,candidate,false);
     SELECT o.id INTO STRICT occurrence_id FROM beta.occurrence o WHERE o.rule=p.id AND o.starts=candidate;
     INSERT INTO beta.lunar_generic_occurrence VALUES(p.id,f.profile,f.identity,occurrence_id,'materialized');
   END LOOP;
 EXCEPTION WHEN unique_violation OR exclusion_violation THEN
   GET STACKED DIAGNOSTICS violated=CONSTRAINT_NAME;
   IF NOT rolling OR violated NOT IN ('beta_active_start','beta_active_duration') THEN RAISE; END IF;
   INSERT INTO beta.projection_conflict VALUES(p.id,candidate,p.revision)
     ON CONFLICT(rule,starts) DO UPDATE SET revision=excluded.revision;
   INSERT INTO beta.lunar_generic_occurrence VALUES(p.id,f.profile,f.identity,NULL,'conflict');
 END;
 IF NOT rolling AND EXISTS(SELECT FROM beta.lunar_rule_member m WHERE m.rule=p.id
     AND NOT EXISTS(SELECT FROM beta.lunar_generic_occurrence o WHERE o.rule=p.id
       AND (o.profile,o.identity)=(m.profile,m.first_identity) AND o.occurrence IS NOT NULL)) THEN
   RAISE EXCEPTION 'lunar member preview expired' USING ERRCODE='P2001';
 END IF;
END $$;

CREATE OR REPLACE FUNCTION beta.project_generic_lunar_scope_base(p beta.proposal, rolling boolean) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE bound beta.lunar_generic_rule; f beta.lunar_forecast; candidate timestamptz; occurrence_id bigint;
BEGIN
 IF EXISTS(SELECT FROM beta.lunar_rule_member WHERE rule=p.id AND position>1) THEN
   PERFORM beta.project_lunar_members(p,rolling);
   RETURN;
 END IF;
 SELECT * INTO STRICT bound FROM beta.lunar_generic_rule WHERE rule=p.id;
 IF EXISTS(SELECT FROM beta.lunar_profile_withdrawal WHERE profile=bound.profile) THEN
   IF NOT rolling THEN RAISE EXCEPTION 'lunar profile withdrawn' USING ERRCODE='P2001'; END IF;
   RETURN;
 END IF;
 IF rolling AND NOT bound.automatic THEN RETURN; END IF;
 FOR f IN SELECT * FROM beta.single_lunar_candidates(p,bound) ORDER BY selected_day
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

CREATE OR REPLACE FUNCTION beta.project_lunar(p beta.proposal) RETURNS void LANGUAGE plpgsql
SET search_path=pg_catalog,pg_temp AS $$
DECLARE candidate timestamptz;
BEGIN
 FOR candidate IN
 SELECT x FROM beta.legacy_lunar_candidates(p) x ORDER BY x
 LOOP
   PERFORM beta.materialize_candidate(p,candidate,true);
 END LOOP;
END $$;
-- Read-only preview of the next automatic projection. Rule and epoch authority
-- are checked here so the planner cannot advertise an ineligible recurrence.
-- It describes starts, not permission to materialize them.
CREATE FUNCTION beta.recurring_occurrence_plan(rule_arg uuid,cutoff timestamptz DEFAULT now())
RETURNS TABLE(path text, member_profile text, identity jsonb, plan beta.civil_plan_row)
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
DECLARE p beta.proposal; bound beta.lunar_generic_rule; is_paired boolean; ready boolean;
 common_start date; common_end date; horizon date;
BEGIN
 IF cutoff IS NULL OR NOT isfinite(cutoff) THEN RETURN; END IF;
 SELECT r.* INTO p FROM beta.proposal r JOIN beta.authority a ON a.epoch=r.epoch
 WHERE r.id=rule_arg AND r.state='active' AND a.enabled;
 IF NOT FOUND THEN RETURN; END IF;

 SELECT * INTO bound FROM beta.lunar_generic_rule g WHERE g.rule=p.id;
 IF NOT FOUND THEN
   RETURN QUERY SELECT 'civil'::text,NULL::text,jsonb_build_object('day',x.cand_day),x
     FROM beta.civil_enumerate(p,NULL,cutoff) x;
   RETURN QUERY SELECT 'legacy'::text,NULL::text,jsonb_build_object('day',x.cand_day),x
     FROM beta.plan_occurrence_starts(p,ARRAY(
       SELECT s FROM beta.legacy_lunar_candidates(p,cutoff) s),NULL,cutoff) x;
   RETURN;
 END IF;
 IF NOT bound.automatic OR NOT beta.lunar_rule_allowed(p.id)
    OR EXISTS(SELECT FROM beta.lunar_rule_member m JOIN beta.lunar_profile_withdrawal w USING(profile) WHERE m.rule=p.id)
 THEN RETURN; END IF;

 SELECT EXISTS(SELECT FROM beta.lunar_rule_member m WHERE m.rule=p.id AND m.position>1) INTO is_paired;
 IF is_paired THEN
   IF EXISTS(SELECT FROM beta.lunar_generic_occurrence o WHERE o.rule=p.id AND o.disposition='conflict')
   THEN RETURN; END IF;
   SELECT w.common_start,w.common_end,w.horizon,w.ready INTO common_start,common_end,horizon,ready
   FROM beta.paired_lunar_window(p,true,cutoff) w;
   IF NOT ready THEN RETURN; END IF;
 END IF;

 RETURN QUERY WITH candidates AS MATERIALIZED (
   SELECT f.profile,f.identity,(f.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata' AS starts
   FROM beta.paired_lunar_candidates(p,true,common_start,common_end,horizon,cutoff) f WHERE is_paired
   UNION ALL
   SELECT f.profile,f.identity,(f.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata'
   FROM beta.single_lunar_candidates(p,bound,cutoff) f WHERE NOT is_paired
 ), starts AS (
   SELECT DISTINCT c.starts FROM candidates c
 )
 SELECT CASE WHEN is_paired THEN 'paired' ELSE 'generic' END,c.profile,c.identity,x
 FROM beta.plan_occurrence_starts(p,ARRAY(SELECT y.starts FROM starts y ORDER BY y.starts),NULL,cutoff) x
 JOIN candidates c ON c.starts=x.cand_starts
 ORDER BY x.cand_starts,c.profile,c.identity;
END $$;

REVOKE ALL ON FUNCTION beta.plan_occurrence_starts(beta.proposal,timestamptz[],uuid,timestamptz),
 beta.paired_lunar_candidates(beta.proposal,boolean,date,date,date,timestamptz),
 beta.single_lunar_candidates(beta.proposal,beta.lunar_generic_rule,timestamptz),
 beta.legacy_lunar_candidates(beta.proposal,timestamptz),
 beta.paired_lunar_window(beta.proposal,boolean,timestamptz),
 beta.recurring_occurrence_plan(uuid,timestamptz) FROM PUBLIC;
COMMIT;
