-- EXPERIMENTAL e0035_03. NOT EXECUTED. No PostgreSQL parser has run on this file.
-- Receipt-bound, journaled approve/skip of ONE withheld occurrence review. Apply after e0035_00..02 on a disposable candidate.
--
-- Reuses (never replaces): the Stage 1 authenticated journal (beta.journal_intent, require_journal_intent, journal_operation),
-- the offer/pair guard (beta.override_offer/override_pair, beta.override_guard e0034_05), beta.plan_occurrence_starts and
-- beta.override_pairs_of for the candidate and partner set, and the Stage 1 digest formulas in e0034_restore.
-- Adds: dedicated journal event `occurrence_review`; beta.occurrence_offer (the PREVIEW RECEIPT: exact candidate digest, partner-set
-- digest, conflict-set digest, owner chat, bot, origin message, epoch, rule revision); beta.occurrence_offer_pair (frozen partner set);
-- beta.occurrence_decision (terminal, one per review); the decision, replay and binding functions.
--
-- Journal shape (authority_journal.py event occurrence_review, role gateway):
--   object   {review_id,rule_id,rule_revision,decision accept_override|skip,offer_id,digest_sha256,digest_version=1}
--   evidence {request_id,receipt_sha256 = beta.occurrence_receipt(offer)}
--   dedupe   ("offer",offer_id) and ("request",request_id). A stale or expired attempt burns only its own offer and request; the
--            review stays open for a fresh offer. The terminal decision is enforced by the PK on beta.occurrence_decision(review).
-- Outcomes written to beta.journal_operation: approved | skipped | stale | expired | duplicate (| orphaned, e0035_04).
-- LOCK ORDER for every mutating function: owned() and READ COMMITTED check, pg_advisory_xact_lock(18890421), proposal FOR UPDATE,
-- offer FOR UPDATE, then writes (bridge offer/pairs, materialize_candidate -> override_guard). Read-only functions take no lock.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR to_regclass('beta.occurrence_review_notice') IS NULL
    OR to_regprocedure('beta.override_guard()') IS NULL
    OR to_regprocedure('beta.override_pairs_of(beta.proposal,beta.civil_plan_row[])') IS NULL
    OR to_regprocedure('e0034_restore.offer_digest(text,text,text)') IS NULL
    OR to_regprocedure('beta.plan_occurrence_starts(beta.proposal,timestamptz[],uuid,timestamptz)') IS NULL
 THEN RAISE EXCEPTION 'unified e0035_00..02 and Stage 1 e0034 candidate required'; END IF;
 IF to_regclass('beta.occurrence_offer') IS NOT NULL THEN RAISE EXCEPTION 'e0035_03 already applied'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

-- Journal event. The unnamed 0020 CHECK is located by content, never by an assumed name.
DO $$ DECLARE c name; BEGIN
 SELECT conname INTO STRICT c FROM pg_constraint
 WHERE conrelid='beta.journal_intent'::regclass AND contype='c' AND pg_get_constraintdef(oid) LIKE '%preference_change%';
 EXECUTE format('ALTER TABLE beta.journal_intent DROP CONSTRAINT %I',c);
END $$;
ALTER TABLE beta.journal_intent ADD CONSTRAINT journal_intent_event_check CHECK(event IN
 ('grant_authorization','profile_publication','profile_withdrawal','approval_consumption','preference_change','occurrence_review'));

CREATE TABLE beta.occurrence_offer (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 review uuid NOT NULL REFERENCES beta.occurrence_review(id),
 epoch uuid NOT NULL,
 rule uuid NOT NULL REFERENCES beta.proposal,
 rule_revision integer NOT NULL CHECK(rule_revision>0),
 conflict_start timestamptz NOT NULL CHECK(isfinite(conflict_start)),
 chat bigint NOT NULL CHECK(chat>0),
 bot bigint NOT NULL CHECK(bot>0),
 candidate_digest text NOT NULL CHECK(candidate_digest~'^[0-9a-f]{64}$'),
 plan_digest text NOT NULL CHECK(plan_digest~'^[0-9a-f]{64}$'),
 pair_set_digest text NOT NULL CHECK(pair_set_digest~'^[0-9a-f]{64}$'),
 digest text NOT NULL CHECK(digest~'^[0-9a-f]{64}$'),
 pair_count integer NOT NULL CHECK(pair_count BETWEEN 1 AND 50),
 created timestamptz NOT NULL DEFAULT clock_timestamp(),
 expires timestamptz NOT NULL,
 origin bigint CHECK(origin>0),
 state text NOT NULL DEFAULT 'offered' CHECK(state IN ('offered','approved','skipped','stale','expired','cancelled')),
 operation uuid UNIQUE REFERENCES beta.journal_intent(operation),
 FOREIGN KEY(review,rule,conflict_start) REFERENCES beta.occurrence_review(id,rule,conflict_start),
 CHECK(state NOT IN ('approved','skipped') OR (operation IS NOT NULL AND origin IS NOT NULL))
);
CREATE UNIQUE INDEX occurrence_offer_one_open ON beta.occurrence_offer(review) WHERE state='offered';
CREATE UNIQUE INDEX occurrence_offer_origin ON beta.occurrence_offer(chat,origin) WHERE origin IS NOT NULL;

-- Only offered -> terminal, and origin may be set once while offered (the send acknowledgement). Frozen columns never change.
CREATE FUNCTION beta.occurrence_offer_transition() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF OLD.state<>'offered'
 OR ROW(NEW.id,NEW.review,NEW.epoch,NEW.rule,NEW.rule_revision,NEW.conflict_start,NEW.chat,NEW.bot,NEW.candidate_digest,
        NEW.plan_digest,NEW.pair_set_digest,NEW.digest,NEW.pair_count,NEW.created,NEW.expires)
    IS DISTINCT FROM
    ROW(OLD.id,OLD.review,OLD.epoch,OLD.rule,OLD.rule_revision,OLD.conflict_start,OLD.chat,OLD.bot,OLD.candidate_digest,
        OLD.plan_digest,OLD.pair_set_digest,OLD.digest,OLD.pair_count,OLD.created,OLD.expires)
 OR (OLD.origin IS NOT NULL AND NEW.origin IS DISTINCT FROM OLD.origin)
 THEN RAISE EXCEPTION 'immutable occurrence offer' USING ERRCODE='23000'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER occurrence_offer_transition BEFORE UPDATE ON beta.occurrence_offer
 FOR EACH ROW EXECUTE FUNCTION beta.occurrence_offer_transition();
CREATE TRIGGER occurrence_offer_no_delete BEFORE DELETE OR TRUNCATE ON beta.occurrence_offer
 FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();

-- The exact partner set disclosed with the offer (same columns as beta.override_pair minus the guard-filled identity).
CREATE TABLE beta.occurrence_offer_pair (
 offer uuid NOT NULL REFERENCES beta.occurrence_offer,
 ord integer NOT NULL CHECK(ord BETWEEN 1 AND 50),
 new_starts timestamptz NOT NULL,
 new_ends timestamptz,
 new_duration_minutes integer,
 new_offsets integer[] NOT NULL,
 partner_occurrence bigint NOT NULL REFERENCES beta.occurrence,
 partner_generation integer NOT NULL,
 partner_rule uuid NOT NULL REFERENCES beta.proposal,
 partner_revision integer NOT NULL,
 partner_title_sha text NOT NULL CHECK(partner_title_sha~'^[0-9a-f]{64}$'),
 partner_starts timestamptz NOT NULL,
 partner_ends timestamptz,
 partner_duration_minutes integer,
 partner_offsets integer[] NOT NULL,
 PRIMARY KEY(offer,ord),
 UNIQUE(offer,new_starts,partner_occurrence)
);
CREATE TRIGGER occurrence_offer_pair_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON beta.occurrence_offer_pair
 FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();

-- Terminal owner decision, one per review. A skipped review is the durable record later projection must honour (e0035_04).
CREATE TABLE beta.occurrence_decision (
 review uuid PRIMARY KEY REFERENCES beta.occurrence_review(id),
 offer uuid NOT NULL UNIQUE REFERENCES beta.occurrence_offer(id),
 decision text NOT NULL CHECK(decision IN ('approved','skipped')),
 operation uuid NOT NULL UNIQUE REFERENCES beta.journal_intent(operation),
 decided_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE beta.occurrence_decision_row (
 review uuid NOT NULL REFERENCES beta.occurrence_decision(review),
 occurrence bigint NOT NULL UNIQUE REFERENCES beta.occurrence(id),
 PRIMARY KEY(review,occurrence)
);
-- Why a decision was refused (stale or expired). Insert-only evidence beside the journal marker; it never authorizes anything.
CREATE TABLE beta.occurrence_refusal (
 operation uuid PRIMARY KEY REFERENCES beta.journal_intent(operation),
 offer uuid NOT NULL REFERENCES beta.occurrence_offer(id),
 reason text NOT NULL CHECK(reason IN ('offer_expired','revision_changed','rule_inactive','rule_changed','decided',
   'candidate_unavailable','no_conflict','candidate_changed','conflict_set_changed','plan_changed','path_not_enabled'))
);
CREATE TRIGGER occurrence_refusal_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON beta.occurrence_refusal
 FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
CREATE TRIGGER occurrence_decision_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON beta.occurrence_decision
 FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
CREATE TRIGGER occurrence_decision_row_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON beta.occurrence_decision_row
 FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();

DO $$ DECLARE target text; BEGIN
 FOREACH target IN ARRAY ARRAY['beta.occurrence_offer','beta.occurrence_offer_pair','beta.occurrence_decision',
   'beta.occurrence_decision_row','beta.occurrence_refusal'] LOOP
  EXECUTE format('CREATE TRIGGER journal_sync BEFORE INSERT OR UPDATE OR DELETE ON %s
                  FOR EACH STATEMENT EXECUTE FUNCTION beta.journal_force_sync()',target);
  EXECUTE format('REVOKE ALL ON %s FROM PUBLIC',target);
  EXECUTE format('GRANT SELECT ON %s TO personal_backup',target);
 END LOOP;
END $$;

-- The preview receipt. ONE formula; dincharya/conflict_occurrence_decision.py mirrors the field order exactly.
-- Carries: offer, review, epoch, rule + revision, candidate start, owner chat, bot, origin message, exact candidate digest,
-- partner-set digest and the conflict-set digest.
CREATE FUNCTION beta.occurrence_receipt(o beta.occurrence_offer) RETURNS text
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT encode(sha256(convert_to(concat_ws(':','occurrence-v1',o.id,o.review,o.epoch,o.rule,o.rule_revision,
   (extract(epoch FROM o.conflict_start)*1000000)::bigint,o.chat,o.bot,o.origin,o.candidate_digest,o.pair_set_digest,
   o.digest),'UTF8')),'hex')
$$;

CREATE FUNCTION beta.occurrence_binding_for(o beta.occurrence_offer,decision_arg text,request_arg bigint) RETURNS jsonb
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT jsonb_build_object('object',jsonb_build_object('review_id',o.review,'rule_id',o.rule,'rule_revision',o.rule_revision,
   'decision',decision_arg,'offer_id',o.id,'digest_sha256',o.digest,'digest_version',1),
  'evidence',jsonb_build_object('request_id',request_arg,'receipt_sha256',beta.occurrence_receipt(o)))
$$;

-- Candidate starts that are STILL a valid candidate for this review, or NULL when the path is not enabled here.
-- civil/legacy only in this migration; e0035_05 replaces it with the lunar-qualified definition.
-- VOLATILE: each statement takes a fresh snapshot after the caller's advisory lock under READ COMMITTED.
CREATE FUNCTION beta.occurrence_review_candidates(rv beta.occurrence_review,p beta.proposal,cutoff timestamptz)
RETURNS timestamptz[] LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF rv.path='civil' THEN
   RETURN ARRAY(SELECT e.cand_starts FROM beta.civil_enumerate(p,NULL,cutoff) e WHERE e.cand_starts=rv.conflict_start);
 ELSIF rv.path='legacy' THEN
   RETURN ARRAY(SELECT s FROM beta.legacy_lunar_candidates(p,cutoff) s WHERE s=rv.conflict_start);
 END IF;
 RETURN NULL;
END $$;

-- The ONE snapshot of a review: recomputes the complete candidate and the complete partner set from live rows. Used to freeze
-- an offer and, under the writer lock, to revalidate before any decision is applied.
CREATE FUNCTION beta.occurrence_review_snapshot(rv beta.occurrence_review)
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

-- Reserve a preview receipt BEFORE any send. No row when the review has no live conflict or its path is not enabled.
-- Idempotent while the open offer still matches the live snapshot; otherwise the open offer is retired and a new identity made.
CREATE FUNCTION beta.reserve_occurrence_offer(actor bigint,bot_id bigint,review_arg uuid)
RETURNS TABLE(out_offer uuid,out_pairs integer,out_digest text,out_expires timestamptz,out_candidate_digest text,
 out_pair_set_digest text,out_rule uuid,out_rule_revision integer,out_epoch uuid,out_conflict_start timestamptz)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; rv beta.occurrence_review; r beta.proposal; o beta.occurrence_offer; s record; n integer; fresh uuid;
 fresh_expires timestamptz; had_open boolean;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 IF current_setting('transaction_isolation')<>'read committed' THEN
   RAISE EXCEPTION 'occurrence offer requires READ COMMITTED' USING ERRCODE='25000'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO rv FROM beta.occurrence_review x WHERE x.id=review_arg AND x.epoch=ep;
 IF NOT FOUND THEN RAISE EXCEPTION 'occurrence review unavailable' USING ERRCODE='P2105'; END IF;
 SELECT * INTO r FROM beta.proposal x WHERE x.id=rv.rule FOR UPDATE;
 IF EXISTS(SELECT 1 FROM beta.occurrence_decision d WHERE d.review=rv.id)
 THEN RAISE EXCEPTION 'occurrence review already decided' USING ERRCODE='P2112'; END IF;
 SELECT * INTO s FROM beta.occurrence_review_snapshot(rv);
 IF NOT s.qualified THEN RETURN; END IF;
 n:=cardinality(s.pairs);
 IF n>50 THEN RAISE EXCEPTION 'occurrence disclosure exceeds the reviewable limit' USING ERRCODE='P2101'; END IF;
 SELECT * INTO o FROM beta.occurrence_offer x WHERE x.review=rv.id AND x.state='offered' FOR UPDATE;
 had_open:=FOUND;
 IF had_open AND o.digest=s.digest AND o.candidate_digest=s.candidate_digest AND o.rule_revision=rv.rule_revision
    AND o.expires>clock_timestamp() THEN
   RETURN QUERY SELECT o.id,o.pair_count,o.digest,o.expires,o.candidate_digest,o.pair_set_digest,o.rule,o.rule_revision,
     o.epoch,o.conflict_start;
   RETURN;
 END IF;
 IF had_open THEN
   UPDATE beta.occurrence_offer SET state=CASE WHEN o.expires<=clock_timestamp() THEN 'expired' ELSE 'stale' END WHERE id=o.id;
 END IF;
 INSERT INTO beta.occurrence_offer(review,epoch,rule,rule_revision,conflict_start,chat,bot,candidate_digest,plan_digest,
   pair_set_digest,digest,pair_count,expires)
 VALUES(rv.id,ep,rv.rule,rv.rule_revision,rv.conflict_start,actor,bot_id,s.candidate_digest,s.plan_digest,s.pair_set_digest,
   s.digest,n,clock_timestamp()+interval '15 minutes') RETURNING id,expires INTO fresh,fresh_expires;
 INSERT INTO beta.occurrence_offer_pair(offer,ord,new_starts,new_ends,new_duration_minutes,new_offsets,partner_occurrence,
   partner_generation,partner_rule,partner_revision,partner_title_sha,partner_starts,partner_ends,partner_duration_minutes,
   partner_offsets)
 SELECT fresh,z.ord,z.new_starts,z.new_ends,z.new_duration_minutes,z.new_offsets,z.partner_occurrence,z.partner_generation,
   z.partner_rule,z.partner_revision,z.partner_title_sha,z.partner_starts,z.partner_ends,z.partner_duration_minutes,
   z.partner_offsets
 FROM unnest(s.pairs) AS z;
 RETURN QUERY SELECT fresh,n,s.digest,fresh_expires,s.candidate_digest,s.pair_set_digest,rv.rule,rv.rule_revision,ep,
   rv.conflict_start;
END $$;

-- Acknowledgement of the preview message. Sets the origin once; the receipt is only complete afterwards.
CREATE FUNCTION beta.finish_occurrence_offer(actor bigint,bot_id bigint,offer_arg uuid,origin_arg bigint) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 IF origin_arg IS NULL OR origin_arg<=0 THEN RETURN false; END IF;
 UPDATE beta.occurrence_offer o SET origin=origin_arg
  WHERE o.id=offer_arg AND o.epoch=ep AND o.chat=actor AND o.bot=bot_id AND o.state='offered' AND o.origin IS NULL
    AND o.expires>clock_timestamp();
 RETURN FOUND;
END $$;

-- Binding the gateway attests BEFORE the decision. READ-ONLY. P0002 (no row) for a terminal, unknown or foreign offer.
CREATE FUNCTION beta.journal_occurrence_binding(actor bigint,bot_id bigint,offer_arg uuid,origin_arg bigint,decision_arg text,
 request_arg bigint) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; o beta.occurrence_offer;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 IF decision_arg IS NULL OR decision_arg NOT IN ('accept_override','skip') OR request_arg IS NULL OR request_arg<=0
 THEN RAISE EXCEPTION 'unsupported occurrence decision' USING ERRCODE='P2113'; END IF;
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO STRICT o FROM beta.occurrence_offer x WHERE x.id=offer_arg AND x.epoch=ep AND x.chat=actor AND x.bot=bot_id
  AND x.origin=origin_arg AND x.state='offered';
 RETURN beta.occurrence_binding_for(o,decision_arg,request_arg);
END $$;

-- Approval materialization for the civil and legacy paths: the SAME guard as the series override. A bridge override_offer
-- (id = the occurrence offer id, digests copied) is inserted already CONSUMED in this transaction together with its pairs, so
-- beta.override_guard binds every disclosed pair to the REAL new row id and stamps the row. Lunar paths are refused here
-- (replaced in e0035_05). Raises P2103 (candidate drift) when the candidate is gone and P2117 (internal fault, never a
-- refusal) when the disclosed set was not exactly realized.
-- LOCK ORDER: advisory lock first (re-entrant); the caller already holds the proposal row.
CREATE FUNCTION beta.apply_occurrence_approval(o beta.occurrence_offer,rv beta.occurrence_review,p beta.proposal,op uuid)
RETURNS integer LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE c beta.ui_call; cand_arr timestamptz[]; s timestamptz; written integer:=0;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 IF rv.path NOT IN ('civil','legacy') THEN RAISE EXCEPTION 'occurrence path not enabled' USING ERRCODE='P2110'; END IF;
 SELECT * INTO c FROM beta.ui_call x WHERE x.proposal=p.id AND x.method='sendMessage' AND x.epoch=p.epoch;
 IF NOT FOUND THEN RAISE EXCEPTION 'occurrence rule has no preview call' USING ERRCODE='P2117'; END IF;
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
 IF (SELECT count(*) FROM beta.override_pair f WHERE f.offer=o.id AND f.new_occurrence IS NOT NULL)<>o.pair_count
 OR (SELECT count(*) FROM beta.occurrence occ WHERE occ.rule=p.id AND occ.override_offer=o.id)
    <>(SELECT count(DISTINCT f.new_starts) FROM beta.override_pair f WHERE f.offer=o.id)
 THEN RAISE EXCEPTION 'occurrence approval not realized' USING ERRCODE='P2117'; END IF;
 DELETE FROM beta.projection_conflict WHERE rule=p.id AND starts=ANY(cand_arr);
 RETURN written;
END $$;

-- Skip side effects. civil/legacy: the withheld conflict is closed; the durable skip is beta.occurrence_decision itself, which the
-- projection sources honour (e0035_04). e0035_05 replaces this with the lunar-aware definition (permanent batch markers).
CREATE FUNCTION beta.apply_occurrence_skip(rv beta.occurrence_review,p beta.proposal) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 DELETE FROM beta.projection_conflict WHERE rule=p.id AND starts=rv.conflict_start;
END $$;

-- THE decision. Revalidates the complete candidate and partner set UNDER the writer lock (P2: a changed conflict set, rule
-- revision, timing, duration or epoch yields stale/expired, never a silent apply). Every non-raising path writes exactly one
-- journal marker, so an attested intent never strands:
--   approved   exact offer and digest; occurrences + slots created once through the guard; review terminal.
--   skipped    exact offer and digest; review terminal; nothing materialized.
--   stale      the recomputed snapshot differs from what was shown: nothing written except the closed offer; review stays open.
--   expired    offer, rule revision, rule state or epoch no longer current: same no-mutation effect.
--   duplicate  the offer was already terminal under another operation: marker only.
-- Anything unexpected RAISEs and rolls back; the unresolved intent is then recovered by e0035_04 recover_occurrence_intent.
-- Only expected candidate drift is a stale refusal: P2001 (lunar qualification), P2103 (candidate or disclosed pair set changed)
-- and a violation of the two scheduling constraints beta_active_start/beta_active_duration. Any other integrity error and every
-- internal consistency fault (P2117) propagates with zero batch writes.
CREATE FUNCTION beta.journal_decide_occurrence(op uuid,actor bigint,bot_id bigint,offer_arg uuid,origin bigint,
 decision_arg text,request_arg bigint)
RETURNS TABLE(status text,review uuid,offer uuid,applied integer,reason text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; rule_id uuid; o beta.occurrence_offer; r beta.proposal; rv beta.occurrence_review; snap record;
 verdict text; done integer:=0; registered integer; why text; violated text;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 IF current_setting('transaction_isolation')<>'read committed' THEN
   RAISE EXCEPTION 'occurrence decision requires READ COMMITTED' USING ERRCODE='25000'; END IF;
 IF decision_arg IS NULL OR decision_arg NOT IN ('accept_override','skip')
 THEN RAISE EXCEPTION 'unsupported occurrence decision' USING ERRCODE='P2113'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT x.rule INTO rule_id FROM beta.occurrence_offer x WHERE x.id=offer_arg AND x.epoch=ep AND x.chat=actor AND x.bot=bot_id;
 IF NOT FOUND THEN RAISE EXCEPTION 'occurrence offer unavailable' USING ERRCODE='42501'; END IF;
 SELECT * INTO STRICT r FROM beta.proposal x WHERE x.id=rule_id FOR UPDATE;
 SELECT * INTO STRICT o FROM beta.occurrence_offer x WHERE x.id=offer_arg FOR UPDATE;
 IF origin IS NULL OR origin<=0 OR o.origin IS DISTINCT FROM origin
 THEN RAISE EXCEPTION 'occurrence origin mismatch' USING ERRCODE='42501'; END IF;
 IF request_arg IS NULL OR request_arg<=0
 THEN RAISE EXCEPTION 'unsupported occurrence request' USING ERRCODE='P2113'; END IF;
 PERFORM beta.require_journal_intent(op,'occurrence_review',beta.occurrence_binding_for(o,decision_arg,request_arg));
 SELECT * INTO STRICT rv FROM beta.occurrence_review x WHERE x.id=o.review;

 IF o.state<>'offered' THEN
   verdict:=CASE WHEN o.operation IS NOT NULL THEN 'duplicate' ELSE o.state END;
 ELSIF EXISTS(SELECT 1 FROM beta.occurrence_decision d WHERE d.review=rv.id) THEN
   verdict:='duplicate';
 ELSIF o.expires<=clock_timestamp() THEN verdict:='expired'; why:='offer_expired';
 ELSIF r.revision<>o.rule_revision THEN verdict:='expired'; why:='revision_changed';
 ELSIF r.state<>'active' OR r.epoch<>o.epoch THEN verdict:='expired'; why:='rule_inactive';
 ELSE
   -- Recompute the COMPLETE candidate and partner set under the writer lock; any difference is a fresh-review refusal.
   SELECT * INTO snap FROM beta.occurrence_review_snapshot(rv);
   IF NOT snap.qualified THEN verdict:='stale'; why:=snap.reason;
   ELSIF snap.candidate_digest<>o.candidate_digest THEN verdict:='stale'; why:='candidate_changed';
   ELSIF snap.pair_set_digest<>o.pair_set_digest THEN verdict:='stale'; why:='conflict_set_changed';
   ELSIF snap.digest<>o.digest THEN verdict:='stale'; why:='plan_changed';
   ELSIF decision_arg='skip' THEN
     INSERT INTO beta.occurrence_decision(review,offer,decision,operation) VALUES(rv.id,o.id,'skipped',op);
     PERFORM beta.apply_occurrence_skip(rv,r);
     verdict:='skipped';
   ELSE
     BEGIN
       done:=beta.apply_occurrence_approval(o,rv,r,op);
       INSERT INTO beta.occurrence_decision(review,offer,decision,operation) VALUES(rv.id,o.id,'approved',op);
       INSERT INTO beta.occurrence_decision_row(review,occurrence)
       SELECT rv.id,occ.id FROM beta.occurrence occ
       JOIN jsonb_array_elements(rv.candidates) c(item) ON occ.starts=(c.item->>'start')::timestamptz
       WHERE occ.rule=r.id AND occ.enabled;
       GET DIAGNOSTICS registered=ROW_COUNT;
       IF registered<>done THEN RAISE EXCEPTION 'incomplete reviewed occurrence result' USING ERRCODE='P2117'; END IF;
       verdict:='approved';
     EXCEPTION
       WHEN SQLSTATE 'P2001' THEN
         verdict:='stale'; why:='candidate_changed'; done:=0;
       WHEN SQLSTATE 'P2103' THEN
         verdict:='stale'; why:='conflict_set_changed'; done:=0;
       WHEN unique_violation OR exclusion_violation THEN
         GET STACKED DIAGNOSTICS violated=CONSTRAINT_NAME;
         IF violated IS NULL OR violated NOT IN ('beta_active_start','beta_active_duration') THEN RAISE; END IF;
         verdict:='stale'; why:='conflict_set_changed'; done:=0;
     END;
   END IF;
 END IF;

 IF o.state='offered' THEN
   UPDATE beta.occurrence_offer SET state=CASE WHEN verdict IN ('approved','skipped','stale','expired') THEN verdict
     ELSE state END,operation=op WHERE id=o.id;
 END IF;
 INSERT INTO beta.journal_operation VALUES(op,verdict);
 IF verdict IN ('stale','expired') AND why IS NOT NULL THEN
   INSERT INTO beta.occurrence_refusal(operation,offer,reason) VALUES(op,o.id,why);
 END IF;
 RETURN QUERY SELECT verdict,rv.id,o.id,done,why;
END $$;

-- Exact replay of a committed decision. STABLE: it cannot write. Returns the STORED marker outcome only when the attested
-- intent equals the exact binding of this offer (receipt, digest, decision, request) and the origin matches. No locks, no xid.
CREATE FUNCTION beta.journal_replay_occurrence(actor bigint,bot_id bigint,offer_arg uuid,origin_arg bigint,decision_arg text,
 request_arg bigint)
RETURNS TABLE(status text,review uuid,offer uuid,applied integer,reason text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 SELECT a.epoch INTO ep FROM beta.authority a WHERE a.recipient=actor AND a.bot=bot_id AND a.enabled;
 IF ep IS NULL OR decision_arg IS NULL OR request_arg IS NULL THEN RETURN; END IF;
 RETURN QUERY SELECT m.outcome,o.review,o.id,
   (SELECT count(*)::integer FROM beta.occurrence_decision_row k JOIN beta.occurrence_decision d USING(review)
     WHERE d.operation=j.operation AND d.offer=o.id AND d.decision='approved'),
   (SELECT f.reason FROM beta.occurrence_refusal f WHERE f.operation=j.operation)
 FROM beta.occurrence_offer o
 JOIN beta.journal_intent j ON j.epoch=o.epoch AND j.event='occurrence_review'
   AND j.binding_text::jsonb=beta.occurrence_binding_for(o,decision_arg,request_arg)
 JOIN beta.journal_operation m ON m.operation=j.operation
 WHERE o.id=offer_arg AND o.epoch=ep AND o.chat=actor AND o.bot=bot_id AND o.origin=origin_arg AND o.state<>'offered'
 ORDER BY j.operation LIMIT 1;
END $$;

REVOKE ALL ON FUNCTION
 beta.occurrence_offer_transition(), beta.occurrence_receipt(beta.occurrence_offer),
 beta.occurrence_binding_for(beta.occurrence_offer,text,bigint),
 beta.occurrence_review_candidates(beta.occurrence_review,beta.proposal,timestamptz),
 beta.occurrence_review_snapshot(beta.occurrence_review),
 beta.apply_occurrence_approval(beta.occurrence_offer,beta.occurrence_review,beta.proposal,uuid),
 beta.apply_occurrence_skip(beta.occurrence_review,beta.proposal),
 beta.reserve_occurrence_offer(bigint,bigint,uuid), beta.finish_occurrence_offer(bigint,bigint,uuid,bigint),
 beta.journal_occurrence_binding(bigint,bigint,uuid,bigint,text,bigint),
 beta.journal_decide_occurrence(uuid,bigint,bigint,uuid,bigint,text,bigint),
 beta.journal_replay_occurrence(bigint,bigint,uuid,bigint,text,bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION
 beta.reserve_occurrence_offer(bigint,bigint,uuid), beta.finish_occurrence_offer(bigint,bigint,uuid,bigint),
 beta.journal_occurrence_binding(bigint,bigint,uuid,bigint,text,bigint),
 beta.journal_decide_occurrence(uuid,bigint,bigint,uuid,bigint,text,bigint),
 beta.journal_replay_occurrence(bigint,bigint,uuid,bigint,text,bigint) TO personal_gateway;
COMMIT;
