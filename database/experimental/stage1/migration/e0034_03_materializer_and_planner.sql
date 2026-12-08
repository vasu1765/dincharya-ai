-- EXPERIMENTAL / NON-AUTHORITATIVE / NOT EXECUTED. Never place in database/personal/. No PostgreSQL parser has run on this file.
-- e0034 migration sequence, file 03 of 09: the ONE materializer and the owner-facing planner (pairs and offer digests).
-- Apply AFTER e0034_02_enumerator.sql.
--
-- Consolidated from planner/e0034_shared_enumerator.sql (section 2, materializer, project_candidates replacement) plus the
-- pair/digest derivation that the journal stream implemented over a second candidate expression (replay.sql:33-73), now
-- rebuilt on the single enumerator.
--
-- SUPERSEDES (CREATE OR REPLACE below, nothing else):
--   * beta.project_candidates(beta.proposal,boolean)   database/personal/0011_duration.sql:150-166
--       same signature, parameter names and return type; the inline enumeration is replaced by beta.civil_materialize.
-- CALLED UNCHANGED (never replaced anywhere in this sequence):
--   beta.materialize_candidate(beta.proposal,timestamptz,boolean)  0011:130-148  (the only occurrence/slot writer)
--   beta.project 0012:238-246, beta.roll_forward 0012:311-327, beta.decide/apply_change/review_change 0001:98-160,
--   beta.ui_decide 0012:248-309 and beta.ui_decide_v2 0011:233-239, beta.snapshot_duration 0011:18-29.
-- Not covered (not civil): project_lunar 0011:241, project_generic_lunar 0012:190/0015:217/0017:128,
--   project_lunar_members 0015:153. They keep their own candidate logic and pass through the same guard (e0034_05).
--
-- LOCK ORDER (every function below): mutating functions take pg_advisory_xact_lock(18890421) as their FIRST statement,
-- before any occurrence or proposal row lock; this is re-entrant for callers that already hold it (ui_decide 0012:255,
-- roll_forward 0012:316, apply_change 0001:138). Read-only functions take no lock and rely on the caller.
-- PRIVILEGES: none granted here (e0034_09). None of these is SECURITY DEFINER.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
 IF to_regprocedure('beta.civil_enumerate(beta.proposal,uuid,timestamp with time zone)') IS NULL
    OR to_regprocedure('beta.materialize_candidate(beta.proposal,timestamp with time zone,boolean)') IS NULL
    OR to_regprocedure('beta.project_candidates(beta.proposal,boolean)') IS NULL
    OR to_regclass('beta.projection_conflict') IS NULL
 THEN RAISE EXCEPTION 'e0034_02 and authoritative migrations 0001..0033 must be applied first'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

-- The materializer. The ONLY candidate source is beta.civil_enumerate(p, replaced_rule) at now(); there is no as_of argument,
-- so it cannot be time-shifted away from the planner. Every write goes through the authoritative beta.materialize_candidate,
-- which inserts the occurrence and its reminder slots in one exception block (and the guard trigger of e0034_05 fires inside
-- that insert). Any error that propagates aborts the caller's (sub)transaction and removes every candidate written so far.
-- Strict mode raises 23505/23P01 on the first conflict; rolling mode records projection_conflict per candidate (0011:130-148).
-- replaced_rule is the self-exclusion claim, verified BEFORE any write: if an enabled future occurrence of replaced_rule
-- remains, the claim is false and the call refuses with 55000 without writing.
-- LOCK ORDER: pg_advisory_xact_lock(18890421) first (below), then the claim check, then writes.
CREATE FUNCTION beta.civil_materialize(p beta.proposal, rolling boolean,
  replaced_rule uuid DEFAULT NULL) RETURNS integer
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
DECLARE candidate timestamptz; written integer:=0;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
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

-- Supersedes database/personal/0011_duration.sql:150-166 (same signature). beta.project (0012:238), beta.decide (0001:98) and
-- beta.roll_forward (0012:311) reach the shared enumerator through this function unchanged.
-- LOCK ORDER: pg_advisory_xact_lock(18890421) first; roll_forward and ui_decide already hold it (re-entrant). A direct call
-- of beta.decide (no lock of its own, 0001:98-113, row lock on the proposal first) is owner-only and is open item O-LOCK-2.
CREATE OR REPLACE FUNCTION beta.project_candidates(p beta.proposal, rolling boolean) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 PERFORM beta.civil_materialize(p,rolling,NULL);
END $$;

-- Proposal-level part of the offer digest: what the owner asked for and what the preview rested on.
-- LOCK ORDER: read-only, no lock.
CREATE FUNCTION beta.override_request_digest(prop beta.proposal) RETURNS text
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT encode(sha256(convert_to(concat_ws('|','override-v2-request',prop.id,prop.revision,prop.epoch,prop.frequency,
   encode(sha256(convert_to(prop.title,'UTF8')),'hex'),
   to_char(prop.starts,'YYYY-MM-DD'),to_char(prop.at_time,'HH24:MI:SS'),coalesce(prop.duration_minutes::text,'-'),
   array_to_string(prop.offsets,','),
   coalesce((SELECT b.revision::text FROM beta.proposal_preference b WHERE b.proposal=prop.id),'-'),
   (SELECT concat_ws('|',x.action,x.target,x.revision) FROM beta.ui_change x WHERE x.proposal=prop.id)),'UTF8')),'hex')
$$;

-- Disclosed pairs derived from ONE plan (the same rows that are digested): every (candidate, live partner) the enumerator
-- predicted. Partner identity is the real row id AND its enabling generation (a re-enabled or replaced row is a different
-- partner). Interior points are not conflicts (the predicates are the two SQL predicates, see e0034_02).
-- VOLATILE: each statement takes a fresh snapshot after the caller's advisory lock under READ COMMITTED.
-- LOCK ORDER: read-only, no lock; callers hold 18890421.
CREATE FUNCTION beta.override_pairs_of(prop beta.proposal, plan beta.civil_plan_row[])
RETURNS SETOF beta.override_pair_row
LANGUAGE sql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
 SELECT (row_number() OVER (ORDER BY c.cand_starts,o.id))::integer, c.cand_starts, c.cand_ends, prop.duration_minutes,
        c.slot_minutes, o.id, o.generation, o.rule, q.revision, encode(sha256(convert_to(q.title,'UTF8')),'hex'),
        o.starts, o.ends, o.duration_minutes, q.offsets
 FROM unnest(plan) AS c
 CROSS JOIN LATERAL unnest(c.conflict_with) AS w(partner)
 JOIN beta.occurrence o ON o.id=w.partner
 JOIN beta.proposal q ON q.id=o.rule
 ORDER BY 1
$$;

-- The single snapshot of an offer-relevant plan: ONE enumerator call, one pair derivation, all digests from the same rows.
-- digest = e0034_restore.offer_digest(request, plan, pair set) (e0034_00; the validator recomputes the same value).
-- Used by offer_override (freeze) and journal_decide_override (consume-time revalidation: recompute and compare).
-- LOCK ORDER: read-only, no lock; callers hold 18890421 and run under READ COMMITTED.
CREATE FUNCTION beta.override_snapshot(prop beta.proposal)
RETURNS TABLE(request_digest text,plan_digest text,pair_set_digest text,digest text,pairs beta.override_pair_row[])
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
DECLARE plan beta.civil_plan_row[]; prs beta.override_pair_row[]; replaced_rule uuid;
BEGIN
 SELECT x.target INTO replaced_rule FROM beta.ui_change x WHERE x.proposal=prop.id AND x.action='replace';
 SELECT coalesce(array_agg(e ORDER BY e.cand_ord),'{}'::beta.civil_plan_row[]) INTO plan
 FROM beta.civil_enumerate(prop,replaced_rule,now()) e;
 SELECT coalesce(array_agg(x ORDER BY x.ord),'{}'::beta.override_pair_row[]) INTO prs
 FROM beta.override_pairs_of(prop,plan) x;
 request_digest:=beta.override_request_digest(prop);
 plan_digest:=beta.civil_plan_digest_of(plan);
 pair_set_digest:=e0034_restore.pair_set_digest_of(ARRAY(
   SELECT e0034_restore.pair_canon(x.ord,prop.id,x.new_starts,x.new_ends,x.new_duration_minutes,x.new_offsets,
     x.partner_occurrence,x.partner_generation,x.partner_rule,x.partner_revision,x.partner_title_sha,x.partner_starts,
     x.partner_ends,x.partner_duration_minutes,x.partner_offsets)
   FROM unnest(prs) AS x ORDER BY x.ord));
 digest:=e0034_restore.offer_digest(request_digest,plan_digest,pair_set_digest);
 pairs:=prs;
 RETURN NEXT;
END $$;
COMMIT;
