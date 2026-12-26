-- EXPERIMENTAL / NON-AUTHORITATIVE / NOT EXECUTED. Never place in database/personal/. No PostgreSQL parser has run on this file.
-- e0034 migration sequence, file 00 of 09: restore validator package (schema e0034_restore).
--
-- Consolidated from database/experimental/stage1/restore/e0034_restore_validator.sql (the only source stream for this file).
-- SUPERSEDES: no historical definition (the schema and every object in it are new). Re-installation is idempotent
-- (CREATE SCHEMA/TABLE IF NOT EXISTS, CREATE OR REPLACE FUNCTION, DROP TRIGGER IF EXISTS + CREATE TRIGGER) because a restore
-- target must receive this package BEFORE fence_restore() (pre-fence evidence) and the full sequence is applied later;
-- the second application replaces the functions with the identical text and keeps the evidence rows.
--
-- Depends on nothing in schema beta at creation time (all archive access is dynamic SQL over the archive schema name),
-- so it can be installed alone on a restored pre-0034 target. Must be run as a superuser (CREATE SCHEMA ... AUTHORIZATION
-- personal_executor); every object is then created by, and owned by, personal_executor.
--
-- Decisions embedded here (see MIGRATION_DECISIONS.md):
--   * ONE canonical pair text (pair_canon), ONE offer digest formula (offer_digest), ONE receipt formula (override_receipt):
--     the beta-side offer builder and this validator both call these three functions; neither re-implements them.
--   * Journal evidence model = the journal stream's: an accepted override is an ordinary approval_consumption intent with
--     decision 'accept' and the exact historical key set; the offer is bound only through receipt_sha256. The restore
--     stream's keys (offer_id, digest_sha256, decision accept_override) are NOT used.
--   * accepting marker outcome = 'active' (the value written by beta.journal_decide_override).
--   * the offer digest does not cover new_occurrence/new_generation (they are filled after the digest is frozen);
--     the validator checks them separately against the real rows.
--
-- LOCK ORDER (applies to every mutating function below): advisory lock 18890421 is taken before any occurrence or proposal
-- row lock. Read-only functions take no lock and rely on the caller.
-- PRIVILEGES: this file contains no GRANT or REVOKE. All privilege statements are in e0034_09_privileges.sql. The DO block
-- below refuses to continue unless personal_executor's default ACL already withholds EXECUTE from PUBLIC (0001:18), so
-- functions created here are never PUBLIC-executable even if the sequence stops after this file.
BEGIN;
DO $$ BEGIN
 IF current_setting('server_version_num')::int/10000 < 17 THEN RAISE EXCEPTION 'PostgreSQL 17 required'; END IF;
 IF to_regrole('personal_executor') IS NULL THEN RAISE EXCEPTION 'role personal_executor must exist'; END IF;
 IF NOT EXISTS(SELECT 1 FROM pg_default_acl d WHERE d.defaclrole='personal_executor'::regrole AND d.defaclnamespace=0
     AND d.defaclobjtype='f' AND NOT EXISTS(SELECT 1 FROM aclexplode(d.defaclacl) a WHERE a.grantee=0))
 THEN RAISE EXCEPTION 'personal_executor default ACL must withhold EXECUTE on functions from PUBLIC'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
CREATE SCHEMA IF NOT EXISTS e0034_restore AUTHORIZATION personal_executor;
SET LOCAL ROLE personal_executor;

-- Outcomes of a journal marker that count as an accepted override. ONE definition; equals the marker written by
-- beta.journal_decide_override (e0034_04) for an applied override.
-- LOCK ORDER: read-only, no lock.
CREATE OR REPLACE FUNCTION e0034_restore.accepting_outcomes() RETURNS text[]
LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,pg_temp AS $$ SELECT ARRAY['active','replaced'] $$;

-- Canonical text of one frozen disclosed pair. ONE definition (beta.override_pair_set_digest preimage and the validator
-- both use it). NULL never collapses into a separator. Epoch microseconds are exact (extract returns numeric).
-- Does NOT include new_occurrence/new_generation (filled after the digest is frozen).
-- LOCK ORDER: read-only, no lock.
CREATE OR REPLACE FUNCTION e0034_restore.pair_canon(ord integer,new_rule uuid,new_starts timestamptz,new_ends timestamptz,
 new_duration integer,new_offsets integer[],partner_occ bigint,partner_gen integer,partner_rule uuid,partner_revision integer,
 partner_title_sha text,partner_starts timestamptz,partner_ends timestamptz,partner_duration integer,partner_offsets integer[])
RETURNS text LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT concat_ws('|',coalesce(ord::text,'~'),coalesce(new_rule::text,'~'),
  coalesce((extract(epoch FROM new_starts)*1000000)::bigint::text,'~'),
  coalesce((extract(epoch FROM new_ends)*1000000)::bigint::text,'~'),
  coalesce(new_duration::text,'~'),coalesce(array_to_string(new_offsets,','),'~'),
  coalesce(partner_occ::text,'~'),coalesce(partner_gen::text,'~'),coalesce(partner_rule::text,'~'),
  coalesce(partner_revision::text,'~'),coalesce(partner_title_sha,'~'),
  coalesce((extract(epoch FROM partner_starts)*1000000)::bigint::text,'~'),
  coalesce((extract(epoch FROM partner_ends)*1000000)::bigint::text,'~'),
  coalesce(partner_duration::text,'~'),coalesce(array_to_string(partner_offsets,','),'~'))
$$;

-- Digest over canonical pair texts supplied in ord order by the caller. ONE aggregate formula.
-- LOCK ORDER: read-only, no lock.
CREATE OR REPLACE FUNCTION e0034_restore.pair_set_digest_of(canons text[]) RETURNS text
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT encode(sha256(convert_to(coalesce(array_to_string(canons,';'),''),'UTF8')),'hex')
$$;

-- The offer digest: the ONLY formula. request = proposal-level fields (beta.override_request_digest), plan = the shared
-- enumerator digest (beta.civil_plan_digest_of), pairs = pair_set_digest_of over the frozen pairs.
-- LOCK ORDER: read-only, no lock.
CREATE OR REPLACE FUNCTION e0034_restore.offer_digest(request_digest text,plan_digest text,pair_set_digest text) RETURNS text
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT encode(sha256(convert_to(concat_ws(':','override-v2',request_digest,plan_digest,pair_set_digest),'UTF8')),'hex')
$$;

-- The journal receipt that binds an offer to an approval_consumption intent. ONE formula. The offer id and the offer digest
-- enter the journal only through this value (the reader's key set is unchanged).
-- LOCK ORDER: read-only, no lock.
CREATE OR REPLACE FUNCTION e0034_restore.override_receipt(call_id uuid,chat_id bigint,message_id bigint,offer_id uuid,digest_arg text)
RETURNS text LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT encode(sha256(convert_to(concat_ws(':','override-v2',call_id,chat_id,message_id,offer_id,digest_arg),'UTF8')),'hex')
$$;

-- LOCK ORDER: read-only, no lock.
CREATE OR REPLACE FUNCTION e0034_restore.has_rel(arch name,rel name) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT to_regclass(format('%I.%I',arch,rel)) IS NOT NULL $$;
-- LOCK ORDER: read-only, no lock.
CREATE OR REPLACE FUNCTION e0034_restore.has_col(arch name,rel name,col name) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT EXISTS(SELECT FROM pg_attribute WHERE attrelid=to_regclass(format('%I.%I',arch,rel))
  AND attname=col AND attnum>0 AND NOT attisdropped) $$;

-- Layout detection. A pre-0034 archive has neither stamps, generations nor override tables.
-- LOCK ORDER: read-only, no lock.
CREATE OR REPLACE FUNCTION e0034_restore.stamp_layout(arch name) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT e0034_restore.has_col(arch,'occurrence','override_offer') OR e0034_restore.has_col(arch,'occurrence','generation')
  OR e0034_restore.has_rel(arch,'override_offer') OR e0034_restore.has_rel(arch,'override_pair') $$;
-- LOCK ORDER: read-only, no lock.
CREATE OR REPLACE FUNCTION e0034_restore.layout(arch name) RETURNS text
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT CASE WHEN e0034_restore.stamp_layout(arch) THEN '0034' ELSE 'pre0034' END $$;

-- Digest of every occurrence row, including stamps and generations when present.
-- LOCK ORDER: read-only, no lock.
CREATE OR REPLACE FUNCTION e0034_restore.occurrence_digest(arch name) RETURNS text
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
DECLARE d text;
BEGIN
 EXECUTE format($q$SELECT encode(sha256(convert_to(coalesce(string_agg(concat_ws('|',o.id,o.rule,
   (extract(epoch FROM o.starts)*1000000)::bigint,coalesce((extract(epoch FROM o.ends)*1000000)::bigint::text,'-'),
   o.enabled,coalesce(to_jsonb(o)->>'generation','-'),
   coalesce(to_jsonb(o)->>'override_offer','-')),';' ORDER BY o.id),''),'UTF8')),'hex') FROM %I.occurrence o$q$,arch) INTO d;
 RETURN d;
END $$;

-- THE VALIDATOR. Read-only. Examines ALL enabled rows (elapsed and future). Fails closed: a missing evidence table or column
-- is itself a violation (kind evidence_missing) and suppresses the data checks. Never raises on bad archive contents.
--   unauthorized_overlap  an enabled pair (same start, or overlapping [) durations) lacking a complete authorization chain
--   orphan_stamp          an enabled stamped row whose stamp lacks the same chain
-- Chain per pair row: offer consumed; recomputed pair-set digest = offer.pair_set_digest and offer.digest =
-- offer_digest(request,plan,pair set); journal intent for offer.operation (epoch, event approval_consumption, proposal id,
-- revision, decision accept, receipt = override_receipt(...)) exists; journal marker with an accepting outcome exists; the pair
-- row names the REAL occurrence ids AND enable generations of both rows; the new row's stamp equals the offer.
-- LOCK ORDER: read-only, no lock (caller holds 18890421 when it matters: record_validation, activation_guard).
CREATE OR REPLACE FUNCTION e0034_restore.violations(arch name)
RETURNS TABLE(kind text,reason text,occurrence_a bigint,occurrence_b bigint,offer uuid)
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
DECLARE missing text[]:='{}'; stamp boolean; item text; q text; pair_src text; offer_src text;
BEGIN
 IF arch IS NULL OR to_regnamespace(quote_ident(arch)) IS NULL THEN
  RAISE EXCEPTION 'archive schema is absent' USING ERRCODE='3F000'; END IF;
 stamp:=e0034_restore.stamp_layout(arch);
 FOREACH item IN ARRAY ARRAY['authority.epoch','authority.enabled','recovery_epoch_fence.epoch','recovery_epoch_fence.prior_epoch',
   'recovery_epoch_fence.fenced_at','occurrence.id','occurrence.rule','occurrence.starts','occurrence.ends','occurrence.enabled',
   'journal_intent.operation','journal_intent.event','journal_intent.epoch','journal_intent.binding_text',
   'journal_operation.operation','journal_operation.outcome','ui_call.id','ui_call.chat','ui_call.message'] LOOP
  IF NOT e0034_restore.has_col(arch,split_part(item,'.',1),split_part(item,'.',2)) THEN missing:=missing||item; END IF;
 END LOOP;
 IF stamp THEN
  FOREACH item IN ARRAY ARRAY['occurrence.generation','occurrence.override_offer','override_offer.id','override_offer.epoch',
    'override_offer.state','override_offer.digest','override_offer.operation','override_offer.proposal',
    'override_offer.proposal_revision','override_offer.preview_call','override_offer.request_digest',
    'override_offer.plan_digest','override_offer.pair_set_digest','override_pair.offer','override_pair.ord',
    'override_pair.new_rule','override_pair.new_starts','override_pair.new_ends','override_pair.new_duration_minutes',
    'override_pair.new_offsets','override_pair.new_occurrence','override_pair.new_generation',
    'override_pair.partner_occurrence','override_pair.partner_generation','override_pair.partner_rule',
    'override_pair.partner_revision','override_pair.partner_title_sha','override_pair.partner_starts',
    'override_pair.partner_ends','override_pair.partner_duration_minutes','override_pair.partner_offsets'] LOOP
   IF NOT e0034_restore.has_col(arch,split_part(item,'.',1),split_part(item,'.',2)) THEN missing:=missing||item; END IF;
  END LOOP;
 END IF;
 IF cardinality(missing)>0 THEN
  RETURN QUERY SELECT 'evidence_missing'::text,m,NULL::bigint,NULL::bigint,NULL::uuid FROM unnest(missing) m ORDER BY m;
  RETURN;
 END IF;
 IF stamp THEN pair_src:=format('%I.override_pair',arch); offer_src:=format('%I.override_offer',arch);
 ELSE
  pair_src:='(SELECT NULL::uuid AS offer,NULL::integer AS ord,NULL::uuid AS new_rule,NULL::timestamptz AS new_starts,'
   'NULL::timestamptz AS new_ends,NULL::integer AS new_duration_minutes,NULL::integer[] AS new_offsets,'
   'NULL::bigint AS new_occurrence,NULL::integer AS new_generation,NULL::bigint AS partner_occurrence,'
   'NULL::integer AS partner_generation,NULL::uuid AS partner_rule,NULL::integer AS partner_revision,'
   'NULL::text AS partner_title_sha,NULL::timestamptz AS partner_starts,NULL::timestamptz AS partner_ends,'
   'NULL::integer AS partner_duration_minutes,NULL::integer[] AS partner_offsets WHERE false)';
  offer_src:='(SELECT NULL::uuid AS id,NULL::uuid AS epoch,NULL::text AS state,NULL::text AS digest,NULL::uuid AS operation,'
   'NULL::uuid AS proposal,NULL::integer AS proposal_revision,NULL::uuid AS preview_call,NULL::text AS request_digest,'
   'NULL::text AS plan_digest,NULL::text AS pair_set_digest WHERE false)';
 END IF;
 q:=$q$
 WITH occ AS (SELECT o.id,o.rule,o.starts,o.ends,@GEN@ AS gen,@STAMP@ AS stamp FROM @S@.occurrence o WHERE o.enabled),
 jb AS (SELECT j.operation,j.event,j.epoch,CASE WHEN j.binding_text IS JSON OBJECT THEN j.binding_text::jsonb END AS b
        FROM @S@.journal_intent j),
 pdig AS (SELECT q.offer,e0034_restore.pair_set_digest_of(array_agg(e0034_restore.pair_canon(q.ord,q.new_rule,q.new_starts,
        q.new_ends,q.new_duration_minutes,q.new_offsets,q.partner_occurrence,q.partner_generation,q.partner_rule,
        q.partner_revision,q.partner_title_sha,q.partner_starts,q.partner_ends,q.partner_duration_minutes,q.partner_offsets)
        ORDER BY q.ord)) AS d FROM @PAIR@ q GROUP BY q.offer),
 oe AS (SELECT f.id AS offer,(f.state='consumed') AS consumed,
        (f.digest IS NOT NULL AND p.d IS NOT NULL AND f.pair_set_digest=p.d
         AND f.digest=e0034_restore.offer_digest(f.request_digest,f.plan_digest,p.d)) AS digest_ok,
        EXISTS(SELECT 1 FROM jb JOIN @S@.ui_call c ON c.id=f.preview_call
          WHERE jb.operation=f.operation AND jb.epoch=f.epoch AND jb.event='approval_consumption'
          AND jb.b->'object'->>'proposal_id'=f.proposal::text AND jb.b->'object'->>'revision'=f.proposal_revision::text
          AND jb.b->'object'->>'decision'='accept'
          AND jb.b->'evidence'->>'receipt_sha256'=e0034_restore.override_receipt(c.id,c.chat,c.message,f.id,f.digest)) AS intent_ok,
        EXISTS(SELECT 1 FROM @S@.journal_operation m WHERE m.operation=f.operation
          AND m.outcome=ANY(e0034_restore.accepting_outcomes())) AS marker_ok
        FROM @OFFER@ f LEFT JOIN pdig p ON p.offer=f.id),
 pe AS (SELECT q.offer,q.ord,q.new_occurrence AS na,q.new_generation AS ng,q.partner_occurrence AS pa,
        q.partner_generation AS pg,
        (n.rule,n.starts,n.ends) IS NOT DISTINCT FROM (q.new_rule,q.new_starts,q.new_ends) AS new_identity_ok,
        (partner.rule,partner.starts,partner.ends) IS NOT DISTINCT FROM
          (q.partner_rule,q.partner_starts,q.partner_ends) AS partner_identity_ok,coalesce(oe.consumed,false) AS consumed,coalesce(oe.digest_ok,false) AS digest_ok,
        coalesce(oe.intent_ok,false) AS intent_ok,coalesce(oe.marker_ok,false) AS marker_ok
        FROM @PAIR@ q LEFT JOIN oe ON oe.offer=q.offer
        LEFT JOIN occ n ON n.id=q.new_occurrence LEFT JOIN @S@.occurrence partner ON partner.id=q.partner_occurrence),
 ov AS (SELECT x.id AS xa,y.id AS ya,x.gen AS xg,y.gen AS yg FROM occ x JOIN occ y ON x.id<y.id
        AND (x.starts=y.starts OR (x.ends IS NOT NULL AND y.ends IS NOT NULL
             AND tstzrange(x.starts,x.ends,'[)') && tstzrange(y.starts,y.ends,'[)')))),
 cand AS (SELECT ov.xa,ov.ya,p.consumed,p.digest_ok,p.intent_ok,p.marker_ok,
        p.new_identity_ok AND p.partner_identity_ok AS identity_ok,
        ((p.na=ov.xa AND p.ng=ov.xg AND p.pa=ov.ya AND p.pg=ov.yg)
         OR (p.na=ov.ya AND p.ng=ov.yg AND p.pa=ov.xa AND p.pg=ov.xg)) AS gen_ok,
        EXISTS(SELECT 1 FROM occ n WHERE n.id=p.na AND n.stamp=p.offer) AS stamp_ok
        FROM ov JOIN pe p ON (p.na=ov.xa AND p.pa=ov.ya) OR (p.na=ov.ya AND p.pa=ov.xa))
 SELECT 'unauthorized_overlap'::text,
  CASE WHEN NOT EXISTS(SELECT 1 FROM cand c WHERE c.xa=ov.xa AND c.ya=ov.ya) THEN 'no_grant'
   WHEN NOT EXISTS(SELECT 1 FROM cand c WHERE c.xa=ov.xa AND c.ya=ov.ya AND c.identity_ok) THEN 'occurrence_identity_mismatch'
   WHEN NOT EXISTS(SELECT 1 FROM cand c WHERE c.xa=ov.xa AND c.ya=ov.ya AND c.identity_ok AND c.gen_ok) THEN 'generation_mismatch'
   WHEN NOT EXISTS(SELECT 1 FROM cand c WHERE c.xa=ov.xa AND c.ya=ov.ya AND c.identity_ok AND c.gen_ok AND c.stamp_ok) THEN 'stamp_mismatch'
   WHEN NOT EXISTS(SELECT 1 FROM cand c WHERE c.xa=ov.xa AND c.ya=ov.ya AND c.identity_ok AND c.gen_ok AND c.stamp_ok AND c.consumed)
     THEN 'offer_not_consumed'
   WHEN NOT EXISTS(SELECT 1 FROM cand c WHERE c.xa=ov.xa AND c.ya=ov.ya AND c.identity_ok AND c.gen_ok AND c.stamp_ok AND c.consumed
     AND c.digest_ok) THEN 'digest_mismatch'
   WHEN NOT EXISTS(SELECT 1 FROM cand c WHERE c.xa=ov.xa AND c.ya=ov.ya AND c.identity_ok AND c.gen_ok AND c.stamp_ok AND c.consumed
     AND c.digest_ok AND c.intent_ok) THEN 'journal_intent_missing'
   ELSE 'journal_marker_missing' END,
  ov.xa,ov.ya,NULL::uuid
 FROM ov WHERE NOT EXISTS(SELECT 1 FROM cand c WHERE c.xa=ov.xa AND c.ya=ov.ya AND c.identity_ok AND c.gen_ok AND c.stamp_ok AND c.consumed
   AND c.digest_ok AND c.intent_ok AND c.marker_ok)
 UNION ALL
 SELECT 'orphan_stamp'::text,
  CASE WHEN NOT EXISTS(SELECT 1 FROM pe p WHERE p.offer=o.stamp AND p.na=o.id) THEN 'no_grant'
   WHEN NOT EXISTS(SELECT 1 FROM pe p WHERE p.offer=o.stamp AND p.na=o.id
      AND p.new_identity_ok AND p.partner_identity_ok) THEN 'occurrence_identity_mismatch'
   WHEN NOT EXISTS(SELECT 1 FROM pe p WHERE p.offer=o.stamp AND p.na=o.id AND p.new_identity_ok AND p.partner_identity_ok AND p.ng=o.gen) THEN 'generation_mismatch'
   WHEN NOT EXISTS(SELECT 1 FROM pe p WHERE p.offer=o.stamp AND p.na=o.id AND p.new_identity_ok AND p.partner_identity_ok AND p.ng=o.gen AND p.consumed)
     THEN 'offer_not_consumed'
   WHEN NOT EXISTS(SELECT 1 FROM pe p WHERE p.offer=o.stamp AND p.na=o.id AND p.new_identity_ok AND p.partner_identity_ok AND p.ng=o.gen AND p.consumed AND p.digest_ok)
     THEN 'digest_mismatch'
   WHEN NOT EXISTS(SELECT 1 FROM pe p WHERE p.offer=o.stamp AND p.na=o.id AND p.new_identity_ok AND p.partner_identity_ok AND p.ng=o.gen AND p.consumed AND p.digest_ok
     AND p.intent_ok) THEN 'journal_intent_missing'
   ELSE 'journal_marker_missing' END,
  o.id,NULL::bigint,o.stamp
 FROM occ o WHERE o.stamp IS NOT NULL AND NOT EXISTS(SELECT 1 FROM pe p WHERE p.offer=o.stamp AND p.na=o.id AND p.new_identity_ok AND p.partner_identity_ok AND p.ng=o.gen
   AND p.consumed AND p.digest_ok AND p.intent_ok AND p.marker_ok)$q$;
 q:=replace(replace(replace(replace(replace(q,'@S@',quote_ident(arch)),'@PAIR@',pair_src),'@OFFER@',offer_src),
   '@GEN@',CASE WHEN stamp THEN 'o.generation' ELSE '1' END),
   '@STAMP@',CASE WHEN stamp THEN 'o.override_offer' ELSE 'NULL::uuid' END);
 RETURN QUERY EXECUTE q;
END $$;

-- Immutable evidence of every validation run.
CREATE TABLE IF NOT EXISTS e0034_restore.validation_run (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 archive name NOT NULL,
 archive_sha256 text NOT NULL CHECK(archive_sha256~'^[0-9a-f]{64}$'),
 operation_id uuid NOT NULL,
 target_database name NOT NULL,
 target_oid oid NOT NULL,
 stage text NOT NULL CHECK(stage IN ('pre_fence','post_fence','activation')),
 layout text NOT NULL CHECK(layout IN ('pre0034','0034')),
 authority_epoch uuid NOT NULL,
 enabled_occurrences bigint NOT NULL,
 future_enabled_occurrences bigint NOT NULL,
 violation_count integer NOT NULL CHECK(violation_count>=0),
 violations_sha256 text NOT NULL CHECK(violations_sha256~'^[0-9a-f]{64}$'),
 occurrence_sha256 text NOT NULL CHECK(occurrence_sha256~'^[0-9a-f]{64}$'),
 recorded_xid xid8 NOT NULL DEFAULT pg_current_xact_id(),
 recorded_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE UNIQUE INDEX IF NOT EXISTS pre_fence_operation ON e0034_restore.validation_run(operation_id) WHERE stage='pre_fence';
-- LOCK ORDER: statement trigger on an immutable evidence table; no lock, no row access.
CREATE OR REPLACE FUNCTION e0034_restore.evidence_immutable() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN RAISE EXCEPTION 'restore validation evidence is immutable' USING ERRCODE='42501'; END $$;
DROP TRIGGER IF EXISTS validation_run_immutable ON e0034_restore.validation_run;
CREATE TRIGGER validation_run_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON e0034_restore.validation_run
 FOR EACH STATEMENT EXECUTE FUNCTION e0034_restore.evidence_immutable();

-- One durable association between a fence and its exact pre-fence validation.
-- The wrapper inserts it immediately before invoking the historical fence. Both writes commit together.
CREATE TABLE IF NOT EXISTS e0034_restore.fence_validation (
 archive name NOT NULL,
 prior_epoch uuid NOT NULL,
 validation_id bigint NOT NULL UNIQUE REFERENCES e0034_restore.validation_run(id),
 recorded_xid xid8 NOT NULL DEFAULT pg_current_xact_id(),
 PRIMARY KEY (archive,prior_epoch)
);
DROP TRIGGER IF EXISTS fence_validation_immutable ON e0034_restore.fence_validation;
CREATE TRIGGER fence_validation_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON e0034_restore.fence_validation
 FOR EACH STATEMENT EXECUTE FUNCTION e0034_restore.evidence_immutable();

-- The archive digest is supplied by the restore driver after verifying the exact bytes it restored.
-- Every validation row identifies the current database and the caller's fresh recovery operation.
CREATE OR REPLACE FUNCTION e0034_restore.record_validation(
 arch name,stage_arg text,archive_digest text,operation_arg uuid,target_arg name
) RETURNS integer
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; en boolean; n integer; prior uuid; vd text; en_count bigint; fut_count bigint;
 target oid; binding e0034_restore.validation_run;
BEGIN
 IF stage_arg IS NULL OR stage_arg NOT IN ('pre_fence','post_fence','activation')
    OR archive_digest IS NULL OR archive_digest !~ '^[0-9a-f]{64}$'
    OR operation_arg IS NULL OR target_arg IS DISTINCT FROM current_database()
 THEN RAISE EXCEPTION 'invalid recovery validation identity or stage' USING ERRCODE='42501'; END IF;
 IF current_setting('transaction_isolation')<>'read committed'
 THEN RAISE EXCEPTION 'restore validation requires READ COMMITTED' USING ERRCODE='25000'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 SELECT oid INTO STRICT target FROM pg_database WHERE datname=current_database();
 EXECUTE format('SELECT epoch,enabled FROM %I.authority',arch) INTO STRICT ep,en;
 IF stage_arg='pre_fence' THEN
  IF NOT en THEN RAISE EXCEPTION 'pre-fence authority must be enabled' USING ERRCODE='42501'; END IF;
  IF EXISTS(SELECT FROM e0034_restore.validation_run WHERE operation_id=operation_arg)
  THEN RAISE EXCEPTION 'recovery operation has already been validated' USING ERRCODE='42501'; END IF;
 ELSE
  EXECUTE format('SELECT prior_epoch FROM %I.recovery_epoch_fence WHERE epoch=$1',arch) INTO prior USING ep;
  IF en OR prior IS NULL THEN
   RAISE EXCEPTION 'target must be fenced and disabled' USING ERRCODE='42501'; END IF;
  SELECT r.* INTO binding FROM e0034_restore.fence_validation f
   JOIN e0034_restore.validation_run r ON r.id=f.validation_id WHERE f.archive=arch AND f.prior_epoch=prior;
  IF NOT FOUND OR (binding.archive_sha256,binding.operation_id,binding.target_database,binding.target_oid)
     IS DISTINCT FROM (archive_digest,operation_arg,target_arg,target)
  THEN RAISE EXCEPTION 'validation does not match the fenced recovery operation' USING ERRCODE='42501'; END IF;
 END IF;
 SELECT count(*),encode(sha256(convert_to(coalesce(string_agg(concat_ws('|',v.kind,v.reason,v.occurrence_a,v.occurrence_b,
   v.offer),';' ORDER BY v.kind,v.reason,v.occurrence_a,v.occurrence_b,v.offer),''),'UTF8')),'hex')
  INTO n,vd FROM e0034_restore.violations(arch) v;
 EXECUTE format('SELECT count(*) FILTER (WHERE enabled),count(*) FILTER (WHERE enabled AND starts>clock_timestamp()) FROM %I.occurrence',
   arch) INTO en_count,fut_count;
 PERFORM set_config('synchronous_commit','on',true);
 INSERT INTO e0034_restore.validation_run(archive,archive_sha256,operation_id,target_database,target_oid,
   stage,layout,authority_epoch,enabled_occurrences,future_enabled_occurrences,violation_count,violations_sha256,occurrence_sha256)
 VALUES(arch,archive_digest,operation_arg,target_arg,target,stage_arg,e0034_restore.layout(arch),ep,en_count,fut_count,n,vd,
   e0034_restore.occurrence_digest(arch));
 RETURN n;
END $$;

-- The caller must supply the exact previously validated archive, target and recovery operation.
-- Recheck current occurrence content and all authorization evidence under the writer lock before fencing.
CREATE OR REPLACE FUNCTION e0034_restore.fence_with_validation(
 arch name,archive_digest text,operation_arg uuid,target_arg name
) RETURNS void
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; en boolean; validation e0034_restore.validation_run; target oid;
BEGIN
 IF current_setting('transaction_isolation')<>'read committed'
 THEN RAISE EXCEPTION 'restore fencing requires READ COMMITTED' USING ERRCODE='25000'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 IF target_arg IS DISTINCT FROM current_database() THEN
  RAISE EXCEPTION 'recovery target database mismatch' USING ERRCODE='42501'; END IF;
 SELECT oid INTO STRICT target FROM pg_database WHERE datname=current_database();
 EXECUTE format('SELECT epoch,enabled FROM %I.authority',arch) INTO STRICT ep,en;
 IF NOT en THEN RAISE EXCEPTION 'pre-fence authority must be enabled' USING ERRCODE='42501'; END IF;
 SELECT * INTO validation FROM e0034_restore.validation_run
  WHERE archive=arch AND stage='pre_fence' AND authority_epoch=ep AND operation_id=operation_arg
    AND target_database=target_arg AND target_oid=target;
 IF NOT FOUND THEN RAISE EXCEPTION 'matching pre-fence validation required' USING ERRCODE='42501'; END IF;
 IF validation.archive_sha256 IS DISTINCT FROM archive_digest
 THEN RAISE EXCEPTION 'pre-fence archive digest mismatch' USING ERRCODE='42501'; END IF;
 IF EXISTS(SELECT FROM e0034_restore.validation_run r WHERE r.archive=arch AND r.stage='pre_fence'
    AND r.authority_epoch=ep AND r.target_oid=target AND r.target_database=target_arg
    AND r.archive_sha256=archive_digest AND r.violation_count>0)
    OR EXISTS(SELECT FROM e0034_restore.violations(arch))
 THEN RAISE EXCEPTION 'pre-fence authorization violations' USING ERRCODE='42501'; END IF;
 IF validation.layout IS DISTINCT FROM e0034_restore.layout(arch)
    OR validation.occurrence_sha256 IS DISTINCT FROM e0034_restore.occurrence_digest(arch)
 THEN RAISE EXCEPTION 'archive changed since pre-fence validation' USING ERRCODE='42501'; END IF;
 INSERT INTO e0034_restore.fence_validation(archive,prior_epoch,validation_id) VALUES(arch,ep,validation.id);
 EXECUTE format('SELECT %I.fence_restore()',arch);
END $$;

-- Bare historical fence calls are refused. The wrapper's association must have been inserted in this transaction.
-- A row from a previous transaction or a restored snapshot cannot authorize a new fence.
CREATE OR REPLACE FUNCTION e0034_restore.require_prefence_evidence() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE arch name:=TG_ARGV[0]; ep uuid; en boolean;
BEGIN
 EXECUTE format('SELECT epoch,enabled FROM %I.authority',arch) INTO STRICT ep,en;
 IF NOT en OR NEW.prior_epoch IS DISTINCT FROM ep OR NOT EXISTS(
   SELECT FROM e0034_restore.fence_validation f JOIN e0034_restore.validation_run r ON r.id=f.validation_id
   JOIN pg_database d ON d.datname=current_database()
   WHERE f.archive=arch AND f.prior_epoch=ep AND f.recorded_xid=pg_current_xact_id_if_assigned()
     AND r.archive=arch AND r.stage='pre_fence' AND r.authority_epoch=ep AND r.violation_count=0
     AND r.target_database=d.datname AND r.target_oid=d.oid)
 THEN RAISE EXCEPTION 'validated recovery operation required before fence_restore' USING ERRCODE='42501'; END IF;
 RETURN NEW;
END $$;
-- LOCK ORDER: DDL; takes 18890421 first, before the trigger DDL takes its table lock.
CREATE OR REPLACE FUNCTION e0034_restore.install_fence_precondition(arch name) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 EXECUTE format('DROP TRIGGER IF EXISTS e0034_prefence_evidence ON %I.recovery_epoch_fence',arch);
 EXECUTE format('CREATE TRIGGER e0034_prefence_evidence BEFORE INSERT ON %I.recovery_epoch_fence FOR EACH ROW '
  'EXECUTE FUNCTION e0034_restore.require_prefence_evidence(%L)',arch,arch);
END $$;

-- Independently verify the exact evidence chain before attestation or activation.
CREATE OR REPLACE FUNCTION e0034_restore.activation_guard(arch name DEFAULT 'beta') RETURNS void
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; en boolean; f_prior uuid; f_at timestamptz; target oid; pre e0034_restore.validation_run;
 review_digest text;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 SELECT oid INTO STRICT target FROM pg_database WHERE datname=current_database();
 EXECUTE format('SELECT epoch,enabled FROM %I.authority',arch) INTO STRICT ep,en;
 EXECUTE format('SELECT prior_epoch,fenced_at FROM %I.recovery_epoch_fence WHERE epoch=$1',arch)
  INTO f_prior,f_at USING ep;
 IF en OR f_prior IS NULL THEN
  RAISE EXCEPTION 'activation target is not fenced and disabled' USING ERRCODE='42501'; END IF;
 SELECT r.* INTO pre FROM e0034_restore.fence_validation f
 JOIN e0034_restore.validation_run r ON r.id=f.validation_id
 WHERE f.archive=arch AND f.prior_epoch=f_prior AND r.archive=arch AND r.stage='pre_fence'
   AND r.authority_epoch=f_prior AND r.target_database=current_database() AND r.target_oid=target
   AND r.recorded_at<=f_at;
 IF NOT FOUND THEN RAISE EXCEPTION 'pre-fence validation evidence missing' USING ERRCODE='42501'; END IF;
 IF pre.violation_count<>0 OR EXISTS(SELECT FROM e0034_restore.validation_run r
   WHERE r.archive=arch AND r.stage='pre_fence' AND r.authority_epoch=f_prior AND r.target_oid=target
    AND r.target_database=current_database() AND r.archive_sha256=pre.archive_sha256 AND r.violation_count>0)
 THEN RAISE EXCEPTION 'pre-fence validation recorded authorization violations' USING ERRCODE='42501'; END IF;
 IF NOT EXISTS(SELECT FROM e0034_restore.validation_run r
   WHERE r.archive=arch AND r.stage='post_fence' AND r.authority_epoch=ep AND r.recorded_at>=f_at
   AND r.target_database=current_database() AND r.target_oid=target AND r.operation_id=pre.operation_id
   AND r.archive_sha256=pre.archive_sha256 AND r.layout='0034')
 THEN RAISE EXCEPTION 'post-fence validation evidence missing' USING ERRCODE='42501'; END IF;
 IF EXISTS(SELECT FROM e0034_restore.validation_run r
   WHERE r.archive=arch AND r.stage='post_fence' AND r.authority_epoch=ep AND r.recorded_at>=f_at
   AND r.target_database=current_database() AND r.target_oid=target AND r.operation_id=pre.operation_id
   AND r.archive_sha256=pre.archive_sha256 AND r.violation_count>0)
 THEN RAISE EXCEPTION 'post-fence validation recorded authorization violations' USING ERRCODE='42501'; END IF;
 IF e0034_restore.layout(arch)<>'0034' OR EXISTS(SELECT FROM e0034_restore.violations(arch))
 THEN RAISE EXCEPTION 'activation layout or authorization validation failed' USING ERRCODE='42501'; END IF;
 EXECUTE format('SELECT archive_sha256 FROM %I.recovery_activation_review WHERE epoch=$1',arch)
  INTO review_digest USING ep;
 IF review_digest IS NOT NULL AND review_digest<>pre.archive_sha256
 THEN RAISE EXCEPTION 'activation review archive digest mismatch' USING ERRCODE='42501'; END IF;
 PERFORM e0034_restore.record_validation(arch,'activation',pre.archive_sha256,pre.operation_id,current_database());
END $$;

-- Attestation checks the plan before inserting the review. Bind that INSERT to the pre-fence archive as well.
CREATE OR REPLACE FUNCTION e0034_restore.require_review_archive() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF NOT EXISTS(SELECT FROM beta.recovery_epoch_fence e
    JOIN e0034_restore.fence_validation f ON f.archive='beta' AND f.prior_epoch=e.prior_epoch
    JOIN e0034_restore.validation_run r ON r.id=f.validation_id
    JOIN pg_database d ON d.datname=current_database()
    WHERE e.epoch=NEW.epoch AND r.archive_sha256=NEW.archive_sha256
      AND r.target_database=d.datname AND r.target_oid=d.oid)
 THEN RAISE EXCEPTION 'activation review archive digest mismatch' USING ERRCODE='42501'; END IF;
 RETURN NEW;
END $$;

-- Backup-role helpers. pg_dump -Fc as the backup role needs USAGE and SELECT on every table and sequence and nothing else.
-- Operator/superuser tool: runs GRANT as the caller. Not scheduling-mutating.
-- LOCK ORDER: no occurrence or proposal access; no lock needed.
CREATE OR REPLACE FUNCTION e0034_restore.grant_backup_read(role_arg name,schemas name[]) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE s name;
BEGIN
 FOREACH s IN ARRAY schemas LOOP
  EXECUTE format('GRANT USAGE ON SCHEMA %I TO %I',s,role_arg);
  EXECUTE format('GRANT SELECT ON ALL TABLES IN SCHEMA %I TO %I',s,role_arg);
  EXECUTE format('GRANT SELECT ON ALL SEQUENCES IN SCHEMA %I TO %I',s,role_arg);
 END LOOP;
END $$;
-- LOCK ORDER: read-only catalog report, no lock.
CREATE OR REPLACE FUNCTION e0034_restore.backup_gaps(role_arg name,arch name) RETURNS TABLE(relation text,problem text)
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT arch::text,'missing_schema_usage' WHERE NOT has_schema_privilege(role_arg,quote_ident(arch),'USAGE')
 UNION ALL
 SELECT c.oid::regclass::text,'missing_select' FROM pg_class c
  WHERE c.relnamespace=to_regnamespace(quote_ident(arch)) AND c.relkind IN ('r','p') AND NOT has_table_privilege(role_arg,c.oid,'SELECT')
 UNION ALL
 SELECT c.oid::regclass::text,'missing_sequence_select' FROM pg_class c
  WHERE c.relnamespace=to_regnamespace(quote_ident(arch))
  -- WHERE terms can be reordered. The privilege function rejects non-sequence OIDs.
  AND CASE WHEN c.relkind='S' THEN NOT has_sequence_privilege(role_arg,c.oid,'SELECT') ELSE false END
 UNION ALL
 SELECT c.oid::regclass::text,'writable' FROM pg_class c
  WHERE c.relnamespace=to_regnamespace(quote_ident(arch)) AND c.relkind IN ('r','p')
  AND has_table_privilege(role_arg,c.oid,'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
$$;
COMMIT;
