-- EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE. Not a migration. Never place in database/personal/.
-- Stage 1 Blocker 2: one read-only civil enumerator shared by the planner (what the owner is shown)
-- and the materializer (what is written), so they cannot drift.
--
-- Requires the fresh PG17 personal candidate with authoritative migrations 0001..0033 applied.
-- Authoritative definitions SUPERSEDED here by CREATE OR REPLACE (no applied migration is edited):
--   beta.project_candidates(beta.proposal,boolean)   database/personal/0011_duration.sql:150-166
-- Authoritative definitions CALLED UNCHANGED:
--   beta.materialize_candidate(beta.proposal,timestamptz,boolean)  0011_duration.sql:130-148 (the only writer)
--   beta.project(beta.proposal)   0012_generic_lunar.sql:238-246 (dispatches civil rules to project_candidates)
--   beta.roll_forward()           0012_generic_lunar.sql:311-327 (calls project_candidates(p,true))
--   beta.decide / apply_change / review_change   0001_civil.sql:98-160
-- Not covered (not civil): beta.project_lunar 0011:241, beta.project_generic_lunar 0012:190 / 0017:128,
--   beta.project_lunar_members 0015:153. Those keep their own, separate candidate logic.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 candidate required'; END IF;
 IF to_regprocedure('beta.materialize_candidate(beta.proposal,timestamp with time zone,boolean)') IS NULL
    OR to_regprocedure('beta.project_candidates(beta.proposal,boolean)') IS NULL
    OR to_regprocedure('beta.apply_change(bigint,uuid)') IS NULL
    OR to_regclass('beta.projection_conflict') IS NULL
 THEN RAISE EXCEPTION 'authoritative migrations 0001..0033 must be applied first'; END IF;
END $$;
SET LOCAL ROLE personal_executor;

-- ---------------------------------------------------------------------------------------------
-- 1. Enumerator. READ-ONLY (no INSERT/UPDATE/DELETE/lock statement anywhere in the body).
--
-- Volatility: VOLATILE, deliberately. A STABLE function would reuse the snapshot of the calling statement;
-- under READ COMMITTED, a caller that has just taken advisory lock 18890421 (0012:255, 0012:316, 0001:138)
-- must see rows committed by the previous lock holder, so each inner statement needs a fresh snapshot.
-- Read-only behaviour is therefore enforced by construction and proven by the digest tests, not by the label.
-- The function is not SECURITY DEFINER and is granted to nobody; a gateway-facing wrapper is a migration-phase item.
--
-- Output is fully materialized (RETURN QUERY) before the caller sees its first row, so no candidate
-- can be influenced by writes the caller makes while iterating (the authoritative loop had the same property
-- through its loop-open snapshot, 0011:150-166).
--
-- Candidate rules reproduce 0011:150-166 exactly:
--   days  : generate_series(greatest(p.starts, IST today), IST today + 400, 1 day)
--   match : daily, or day = p.starts, or weekly (day-p.starts)%7=0, or yearly to_char(day,'MM-DD') equal
--           (so a Feb 29 anniversary matches only Feb 29: no Feb 28 / Mar 1 fallback, as today)
--   start : (day + at_time) AT TIME ZONE 'Asia/Kolkata', kept only if > as_of and no row of THIS rule exists
--           at that start, whether enabled or disabled (disabled duplicates are never re-created or re-enabled)
-- Conflict prediction mirrors the two constraints that arbitrate in the database:
--   beta_active_start    UNIQUE(starts) WHERE enabled                         0001:48   -> 23505
--   beta_active_duration EXCLUDE tstzrange(starts,ends,'[)') && WHERE enabled
--                        AND ends IS NOT NULL                                 0011:15   -> 23P01
-- The constraints stay the arbiter; the predicted columns are verified against them by the tests.
--
-- Self-exclusion (replace): when replaced_rule is given, occurrences with rule = replaced_rule AND
-- starts > as_of are ignored as partners. That is exactly the set beta.apply_change disables
-- (0001:134-160: UPDATE ... WHERE rule=p.id AND starts>now()). An occurrence of that rule with
-- starts <= as_of (a running one) is NOT excluded because apply_change does not disable it.
-- cand_self_excluded lists the enabled occurrences ignored for a candidate; the materializer verifies
-- the claim before it writes anything.
-- ---------------------------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION beta.civil_enumerate(p beta.proposal, replaced_rule uuid DEFAULT NULL,
  as_of timestamptz DEFAULT now())
RETURNS TABLE(cand_ord integer, cand_starts timestamptz, cand_day date, cand_ends timestamptz,
  slot_minutes integer[], slot_due timestamptz[],
  conflict_kind text, conflict_with bigint[], cand_self_excluded bigint[])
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

-- Digest of what the owner would be shown (candidates, durations, bound reminders, live conflicts).
-- cand_self_excluded is deliberately omitted: it differs before and after the replacement disables the
-- source, while the owner-visible result does not. A caller freezes this at preview and compares at consume.
CREATE OR REPLACE FUNCTION beta.civil_plan_digest(p beta.proposal, replaced_rule uuid DEFAULT NULL,
  as_of timestamptz DEFAULT now()) RETURNS text
LANGUAGE sql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
 SELECT encode(sha256(convert_to(coalesce(string_agg(concat_ws('|',
   e.cand_ord, extract(epoch FROM e.cand_starts)::text, coalesce(extract(epoch FROM e.cand_ends)::text,'-'),
   array_to_string(e.slot_minutes,','),
   array_to_string(ARRAY(SELECT extract(epoch FROM t.x)::text
                         FROM unnest(e.slot_due) WITH ORDINALITY AS t(x,n) ORDER BY t.n),','),
   coalesce(e.conflict_kind,'-'), array_to_string(e.conflict_with,',')),
   E'\n' ORDER BY e.cand_ord),''),'UTF8')),'hex')
 FROM beta.civil_enumerate(p,replaced_rule,as_of) e
$$;

-- ---------------------------------------------------------------------------------------------
-- 2. Materializer. The ONLY candidate source is beta.civil_enumerate(p, replaced_rule) at now();
-- there is no as_of argument, so it cannot be time-shifted away from the planner. Every write goes through the
-- authoritative beta.materialize_candidate, which inserts the occurrence and its reminder slots in one
-- statement sequence inside its own exception block: a failure while creating a slot rolls back that
-- occurrence, and any error that propagates out of this function aborts the caller's (sub)transaction, which
-- removes every candidate written so far. Strict mode (rolling=false) raises 23505/23P01 on the first conflict;
-- rolling mode records projection_conflict per candidate and continues, both exactly as today (0011:130-148).
--
-- replaced_rule is the self-exclusion claim. The claim is checked BEFORE any write: if any enabled occurrence of
-- replaced_rule with starts > now() remains, the transaction has not disabled the source, so excluding it would
-- be wrong and the call refuses (55000) without writing.
-- ---------------------------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION beta.civil_materialize(p beta.proposal, rolling boolean,
  replaced_rule uuid DEFAULT NULL) RETURNS integer
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
DECLARE candidate timestamptz; written integer:=0;
BEGIN
 IF replaced_rule IS NOT NULL AND EXISTS(SELECT 1 FROM beta.occurrence o
      WHERE o.rule=replaced_rule AND o.enabled AND o.starts>now())
 THEN RAISE EXCEPTION 'self-excluded occurrences are still enabled; disable the replaced schedule first'
      USING ERRCODE='55000'; END IF;
 FOR candidate IN
   SELECT e.cand_starts FROM beta.civil_enumerate(p,replaced_rule,now()) e ORDER BY e.cand_ord
 LOOP
   PERFORM beta.materialize_candidate(p,candidate,rolling);
   written:=written+1;
 END LOOP;
 RETURN written;
END $$;

-- Supersedes 0011_duration.sql:150-166. Same signature, parameter names and return type; the inline
-- enumeration is replaced by the shared materializer, so beta.project (0012:238), beta.decide (0001:98)
-- and beta.roll_forward (0012:311) all reach the shared enumerator unchanged.
CREATE OR REPLACE FUNCTION beta.project_candidates(p beta.proposal, rolling boolean) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM beta.civil_materialize(p,rolling,NULL);
END $$;

REVOKE ALL ON FUNCTION beta.civil_enumerate(beta.proposal,uuid,timestamptz),
  beta.civil_plan_digest(beta.proposal,uuid,timestamptz),
  beta.civil_materialize(beta.proposal,boolean,uuid) FROM PUBLIC;
COMMIT;
