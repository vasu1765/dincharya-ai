-- EXPERIMENTAL e0035_06. NOT EXECUTED. No PostgreSQL parser has run on this file.
-- Safe pause/resume bound to the CURRENT rule revision and enabling generation, and supported civil modification that excludes
-- the source occurrences by REAL identity. Apply after e0035_05.
--
--   * Pause/resume: a transition snapshot carries the rule revision, a digest of the rule's future occurrence rows with their
--     enabling generations, and (resume) the conflict set the re-enabled rows would meet. apply_rule_transition recomputes it under
--     the writer lock; any difference returns 'fresh_review' with a reason and writes nothing. Resume into a conflict stays
--     fail-closed ('refused'/'conflict'): there is no override route for resume. Lunar resume stays fenced. The write itself is
--     the unchanged historical review_change/apply_change pair, so existing schedules, slots and reminders behave as before.
--   * Exact replay of a committed transition is a separate read-only function; it never re-enters the mutating path.
--   * Modification: civil_enumerate (third definition) refuses a lunar or unsupported source and excludes ONLY the source rule's
--     enabled future occurrence ids (beta.source_occurrence_ids) instead of testing rule uuid and time in the overlap scan.
--     The new rule never excludes itself, and a stranger occurrence at the same time remains a real conflict.
-- LOCK ORDER: owned(), READ COMMITTED check, advisory 18890421, authority share (ui_owner), proposal FOR UPDATE, historical writers.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR to_regprocedure('beta.lunar_conflict_unresolved(uuid)') IS NULL
    OR to_regprocedure('beta.review_change(bigint,bigint,uuid,text)') IS NULL
    OR to_regprocedure('beta.apply_change(bigint,uuid)') IS NULL
 THEN RAISE EXCEPTION 'e0035_05 and Stage 1 e0034 candidate required'; END IF;
 IF to_regprocedure('beta.apply_rule_transition(bigint,bigint,uuid,text,bigint,integer,text,text)') IS NOT NULL
 THEN RAISE EXCEPTION 'e0035_06 already applied'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

-- Source and rule classification. NULL means supported. The source STATE is not tested here: at materialization time the replaced
-- source has already been cancelled by ui_decide, and its (now disabled) rows are simply not scanned.
CREATE FUNCTION beta.rule_is_lunar(rule_arg uuid) RETURNS boolean LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT EXISTS(SELECT 1 FROM beta.lunar_generic_rule x WHERE x.rule=rule_arg)
     OR EXISTS(SELECT 1 FROM beta.lunar_schedule x WHERE x.rule=rule_arg)
     OR EXISTS(SELECT 1 FROM beta.monthly_dashami_rule x WHERE x.rule=rule_arg)
     OR EXISTS(SELECT 1 FROM beta.lunar_rule_member x WHERE x.rule=rule_arg)
$$;

CREATE FUNCTION beta.modification_unsupported(source_rule uuid,new_rule uuid,new_epoch uuid) RETURNS text
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT CASE WHEN s.id IS NULL THEN 'unknown_source' WHEN s.id=new_rule THEN 'self_reference'
   WHEN s.epoch IS DISTINCT FROM new_epoch THEN 'epoch'
   WHEN beta.rule_is_lunar(s.id) THEN 'lunar_unsupported' END
 FROM (SELECT 1) one LEFT JOIN beta.proposal s ON s.id=source_rule
$$;

-- The source's REAL enabled future occurrence ids: the only rows a modification may exclude.
CREATE FUNCTION beta.source_occurrence_ids(source_rule uuid,as_of timestamptz) RETURNS bigint[]
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT coalesce(array_agg(o.id ORDER BY o.id),'{}'::bigint[]) FROM beta.occurrence o
 WHERE o.rule=source_rule AND o.enabled AND o.starts>as_of
$$;

-- plan_occurrence_starts (e0035_00) with the exclusion by occurrence id instead of rule uuid and time.
CREATE FUNCTION beta.plan_occurrence_starts_by_id(p beta.proposal,candidate_starts timestamptz[],
 excluded bigint[],as_of timestamptz) RETURNS SETOF beta.civil_plan_row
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
            (o.id=ANY(excluded)) AS skip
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

-- civil_enumerate, third definition: the e0035_04 body plus a source-support check and exclusion by real identity.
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
   IF beta.modification_unsupported(replaced_rule,p.id,p.epoch) IS NOT NULL
   THEN RAISE EXCEPTION 'replaced schedule is not a supported civil source' USING ERRCODE='22023'; END IF;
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
     AND NOT beta.occurrence_skipped(p.id,e.s)
 )
 SELECT * FROM beta.plan_occurrence_starts_by_id(p, ARRAY(SELECT c.s FROM cand c ORDER BY c.s),
   CASE WHEN replaced_rule IS NULL THEN '{}'::bigint[] ELSE beta.source_occurrence_ids(replaced_rule,as_of) END, as_of);
END $$;

-- Transition snapshot: what an owner reviewed. VOLATILE (clock); callers hold the lock for any decisive use.
CREATE FUNCTION beta.rule_transition_snapshot(rule_arg uuid,action_arg text)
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
   IF p.frequency IN ('once','daily','weekly','yearly') AND p.starts IS NOT NULL AND p.at_time IS NOT NULL THEN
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

CREATE FUNCTION beta.rule_transition_unsupported(rule_arg uuid,action_arg text,ep uuid) RETURNS text
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT CASE WHEN p.id IS NULL OR p.epoch IS DISTINCT FROM ep THEN 'unknown_rule'
   WHEN action_arg NOT IN ('pause','resume') THEN 'unsupported_action'
   WHEN action_arg='pause' AND p.state<>'active' THEN 'wrong_state'
   WHEN action_arg='resume' AND p.state<>'paused' THEN 'wrong_state'
   WHEN action_arg='resume' AND beta.rule_is_lunar(p.id) THEN 'lunar_resume_fenced' END
 FROM (SELECT 1) one LEFT JOIN beta.proposal p ON p.id=rule_arg
$$;

-- Read-only preview for the owner. status ok | refused (reason) ; a refused preview carries no digests that could be applied.
CREATE FUNCTION beta.preview_rule_transition(actor bigint,bot_id bigint,rule_arg uuid,action_arg text)
RETURNS TABLE(out_status text,out_reason text,out_revision integer,out_generation text,out_conflicts text,out_conflict_count integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; why text; s record;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 SELECT a.epoch INTO ep FROM beta.authority a WHERE a.recipient=actor AND a.bot=bot_id AND a.enabled;
 IF ep IS NULL THEN RAISE EXCEPTION 'owner authority unavailable' USING ERRCODE='42501'; END IF;
 why:=beta.rule_transition_unsupported(rule_arg,action_arg,ep);
 IF why IS NOT NULL THEN RETURN QUERY SELECT 'refused',why,NULL::integer,NULL::text,NULL::text,NULL::integer; RETURN; END IF;
 SELECT * INTO s FROM beta.rule_transition_snapshot(rule_arg,action_arg);
 RETURN QUERY SELECT CASE WHEN s.conflict_count>0 THEN 'refused' ELSE 'ok' END,
   CASE WHEN s.conflict_count>0 THEN 'conflict' ELSE NULL END,s.rule_revision,s.generation_digest,s.conflict_digest,
   s.conflict_count;
END $$;

-- Exact replay of a committed transition by its request identity. STABLE: no writes, no lock.
CREATE FUNCTION beta.rule_transition_replay(actor bigint,bot_id bigint,rule_arg uuid,action_arg text,request_arg bigint)
RETURNS TABLE(out_state text) LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 SELECT a.epoch INTO ep FROM beta.authority a WHERE a.recipient=actor AND a.bot=bot_id AND a.enabled;
 IF ep IS NULL THEN RETURN; END IF;
 RETURN QUERY SELECT c.result FROM beta.change_review c
 WHERE c.request_id=request_arg AND c.rule=rule_arg AND c.action=action_arg AND c.epoch=ep AND c.result IS NOT NULL;
END $$;

-- Apply a pause or resume the owner reviewed. fresh_review and refused write NOTHING.
CREATE FUNCTION beta.apply_rule_transition(actor bigint,bot_id bigint,rule_arg uuid,action_arg text,request_arg bigint,
 expected_revision integer,expected_generation text,expected_conflicts text)
RETURNS TABLE(out_status text,out_reason text,out_state text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; p beta.proposal; why text; s record; token uuid; resulting text;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 IF current_setting('transaction_isolation')<>'read committed' THEN
   RAISE EXCEPTION 'rule transition requires READ COMMITTED' USING ERRCODE='25000'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 IF request_arg IS NULL OR request_arg<=0 OR expected_revision IS NULL OR expected_generation IS NULL
    OR expected_conflicts IS NULL THEN RAISE EXCEPTION 'incomplete transition review' USING ERRCODE='P2113'; END IF;
 SELECT * INTO p FROM beta.proposal x WHERE x.id=rule_arg AND x.epoch=ep FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'rule unavailable' USING ERRCODE='P2105'; END IF;
 why:=beta.rule_transition_unsupported(rule_arg,action_arg,ep);
 IF why IS NOT NULL THEN RETURN QUERY SELECT 'refused',why,p.state; RETURN; END IF;
 SELECT * INTO s FROM beta.rule_transition_snapshot(rule_arg,action_arg);
 IF s.rule_revision<>expected_revision THEN
   RETURN QUERY SELECT 'fresh_review','rule_revision_changed',p.state; RETURN; END IF;
 IF s.generation_digest<>expected_generation THEN
   RETURN QUERY SELECT 'fresh_review','enabling_generation_changed',p.state; RETURN; END IF;
 IF action_arg='resume' AND s.conflict_digest<>expected_conflicts THEN
   RETURN QUERY SELECT 'fresh_review','conflict_set_changed',p.state; RETURN; END IF;
 IF action_arg='resume' AND s.conflict_count>0 THEN
   RETURN QUERY SELECT 'refused','conflict',p.state; RETURN; END IF;
 token:=beta.review_change(actor,request_arg,rule_arg,action_arg);
 resulting:=beta.apply_change(actor,token);
 RETURN QUERY SELECT 'applied',NULL::text,resulting;
END $$;

REVOKE ALL ON FUNCTION
 beta.rule_is_lunar(uuid), beta.modification_unsupported(uuid,uuid,uuid), beta.source_occurrence_ids(uuid,timestamptz),
 beta.plan_occurrence_starts_by_id(beta.proposal,timestamptz[],bigint[],timestamptz),
 beta.civil_enumerate(beta.proposal,uuid,timestamptz), beta.rule_transition_snapshot(uuid,text),
 beta.rule_transition_unsupported(uuid,text,uuid), beta.preview_rule_transition(bigint,bigint,uuid,text),
 beta.rule_transition_replay(bigint,bigint,uuid,text,bigint),
 beta.apply_rule_transition(bigint,bigint,uuid,text,bigint,integer,text,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION
 beta.preview_rule_transition(bigint,bigint,uuid,text), beta.rule_transition_replay(bigint,bigint,uuid,text,bigint),
 beta.apply_rule_transition(bigint,bigint,uuid,text,bigint,integer,text,text) TO personal_gateway;
COMMIT;
