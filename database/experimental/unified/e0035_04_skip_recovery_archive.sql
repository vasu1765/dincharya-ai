-- EXPERIMENTAL e0035_04. NOT EXECUTED. No PostgreSQL parser has run on this file.
-- Skip enforcement, read-only status, orphan recovery and archive validation for the occurrence_review event.
-- Apply after e0035_03. Nothing here enables an offer producer; e0035_05 enables lunar paths.
--
--   * A skipped review is a durable owner decision. beta.occurrence_skipped(rule,start) is excluded by the two projection
--     sources that can re-enumerate a start (civil_enumerate, legacy_lunar_candidates). The copies below are the e0035_00 bodies
--     plus exactly one added predicate (a unit test compares them). Only an explicit beta.occurrence_supersession row lifts a skip.
--   * recover_occurrence_intent closes ONE orphaned intent with a marker. The authenticated intent is never changed or discarded;
--     it never applies a decision (no occurrence, slot, stamp or pair is written).
--   * Archive validation: e0034_restore.violations is wrapped so every validation run and the activation guard also see
--     occurrence_review evidence (unresolved intent, unjournaled or mismatched decision, receipt mismatch, stamp mismatch).
--     The Stage 1 function is patched in place (exactly-once anchors, fail closed) so bridge pairs of an approved occurrence
--     are accepted when their intent is an occurrence_review intent, then renamed behind the wrapper.
-- LOCK ORDER for every mutating function: owned(), advisory 18890421, proposal FOR UPDATE, offer FOR UPDATE, then writes.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR to_regclass('beta.occurrence_offer') IS NULL OR to_regclass('beta.occurrence_decision') IS NULL
    OR to_regprocedure('e0034_restore.violations(name)') IS NULL
 THEN RAISE EXCEPTION 'e0035_03 and Stage 1 e0034 candidate required'; END IF;
 IF to_regclass('beta.occurrence_supersession') IS NOT NULL THEN RAISE EXCEPTION 'e0035_04 already applied'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
CREATE SCHEMA IF NOT EXISTS e0035_restore AUTHORIZATION personal_executor;
SET LOCAL ROLE personal_executor;

-- Explicit supersession of a skip. Without a row here a skipped (rule,start) is never enumerated again.
CREATE TABLE beta.occurrence_supersession (
 review uuid PRIMARY KEY REFERENCES beta.occurrence_decision(review),
 chat bigint NOT NULL CHECK(chat>0),
 bot bigint NOT NULL CHECK(bot>0),
 superseded_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TRIGGER occurrence_supersession_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON beta.occurrence_supersession
 FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
CREATE TRIGGER journal_sync BEFORE INSERT OR UPDATE OR DELETE ON beta.occurrence_supersession
 FOR EACH STATEMENT EXECUTE FUNCTION beta.journal_force_sync();
REVOKE ALL ON beta.occurrence_supersession FROM PUBLIC;
GRANT SELECT ON beta.occurrence_supersession TO personal_backup;

-- Read-only: is this (rule,start) an owner-skipped occurrence that has not been explicitly superseded?
CREATE FUNCTION beta.occurrence_skipped(rule_arg uuid,start_arg timestamptz) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT EXISTS(SELECT 1 FROM beta.occurrence_decision d JOIN beta.occurrence_review r ON r.id=d.review
   WHERE d.decision='skipped' AND r.rule=rule_arg AND r.conflict_start=start_arg
     AND NOT EXISTS(SELECT 1 FROM beta.occurrence_supersession s WHERE s.review=d.review))
$$;

-- Projection sources with the skip filter (bodies of e0035_00 plus exactly one predicate each).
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
     AND NOT beta.occurrence_skipped(p.id,e.s)
 )
 SELECT * FROM beta.plan_occurrence_starts(p, ARRAY(SELECT c.s FROM cand c ORDER BY c.s), replaced_rule, as_of);
END $$;

CREATE OR REPLACE FUNCTION beta.legacy_lunar_candidates(p beta.proposal,cutoff timestamptz DEFAULT now())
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
   AND NOT beta.occurrence_skipped(p.id,e.starts)
 ORDER BY e.starts
$$;

-- Explicit, owner-bound supersession of one skip. The next ordinary projection then treats the start like any other
-- candidate (inserted if free, withheld and visible in status if it conflicts again). Idempotent: false when already superseded.
CREATE FUNCTION beta.supersede_occurrence_skip(actor bigint,bot_id bigint,review_arg uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; rv beta.occurrence_review; r beta.proposal;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO rv FROM beta.occurrence_review x WHERE x.id=review_arg AND x.epoch=ep;
 IF NOT FOUND OR NOT EXISTS(SELECT 1 FROM beta.occurrence_decision d WHERE d.review=rv.id AND d.decision='skipped')
 THEN RAISE EXCEPTION 'no skipped occurrence to supersede' USING ERRCODE='P2114'; END IF;
 SELECT * INTO r FROM beta.proposal x WHERE x.id=rv.rule FOR UPDATE;
 IF r.state<>'active' OR r.epoch<>ep THEN RAISE EXCEPTION 'rule is not active' USING ERRCODE='P2115'; END IF;
 INSERT INTO beta.occurrence_supersession(review,chat,bot) VALUES(rv.id,actor,bot_id) ON CONFLICT DO NOTHING;
 RETURN FOUND;
END $$;

-- Read-only status of a review for the inspect action. No locks, no writes.
CREATE FUNCTION beta.occurrence_review_status(actor bigint,bot_id bigint,review_arg uuid)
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
     WHEN r.conflict_start<=clock_timestamp() THEN 'lapsed'
     WHEN o.id IS NOT NULL THEN 'offered'
     ELSE 'withheld' END,
   coalesce(d.offer,o.id),coalesce(f.pair_count,o.pair_count)
 FROM beta.occurrence_review r
 LEFT JOIN beta.occurrence_decision d ON d.review=r.id
 LEFT JOIN beta.occurrence_supersession s ON s.review=r.id
 LEFT JOIN beta.occurrence_offer o ON o.review=r.id AND o.state='offered'
 LEFT JOIN beta.occurrence_offer f ON f.id=d.offer
 WHERE r.id=review_arg AND r.epoch=ep;
END $$;

-- RECOVERY of ONE orphaned occurrence_review intent of the CURRENT epoch. The authenticated intent is never changed or discarded
-- (journal_intent is immutable); the marker is what the unchanged journal layer reads to finish its own record.
--   marker exists                          -> returns the stored outcome; writes nothing (idempotent)
--   receipt differs from the stored offer   -> P2110 (not this offer's intent)
--   offer open and still decidable          -> P2111 (replay the decision with the explicit origin instead)
--   offer open but not decidable            -> offer retired (expired) with this operation, reason recorded, marker 'orphaned'
--   offer terminal with ANOTHER operation   -> marker 'duplicate'
--   offer terminal without an operation     -> marker 'orphaned'
CREATE FUNCTION beta.recover_occurrence_intent(op uuid,actor bigint,bot_id bigint)
RETURNS TABLE(out_status text,out_offer uuid,out_review uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; j beta.journal_intent; oid uuid; rule_id uuid; o beta.occurrence_offer; r beta.proposal;
 m beta.journal_operation; verdict text; why text;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO j FROM beta.journal_intent x WHERE x.operation=op AND x.event='occurrence_review';
 IF NOT FOUND OR j.epoch<>ep THEN RAISE EXCEPTION 'occurrence intent unavailable' USING ERRCODE='42501'; END IF;
 oid:=(j.binding_text::jsonb->'object'->>'offer_id')::uuid;
 SELECT x.rule INTO rule_id FROM beta.occurrence_offer x WHERE x.id=oid AND x.epoch=ep AND x.chat=actor AND x.bot=bot_id;
 IF NOT FOUND THEN RAISE EXCEPTION 'occurrence intent has no offer for this owner' USING ERRCODE='P2110'; END IF;
 SELECT * INTO STRICT r FROM beta.proposal x WHERE x.id=rule_id FOR UPDATE;
 SELECT * INTO STRICT o FROM beta.occurrence_offer x WHERE x.id=oid FOR UPDATE;
 IF o.origin IS NULL
    OR jsonb_typeof(j.binding_text::jsonb->'evidence'->'request_id') IS DISTINCT FROM 'number'
    OR j.binding_text::jsonb->'object'->>'decision' IS NULL
    OR j.binding_text::jsonb->'object'->>'decision' NOT IN ('accept_override','skip')
    OR j.binding_text::jsonb IS DISTINCT FROM beta.occurrence_binding_for(o,
      j.binding_text::jsonb->'object'->>'decision',(j.binding_text::jsonb->'evidence'->>'request_id')::bigint)
 THEN RAISE EXCEPTION 'occurrence intent receipt differs from the offer' USING ERRCODE='P2110'; END IF;
 SELECT * INTO m FROM beta.journal_operation x WHERE x.operation=op;
 IF FOUND THEN RETURN QUERY SELECT m.outcome,o.id,o.review; RETURN; END IF;
 IF o.state='offered' THEN
   IF o.expires>clock_timestamp() AND r.revision=o.rule_revision AND r.state='active'
   THEN RAISE EXCEPTION 'occurrence intent is still decidable; replay the decision' USING ERRCODE='P2111'; END IF;
   why:=CASE WHEN o.expires<=clock_timestamp() THEN 'offer_expired' WHEN r.revision<>o.rule_revision THEN 'revision_changed'
        ELSE 'rule_inactive' END;
   UPDATE beta.occurrence_offer SET state='expired',operation=op WHERE id=o.id;
   verdict:='orphaned';
 ELSIF o.operation IS NOT NULL AND o.operation<>op THEN
   verdict:='duplicate';
 ELSE
   verdict:='orphaned';
 END IF;
 INSERT INTO beta.journal_operation VALUES(op,verdict);
 IF why IS NOT NULL THEN INSERT INTO beta.occurrence_refusal(operation,offer,reason) VALUES(op,o.id,why); END IF;
 RETURN QUERY SELECT verdict,o.id,o.review;
END $$;

-- ARCHIVE VALIDATION. An approved occurrence's bridge pairs must be accepted by the Stage 1 validator, and nothing else may be:
-- (1) its intent clause also accepts an occurrence_review intent naming the same offer id, digest, rule and revision with
--     decision accept_override;
-- (2) its marker clause accepts the outcome 'approved' ONLY for an operation whose intent is an occurrence_review event. The
--     Stage 1 accepting outcomes stay exactly ['active','replaced'] (e0034_00), so a series approval_consumption marker that
--     reads 'approved' is still journal_marker_missing.
-- Both are applied by patching the INSTALLED Stage 1 definition with exactly-once anchors; any drift in the installed text
-- aborts this migration (fail closed) instead of silently weakening validation. e0035_restore.occurrence_violations below also
-- requires the matching approved occurrence decision for every bridge offer.
DO $$ DECLARE d text; a1 text:='jb.event=''approval_consumption'''; a2 text:='f.id,f.digest)) AS intent_ok';
 a3 text:='AND m.outcome=ANY(e0034_restore.accepting_outcomes())) AS marker_ok'; n1 integer; n2 integer; n3 integer;
BEGIN
 IF e0034_restore.accepting_outcomes() IS DISTINCT FROM ARRAY['active','replaced'] THEN
   RAISE EXCEPTION 'installed e0034_restore.accepting_outcomes differs from Stage 1'; END IF;
 d:=pg_get_functiondef('e0034_restore.violations(name)'::regprocedure);
 n1:=(length(d)-length(replace(d,a1,'')))/length(a1);
 n2:=(length(d)-length(replace(d,a2,'')))/length(a2);
 n3:=(length(d)-length(replace(d,a3,'')))/length(a3);
 IF n1<>1 OR n2<>1 OR n3<>1 THEN RAISE EXCEPTION 'installed e0034_restore.violations differs from the pinned Stage 1 text'; END IF;
 d:=replace(d,a1,'(jb.event=''occurrence_review'' AND jb.b->''object''->>''offer_id''=f.id::text'
   ' AND jb.b->''object''->>''digest_sha256''=f.digest AND jb.b->''object''->>''rule_id''=f.proposal::text'
   ' AND jb.b->''object''->>''rule_revision''=f.proposal_revision::text AND jb.b->''object''->>''decision''=''accept_override'''
   ' OR jb.event=''approval_consumption''');
 d:=replace(d,a2,'f.id,f.digest))) AS intent_ok');
 d:=replace(d,a3,'AND (m.outcome=ANY(e0034_restore.accepting_outcomes()) OR (m.outcome=''approved'' AND EXISTS(SELECT 1'
   ' FROM jb WHERE jb.operation=f.operation AND jb.epoch=f.epoch AND jb.event=''occurrence_review'')))) AS marker_ok');
 EXECUTE d;
END $$;
ALTER FUNCTION e0034_restore.violations(name) RENAME TO violations_stage1;

REVOKE ALL ON SCHEMA e0035_restore FROM PUBLIC;

-- Receipt formula of beta.occurrence_receipt, over archive columns. A test pins both field lists to the same order.
CREATE FUNCTION e0035_restore.occurrence_receipt_of(id uuid,review uuid,epoch uuid,rule uuid,rule_revision integer,
 conflict_start timestamptz,chat bigint,bot bigint,origin bigint,candidate_digest text,pair_set_digest text,digest text)
RETURNS text LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT encode(sha256(convert_to(concat_ws(':','occurrence-v1',id,review,epoch,rule,rule_revision,
   (extract(epoch FROM conflict_start)*1000000)::bigint,chat,bot,origin,candidate_digest,pair_set_digest,digest),'UTF8')),'hex')
$$;

-- Evidence checks over an archive schema. Read-only. A pre-e0035_03 archive may not hold an occurrence_review intent.
CREATE FUNCTION e0035_restore.occurrence_violations(arch name)
RETURNS TABLE(kind text,reason text,occurrence_a bigint,occurrence_b bigint,offer uuid)
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
DECLARE q text;
BEGIN
 IF arch IS NULL OR to_regnamespace(quote_ident(arch)) IS NULL THEN
   RAISE EXCEPTION 'archive schema is absent' USING ERRCODE='3F000'; END IF;
 IF NOT e0034_restore.has_rel(arch,'occurrence_offer') OR NOT e0034_restore.has_rel(arch,'occurrence_decision')
    OR NOT e0034_restore.has_rel(arch,'occurrence_review') THEN
   RETURN QUERY EXECUTE format($q$SELECT 'occurrence_review'::text,'evidence_missing'::text,NULL::bigint,NULL::bigint,
     NULL::uuid FROM %I.journal_intent j WHERE j.event='occurrence_review' LIMIT 1$q$,arch);
   RETURN;
 END IF;
 q:=$q$
 WITH jb AS (SELECT j.operation,j.epoch,CASE WHEN j.binding_text IS JSON OBJECT THEN j.binding_text::jsonb END AS b
             FROM @S@.journal_intent j WHERE j.event='occurrence_review'),
 mk AS (SELECT m.operation,m.outcome FROM @S@.journal_operation m)
 SELECT 'occurrence_review'::text,'intent_unresolved'::text,NULL::bigint,NULL::bigint,NULL::uuid
   FROM jb WHERE NOT EXISTS(SELECT 1 FROM mk WHERE mk.operation=jb.operation)
 UNION ALL
 SELECT 'occurrence_review','decision_unjournaled',NULL::bigint,NULL::bigint,d.offer
   FROM @S@.occurrence_decision d WHERE NOT EXISTS(
     SELECT 1 FROM jb JOIN mk ON mk.operation=jb.operation
     JOIN @S@.occurrence_offer o ON o.id=d.offer
     JOIN @S@.occurrence_review r ON r.id=d.review
     WHERE jb.operation=d.operation AND jb.epoch=o.epoch AND o.epoch=r.epoch
       AND o.review=d.review AND o.rule=r.rule AND o.rule_revision=r.rule_revision AND o.conflict_start=r.conflict_start
       AND o.operation=d.operation AND o.state=d.decision
       AND jb.b->'object'->>'offer_id'=d.offer::text
       AND jb.b->'object'->>'rule_id'=o.rule::text AND jb.b->'object'->>'rule_revision'=o.rule_revision::text
       AND jb.b->'object'->>'review_id'=d.review::text
       AND jb.b->'object'->>'decision'=CASE d.decision WHEN 'approved' THEN 'accept_override' ELSE 'skip' END
       AND mk.outcome=d.decision)
 UNION ALL
 SELECT 'occurrence_review','receipt_mismatch',NULL::bigint,NULL::bigint,d.offer
   FROM @S@.occurrence_decision d JOIN @S@.occurrence_offer o ON o.id=d.offer
   JOIN jb ON jb.operation=d.operation
   WHERE o.origin IS NULL OR jb.b->'evidence'->>'receipt_sha256' IS DISTINCT FROM e0035_restore.occurrence_receipt_of(o.id,o.review,o.epoch,
     o.rule,o.rule_revision,o.conflict_start,o.chat,o.bot,o.origin,o.candidate_digest,o.pair_set_digest,o.digest)
     OR jb.b->'object'->>'digest_sha256' IS DISTINCT FROM o.digest
 UNION ALL
 SELECT 'occurrence_review','terminal_offer_without_decision',NULL::bigint,NULL::bigint,o.id
   FROM @S@.occurrence_offer o WHERE o.state IN ('approved','skipped')
     AND NOT EXISTS(SELECT 1 FROM @S@.occurrence_decision d WHERE d.offer=o.id AND d.decision=o.state)
 UNION ALL
 SELECT 'occurrence_review','approved_without_stamped_rows',NULL::bigint,NULL::bigint,d.offer
   FROM @S@.occurrence_decision d WHERE d.decision='approved'
     AND NOT EXISTS(SELECT 1 FROM @S@.occurrence_decision_row k WHERE k.review=d.review)
 UNION ALL
 SELECT 'occurrence_review','incomplete_candidate_batch',NULL::bigint,NULL::bigint,d.offer
   FROM @S@.occurrence_decision d JOIN @S@.occurrence_review r ON r.id=d.review
   WHERE d.decision='approved' AND
     (ARRAY(SELECT (c.item->>'start')::timestamptz FROM jsonb_array_elements(r.candidates)c(item) ORDER BY 1)
      IS DISTINCT FROM
      ARRAY(SELECT occ.starts FROM @S@.occurrence_decision_row k JOIN @S@.occurrence occ ON occ.id=k.occurrence
            WHERE k.review=d.review AND occ.rule=r.rule ORDER BY 1)
      OR EXISTS(SELECT FROM @S@.occurrence_decision_row k JOIN @S@.occurrence occ ON occ.id=k.occurrence
                WHERE k.review=d.review AND occ.rule<>r.rule))
 UNION ALL
 SELECT 'occurrence_review','stamp_mismatch',occ.id,NULL::bigint,d.offer
   FROM @S@.occurrence_decision d JOIN @S@.occurrence_decision_row k ON k.review=d.review
   JOIN @S@.occurrence occ ON occ.id=k.occurrence
   WHERE occ.enabled AND occ.generation=1 AND occ.override_offer IS DISTINCT FROM d.offer
     AND EXISTS(SELECT 1 FROM @S@.override_pair p WHERE p.offer=d.offer AND p.new_starts=occ.starts)$q$;
 RETURN QUERY EXECUTE replace(q,'@S@',quote_ident(arch));
 -- A bridge offer consumed under an occurrence_review intent is valid only with the matching approved decision and offer.
 IF e0034_restore.has_rel(arch,'override_offer') THEN
   RETURN QUERY EXECUTE replace($q$
   SELECT 'occurrence_review'::text,'bridge_without_decision'::text,NULL::bigint,NULL::bigint,f.id
     FROM @S@.override_offer f
    WHERE EXISTS(SELECT 1 FROM @S@.journal_intent j WHERE j.operation=f.operation AND j.event='occurrence_review')
      AND NOT EXISTS(SELECT 1 FROM @S@.occurrence_decision d JOIN @S@.occurrence_offer o ON o.id=d.offer
                     WHERE d.offer=f.id AND d.operation=f.operation AND d.decision='approved'
                       AND o.state='approved' AND o.digest=f.digest AND o.rule=f.proposal)$q$,'@S@',quote_ident(arch));
 END IF;
 -- A skipped lunar review is permanent only through its markers: every captured identity needs its 'conflict' marker.
 IF e0034_restore.has_rel(arch,'lunar_generic_occurrence') THEN
   RETURN QUERY EXECUTE replace($q$
   SELECT 'occurrence_review'::text,'incomplete_skip_markers'::text,NULL::bigint,NULL::bigint,d.offer
     FROM @S@.occurrence_decision d JOIN @S@.occurrence_review r ON r.id=d.review
    WHERE d.decision='skipped' AND r.path IN ('generic','paired')
      AND EXISTS(SELECT 1 FROM jsonb_array_elements(r.candidates) c(e)
                 WHERE NOT EXISTS(SELECT 1 FROM @S@.lunar_generic_occurrence m
                                  WHERE m.rule=r.rule AND m.identity=c.e->'identity' AND m.disposition='conflict'))$q$,
     '@S@',quote_ident(arch));
 ELSE
   RETURN QUERY EXECUTE replace($q$
   SELECT 'occurrence_review'::text,'incomplete_skip_markers'::text,NULL::bigint,NULL::bigint,d.offer
     FROM @S@.occurrence_decision d JOIN @S@.occurrence_review r ON r.id=d.review
    WHERE d.decision='skipped' AND r.path IN ('generic','paired')$q$,'@S@',quote_ident(arch));
 END IF;
END $$;

-- The single choke point every validation run and the activation guard already call.
CREATE FUNCTION e0034_restore.violations(arch name)
RETURNS TABLE(kind text,reason text,occurrence_a bigint,occurrence_b bigint,offer uuid)
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 RETURN QUERY SELECT s.kind,s.reason,s.occurrence_a,s.occurrence_b,s.offer FROM e0034_restore.violations_stage1(arch) s;
 RETURN QUERY SELECT t.kind,t.reason,t.occurrence_a,t.occurrence_b,t.offer FROM e0035_restore.occurrence_violations(arch) t;
END $$;

REVOKE ALL ON FUNCTION
 beta.occurrence_skipped(uuid,timestamptz), beta.supersede_occurrence_skip(bigint,bigint,uuid),
 beta.occurrence_review_status(bigint,bigint,uuid), beta.recover_occurrence_intent(uuid,bigint,bigint),
 e0035_restore.occurrence_receipt_of(uuid,uuid,uuid,uuid,integer,timestamptz,bigint,bigint,bigint,text,text,text),
 e0035_restore.occurrence_violations(name), e0034_restore.violations(name), e0034_restore.violations_stage1(name)
 FROM PUBLIC;
GRANT EXECUTE ON FUNCTION
 beta.supersede_occurrence_skip(bigint,bigint,uuid), beta.occurrence_review_status(bigint,bigint,uuid),
 beta.recover_occurrence_intent(uuid,bigint,bigint) TO personal_gateway;
COMMIT;
