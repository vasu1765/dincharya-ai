-- EXPERIMENTAL. Pending lunar rules use the accepted series offer and receipt.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR to_regprocedure('beta.occurrence_offer_disclosure(bigint,bigint,uuid)') IS NULL
 THEN RAISE EXCEPTION 'unified PG17 candidate required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

CREATE TYPE beta.initial_lunar_candidate AS (starts timestamptz, profile text, identity jsonb);

-- Use the installed forecast selectors and strict first-identity/window checks.
-- A duplicate start for two forecast identities cannot be realized atomically.
CREATE FUNCTION beta.initial_lunar_candidates(p beta.proposal, cutoff timestamptz)
RETURNS SETOF beta.initial_lunar_candidate
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
DECLARE bound beta.lunar_generic_rule; candidates beta.initial_lunar_candidate[];
BEGIN
 IF p.state IS DISTINCT FROM 'pending' OR p.frequency IS DISTINCT FROM 'once'
    OR p.expires<=cutoff OR (p.starts+p.at_time) AT TIME ZONE 'Asia/Kolkata'<=cutoff
    OR p.starts>(cutoff AT TIME ZONE 'Asia/Kolkata')::date+400
    OR EXISTS(SELECT FROM beta.ui_change x WHERE x.proposal=p.id)
    OR EXISTS(SELECT FROM beta.occurrence x WHERE x.rule=p.id)
    OR EXISTS(SELECT FROM beta.lunar_generic_occurrence x WHERE x.rule=p.id)
 THEN RETURN; END IF;

 SELECT g.* INTO bound FROM beta.lunar_generic_rule g WHERE g.rule=p.id;
 IF NOT FOUND THEN
   -- Legacy confirmation writes its reviewed anchor. Later dates remain
   -- subject to the separate rolling review path.
   RETURN QUERY
   SELECT (p.starts+p.at_time) AT TIME ZONE 'Asia/Kolkata', NULL::text,
     jsonb_build_object('day',p.starts,'key',l.lunar_key,'month_kind',l.month_kind,
       'annual',l.annual,'basis',l.basis,'repeated',l.repeated,'convention',m.convention)
   FROM beta.lunar_schedule l LEFT JOIN beta.monthly_dashami_rule m ON m.rule=l.rule
   WHERE l.rule=p.id AND CASE WHEN m.rule IS NOT NULL THEN EXISTS(
     SELECT FROM beta.monthly_dashami_calendar c WHERE c.convention=m.convention AND c.day=p.starts
   ) ELSE EXISTS(
     SELECT FROM beta.lunar_reference r WHERE r.lunar_key=l.lunar_key AND r.month_kind=l.month_kind
       AND r.day=p.starts AND (r.selection='single' OR r.selection=l.repeated)
   ) END;
   RETURN;
 END IF;
 IF NOT beta.lunar_rule_allowed(p.id) OR EXISTS(
   SELECT FROM beta.lunar_rule_member m JOIN beta.lunar_profile_withdrawal w USING(profile) WHERE m.rule=p.id
 ) THEN RETURN; END IF;

 IF EXISTS(SELECT FROM beta.lunar_rule_member m WHERE m.rule=p.id AND m.position>1) THEN
   SELECT ARRAY(
     SELECT ROW((f.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata',f.profile,f.identity)::beta.initial_lunar_candidate
     FROM beta.paired_lunar_window(p,false,cutoff) w
     CROSS JOIN LATERAL beta.paired_lunar_candidates(p,bound.automatic,w.common_start,w.common_end,w.horizon,cutoff) f
     WHERE w.ready ORDER BY f.selected_day,f.profile,f.identity
   ) INTO candidates;
 ELSE
   SELECT ARRAY(
     SELECT ROW((f.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata',f.profile,f.identity)::beta.initial_lunar_candidate
     FROM beta.single_lunar_candidates(p,bound,cutoff) f ORDER BY f.selected_day,f.profile,f.identity
   ) INTO candidates;
 END IF;

 IF cardinality(candidates)=0 OR
    (SELECT count(DISTINCT c.starts) FROM unnest(candidates) c)<>cardinality(candidates) OR
    EXISTS(SELECT FROM beta.lunar_rule_member m WHERE m.rule=p.id AND NOT EXISTS(
      SELECT FROM unnest(candidates) c WHERE (c.profile,c.identity)=(m.profile,m.first_identity)))
 THEN RETURN; END IF;
 RETURN QUERY SELECT * FROM unnest(candidates);
END $$;

CREATE OR REPLACE FUNCTION beta.override_offerable(r beta.proposal) RETURNS boolean
LANGUAGE sql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
 SELECT r.id IS NOT NULL AND r.state='pending' AND r.expires>clock_timestamp()
  AND (r.starts+r.at_time) AT TIME ZONE 'Asia/Kolkata'>clock_timestamp()
  AND NOT EXISTS(SELECT FROM beta.ui_change x WHERE x.proposal=r.id AND (
      x.action<>'replace' OR NOT EXISTS(SELECT FROM beta.proposal target
        WHERE target.id=x.target AND target.epoch=r.epoch AND target.state='active' AND target.revision=x.revision)
      OR beta.rule_is_lunar(x.target)))
  AND (NOT beta.rule_is_lunar(r.id) OR EXISTS(
     SELECT FROM beta.initial_lunar_candidates(r,clock_timestamp())))
$$;

-- Freeze the complete candidate provenance in the request digest. Plan and
-- slot arithmetic use the transaction clock, as beta.materialize_candidate does.
CREATE FUNCTION beta.initial_lunar_plan(p beta.proposal)
RETURNS TABLE(candidates beta.initial_lunar_candidate[], plan beta.civil_plan_row[], request_digest text)
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 SELECT ARRAY(SELECT c FROM beta.initial_lunar_candidates(p,clock_timestamp()) c ORDER BY c.starts)
 INTO candidates;
 plan:=ARRAY(SELECT x FROM beta.plan_occurrence_starts(p,
   ARRAY(SELECT c.starts FROM unnest(candidates) c ORDER BY c.starts),NULL,now()) x ORDER BY x.cand_ord);
 SELECT encode(sha256(convert_to(concat_ws('|','initial-lunar-v1',beta.override_request_digest(p),
     jsonb_agg(jsonb_build_array((extract(epoch FROM c.starts)*1000000)::bigint,c.profile,c.identity)
               ORDER BY c.starts)),'UTF8')),'hex')
 INTO request_digest FROM unnest(candidates) c;
 RETURN NEXT;
END $$;

-- Give both preview and consume-time project one implementation of the
-- accepted offer digest and partner tuple. Civil digest bytes stay unchanged.
CREATE FUNCTION beta.snapshot_override_plan(prop beta.proposal, plan beta.civil_plan_row[], request_arg text)
RETURNS TABLE(request_digest text,plan_digest text,pair_set_digest text,digest text,pairs beta.override_pair_row[])
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 pairs:=ARRAY(SELECT x FROM beta.override_pairs_of(prop,plan) x ORDER BY x.ord);
 request_digest:=request_arg;
 plan_digest:=beta.civil_plan_digest_of(plan);
 pair_set_digest:=e0034_restore.pair_set_digest_of(ARRAY(
   SELECT e0034_restore.pair_canon(x.ord,prop.id,x.new_starts,x.new_ends,x.new_duration_minutes,x.new_offsets,
     x.partner_occurrence,x.partner_generation,x.partner_rule,x.partner_revision,x.partner_title_sha,x.partner_starts,
     x.partner_ends,x.partner_duration_minutes,x.partner_offsets)
   FROM unnest(pairs) x ORDER BY x.ord));
 digest:=e0034_restore.offer_digest(request_digest,plan_digest,pair_set_digest);
 RETURN NEXT;
END $$;

CREATE OR REPLACE FUNCTION beta.override_snapshot(prop beta.proposal)
RETURNS TABLE(request_digest text,plan_digest text,pair_set_digest text,digest text,pairs beta.override_pair_row[])
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
DECLARE plan beta.civil_plan_row[]; replaced_rule uuid; request_arg text;
BEGIN
 IF beta.rule_is_lunar(prop.id) THEN
   SELECT l.plan,l.request_digest INTO STRICT plan,request_arg FROM beta.initial_lunar_plan(prop) l;
 ELSE
   SELECT x.target INTO replaced_rule FROM beta.ui_change x WHERE x.proposal=prop.id AND x.action='replace';
   plan:=ARRAY(SELECT c FROM beta.civil_enumerate(prop,replaced_rule,now()) c ORDER BY c.cand_ord);
   request_arg:=beta.override_request_digest(prop);
 END IF;
 RETURN QUERY SELECT * FROM beta.snapshot_override_plan(prop,plan,request_arg);
END $$;

-- Run inside the existing journal_decide_override subtransaction. No caller
-- can make this path authoritative without a consumed offer in the current xid.
CREATE FUNCTION beta.apply_initial_lunar_override(p beta.proposal) RETURNS boolean
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE expected text; current_plan record; snapshot record; candidate beta.initial_lunar_candidate; occurrence_id bigint;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 SELECT o.digest INTO expected FROM beta.override_offer o JOIN beta.journal_intent j ON j.operation=o.operation
 WHERE o.proposal=p.id AND o.epoch=p.epoch AND o.proposal_revision=p.revision AND o.state='consumed'
   AND o.consumed_xid=pg_current_xact_id_if_assigned() AND j.event='approval_consumption' AND j.epoch=o.epoch;
 IF NOT FOUND THEN RETURN false; END IF;

 SELECT * INTO STRICT current_plan FROM beta.initial_lunar_plan(p);
 SELECT * INTO STRICT snapshot
 FROM beta.snapshot_override_plan(p,current_plan.plan,current_plan.request_digest);
 IF cardinality(current_plan.candidates)=0 OR snapshot.digest IS DISTINCT FROM expected
 THEN RAISE EXCEPTION 'initial lunar plan changed' USING ERRCODE='P2103'; END IF;

 FOREACH candidate IN ARRAY current_plan.candidates LOOP
   PERFORM beta.materialize_candidate(p,candidate.starts,false);
   SELECT o.id INTO occurrence_id FROM beta.occurrence o WHERE o.rule=p.id AND o.starts=candidate.starts AND o.enabled;
   IF NOT FOUND THEN RAISE EXCEPTION 'initial lunar candidate not realized' USING ERRCODE='P2103'; END IF;
   IF candidate.profile IS NOT NULL THEN
     INSERT INTO beta.lunar_generic_occurrence VALUES(p.id,candidate.profile,candidate.identity,occurrence_id,'materialized');
   END IF;
 END LOOP;
 RETURN true;
END $$;

CREATE OR REPLACE FUNCTION beta.project(p beta.proposal) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF p.state='pending' AND beta.rule_is_lunar(p.id) THEN
   IF beta.apply_initial_lunar_override(p) THEN RETURN; END IF;
 END IF;
 IF EXISTS(SELECT FROM beta.lunar_generic_rule WHERE rule=p.id) THEN
   PERFORM beta.project_generic_lunar(p,false);
 ELSE
   PERFORM beta.project_candidates(p,false);
 END IF;
END $$;

-- The current civil retry API rebuilds a civil draft. Refuse it for lunar
-- before the transaction can commit a draft stripped of forecast bindings.
CREATE FUNCTION beta.require_lunar_redraft() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF EXISTS(SELECT FROM beta.override_offer o WHERE o.id=NEW.prior_offer AND beta.rule_is_lunar(o.proposal))
 THEN RAISE EXCEPTION 'lunar override requires a fresh lunar draft' USING ERRCODE='P2108'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER require_lunar_redraft BEFORE INSERT ON beta.override_retry
 FOR EACH ROW EXECUTE FUNCTION beta.require_lunar_redraft();

REVOKE ALL ON TYPE beta.initial_lunar_candidate FROM PUBLIC;
REVOKE ALL ON FUNCTION beta.initial_lunar_candidates(beta.proposal,timestamptz),
 beta.initial_lunar_plan(beta.proposal), beta.snapshot_override_plan(beta.proposal,beta.civil_plan_row[],text),
 beta.apply_initial_lunar_override(beta.proposal), beta.require_lunar_redraft() FROM PUBLIC;
COMMIT;
