-- EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE. Stage 1 conflict override, restore validator (Blocker 3).
-- Not a migration. Not part of database/personal. Installs ONLY schema e0034_restore; it never alters an archive table
-- except through install_fence_precondition(), which adds one trigger to <archive>.recovery_epoch_fence.
--
-- Problem: beta.fence_restore() (0020:28-41) disables every future enabled occurrence. If the first validation ran after the
-- fence, an invalid future overlap authorization would be invisible. This file therefore provides:
--   violations(arch)            read-only validator over an archive-loaded schema (arch may be 'beta' on a real target)
--   record_validation(arch,st)  immutable evidence row for stage pre_fence | post_fence | activation
--   fence_with_validation(arch) records pre_fence evidence, THEN calls <arch>.fence_restore() (unchanged)
--   install_fence_precondition  trigger: a bare fence_restore() is refused unless matching pre_fence evidence exists
--   activation_guard(arch)      refuses activation unless pre-fence evidence is clean, post-fence evidence is clean,
--                               the 0034 layout is present and a fresh recheck is clean
-- The validator lives OUTSIDE the archive, so an archive that omits evidence tables cannot also omit the validator.
-- Contract with the (not yet written) experimental 0034 migration is listed in README.md.
\set ON_ERROR_STOP on
BEGIN;
DO $$ BEGIN
 IF current_setting('server_version_num')::int/10000 < 17 THEN RAISE EXCEPTION 'PostgreSQL 17 required'; END IF;
END $$;
CREATE SCHEMA e0034_restore;

-- Outcomes of a journal marker that count as an accepted override. OPEN: align with the real 0034 marker vocabulary.
CREATE FUNCTION e0034_restore.accepting_outcomes() RETURNS text[]
LANGUAGE sql IMMUTABLE AS $$ SELECT ARRAY['accept_override','accepted'] $$;

-- Canonical text of one disclosed pair. NULL never collapses into a separator. OPEN: the real override-v2 preimage differs.
CREATE FUNCTION e0034_restore.pair_canon(ord integer,new_rule uuid,new_starts timestamptz,new_occ bigint,new_gen integer,
 partner_occ bigint,partner_gen integer,partner_starts timestamptz,partner_ends timestamptz) RETURNS text
LANGUAGE sql STABLE AS $$
 SELECT concat_ws('|',ord::text,coalesce(new_rule::text,'~'),
  coalesce((extract(epoch FROM new_starts)*1000000)::bigint::text,'~'),coalesce(new_occ::text,'~'),coalesce(new_gen::text,'~'),
  coalesce(partner_occ::text,'~'),coalesce(partner_gen::text,'~'),
  coalesce((extract(epoch FROM partner_starts)*1000000)::bigint::text,'~'),
  coalesce((extract(epoch FROM partner_ends)*1000000)::bigint::text,'~'))
$$;

CREATE FUNCTION e0034_restore.has_rel(arch name,rel name) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT to_regclass(format('%I.%I',arch,rel)) IS NOT NULL $$;
CREATE FUNCTION e0034_restore.has_col(arch name,rel name,col name) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT EXISTS(SELECT FROM pg_attribute WHERE attrelid=to_regclass(format('%I.%I',arch,rel))
  AND attname=col AND attnum>0 AND NOT attisdropped) $$;

-- Layout detection. A pre-0034 archive has neither stamps, generations nor override tables.
CREATE FUNCTION e0034_restore.stamp_layout(arch name) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT e0034_restore.has_col(arch,'occurrence','override_offer') OR e0034_restore.has_col(arch,'occurrence','generation')
  OR e0034_restore.has_rel(arch,'override_offer') OR e0034_restore.has_rel(arch,'override_pair') $$;
CREATE FUNCTION e0034_restore.layout(arch name) RETURNS text
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT CASE WHEN e0034_restore.stamp_layout(arch) THEN '0034' ELSE 'pre0034' END $$;

-- Digest of one offer's frozen pair set, as the validator recomputes it.
CREATE FUNCTION e0034_restore.pair_set_digest(arch name,offer_arg uuid) RETURNS text
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
DECLARE d text;
BEGIN
 EXECUTE format($q$SELECT encode(sha256(convert_to(string_agg(e0034_restore.pair_canon(q.ord,q.new_rule,q.new_starts,
   q.new_occurrence,q.new_generation,q.partner_occurrence,q.partner_generation,q.partner_starts,q.partner_ends),';' ORDER BY q.ord),
   'UTF8')),'hex') FROM %I.override_pair q WHERE q.offer=$1$q$,arch) INTO d USING offer_arg;
 RETURN d;
END $$;

-- Digest of every occurrence row, including stamps and generations when present.
CREATE FUNCTION e0034_restore.occurrence_digest(arch name) RETURNS text
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
DECLARE d text;
BEGIN
 EXECUTE format($q$SELECT encode(sha256(convert_to(coalesce(string_agg(concat_ws('|',o.id,
   (extract(epoch FROM o.starts)*1000000)::bigint,o.enabled,coalesce(to_jsonb(o)->>'generation','-'),
   coalesce(to_jsonb(o)->>'override_offer','-')),';' ORDER BY o.id),''),'UTF8')),'hex') FROM %I.occurrence o$q$,arch) INTO d;
 RETURN d;
END $$;

-- THE VALIDATOR. Read-only. Examines ALL enabled rows (elapsed and future). Fails closed: a missing evidence table or column
-- is itself a violation (kind evidence_missing) and suppresses the data checks. Never raises on bad archive contents.
--   unauthorized_overlap  an enabled pair (same start, or overlapping [) durations) lacking a complete authorization chain
--   orphan_stamp          an enabled stamped row whose stamp lacks the same chain
-- Chain per pair row: offer consumed; recomputed pair-set digest = offer digest; journal intent (offer id, digest, decision,
-- epoch, operation) exists; journal marker with an accepting outcome exists; pair row names the REAL occurrence ids AND enable
-- generations of both rows; the new row's stamp equals the offer.
CREATE FUNCTION e0034_restore.violations(arch name)
RETURNS TABLE(kind text,reason text,occurrence_a bigint,occurrence_b bigint,offer uuid)
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
DECLARE missing text[]:='{}'; stamp boolean; item text; q text; pair_src text; offer_src text;
BEGIN
 IF arch IS NULL OR to_regnamespace(quote_ident(arch)) IS NULL THEN
  RAISE EXCEPTION 'archive schema is absent' USING ERRCODE='3F000'; END IF;
 stamp:=e0034_restore.stamp_layout(arch);
 FOREACH item IN ARRAY ARRAY['authority.epoch','authority.enabled','recovery_epoch_fence.epoch','recovery_epoch_fence.prior_epoch',
   'recovery_epoch_fence.fenced_at','occurrence.id','occurrence.starts','occurrence.ends','occurrence.enabled',
   'journal_intent.operation','journal_intent.event','journal_intent.epoch','journal_intent.binding_text',
   'journal_operation.operation','journal_operation.outcome'] LOOP
  IF NOT e0034_restore.has_col(arch,split_part(item,'.',1),split_part(item,'.',2)) THEN missing:=missing||item; END IF;
 END LOOP;
 IF stamp THEN
  FOREACH item IN ARRAY ARRAY['occurrence.generation','occurrence.override_offer','override_offer.id','override_offer.epoch',
    'override_offer.state','override_offer.digest','override_offer.operation','override_pair.offer','override_pair.ord',
    'override_pair.new_rule','override_pair.new_starts','override_pair.new_occurrence','override_pair.new_generation',
    'override_pair.partner_occurrence','override_pair.partner_generation','override_pair.partner_starts',
    'override_pair.partner_ends'] LOOP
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
   'NULL::bigint AS new_occurrence,NULL::integer AS new_generation,NULL::bigint AS partner_occurrence,'
   'NULL::integer AS partner_generation,NULL::timestamptz AS partner_starts,NULL::timestamptz AS partner_ends WHERE false)';
  offer_src:='(SELECT NULL::uuid AS id,NULL::uuid AS epoch,NULL::text AS state,NULL::text AS digest,NULL::uuid AS operation WHERE false)';
 END IF;
 q:=$q$
 WITH occ AS (SELECT o.id,o.starts,o.ends,@GEN@ AS gen,@STAMP@ AS stamp FROM @S@.occurrence o WHERE o.enabled),
 jb AS (SELECT j.operation,j.event,j.epoch,CASE WHEN j.binding_text IS JSON OBJECT THEN j.binding_text::jsonb END AS b
        FROM @S@.journal_intent j),
 pdig AS (SELECT q.offer,encode(sha256(convert_to(string_agg(e0034_restore.pair_canon(q.ord,q.new_rule,q.new_starts,
        q.new_occurrence,q.new_generation,q.partner_occurrence,q.partner_generation,q.partner_starts,q.partner_ends),';'
        ORDER BY q.ord),'UTF8')),'hex') AS d FROM @PAIR@ q GROUP BY q.offer),
 oe AS (SELECT f.id AS offer,(f.state='consumed') AS consumed,(f.digest IS NOT NULL AND f.digest=p.d) AS digest_ok,
        EXISTS(SELECT 1 FROM jb WHERE jb.operation=f.operation AND jb.epoch=f.epoch
          AND jb.event IN ('approval_consumption','occurrence_review')
          AND jb.b->'object'->>'offer_id'=f.id::text AND jb.b->'object'->>'digest_sha256'=f.digest
          AND jb.b->'object'->>'decision'='accept_override') AS intent_ok,
        EXISTS(SELECT 1 FROM @S@.journal_operation m WHERE m.operation=f.operation
          AND m.outcome=ANY(e0034_restore.accepting_outcomes())) AS marker_ok
        FROM @OFFER@ f LEFT JOIN pdig p ON p.offer=f.id),
 pe AS (SELECT q.offer,q.ord,q.new_occurrence AS na,q.new_generation AS ng,q.partner_occurrence AS pa,
        q.partner_generation AS pg,coalesce(oe.consumed,false) AS consumed,coalesce(oe.digest_ok,false) AS digest_ok,
        coalesce(oe.intent_ok,false) AS intent_ok,coalesce(oe.marker_ok,false) AS marker_ok
        FROM @PAIR@ q LEFT JOIN oe ON oe.offer=q.offer),
 ov AS (SELECT x.id AS xa,y.id AS ya,x.gen AS xg,y.gen AS yg FROM occ x JOIN occ y ON x.id<y.id
        AND (x.starts=y.starts OR (x.ends IS NOT NULL AND y.ends IS NOT NULL
             AND tstzrange(x.starts,x.ends,'[)') && tstzrange(y.starts,y.ends,'[)')))),
 cand AS (SELECT ov.xa,ov.ya,p.consumed,p.digest_ok,p.intent_ok,p.marker_ok,
        ((p.na=ov.xa AND p.ng=ov.xg AND p.pa=ov.ya AND p.pg=ov.yg)
         OR (p.na=ov.ya AND p.ng=ov.yg AND p.pa=ov.xa AND p.pg=ov.xg)) AS gen_ok,
        EXISTS(SELECT 1 FROM occ n WHERE n.id=p.na AND n.stamp=p.offer) AS stamp_ok
        FROM ov JOIN pe p ON (p.na=ov.xa AND p.pa=ov.ya) OR (p.na=ov.ya AND p.pa=ov.xa))
 SELECT 'unauthorized_overlap'::text,
  CASE WHEN NOT EXISTS(SELECT 1 FROM cand c WHERE c.xa=ov.xa AND c.ya=ov.ya) THEN 'no_grant'
   WHEN NOT EXISTS(SELECT 1 FROM cand c WHERE c.xa=ov.xa AND c.ya=ov.ya AND c.gen_ok) THEN 'generation_mismatch'
   WHEN NOT EXISTS(SELECT 1 FROM cand c WHERE c.xa=ov.xa AND c.ya=ov.ya AND c.gen_ok AND c.stamp_ok) THEN 'stamp_mismatch'
   WHEN NOT EXISTS(SELECT 1 FROM cand c WHERE c.xa=ov.xa AND c.ya=ov.ya AND c.gen_ok AND c.stamp_ok AND c.consumed)
     THEN 'offer_not_consumed'
   WHEN NOT EXISTS(SELECT 1 FROM cand c WHERE c.xa=ov.xa AND c.ya=ov.ya AND c.gen_ok AND c.stamp_ok AND c.consumed
     AND c.digest_ok) THEN 'digest_mismatch'
   WHEN NOT EXISTS(SELECT 1 FROM cand c WHERE c.xa=ov.xa AND c.ya=ov.ya AND c.gen_ok AND c.stamp_ok AND c.consumed
     AND c.digest_ok AND c.intent_ok) THEN 'journal_intent_missing'
   ELSE 'journal_marker_missing' END,
  ov.xa,ov.ya,NULL::uuid
 FROM ov WHERE NOT EXISTS(SELECT 1 FROM cand c WHERE c.xa=ov.xa AND c.ya=ov.ya AND c.gen_ok AND c.stamp_ok AND c.consumed
   AND c.digest_ok AND c.intent_ok AND c.marker_ok)
 UNION ALL
 SELECT 'orphan_stamp'::text,
  CASE WHEN NOT EXISTS(SELECT 1 FROM pe p WHERE p.offer=o.stamp AND p.na=o.id) THEN 'no_grant'
   WHEN NOT EXISTS(SELECT 1 FROM pe p WHERE p.offer=o.stamp AND p.na=o.id AND p.ng=o.gen) THEN 'generation_mismatch'
   WHEN NOT EXISTS(SELECT 1 FROM pe p WHERE p.offer=o.stamp AND p.na=o.id AND p.ng=o.gen AND p.consumed)
     THEN 'offer_not_consumed'
   WHEN NOT EXISTS(SELECT 1 FROM pe p WHERE p.offer=o.stamp AND p.na=o.id AND p.ng=o.gen AND p.consumed AND p.digest_ok)
     THEN 'digest_mismatch'
   WHEN NOT EXISTS(SELECT 1 FROM pe p WHERE p.offer=o.stamp AND p.na=o.id AND p.ng=o.gen AND p.consumed AND p.digest_ok
     AND p.intent_ok) THEN 'journal_intent_missing'
   ELSE 'journal_marker_missing' END,
  o.id,NULL::bigint,o.stamp
 FROM occ o WHERE o.stamp IS NOT NULL AND NOT EXISTS(SELECT 1 FROM pe p WHERE p.offer=o.stamp AND p.na=o.id AND p.ng=o.gen
   AND p.consumed AND p.digest_ok AND p.intent_ok AND p.marker_ok)$q$;
 q:=replace(replace(replace(replace(replace(q,'@S@',quote_ident(arch)),'@PAIR@',pair_src),'@OFFER@',offer_src),
   '@GEN@',CASE WHEN stamp THEN 'o.generation' ELSE '1' END),
   '@STAMP@',CASE WHEN stamp THEN 'o.override_offer' ELSE 'NULL::uuid' END);
 RETURN QUERY EXECUTE q;
END $$;

-- Immutable evidence of every validation run.
CREATE TABLE e0034_restore.validation_run (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 archive name NOT NULL,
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
CREATE FUNCTION e0034_restore.evidence_immutable() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN RAISE EXCEPTION 'restore validation evidence is immutable' USING ERRCODE='42501'; END $$;
CREATE TRIGGER validation_run_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON e0034_restore.validation_run
 FOR EACH STATEMENT EXECUTE FUNCTION e0034_restore.evidence_immutable();

-- Run the validator and persist the result. Returns the violation count; never raises on violations (the caller decides).
-- pre_fence is refused once the authority epoch is fenced (55000); post_fence and activation require a fenced, disabled target.
CREATE FUNCTION e0034_restore.record_validation(arch name,stage_arg text) RETURNS integer
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; en boolean; n integer; fenced boolean; vd text; en_count bigint; fut_count bigint;
BEGIN
 IF stage_arg NOT IN ('pre_fence','post_fence','activation') THEN
  RAISE EXCEPTION 'unknown validation stage' USING ERRCODE='22023'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 EXECUTE format('SELECT count(*) FROM %I.authority',arch) INTO n;
 IF n<>1 THEN RAISE EXCEPTION 'exactly one authority row required' USING ERRCODE='22023'; END IF;
 EXECUTE format('SELECT epoch,enabled FROM %I.authority',arch) INTO ep,en;
 EXECUTE format('SELECT EXISTS(SELECT FROM %I.recovery_epoch_fence WHERE epoch=$1)',arch) INTO fenced USING ep;
 IF stage_arg='pre_fence' AND fenced THEN
  RAISE EXCEPTION 'pre-fence validation must run before fence_restore' USING ERRCODE='55000'; END IF;
 IF stage_arg<>'pre_fence' AND NOT fenced THEN
  RAISE EXCEPTION 'target is not fenced' USING ERRCODE='55000'; END IF;
 IF stage_arg<>'pre_fence' AND en THEN
  RAISE EXCEPTION 'fenced authority is already enabled' USING ERRCODE='42501'; END IF;
 SELECT count(*),encode(sha256(convert_to(coalesce(string_agg(concat_ws('|',v.kind,v.reason,v.occurrence_a,v.occurrence_b,
   v.offer),';' ORDER BY v.kind,v.reason,v.occurrence_a,v.occurrence_b,v.offer),''),'UTF8')),'hex')
  INTO n,vd FROM e0034_restore.violations(arch) v;
 EXECUTE format('SELECT count(*) FILTER (WHERE enabled),count(*) FILTER (WHERE enabled AND starts>clock_timestamp()) FROM %I.occurrence',
   arch) INTO en_count,fut_count;
 INSERT INTO e0034_restore.validation_run(archive,stage,layout,authority_epoch,enabled_occurrences,future_enabled_occurrences,
   violation_count,violations_sha256,occurrence_sha256)
 VALUES(arch,stage_arg,e0034_restore.layout(arch),ep,en_count,fut_count,n,vd,e0034_restore.occurrence_digest(arch));
 RETURN n;
END $$;

-- Pre-fence validation, then the unchanged fence in the same transaction. Returns the PRE-fence violation count.
CREATE FUNCTION e0034_restore.fence_with_validation(arch name) RETURNS integer
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
DECLARE n integer;
BEGIN
 n:=e0034_restore.record_validation(arch,'pre_fence');
 EXECUTE format('SELECT %I.fence_restore()',arch);
 RETURN n;
END $$;

-- A bare fence_restore() is refused unless the latest pre_fence evidence for the current epoch matches the current occurrence
-- content. The fence row is inserted before any row is disabled (0020:31-32), so the refusal happens before any disabling.
-- The evidence may itself record violations: fencing is the containment step and must stay possible.
CREATE FUNCTION e0034_restore.require_prefence_evidence() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE arch name:=TG_ARGV[0]; ep uuid; r e0034_restore.validation_run;
BEGIN
 EXECUTE format('SELECT epoch FROM %I.authority',arch) INTO ep;
 IF NEW.prior_epoch IS DISTINCT FROM ep THEN
  RAISE EXCEPTION 'fence prior epoch does not match the restored authority' USING ERRCODE='42501'; END IF;
 SELECT * INTO r FROM e0034_restore.validation_run
  WHERE archive=arch AND stage='pre_fence' AND authority_epoch=ep ORDER BY id DESC LIMIT 1;
 IF NOT FOUND THEN
  RAISE EXCEPTION 'pre-fence validation required before fence_restore' USING ERRCODE='42501'; END IF;
 IF r.occurrence_sha256 IS DISTINCT FROM e0034_restore.occurrence_digest(arch) THEN
  RAISE EXCEPTION 'archive changed since pre-fence validation' USING ERRCODE='42501'; END IF;
 RETURN NEW;
END $$;
CREATE FUNCTION e0034_restore.install_fence_precondition(arch name) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 EXECUTE format('DROP TRIGGER IF EXISTS e0034_prefence_evidence ON %I.recovery_epoch_fence',arch);
 EXECUTE format('CREATE TRIGGER e0034_prefence_evidence BEFORE INSERT ON %I.recovery_epoch_fence FOR EACH ROW '
  'EXECUTE FUNCTION e0034_restore.require_prefence_evidence(%L)',arch,arch);
END $$;

-- ACTIVATION GUARD. Intended call site: the replaced beta.check_activation_plan (0024:66), so that
-- activate_recovered_epoch (0026) and attest_recovery_activation (0024) both pass through it. Every refusal is 42501.
-- Pre-fence violations can never be cleared by later fencing, disabling, or re-validation.
CREATE FUNCTION e0034_restore.activation_guard(arch name DEFAULT 'beta') RETURNS void
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; en boolean; f_epoch uuid; f_prior uuid; f_at timestamptz; n_pre integer; n_pre_bad integer; n_before integer;
 n_post integer; n_post_bad integer; n_post_0034 integer; bad integer;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 EXECUTE format('SELECT epoch,enabled FROM %I.authority',arch) INTO ep,en;
 EXECUTE format('SELECT epoch,prior_epoch,fenced_at FROM %I.recovery_epoch_fence WHERE epoch=$1',arch)
  INTO f_epoch,f_prior,f_at USING ep;
 IF en OR f_epoch IS NULL THEN
  RAISE EXCEPTION 'activation target is not fenced and disabled' USING ERRCODE='42501'; END IF;
 SELECT count(*),count(*) FILTER (WHERE violation_count>0),count(*) FILTER (WHERE recorded_at<=f_at)
  INTO n_pre,n_pre_bad,n_before FROM e0034_restore.validation_run
  WHERE archive=arch AND stage='pre_fence' AND authority_epoch=f_prior;
 IF n_pre=0 THEN RAISE EXCEPTION 'pre-fence validation evidence missing' USING ERRCODE='42501'; END IF;
 IF n_pre_bad>0 THEN RAISE EXCEPTION 'pre-fence validation recorded authorization violations' USING ERRCODE='42501'; END IF;
 IF n_before<>n_pre THEN RAISE EXCEPTION 'pre-fence validation did not precede the fence' USING ERRCODE='42501'; END IF;
 SELECT count(*),count(*) FILTER (WHERE violation_count>0),count(*) FILTER (WHERE layout='0034')
  INTO n_post,n_post_bad,n_post_0034 FROM e0034_restore.validation_run
  WHERE archive=arch AND stage='post_fence' AND authority_epoch=ep AND recorded_at>=f_at;
 IF n_post=0 THEN RAISE EXCEPTION 'post-fence validation evidence missing' USING ERRCODE='42501'; END IF;
 IF n_post_bad>0 THEN RAISE EXCEPTION 'post-fence validation recorded authorization violations' USING ERRCODE='42501'; END IF;
 IF n_post_0034=0 THEN
  RAISE EXCEPTION 'post-fence validation on the 0034 layout missing' USING ERRCODE='42501'; END IF;
 IF e0034_restore.layout(arch)<>'0034' THEN
  RAISE EXCEPTION 'activation requires the 0034 schema layout' USING ERRCODE='42501'; END IF;
 SELECT count(*) INTO bad FROM e0034_restore.violations(arch);
 IF bad>0 THEN
  RAISE EXCEPTION 'authorization violations present at activation: %',bad USING ERRCODE='42501'; END IF;
 PERFORM e0034_restore.record_validation(arch,'activation');
END $$;

-- Backup-role helpers. pg_dump -Fc as the backup role needs USAGE and SELECT on every table and sequence and nothing else.
CREATE FUNCTION e0034_restore.grant_backup_read(role_arg name,schemas name[]) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE s name;
BEGIN
 FOREACH s IN ARRAY schemas LOOP
  EXECUTE format('GRANT USAGE ON SCHEMA %I TO %I',s,role_arg);
  EXECUTE format('GRANT SELECT ON ALL TABLES IN SCHEMA %I TO %I',s,role_arg);
  EXECUTE format('GRANT SELECT ON ALL SEQUENCES IN SCHEMA %I TO %I',s,role_arg);
 END LOOP;
END $$;
CREATE FUNCTION e0034_restore.backup_gaps(role_arg name,arch name) RETURNS TABLE(relation text,problem text)
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT arch::text,'missing_schema_usage' WHERE NOT has_schema_privilege(role_arg,quote_ident(arch),'USAGE')
 UNION ALL
 SELECT c.oid::regclass::text,'missing_select' FROM pg_class c
  WHERE c.relnamespace=to_regnamespace(quote_ident(arch)) AND c.relkind IN ('r','p') AND NOT has_table_privilege(role_arg,c.oid,'SELECT')
 UNION ALL
 SELECT c.oid::regclass::text,'missing_sequence_select' FROM pg_class c
  WHERE c.relnamespace=to_regnamespace(quote_ident(arch)) AND c.relkind='S' AND NOT has_sequence_privilege(role_arg,c.oid,'SELECT')
 UNION ALL
 SELECT c.oid::regclass::text,'writable' FROM pg_class c
  WHERE c.relnamespace=to_regnamespace(quote_ident(arch)) AND c.relkind IN ('r','p')
  AND has_table_privilege(role_arg,c.oid,'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
$$;

REVOKE ALL ON SCHEMA e0034_restore FROM PUBLIC;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA e0034_restore FROM PUBLIC;
COMMIT;
