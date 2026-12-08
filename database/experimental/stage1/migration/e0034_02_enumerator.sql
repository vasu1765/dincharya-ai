-- EXPERIMENTAL / NON-AUTHORITATIVE / NOT EXECUTED. Never place in database/personal/. No PostgreSQL parser has run on this file.
-- e0034 migration sequence, file 02 of 06: the ONE read-only civil enumerator and the ONE planner digest.
-- Apply AFTER e0034_01_objects.sql.
--
-- Consolidated from planner/e0034_shared_enumerator.sql (sections 1; the enumerator and its digest).
-- The journal stream's override_plan/override_digest (journal/e0034_journal_override_replay.sql:33-73), which copied the candidate
-- expression of 0011:150-166 a second time, are NOT carried forward: partners and digests are derived from this enumerator
-- (e0034_03 override_pairs_of / override_snapshot).
-- SUPERSEDES: no historical definition (both functions are new). The candidate rules reproduce
-- database/personal/0011_duration.sql:150-166 exactly (days, match, start, disabled-duplicate skip).
-- Behavioural note: the planner stream returned RETURNS TABLE(...); here the result type is the named composite
-- beta.civil_plan_row (identical column names, types and order) so that a plan can be held in one array and hashed once.
--
-- Predicates mirror the two native constraints (kept under their names, narrowed in e0034_05):
--   beta_active_start    UNIQUE(starts) WHERE enabled          0001:48   -> 23505
--   beta_active_duration EXCLUDE tstzrange(starts,ends,'[)')   0011:15   -> 23P01
-- and the guard (e0034_05) uses the same two predicates, so preview, planner, guard and SQL share one definition.
--
-- LOCK ORDER: both functions are READ-ONLY (no INSERT/UPDATE/DELETE/lock statement). They take NO lock and NO row lock.
-- Callers that mutate (civil_materialize, offer_override, journal_decide_override) take advisory lock 18890421 first.
-- Volatility: VOLATILE deliberately; a STABLE function would reuse the calling statement's snapshot, but a caller that has
-- just taken 18890421 under READ COMMITTED needs a fresh snapshot per inner statement (planner README, Decisions).
-- PRIVILEGES: not SECURITY DEFINER; EXECUTE granted to nobody (e0034_06). Gateway reaches it only through definer wrappers.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
 IF to_regtype('beta.civil_plan_row') IS NULL THEN RAISE EXCEPTION 'e0034_01 must be applied first'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

-- The enumerator. Self-exclusion (replace): with replaced_rule, occurrences of that rule with starts > as_of are ignored as
-- partners, exactly the set beta.apply_change disables (0001:148); a running occurrence stays a conflict. Stage 1 offers never
-- pass a replaced_rule (replace/cancel proposals are refused by offer_override), so cand_self_excluded is empty there.
CREATE FUNCTION beta.civil_enumerate(p beta.proposal, replaced_rule uuid DEFAULT NULL,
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
   SELECT g.d::date AS day, ((g.d::date+p.at_time) AT TIME ZONE 'Asia/Kolkata') AS s
   FROM generate_series(greatest(p.starts,ist_today)::timestamp,(ist_today+400)::timestamp,interval '1 day') AS g(d)
   WHERE p.frequency='daily' OR g.d::date=p.starts
      OR (p.frequency='weekly' AND (g.d::date-p.starts)%7=0)
      OR (p.frequency='yearly' AND to_char(g.d,'MM-DD')=to_char(p.starts,'MM-DD'))
 ), cand AS (
   SELECT e.day, e.s FROM eligible e
   WHERE e.s>as_of
     AND NOT EXISTS (SELECT 1 FROM beta.occurrence o WHERE o.rule=p.id AND o.starts=e.s)
 )
 SELECT (row_number() OVER (ORDER BY c.s))::integer, c.s, c.day,
        CASE WHEN p.duration_minutes IS NULL THEN NULL::timestamptz
             ELSE c.s+p.duration_minutes*interval '1 minute' END,
        sl.minutes, sl.due,
        CASE WHEN cf.has_start THEN 'start' WHEN cardinality(cf.live)>0 THEN 'duration' END,
        cf.live, cf.skipped
 FROM cand c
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
 ORDER BY c.s;
END $$;

-- THE planner digest: what the owner would be shown (candidates, durations, bound reminders, live conflicts).
-- cand_self_excluded is deliberately omitted: it differs before and after a replacement disables the source, while the
-- owner-visible result does not. The array form exists so a caller that already holds the plan (override_snapshot) hashes the
-- very rows it used, with no second enumerator call; the p-form below is a thin wrapper over it.
-- LOCK ORDER: read-only, no lock.
CREATE FUNCTION beta.civil_plan_digest_of(plan beta.civil_plan_row[]) RETURNS text
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT encode(sha256(convert_to(coalesce(string_agg(concat_ws('|',
   e.cand_ord, extract(epoch FROM e.cand_starts)::text, coalesce(extract(epoch FROM e.cand_ends)::text,'-'),
   array_to_string(e.slot_minutes,','),
   array_to_string(ARRAY(SELECT extract(epoch FROM t.x)::text
                         FROM unnest(e.slot_due) WITH ORDINALITY AS t(x,n) ORDER BY t.n),','),
   coalesce(e.conflict_kind,'-'), array_to_string(e.conflict_with,',')),
   E'\n' ORDER BY e.cand_ord),''),'UTF8')),'hex')
 FROM unnest(plan) AS e
$$;

-- LOCK ORDER: read-only, no lock (VOLATILE for the same snapshot reason as the enumerator).
CREATE FUNCTION beta.civil_plan_digest(p beta.proposal, replaced_rule uuid DEFAULT NULL,
  as_of timestamptz DEFAULT now()) RETURNS text
LANGUAGE sql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
 SELECT beta.civil_plan_digest_of(coalesce(
   (SELECT array_agg(e ORDER BY e.cand_ord) FROM beta.civil_enumerate(p,replaced_rule,as_of) e),
   '{}'::beta.civil_plan_row[]))
$$;
COMMIT;
