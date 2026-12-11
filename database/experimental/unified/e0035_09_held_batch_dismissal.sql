-- EXPERIMENTAL e0035_09. Owner-bound, journaled dismissal of an obsolete held paired review (remediation B2).
-- Apply after e0035_08 on a disposable candidate.
--
-- Problem: a paired rule halts while a conflict marker has no terminal paired decision (beta.lunar_conflict_unresolved).
-- When the review can no longer be decided (the partner cleared: no_conflict; a captured member passed: candidate_unavailable),
-- no offer can be reserved, so neither approve nor skip is possible and the rule never projects again.
--
-- Dismissal (journal event occurrence_dismissal, role gateway):
--   object   {review_id,rule_id,rule_revision,decision dismiss,candidates_sha256,digest_version=1}
--   evidence {request_id,receipt_sha256 = beta.occurrence_dismissal_receipt(review,chat,bot,origin)}
--   * only a paired review, only while the live snapshot is NOT decidable (no_conflict or candidate_unavailable);
--   * owner-bound: current authority epoch of the owner and bot, and the origin is a message this owner received for that
--     review: its delivered notice, an acknowledged offer, or an acknowledged dismissal prompt;
--   * recoverable access (B2.1): the owner can request a fresh dismissal prompt for a still-held review at any time
--     (beta.reserve_occurrence_dismissal_prompt), independent of the original notice, its acknowledgement, the withheld
--     projection_conflict row or the conflict start having passed. Eligibility is rechecked at dismissal under the writer lock;
--   * writes the terminal dismissal, cancels an open offer, clears the withheld start and one journal marker. It materializes
--     nothing and writes no lunar marker: the dismissed identities are neither approved nor skipped.
-- Afterwards the dismissed identities return to normal qualification and conflict checking:
--   * a conflict marker is RELEASED while the latest paired review naming its identity is dismissed
--     (beta.lunar_marker_released); a released marker neither halts the rule nor excludes its identity from enumeration;
--   * the projection keeps the immutable marker row as evidence and never writes a second marker for the same identity;
--   * a renewed conflict at the same rule revision and start captures a NEW review (round = 1 + dismissed rounds) and gets a
--     new notice, so the halt is again actionable.
-- Archive completeness (B2.2): every dismissal intent with a 'dismissed' marker requires its matching, complete dismissal row.
-- Every other path keeps its earlier semantics. A dismissed review is terminal for offers and decisions (snapshot 'decided').
-- LOCK ORDER for every mutating function: owned() and READ COMMITTED check, pg_advisory_xact_lock(18890421), proposal FOR UPDATE,
-- then writes. Read-only functions take no lock.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR to_regprocedure('beta.apply_initial_lunar_override(beta.proposal)') IS NULL
    OR to_regprocedure('beta.lunar_conflict_unresolved(uuid)') IS NULL
 THEN RAISE EXCEPTION 'unified e0035_00..08 candidate required'; END IF;
 IF to_regclass('beta.occurrence_dismissal') IS NOT NULL THEN RAISE EXCEPTION 'e0035_09 already applied'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

-- Journal event. The e0035_03 CHECK is located by content, never by an assumed name.
DO $$ DECLARE c name; BEGIN
 SELECT conname INTO STRICT c FROM pg_constraint
 WHERE conrelid='beta.journal_intent'::regclass AND contype='c' AND pg_get_constraintdef(oid) LIKE '%occurrence_review%';
 EXECUTE format('ALTER TABLE beta.journal_intent DROP CONSTRAINT %I',c);
END $$;
ALTER TABLE beta.journal_intent ADD CONSTRAINT journal_intent_event_check CHECK(event IN
 ('grant_authorization','profile_publication','profile_withdrawal','approval_consumption','preference_change','occurrence_review',
  'occurrence_dismissal'));

-- Review rounds: a dismissed review leaves room for a new review of the same rule revision and start.
ALTER TABLE beta.occurrence_review ADD COLUMN round integer NOT NULL DEFAULT 1 CHECK(round>0);
DO $$ DECLARE c name; BEGIN
 SELECT conname INTO STRICT c FROM pg_constraint
 WHERE conrelid='beta.occurrence_review'::regclass AND contype='u'
   AND pg_get_constraintdef(oid)='UNIQUE (rule, rule_revision, conflict_start)';
 EXECUTE format('ALTER TABLE beta.occurrence_review DROP CONSTRAINT %I',c);
END $$;
ALTER TABLE beta.occurrence_review ADD CONSTRAINT occurrence_review_round_key UNIQUE(rule,rule_revision,conflict_start,round);

-- A dismissed review may be followed by a new notice for the same rule and start (the notice of the dismissed round stays).
DO $$ DECLARE c name; BEGIN
 SELECT conname INTO STRICT c FROM pg_constraint
 WHERE conrelid='beta.occurrence_review_notice'::regclass AND contype='u'
   AND pg_get_constraintdef(oid)='UNIQUE (rule, conflict_start)';
 EXECUTE format('ALTER TABLE beta.occurrence_review_notice DROP CONSTRAINT %I',c);
END $$;

-- Terminal, owner-bound dismissal of one review. Insert-only evidence.
CREATE TABLE beta.occurrence_dismissal (
 review uuid PRIMARY KEY REFERENCES beta.occurrence_review(id),
 operation uuid NOT NULL UNIQUE REFERENCES beta.journal_intent(operation),
 chat bigint NOT NULL CHECK(chat>0),
 bot bigint NOT NULL CHECK(bot>0),
 origin bigint NOT NULL CHECK(origin>0),
 reason text NOT NULL CHECK(reason IN ('no_conflict','candidate_unavailable')),
 dismissed_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TRIGGER occurrence_dismissal_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON beta.occurrence_dismissal
 FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
CREATE TRIGGER journal_sync BEFORE INSERT OR UPDATE OR DELETE ON beta.occurrence_dismissal
 FOR EACH STATEMENT EXECUTE FUNCTION beta.journal_force_sync();
REVOKE ALL ON beta.occurrence_dismissal FROM PUBLIC;
GRANT SELECT ON beta.occurrence_dismissal TO personal_backup;

-- Owner-requested dismissal prompt (B2.1). One row per request; the message is recorded once the send is acknowledged.
CREATE TABLE beta.occurrence_dismissal_prompt (
 ticket uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 review uuid NOT NULL REFERENCES beta.occurrence_review(id),
 chat bigint NOT NULL CHECK(chat>0),
 message bigint CHECK(message>0),
 reserved_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 UNIQUE(chat,message)
);
REVOKE ALL ON beta.occurrence_dismissal_prompt FROM PUBLIC;
GRANT SELECT ON beta.occurrence_dismissal_prompt TO personal_backup;
CREATE TRIGGER journal_sync BEFORE INSERT OR UPDATE ON beta.occurrence_dismissal_prompt
 FOR EACH STATEMENT EXECUTE FUNCTION beta.journal_force_sync();

-- The dismissal receipt. ONE formula; e0035_restore.dismissal_receipt_of repeats it over archive columns (a test pins both).
CREATE FUNCTION beta.occurrence_dismissal_receipt(rv beta.occurrence_review,chat bigint,bot bigint,origin bigint) RETURNS text
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT encode(sha256(convert_to(concat_ws(':','occurrence-dismissal-v1',rv.id,rv.epoch,rv.rule,rv.rule_revision,rv.round,
   (extract(epoch FROM rv.conflict_start)*1000000)::bigint,chat,bot,origin,
   encode(sha256(convert_to(rv.candidates::text,'UTF8')),'hex')),'UTF8')),'hex')
$$;

CREATE FUNCTION beta.occurrence_dismissal_binding_for(rv beta.occurrence_review,chat bigint,bot bigint,origin bigint,
 request_arg bigint) RETURNS jsonb
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT jsonb_build_object('object',jsonb_build_object('review_id',rv.id,'rule_id',rv.rule,'rule_revision',rv.rule_revision,
   'decision','dismiss','candidates_sha256',encode(sha256(convert_to(rv.candidates::text,'UTF8')),'hex'),'digest_version',1),
  'evidence',jsonb_build_object('request_id',request_arg,
   'receipt_sha256',beta.occurrence_dismissal_receipt(rv,chat,bot,origin)))
$$;

-- The callback came from a message this owner received for this review: its delivered notice, an acknowledged offer or an
-- acknowledged dismissal prompt.
CREATE FUNCTION beta.occurrence_dismissal_origin_ok(rv beta.occurrence_review,actor bigint,origin_arg bigint) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT origin_arg IS NOT NULL AND origin_arg>0 AND (
   EXISTS(SELECT 1 FROM beta.occurrence_review_notice n WHERE n.review=rv.id AND n.chat=actor AND n.message=origin_arg)
   OR EXISTS(SELECT 1 FROM beta.occurrence_offer o WHERE o.review=rv.id AND o.chat=actor AND o.origin=origin_arg)
   OR EXISTS(SELECT 1 FROM beta.occurrence_dismissal_prompt q WHERE q.review=rv.id AND q.chat=actor AND q.message=origin_arg))
$$;

-- Released: the LATEST paired review that names this identity is dismissed. A later round, a decision or no review at all
-- keeps the marker in force.
CREATE FUNCTION beta.lunar_marker_released(rule_arg uuid,identity_arg jsonb) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT coalesce((SELECT EXISTS(SELECT 1 FROM beta.occurrence_dismissal x WHERE x.review=r.id)
   FROM beta.occurrence_review r
   WHERE r.rule=rule_arg AND r.path='paired'
     AND r.candidates @> jsonb_build_array(jsonb_build_object('identity',identity_arg))
   ORDER BY r.created_at DESC,r.round DESC,r.id DESC LIMIT 1),false)
$$;

-- Earlier definitions with exactly the changes named in the header (a unit test compares them with their sources).
CREATE OR REPLACE FUNCTION beta.occurrence_review_snapshot(rv beta.occurrence_review)
RETURNS TABLE(qualified boolean,reason text,candidate_digest text,plan_digest text,pair_set_digest text,digest text,
 pairs beta.override_pair_row[])
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
DECLARE p beta.proposal; cand_arr timestamptz[]; plan_arr beta.civil_plan_row[]; prs beta.override_pair_row[];
 cutoff timestamptz:=clock_timestamp();
BEGIN
 qualified:=false; pairs:='{}'::beta.override_pair_row[];
 SELECT r.* INTO p FROM beta.proposal r JOIN beta.authority a ON a.epoch=r.epoch
  WHERE r.id=rv.rule AND r.epoch=rv.epoch AND r.revision=rv.rule_revision AND r.state='active' AND a.enabled;
 IF NOT FOUND THEN reason:='rule_changed'; RETURN NEXT; RETURN; END IF;
 IF EXISTS(SELECT 1 FROM beta.occurrence_decision d WHERE d.review=rv.id) THEN reason:='decided'; RETURN NEXT; RETURN; END IF;
 IF EXISTS(SELECT 1 FROM beta.occurrence_dismissal x WHERE x.review=rv.id) THEN reason:='decided'; RETURN NEXT; RETURN; END IF;
 cand_arr:=beta.occurrence_review_candidates(rv,p,cutoff);
 IF cand_arr IS NULL THEN reason:='path_not_enabled'; RETURN NEXT; RETURN; END IF;
 IF cardinality(cand_arr)=0 THEN reason:='candidate_unavailable'; RETURN NEXT; RETURN; END IF;
 SELECT coalesce(array_agg(x ORDER BY x.cand_ord),'{}'::beta.civil_plan_row[]) INTO plan_arr
 FROM beta.plan_occurrence_starts(p,cand_arr,NULL,cutoff) x;
 SELECT coalesce(array_agg(y ORDER BY y.ord),'{}'::beta.override_pair_row[]) INTO prs
 FROM beta.override_pairs_of(p,plan_arr) y;
 IF cardinality(prs)=0 THEN reason:='no_conflict'; RETURN NEXT; RETURN; END IF;
 candidate_digest:=encode(sha256(convert_to(concat_ws('|','occurrence-v1-candidate',rv.id,rv.epoch,rv.rule,rv.rule_revision,
   rv.path,(extract(epoch FROM rv.conflict_start)*1000000)::bigint,rv.candidates::text,
   coalesce(p.duration_minutes::text,'-'),array_to_string(p.offsets,','),
   encode(sha256(convert_to(p.title,'UTF8')),'hex'),
   coalesce((SELECT b.revision::text FROM beta.proposal_preference b WHERE b.proposal=p.id),'-')),'UTF8')),'hex');
 plan_digest:=beta.civil_plan_digest_of(plan_arr);
 pair_set_digest:=e0034_restore.pair_set_digest_of(ARRAY(
   SELECT e0034_restore.pair_canon(z.ord,p.id,z.new_starts,z.new_ends,z.new_duration_minutes,z.new_offsets,
     z.partner_occurrence,z.partner_generation,z.partner_rule,z.partner_revision,z.partner_title_sha,z.partner_starts,
     z.partner_ends,z.partner_duration_minutes,z.partner_offsets)
   FROM unnest(prs) AS z ORDER BY z.ord));
 digest:=e0034_restore.offer_digest(candidate_digest,plan_digest,pair_set_digest);
 qualified:=true; reason:='ok'; pairs:=prs;
 RETURN NEXT;
END $$;

CREATE OR REPLACE FUNCTION beta.occurrence_review_status(actor bigint,bot_id bigint,review_arg uuid)
RETURNS TABLE(out_state text,out_offer uuid,out_pairs integer)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 SELECT a.epoch INTO ep FROM beta.authority a WHERE a.recipient=actor AND a.bot=bot_id AND a.enabled;
 IF ep IS NULL THEN RETURN; END IF;
 RETURN QUERY SELECT CASE
     WHEN d.review IS NOT NULL AND s.review IS NOT NULL THEN 'superseded'
     WHEN d.review IS NOT NULL THEN d.decision
     WHEN x.review IS NOT NULL THEN 'dismissed'
     WHEN r.conflict_start<=clock_timestamp() THEN 'lapsed'
     WHEN o.id IS NOT NULL THEN 'offered'
     ELSE 'withheld' END,
   coalesce(d.offer,o.id),coalesce(f.pair_count,o.pair_count)
 FROM beta.occurrence_review r
 LEFT JOIN beta.occurrence_decision d ON d.review=r.id
 LEFT JOIN beta.occurrence_supersession s ON s.review=r.id
 LEFT JOIN beta.occurrence_dismissal x ON x.review=r.id
 LEFT JOIN beta.occurrence_offer o ON o.review=r.id AND o.state='offered'
 LEFT JOIN beta.occurrence_offer f ON f.id=d.offer
 WHERE r.id=review_arg AND r.epoch=ep;
END $$;

CREATE OR REPLACE FUNCTION beta.lunar_conflict_unresolved(rule_arg uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT EXISTS(SELECT 1 FROM beta.lunar_generic_occurrence m WHERE m.rule=rule_arg AND m.disposition='conflict'
   AND NOT EXISTS(SELECT 1 FROM beta.occurrence_decision d JOIN beta.occurrence_review r ON r.id=d.review
     WHERE r.rule=rule_arg AND r.path='paired'
       AND r.candidates @> jsonb_build_array(jsonb_build_object('identity',m.identity)))
   AND NOT beta.lunar_marker_released(rule_arg,m.identity))
$$;

CREATE OR REPLACE FUNCTION beta.paired_lunar_candidates(p beta.proposal,automatic boolean,
 common_start date,common_end date,horizon date,cutoff timestamptz)
RETURNS SETOF beta.lunar_forecast
LANGUAGE sql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
 SELECT a.* FROM beta.lunar_rule_member m
      JOIN beta.lunar_forecast a ON a.profile=m.profile
     WHERE m.rule=p.id AND a.selected_day>=greatest(common_start,p.starts)
       AND a.selected_day<common_end AND a.selected_day<=horizon
       AND (automatic OR a.identity=m.first_identity)
       AND (a.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata'>cutoff
       AND NOT EXISTS(SELECT FROM beta.lunar_generic_occurrence o WHERE o.rule=p.id AND o.identity=a.identity
                      AND NOT (o.disposition='conflict' AND beta.lunar_marker_released(p.id,o.identity)))
       AND NOT EXISTS(SELECT FROM beta.occurrence occ WHERE occ.rule=p.id
                      AND occ.starts=(a.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata')
     ORDER BY a.selected_day,a.profile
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
     IF NOT EXISTS(SELECT FROM beta.lunar_generic_occurrence g WHERE g.rule=p.id AND g.identity=f.identity) THEN
       INSERT INTO beta.lunar_generic_occurrence VALUES(p.id,f.profile,f.identity,occurrence_id,'materialized');
     END IF;
   END LOOP;
 EXCEPTION WHEN unique_violation OR exclusion_violation THEN
   GET STACKED DIAGNOSTICS violated=CONSTRAINT_NAME;
   IF NOT rolling OR violated NOT IN ('beta_active_start','beta_active_duration') THEN RAISE; END IF;
   INSERT INTO beta.projection_conflict VALUES(p.id,candidate,p.revision)
     ON CONFLICT(rule,starts) DO UPDATE SET revision=excluded.revision;
   IF NOT EXISTS(SELECT FROM beta.lunar_generic_occurrence g WHERE g.rule=p.id AND g.identity=f.identity) THEN
     INSERT INTO beta.lunar_generic_occurrence VALUES(p.id,f.profile,f.identity,NULL,'conflict');
   END IF;
 END;
 IF NOT rolling AND EXISTS(SELECT FROM beta.lunar_rule_member m WHERE m.rule=p.id
     AND NOT EXISTS(SELECT FROM beta.lunar_generic_occurrence o WHERE o.rule=p.id
       AND (o.profile,o.identity)=(m.profile,m.first_identity) AND o.occurrence IS NOT NULL)) THEN
   RAISE EXCEPTION 'lunar member preview expired' USING ERRCODE='P2001';
 END IF;
END $$;

CREATE OR REPLACE FUNCTION beta.capture_occurrence_review() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE rule_row beta.proposal; review_path text; batch jsonb; cutoff timestamptz:=clock_timestamp();
BEGIN
 IF NEW.starts<=cutoff THEN RETURN NULL; END IF;
 SELECT p.* INTO rule_row FROM beta.proposal p JOIN beta.authority a ON a.epoch=p.epoch
 WHERE p.id=NEW.rule AND p.revision=NEW.revision AND p.state='active' AND a.enabled;
 IF NOT FOUND THEN RETURN NULL; END IF;

 WITH planned AS MATERIALIZED (
   SELECT x.path,x.member_profile,x.identity,(x.plan).cand_starts AS starts
   FROM beta.recurring_occurrence_plan(rule_row.id,cutoff) x
 ), conflicted AS (
   SELECT p.path FROM planned p WHERE p.starts=NEW.starts
 )
 SELECT c.path,jsonb_agg(jsonb_build_object(
   'profile',p.member_profile,'identity',p.identity,'start',
   to_char(p.starts AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US"Z"'))
   ORDER BY p.starts,p.member_profile,p.identity)
 INTO review_path,batch
 FROM (SELECT DISTINCT path FROM conflicted) c JOIN planned p ON p.path=c.path
 WHERE c.path='paired' OR p.starts=NEW.starts
 GROUP BY c.path;

 IF review_path IS NOT NULL THEN
   INSERT INTO beta.occurrence_review(epoch,rule,rule_revision,path,conflict_start,candidates,round)
   VALUES(rule_row.epoch,rule_row.id,rule_row.revision,review_path,NEW.starts,batch,
     1+(SELECT count(*) FROM beta.occurrence_review r JOIN beta.occurrence_dismissal x ON x.review=r.id
        WHERE r.rule=rule_row.id AND r.rule_revision=rule_row.revision AND r.conflict_start=NEW.starts))
   ON CONFLICT(rule,rule_revision,conflict_start,round) DO NOTHING;
 END IF;
 RETURN NULL;
END $$;

CREATE OR REPLACE FUNCTION beta.reserve_occurrence_review_notice(actor bigint,bot_id bigint)
RETURNS TABLE(review_id uuid,notice_ticket uuid,title text,conflict_start timestamptz,candidate_count integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 RETURN QUERY WITH selected AS (
   SELECT r.id,r.rule,r.conflict_start,jsonb_array_length(r.candidates) AS count,p.title
   FROM beta.occurrence_review r JOIN beta.proposal p ON p.id=r.rule
   JOIN beta.projection_conflict c ON (c.rule,c.starts,c.revision)=(r.rule,r.conflict_start,r.rule_revision)
   WHERE r.epoch=ep AND p.epoch=ep AND p.state='active' AND p.revision=r.rule_revision
     AND r.conflict_start>clock_timestamp()
     AND NOT EXISTS(SELECT FROM beta.occurrence_review_notice old WHERE (old.rule,old.conflict_start)=(r.rule,r.conflict_start)
                    AND NOT EXISTS(SELECT FROM beta.occurrence_dismissal x WHERE x.review=old.review))
     AND NOT EXISTS(SELECT FROM beta.occurrence_dismissal x WHERE x.review=r.id)
   ORDER BY r.conflict_start,r.id LIMIT 1
 ), reserved AS (
   INSERT INTO beta.occurrence_review_notice(review,rule,conflict_start,chat)
   SELECT s.id,s.rule,s.conflict_start,actor FROM selected s
   ON CONFLICT DO NOTHING RETURNING review,ticket
 )
 SELECT n.review,n.ticket,s.title,s.conflict_start,s.count FROM reserved n JOIN selected s ON s.id=n.review;
END $$;

-- Binding the gateway attests BEFORE the dismissal. READ-ONLY. P0002 for an unknown or foreign review.
CREATE FUNCTION beta.journal_occurrence_dismissal_binding(actor bigint,bot_id bigint,review_arg uuid,origin_arg bigint,
 request_arg bigint) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; rv beta.occurrence_review;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 IF request_arg IS NULL OR request_arg<=0 THEN RAISE EXCEPTION 'unsupported dismissal request' USING ERRCODE='P2113'; END IF;
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO STRICT rv FROM beta.occurrence_review x WHERE x.id=review_arg AND x.epoch=ep;
 IF NOT beta.occurrence_dismissal_origin_ok(rv,actor,origin_arg)
 THEN RAISE EXCEPTION 'dismissal origin mismatch' USING ERRCODE='42501'; END IF;
 RETURN beta.occurrence_dismissal_binding_for(rv,actor,bot_id,origin_arg,request_arg);
END $$;

-- THE dismissal. Every non-raising path writes exactly one journal marker:
--   dismissed  paired review, snapshot not decidable (no_conflict | candidate_unavailable): terminal dismissal written.
--   refused    still decidable, not paired, or the rule changed: nothing written but the marker.
--   duplicate  the review is already decided or dismissed: marker only.
CREATE FUNCTION beta.journal_dismiss_occurrence(op uuid,actor bigint,bot_id bigint,review_arg uuid,origin_arg bigint,
 request_arg bigint) RETURNS TABLE(out_status text,out_review uuid,out_reason text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; rv beta.occurrence_review; r beta.proposal; snap record; verdict text; why text;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 IF current_setting('transaction_isolation')<>'read committed' THEN
   RAISE EXCEPTION 'occurrence dismissal requires READ COMMITTED' USING ERRCODE='25000'; END IF;
 IF request_arg IS NULL OR request_arg<=0 THEN RAISE EXCEPTION 'unsupported dismissal request' USING ERRCODE='P2113'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO rv FROM beta.occurrence_review x WHERE x.id=review_arg AND x.epoch=ep;
 IF NOT FOUND THEN RAISE EXCEPTION 'occurrence review unavailable' USING ERRCODE='42501'; END IF;
 SELECT * INTO STRICT r FROM beta.proposal x WHERE x.id=rv.rule FOR UPDATE;
 IF NOT beta.occurrence_dismissal_origin_ok(rv,actor,origin_arg)
 THEN RAISE EXCEPTION 'dismissal origin mismatch' USING ERRCODE='42501'; END IF;
 PERFORM beta.require_journal_intent(op,'occurrence_dismissal',
   beta.occurrence_dismissal_binding_for(rv,actor,bot_id,origin_arg,request_arg));

 IF EXISTS(SELECT 1 FROM beta.occurrence_decision d WHERE d.review=rv.id) THEN verdict:='duplicate'; why:='decided';
 ELSIF EXISTS(SELECT 1 FROM beta.occurrence_dismissal x WHERE x.review=rv.id) THEN verdict:='duplicate'; why:='dismissed';
 ELSIF rv.path<>'paired' THEN verdict:='refused'; why:='path_not_enabled';
 ELSE
   SELECT * INTO snap FROM beta.occurrence_review_snapshot(rv);
   IF snap.qualified THEN verdict:='refused'; why:='decidable';
   ELSIF snap.reason NOT IN ('no_conflict','candidate_unavailable') THEN verdict:='refused'; why:=snap.reason;
   ELSE
     INSERT INTO beta.occurrence_dismissal(review,operation,chat,bot,origin,reason)
     VALUES(rv.id,op,actor,bot_id,origin_arg,snap.reason);
     UPDATE beta.occurrence_offer x SET state='cancelled' WHERE x.review=rv.id AND x.state='offered';
     DELETE FROM beta.projection_conflict c WHERE c.rule=rv.rule AND c.starts=rv.conflict_start;
     verdict:='dismissed'; why:=snap.reason;
   END IF;
 END IF;
 INSERT INTO beta.journal_operation VALUES(op,verdict);
 RETURN QUERY SELECT verdict,rv.id,why;
END $$;

-- Still held (B2.1): an undecided, undismissed paired review that is the latest review of its rule while the rule is halted.
CREATE FUNCTION beta.occurrence_review_held(rv beta.occurrence_review) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT rv.path='paired'
   AND NOT EXISTS(SELECT 1 FROM beta.occurrence_decision d WHERE d.review=rv.id)
   AND NOT EXISTS(SELECT 1 FROM beta.occurrence_dismissal x WHERE x.review=rv.id)
   AND NOT EXISTS(SELECT 1 FROM beta.occurrence_review later WHERE later.rule=rv.rule AND later.id<>rv.id
     AND (later.created_at,later.round,later.id)>(rv.created_at,rv.round,rv.id))
   AND beta.lunar_conflict_unresolved(rv.rule)
$$;

-- Owner-requested dismissal prompt (B2.1). Reserves ONE prompt for the oldest still-held review of this owner whose live
-- snapshot is no longer decidable, independent of notices, offers, the projection_conflict row and the conflict start. A
-- decidable held review is NOT prompted (it is decided through its offer). Returns no row when nothing is dismissible.
-- The dismissal itself rechecks every condition under the writer lock.
CREATE FUNCTION beta.reserve_occurrence_dismissal_prompt(actor bigint,bot_id bigint)
RETURNS TABLE(review_id uuid,prompt_ticket uuid,title text,conflict_start timestamptz,candidate_count integer,reason text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; rv beta.occurrence_review; snap record; t uuid; ttl text;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 IF current_setting('transaction_isolation')<>'read committed' THEN
   RAISE EXCEPTION 'dismissal prompt requires READ COMMITTED' USING ERRCODE='25000'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 FOR rv IN SELECT r.* FROM beta.occurrence_review r JOIN beta.proposal p ON p.id=r.rule
   WHERE r.epoch=ep AND p.epoch=ep AND r.path='paired' ORDER BY r.created_at,r.round,r.id LOOP
   SELECT x.title INTO ttl FROM beta.proposal x WHERE x.id=rv.rule FOR UPDATE;
   CONTINUE WHEN NOT beta.occurrence_review_held(rv);
   SELECT * INTO snap FROM beta.occurrence_review_snapshot(rv);
   CONTINUE WHEN snap.qualified OR snap.reason NOT IN ('no_conflict','candidate_unavailable');
   INSERT INTO beta.occurrence_dismissal_prompt(review,chat) VALUES(rv.id,actor) RETURNING ticket INTO t;
   RETURN QUERY SELECT rv.id,t,ttl,rv.conflict_start,jsonb_array_length(rv.candidates),snap.reason::text;
   RETURN;
 END LOOP;
END $$;

-- Acknowledge the delivered prompt (the message becomes a valid dismissal origin). False when not this owner's open ticket.
CREATE FUNCTION beta.finish_occurrence_dismissal_prompt(actor bigint,bot_id bigint,ticket_arg uuid,message_arg bigint)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 IF message_arg IS NULL OR message_arg<=0 THEN RETURN false; END IF;
 UPDATE beta.occurrence_dismissal_prompt q SET message=message_arg FROM beta.occurrence_review r
 WHERE q.ticket=ticket_arg AND q.review=r.id AND q.chat=actor AND r.epoch=ep AND q.message IS NULL;
 RETURN FOUND;
END $$;

-- Read-only: every message of this owner that is a valid dismissal origin for the review (notice, offer, prompt).
CREATE FUNCTION beta.occurrence_dismissal_origins(actor bigint,bot_id bigint,review_arg uuid) RETURNS SETOF bigint
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT m FROM beta.occurrence_review r JOIN beta.authority a ON a.epoch=r.epoch AND a.recipient=actor AND a.bot=bot_id
   AND a.enabled AND beta.owned('personal_gateway')
 CROSS JOIN LATERAL (
   SELECT n.message FROM beta.occurrence_review_notice n WHERE n.review=r.id AND n.chat=actor AND n.message IS NOT NULL
   UNION SELECT o.origin FROM beta.occurrence_offer o WHERE o.review=r.id AND o.chat=actor AND o.origin IS NOT NULL
   UNION SELECT q.message FROM beta.occurrence_dismissal_prompt q WHERE q.review=r.id AND q.chat=actor AND q.message IS NOT NULL
 ) s(m)
 WHERE r.id=review_arg
$$;

-- RECOVERY of ONE orphaned occurrence_dismissal intent of the CURRENT epoch and this owner. Never dismisses: an existing marker
-- is returned unchanged; otherwise the intent is closed with marker 'orphaned' and the owner may dismiss again.
CREATE FUNCTION beta.recover_occurrence_dismissal(op uuid,actor bigint,bot_id bigint)
RETURNS TABLE(out_status text,out_review uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; j beta.journal_intent; rv beta.occurrence_review; m beta.journal_operation; b jsonb;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO j FROM beta.journal_intent x WHERE x.operation=op AND x.event='occurrence_dismissal';
 IF NOT FOUND OR j.epoch<>ep THEN RAISE EXCEPTION 'dismissal intent unavailable' USING ERRCODE='42501'; END IF;
 b:=CASE WHEN j.binding_text IS JSON OBJECT THEN j.binding_text::jsonb END;
 SELECT * INTO rv FROM beta.occurrence_review x WHERE x.id::text=b->'object'->>'review_id' AND x.epoch=ep;
 IF NOT FOUND OR b->'object'->>'rule_id' IS DISTINCT FROM rv.rule::text
    OR b->'object'->>'rule_revision' IS DISTINCT FROM rv.rule_revision::text
    OR b->'object'->>'decision' IS DISTINCT FROM 'dismiss'
    OR b->'object'->>'candidates_sha256' IS DISTINCT FROM encode(sha256(convert_to(rv.candidates::text,'UTF8')),'hex')
 THEN RAISE EXCEPTION 'dismissal intent differs from the review' USING ERRCODE='P2110'; END IF;
 PERFORM 1 FROM beta.proposal x WHERE x.id=rv.rule FOR UPDATE;
 SELECT * INTO m FROM beta.journal_operation x WHERE x.operation=op;
 IF FOUND THEN RETURN QUERY SELECT m.outcome,rv.id; RETURN; END IF;
 INSERT INTO beta.journal_operation VALUES(op,'orphaned');
 RETURN QUERY SELECT 'orphaned'::text,rv.id;
END $$;

-- Read-only scope of one offer for the decision message: the review path and EVERY start the decision covers.
CREATE FUNCTION beta.occurrence_offer_scope(actor bigint,bot_id bigint,offer_arg uuid)
RETURNS TABLE(path text,starts timestamptz)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 SELECT a.epoch INTO ep FROM beta.authority a WHERE a.recipient=actor AND a.bot=bot_id AND a.enabled;
 IF ep IS NULL THEN RETURN; END IF;
 RETURN QUERY SELECT r.path,(c.e->>'start')::timestamptz
 FROM beta.occurrence_offer o JOIN beta.occurrence_review r ON r.id=o.review
 CROSS JOIN LATERAL jsonb_array_elements(r.candidates) c(e)
 WHERE o.id=offer_arg AND o.epoch=ep AND o.chat=actor AND o.bot=bot_id AND r.epoch=ep
 ORDER BY 2;
END $$;

-- ARCHIVE VALIDATION of dismissal evidence. Read-only. Same receipt formula as beta.occurrence_dismissal_receipt.
CREATE FUNCTION e0035_restore.dismissal_receipt_of(review uuid,epoch uuid,rule uuid,rule_revision integer,round integer,
 conflict_start timestamptz,chat bigint,bot bigint,origin bigint,candidates jsonb) RETURNS text
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT encode(sha256(convert_to(concat_ws(':','occurrence-dismissal-v1',review,epoch,rule,rule_revision,round,
   (extract(epoch FROM conflict_start)*1000000)::bigint,chat,bot,origin,
   encode(sha256(convert_to(candidates::text,'UTF8')),'hex')),'UTF8')),'hex')
$$;

-- A completed dismissal marker requires a valid intent and a complete row for its bound review.
CREATE FUNCTION e0035_restore.dismissal_violations(arch name)
RETURNS TABLE(kind text,reason text,occurrence_a bigint,occurrence_b bigint,offer uuid)
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF arch IS NULL OR to_regnamespace(quote_ident(arch)) IS NULL THEN
   RAISE EXCEPTION 'archive schema is absent' USING ERRCODE='3F000'; END IF;
 IF NOT e0034_restore.has_rel(arch,'occurrence_dismissal') OR NOT e0034_restore.has_rel(arch,'occurrence_review') THEN
   RETURN QUERY EXECUTE replace($q$
     SELECT 'occurrence_dismissal'::text,'evidence_missing'::text,NULL::bigint,NULL::bigint,NULL::uuid
     WHERE EXISTS(SELECT 1 FROM @S@.journal_intent j WHERE j.event='occurrence_dismissal')
        OR EXISTS(SELECT 1 FROM @S@.journal_operation m WHERE m.outcome='dismissed')$q$,'@S@',quote_ident(arch));
   RETURN;
 END IF;
 RETURN QUERY EXECUTE replace($q$
 WITH jb AS (SELECT j.operation,j.epoch,CASE WHEN j.binding_text IS JSON OBJECT THEN j.binding_text::jsonb END AS b
             FROM @S@.journal_intent j WHERE j.event='occurrence_dismissal'),
 mk AS (SELECT m.operation,m.outcome FROM @S@.journal_operation m),
 dismissed AS (SELECT m.operation,r.id AS review FROM mk m
               LEFT JOIN jb ON jb.operation=m.operation
               LEFT JOIN @S@.occurrence_review r ON r.id::text=jb.b->'object'->>'review_id' AND r.epoch=jb.epoch
               WHERE m.outcome='dismissed'),
 dismissals AS (SELECT x.*,(x.review IS NOT NULL AND x.operation IS NOT NULL AND x.chat IS NOT NULL
                  AND x.bot IS NOT NULL AND x.origin IS NOT NULL AND x.dismissed_at IS NOT NULL
                  AND x.reason IS NOT NULL AND x.reason IN ('no_conflict','candidate_unavailable')) AS complete
                FROM @S@.occurrence_dismissal x)
 SELECT 'occurrence_dismissal'::text,'intent_unresolved'::text,NULL::bigint,NULL::bigint,NULL::uuid
   FROM jb WHERE NOT EXISTS(SELECT 1 FROM mk WHERE mk.operation=jb.operation)
 UNION ALL
 SELECT 'occurrence_dismissal','dismissal_unjournaled',NULL::bigint,NULL::bigint,NULL::uuid
   FROM @S@.occurrence_dismissal x JOIN @S@.occurrence_review r ON r.id=x.review
   WHERE NOT EXISTS(SELECT 1 FROM jb JOIN mk ON mk.operation=jb.operation
     WHERE jb.operation=x.operation AND jb.epoch=r.epoch AND mk.outcome='dismissed'
       AND jb.b->'object'->>'review_id'=x.review::text AND jb.b->'object'->>'rule_id'=r.rule::text
       AND jb.b->'object'->>'rule_revision'=r.rule_revision::text AND jb.b->'object'->>'decision'='dismiss'
       AND jb.b->'object'->>'candidates_sha256'=encode(sha256(convert_to(r.candidates::text,'UTF8')),'hex'))
 UNION ALL
 SELECT 'occurrence_dismissal','receipt_mismatch',NULL::bigint,NULL::bigint,NULL::uuid
   FROM @S@.occurrence_dismissal x JOIN @S@.occurrence_review r ON r.id=x.review JOIN jb ON jb.operation=x.operation
   WHERE jb.b->'evidence'->>'receipt_sha256' IS DISTINCT FROM e0035_restore.dismissal_receipt_of(r.id,r.epoch,r.rule,
     r.rule_revision,r.round,r.conflict_start,x.chat,x.bot,x.origin,r.candidates)
 UNION ALL
 SELECT 'occurrence_dismissal','dismissal_intent_invalid',NULL::bigint,NULL::bigint,NULL::uuid
   FROM dismissed d WHERE d.review IS NULL
 UNION ALL
 SELECT 'occurrence_dismissal','dismissal_missing',NULL::bigint,NULL::bigint,NULL::uuid
   FROM dismissed d WHERE NOT EXISTS(SELECT 1 FROM dismissals x
     WHERE x.operation=d.operation AND x.review=d.review AND x.complete)
 UNION ALL
 SELECT 'occurrence_dismissal','dismissal_incomplete',NULL::bigint,NULL::bigint,NULL::uuid
   FROM dismissals x WHERE NOT x.complete
 UNION ALL
 SELECT 'occurrence_dismissal','dismissed_and_decided',NULL::bigint,NULL::bigint,NULL::uuid
   FROM @S@.occurrence_dismissal x JOIN @S@.occurrence_decision d ON d.review=x.review
 UNION ALL
 SELECT 'occurrence_dismissal','dismissed_review_not_paired',NULL::bigint,NULL::bigint,NULL::uuid
   FROM @S@.occurrence_dismissal x JOIN @S@.occurrence_review r ON r.id=x.review WHERE r.path<>'paired'$q$,
   '@S@',quote_ident(arch));
END $$;

-- The single choke point every validation run and the activation guard call now also sees dismissal evidence.
CREATE OR REPLACE FUNCTION e0034_restore.violations(arch name)
RETURNS TABLE(kind text,reason text,occurrence_a bigint,occurrence_b bigint,offer uuid)
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 RETURN QUERY SELECT s.kind,s.reason,s.occurrence_a,s.occurrence_b,s.offer FROM e0034_restore.violations_stage1(arch) s;
 RETURN QUERY SELECT t.kind,t.reason,t.occurrence_a,t.occurrence_b,t.offer FROM e0035_restore.occurrence_violations(arch) t;
 RETURN QUERY SELECT u.kind,u.reason,u.occurrence_a,u.occurrence_b,u.offer FROM e0035_restore.dismissal_violations(arch) u;
END $$;

REVOKE ALL ON FUNCTION
 beta.occurrence_dismissal_receipt(beta.occurrence_review,bigint,bigint,bigint),
 beta.occurrence_dismissal_binding_for(beta.occurrence_review,bigint,bigint,bigint,bigint),
 beta.occurrence_dismissal_origin_ok(beta.occurrence_review,bigint,bigint),
 beta.lunar_marker_released(uuid,jsonb),
 beta.journal_occurrence_dismissal_binding(bigint,bigint,uuid,bigint,bigint),
 beta.journal_dismiss_occurrence(uuid,bigint,bigint,uuid,bigint,bigint),
 beta.recover_occurrence_dismissal(uuid,bigint,bigint),
 beta.occurrence_offer_scope(bigint,bigint,uuid),
 beta.occurrence_review_held(beta.occurrence_review),
 beta.reserve_occurrence_dismissal_prompt(bigint,bigint),
 beta.finish_occurrence_dismissal_prompt(bigint,bigint,uuid,bigint),
 beta.occurrence_dismissal_origins(bigint,bigint,uuid),
 e0035_restore.dismissal_receipt_of(uuid,uuid,uuid,integer,integer,timestamptz,bigint,bigint,bigint,jsonb),
 e0035_restore.dismissal_violations(name), e0034_restore.violations(name)
 FROM PUBLIC;
GRANT EXECUTE ON FUNCTION
 beta.journal_occurrence_dismissal_binding(bigint,bigint,uuid,bigint,bigint),
 beta.journal_dismiss_occurrence(uuid,bigint,bigint,uuid,bigint,bigint),
 beta.recover_occurrence_dismissal(uuid,bigint,bigint),
 beta.occurrence_offer_scope(bigint,bigint,uuid),
 beta.reserve_occurrence_dismissal_prompt(bigint,bigint),
 beta.finish_occurrence_dismissal_prompt(bigint,bigint,uuid,bigint),
 beta.occurrence_dismissal_origins(bigint,bigint,uuid) TO personal_gateway;
COMMIT;
