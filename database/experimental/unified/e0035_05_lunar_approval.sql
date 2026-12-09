-- EXPERIMENTAL e0035_05. NOT EXECUTED. No PostgreSQL parser has run on this file.
-- Approval-bound lunar materialization with required batch atomicity. Apply after e0035_04.
--
--   * generic (single) and paired lunar reviews can now be offered, approved or skipped through the SAME receipt-bound journal
--     event and guard as the civil path. Calendar qualification is repeated at decision time: beta.lunar_rule_allowed (P2001 for the
--     strict writers), every member profile allowed and not withdrawn, forecast rows still 'selected', sunrise-guarded or
--     unsupported forecast rows excluded, paired common window still ready. An unqualified candidate is never offered or applied.
--   * A paired approval materializes the WHOLE batch inside the decision's exception block (e0035_03): any failure rolls back every
--     occurrence, slot, bridge pair and marker of the batch and yields a stale refusal. Never a subset.
--   * The immutable conflict marker stays as evidence. Every other batch identity gets a 'materialized' marker; a skip gives every
--     identity a permanent 'conflict' marker so a skipped batch is never retried. The sticky halt of a paired rule now lasts only
--     while a conflict marker has no terminal paired decision (beta.lunar_conflict_unresolved).
--   * Lunar editing, lunar replace, re-enable of generic/paired rows and the Stage 3 grant model are NOT touched: this file writes no
--     UPDATE of beta.occurrence and no grant. The guard of e0034_05 still refuses false->true on a lunar occurrence.
-- LOCK ORDER: every mutating function takes pg_advisory_xact_lock(18890421) first.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR to_regclass('beta.occurrence_supersession') IS NULL
    OR to_regprocedure('beta.recover_occurrence_intent(uuid,bigint,bigint)') IS NULL
 THEN RAISE EXCEPTION 'e0035_04 and Stage 1 e0034 candidate required'; END IF;
 IF to_regprocedure('beta.lunar_conflict_unresolved(uuid)') IS NOT NULL THEN RAISE EXCEPTION 'e0035_05 already applied'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

-- A paired conflict marker is unresolved until a terminal paired decision names its identity.
CREATE FUNCTION beta.lunar_conflict_unresolved(rule_arg uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT EXISTS(SELECT 1 FROM beta.lunar_generic_occurrence m WHERE m.rule=rule_arg AND m.disposition='conflict'
   AND NOT EXISTS(SELECT 1 FROM beta.occurrence_decision d JOIN beta.occurrence_review r ON r.id=d.review
     WHERE r.rule=rule_arg AND r.path='paired'
       AND r.candidates @> jsonb_build_array(jsonb_build_object('identity',m.identity))))
$$;

-- Paired projection writers: bodies of e0035_00 with exactly one predicate changed (a unit test compares them).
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
 IF beta.lunar_conflict_unresolved(p.id)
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

CREATE OR REPLACE FUNCTION beta.recurring_occurrence_plan(rule_arg uuid,cutoff timestamptz DEFAULT now())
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
   IF beta.lunar_conflict_unresolved(p.id)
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

-- Candidate starts that are STILL valid for this review. civil/legacy as in e0035_03. Lunar paths return '{}' (never NULL) when
-- the whole batch is not exactly as captured, so a partial batch can never be offered or applied.
CREATE OR REPLACE FUNCTION beta.occurrence_review_candidates(rv beta.occurrence_review,p beta.proposal,cutoff timestamptz)
RETURNS timestamptz[] LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
DECLARE bound beta.lunar_generic_rule; wanted integer; matched integer; found_starts timestamptz[]; window_ready boolean;
BEGIN
 IF rv.path='civil' THEN
   RETURN ARRAY(SELECT e.cand_starts FROM beta.civil_enumerate(p,NULL,cutoff) e WHERE e.cand_starts=rv.conflict_start);
 ELSIF rv.path='legacy' THEN
   RETURN ARRAY(SELECT s FROM beta.legacy_lunar_candidates(p,cutoff) s WHERE s=rv.conflict_start);
 ELSIF rv.path NOT IN ('generic','paired') THEN
   RETURN NULL;
 END IF;
 SELECT * INTO bound FROM beta.lunar_generic_rule g WHERE g.rule=p.id;
 IF NOT FOUND OR NOT bound.automatic OR NOT beta.lunar_rule_allowed(p.id)
    OR EXISTS(SELECT 1 FROM beta.lunar_rule_member m JOIN beta.lunar_profile_withdrawal w USING(profile) WHERE m.rule=p.id)
    OR (rv.path='paired')<>EXISTS(SELECT 1 FROM beta.lunar_rule_member m WHERE m.rule=p.id AND m.position>1)
 THEN RETURN '{}'::timestamptz[]; END IF;
 IF rv.path='paired' THEN
   SELECT w.ready INTO window_ready FROM beta.paired_lunar_window(p,true,cutoff) w;
   IF NOT coalesce(window_ready,false) THEN RETURN '{}'::timestamptz[]; END IF;
 END IF;
 wanted:=jsonb_array_length(rv.candidates);
 SELECT count(*),array_agg(DISTINCT x.start_at ORDER BY x.start_at) INTO matched,found_starts
 FROM (SELECT (f.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata' AS start_at
   FROM jsonb_array_elements(rv.candidates) c(e)
   JOIN beta.lunar_forecast f ON f.profile=c.e->>'profile' AND f.identity=c.e->'identity'
   WHERE f.disposition IN ('selected','repeated_selected') AND f.selected_day IS NOT NULL
     AND (f.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata'=(c.e->>'start')::timestamptz
     AND (f.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata'>cutoff
     AND beta.lunar_profile_allowed(f.profile)
     AND NOT EXISTS(SELECT 1 FROM beta.lunar_generic_occurrence o
                    WHERE o.rule=p.id AND o.identity=f.identity AND o.disposition='materialized')
     AND NOT EXISTS(SELECT 1 FROM beta.occurrence occ
                    WHERE occ.rule=p.id AND occ.starts=(f.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata')) x;
 IF matched<>wanted OR NOT EXISTS(SELECT 1 FROM beta.lunar_generic_occurrence o
      WHERE o.rule=p.id AND o.disposition='conflict'
        AND EXISTS(SELECT 1 FROM jsonb_array_elements(rv.candidates) c(e) WHERE c.e->'identity'=o.identity))
 THEN RETURN '{}'::timestamptz[]; END IF;
 RETURN found_starts;
END $$;

-- Approval for every path. Same bridge/guard as e0035_03; the lunar branch adds the per-identity markers. The caller's exception
-- block makes the whole batch atomic.
CREATE OR REPLACE FUNCTION beta.apply_occurrence_approval(o beta.occurrence_offer,rv beta.occurrence_review,p beta.proposal,op uuid)
RETURNS integer LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE c beta.ui_call; cand_arr timestamptz[]; s timestamptz; written integer:=0; batch_member jsonb; occ_id bigint;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 IF rv.path NOT IN ('civil','legacy','generic','paired') THEN
   RAISE EXCEPTION 'occurrence path not enabled' USING ERRCODE='P2110'; END IF;
 SELECT * INTO c FROM beta.ui_call x WHERE x.proposal=p.id AND x.method='sendMessage' AND x.epoch=p.epoch;
 IF NOT FOUND THEN RAISE EXCEPTION 'occurrence rule has no preview call' USING ERRCODE='P2103'; END IF;
 cand_arr:=beta.occurrence_review_candidates(rv,p,clock_timestamp());
 IF cand_arr IS NULL OR cardinality(cand_arr)=0 THEN RAISE EXCEPTION 'candidate unavailable' USING ERRCODE='P2103'; END IF;
 INSERT INTO beta.override_offer(id,epoch,proposal,proposal_revision,preview_call,request_digest,plan_digest,pair_set_digest,
   digest,pair_count,expires,state,operation,consumed_xid)
 VALUES(o.id,o.epoch,p.id,o.rule_revision,c.id,o.candidate_digest,o.plan_digest,o.pair_set_digest,o.digest,o.pair_count,
   o.expires,'consumed',op,pg_current_xact_id());
 INSERT INTO beta.override_pair(offer,ord,new_rule,new_starts,new_ends,new_duration_minutes,new_offsets,partner_occurrence,
   partner_generation,partner_rule,partner_revision,partner_title_sha,partner_starts,partner_ends,partner_duration_minutes,
   partner_offsets)
 SELECT z.offer,z.ord,p.id,z.new_starts,z.new_ends,z.new_duration_minutes,z.new_offsets,z.partner_occurrence,
   z.partner_generation,z.partner_rule,z.partner_revision,z.partner_title_sha,z.partner_starts,z.partner_ends,
   z.partner_duration_minutes,z.partner_offsets
 FROM beta.occurrence_offer_pair z WHERE z.offer=o.id;
 FOREACH s IN ARRAY cand_arr LOOP
   PERFORM beta.materialize_candidate(p,s,false);
   written:=written+1;
 END LOOP;
 IF rv.path IN ('generic','paired') THEN
   FOR batch_member IN SELECT value FROM jsonb_array_elements(rv.candidates) LOOP
     SELECT occ.id INTO occ_id FROM beta.occurrence occ WHERE occ.rule=p.id AND occ.starts=(batch_member->>'start')::timestamptz;
     IF occ_id IS NULL THEN RAISE EXCEPTION 'batch member not materialized' USING ERRCODE='P2103'; END IF;
     INSERT INTO beta.lunar_generic_occurrence(rule,profile,identity,occurrence,disposition)
     VALUES(p.id,batch_member->>'profile',batch_member->'identity',occ_id,'materialized') ON CONFLICT(rule,identity) DO NOTHING;
   END LOOP;
 END IF;
 IF written<>cardinality(cand_arr)
 OR (SELECT count(*) FROM beta.override_pair f WHERE f.offer=o.id AND f.new_occurrence IS NOT NULL)<>o.pair_count
 OR (SELECT count(*) FROM beta.occurrence occ WHERE occ.rule=p.id AND occ.override_offer=o.id)
    <>(SELECT count(DISTINCT f.new_starts) FROM beta.override_pair f WHERE f.offer=o.id)
 THEN RAISE EXCEPTION 'occurrence approval not realized' USING ERRCODE='P2103'; END IF;
 DELETE FROM beta.projection_conflict WHERE rule=p.id AND starts=ANY(cand_arr);
 RETURN written;
END $$;

-- Skip for every path. A skipped lunar batch is never retried: every identity becomes a permanent conflict marker.
CREATE OR REPLACE FUNCTION beta.apply_occurrence_skip(rv beta.occurrence_review,p beta.proposal) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE batch_member jsonb;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 IF rv.path IN ('generic','paired') THEN
   FOR batch_member IN SELECT value FROM jsonb_array_elements(rv.candidates) LOOP
     INSERT INTO beta.lunar_generic_occurrence(rule,profile,identity,occurrence,disposition)
     VALUES(p.id,batch_member->>'profile',batch_member->'identity',NULL,'conflict') ON CONFLICT(rule,identity) DO NOTHING;
   END LOOP;
 END IF;
 DELETE FROM beta.projection_conflict WHERE rule=p.id AND starts=rv.conflict_start;
END $$;

-- Lunar skips are permanent evidence: supersession is refused for them.
CREATE OR REPLACE FUNCTION beta.supersede_occurrence_skip(actor bigint,bot_id bigint,review_arg uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; rv beta.occurrence_review; r beta.proposal;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO rv FROM beta.occurrence_review x WHERE x.id=review_arg AND x.epoch=ep;
 IF NOT FOUND OR NOT EXISTS(SELECT 1 FROM beta.occurrence_decision d WHERE d.review=rv.id AND d.decision='skipped')
 THEN RAISE EXCEPTION 'no skipped occurrence to supersede' USING ERRCODE='P2114'; END IF;
 IF rv.path IN ('generic','paired') THEN
   RAISE EXCEPTION 'lunar skip is permanent evidence and cannot be superseded' USING ERRCODE='P2116'; END IF;
 SELECT * INTO r FROM beta.proposal x WHERE x.id=rv.rule FOR UPDATE;
 IF r.state<>'active' OR r.epoch<>ep THEN RAISE EXCEPTION 'rule is not active' USING ERRCODE='P2115'; END IF;
 INSERT INTO beta.occurrence_supersession(review,chat,bot) VALUES(rv.id,actor,bot_id) ON CONFLICT DO NOTHING;
 RETURN FOUND;
END $$;

REVOKE ALL ON FUNCTION
 beta.lunar_conflict_unresolved(uuid), beta.project_lunar_members(beta.proposal,boolean),
 beta.recurring_occurrence_plan(uuid,timestamptz),
 beta.occurrence_review_candidates(beta.occurrence_review,beta.proposal,timestamptz),
 beta.apply_occurrence_approval(beta.occurrence_offer,beta.occurrence_review,beta.proposal,uuid),
 beta.apply_occurrence_skip(beta.occurrence_review,beta.proposal),
 beta.supersede_occurrence_skip(bigint,bigint,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.supersede_occurrence_skip(bigint,bigint,uuid) TO personal_gateway;
COMMIT;
