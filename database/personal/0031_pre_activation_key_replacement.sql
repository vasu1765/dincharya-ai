-- Only an unused, first planned cutover can be superseded with this incident procedure.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
SET LOCAL ROLE personal_executor;
CREATE TABLE beta.pre_activation_key_fence(
 prior_operation uuid PRIMARY KEY REFERENCES beta.cutover_final
);
CREATE TABLE beta.pre_activation_key_review(
 operation uuid PRIMARY KEY REFERENCES beta.cutover_review,
 prior_operation uuid NOT NULL REFERENCES beta.pre_activation_key_fence,
 new_stream uuid NOT NULL,
 incident_sha text NOT NULL CHECK(incident_sha ~ '^[0-9a-f]{64}$')
);
CREATE TRIGGER pre_activation_key_fence_immutable BEFORE UPDATE OR DELETE OR TRUNCATE
 ON beta.pre_activation_key_fence FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
CREATE TRIGGER pre_activation_key_review_immutable BEFORE UPDATE OR DELETE OR TRUNCATE
 ON beta.pre_activation_key_review FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
GRANT SELECT ON beta.pre_activation_key_fence,beta.pre_activation_key_review TO personal_backup;

-- A fresh install has no cutover to fence. A database with actual operation
-- history needs a different recovery procedure.
DO $$ BEGIN
 IF NOT pg_try_advisory_xact_lock(943821,1) OR NOT pg_try_advisory_xact_lock(943821,2)
 OR NOT pg_try_advisory_xact_lock(18890421)
 OR EXISTS(SELECT FROM pg_stat_activity WHERE datname=current_database()
           AND usename IN ('personal_gateway','personal_worker'))
 THEN RAISE EXCEPTION 'parked database required for replacement migration' USING ERRCODE='42501'; END IF;
END $$;
INSERT INTO beta.pre_activation_key_fence
 SELECT r.operation FROM beta.cutover_release r JOIN beta.cutover_progress p USING(operation)
 JOIN beta.authority a ON a.epoch=r.epoch
 WHERE a.enabled AND NOT p.started AND p.cursor_id=r.initial_cursor
 AND (SELECT count(*) FROM beta.cutover_release)=1
 AND NOT EXISTS(SELECT FROM beta.journal_intent)
 AND NOT EXISTS(SELECT FROM beta.journal_delivery_reservation)
 AND NOT EXISTS(SELECT FROM beta.lunar_profile)
 AND NOT EXISTS(SELECT FROM beta.recovery_epoch_fence);

DO $$ BEGIN
 IF EXISTS(SELECT FROM beta.cutover_release) AND NOT EXISTS(SELECT FROM beta.pre_activation_key_fence)
 THEN RAISE EXCEPTION 'existing authority is outside the pre-activation replacement scope' USING ERRCODE='42501'; END IF;
END $$;

CREATE OR REPLACE FUNCTION beta.cutover_baseline() RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE a beta.authority; r beta.cutover_release; pin text; cursor_value bigint;
 target text; part text; history jsonb:='{}';
BEGIN
 IF session_user NOT IN ('personal_cutover_reviewer','personal_cutover_executor','personal_backup') THEN
  RAISE EXCEPTION 'scoped cutover login required' USING ERRCODE='42501'; END IF;
 SELECT * INTO STRICT a FROM beta.authority WHERE singleton AND enabled;
 IF EXISTS(SELECT FROM beta.recovery_epoch_fence WHERE epoch=a.epoch)
 OR a.lookback<>interval '5 minutes' THEN
  RAISE EXCEPTION 'planned cutover requires ordinary authority and five minute catch-up' USING ERRCODE='42501'; END IF;
 SELECT * INTO r FROM beta.cutover_release WHERE epoch=a.epoch ORDER BY generation DESC LIMIT 1;
 IF FOUND THEN
  pin:=r.digest;
  SELECT cursor_id INTO STRICT cursor_value FROM beta.cutover_progress WHERE operation=r.operation;
 ELSE
  SELECT digest,cursor_id INTO STRICT pin,cursor_value FROM beta.live_release WHERE epoch=a.epoch AND profile='daily';
 END IF;
 PERFORM set_config('TimeZone','UTC',true);
 FOR target IN SELECT tablename FROM pg_tables WHERE schemaname='beta'
  AND tablename NOT IN ('cutover_review','cutover_cancel','pre_activation_key_review') ORDER BY tablename LOOP
  EXECUTE format('SELECT encode(sha256(convert_to(coalesce(string_agg(h,'''' ORDER BY h),''''),''UTF8'')),''hex'')
     FROM (SELECT encode(sha256(convert_to(to_jsonb(t)::text,''UTF8'')),''hex'') h FROM beta.%I t) rows',target)
     INTO part;
  history:=history || jsonb_build_object(target,part);
 END LOOP;
 RETURN jsonb_build_object('database',current_database(),'database_oid',
 (SELECT oid::text FROM pg_database WHERE datname=current_database()),
 'system',(SELECT system_identifier::text FROM pg_control_system()),
 'epoch',a.epoch,'owner',a.recipient,'bot',a.bot,'prior_digest',pin,'cursor',cursor_value,'history_sha256',
 encode(sha256(convert_to(history::text,'UTF8')),'hex'));
END $$;

CREATE FUNCTION beta.review_key_replacement(op uuid, plan_digest text, intent_digest text, incident text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE bad beta.cutover_release; q beta.cutover_review; i jsonb:=incident::jsonb;
BEGIN
 IF session_user<>'personal_cutover_reviewer' THEN
  RAISE EXCEPTION 'scoped cutover reviewer required' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 SELECT r.* INTO STRICT bad FROM beta.cutover_release r JOIN beta.pre_activation_key_fence f
  ON f.prior_operation=r.operation;
 SELECT * INTO STRICT q FROM beta.cutover_review
 WHERE operation=op AND plan_sha=plan_digest AND intent_sha=intent_digest;
 IF jsonb_typeof(i) IS DISTINCT FROM 'object'
 OR NOT i ?& ARRAY['old_final','old_stream','pre_archive','post_archive','new_stream','plan_sha256','operation']
 OR i - ARRAY['old_final','old_stream','pre_archive','post_archive','new_stream','plan_sha256','operation'] <> '{}'::jsonb
 OR i->>'old_final' IS DISTINCT FROM (SELECT final_sha FROM beta.cutover_final WHERE operation=bad.operation)
 OR i->>'pre_archive' IS DISTINCT FROM bad.archive_sha256
 OR i->>'post_archive' IS DISTINCT FROM q.plan->>'archive_sha256'
 OR i->>'plan_sha256' IS DISTINCT FROM q.plan_sha OR i->>'operation' IS DISTINCT FROM op::text
 OR i->>'old_stream' IS NULL OR i->>'new_stream' IS NULL
 OR (i->>'old_stream')::uuid=(i->>'new_stream')::uuid OR (i->>'new_stream')::uuid='00000000-0000-0000-0000-000000000000'
 OR q.plan->'baseline' IS DISTINCT FROM beta.cutover_baseline()
 OR q.plan->'baseline'->>'prior_digest' IS DISTINCT FROM bad.digest
 OR to_timestamp((q.plan->>'expires')::bigint)<=clock_timestamp()
 OR EXISTS(SELECT FROM beta.cutover_release WHERE generation>bad.generation)
 THEN RAISE EXCEPTION 'replacement review does not match the parked incident' USING ERRCODE='42501'; END IF;
 PERFORM set_config('synchronous_commit','on',true);
 INSERT INTO beta.pre_activation_key_review VALUES(op,bad.operation,(i->>'new_stream')::uuid,
     encode(sha256(convert_to(incident,'UTF8')),'hex')) ON CONFLICT(operation) DO NOTHING;
 IF NOT EXISTS(SELECT FROM beta.pre_activation_key_review WHERE operation=op
      AND incident_sha=encode(sha256(convert_to(incident,'UTF8')),'hex'))
 THEN RAISE EXCEPTION 'replacement evidence changed' USING ERRCODE='42501'; END IF;
END $$;

-- Keep approval and commit logic from 0030. The additional permit deliberately
-- leaves the legacy row, cutover markers, and scheduling epoch unchanged.
ALTER FUNCTION beta.commit_cutover(uuid,text,text) RENAME TO commit_cutover_reviewed;
REVOKE EXECUTE ON FUNCTION beta.commit_cutover_reviewed(uuid,text,text) FROM personal_cutover_executor;
CREATE FUNCTION beta.commit_cutover(op uuid, plan_digest text, intent_digest text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF session_user<>'personal_cutover_executor' THEN
  RAISE EXCEPTION 'scoped cutover executor required' USING ERRCODE='42501'; END IF;
 IF EXISTS(SELECT FROM beta.pre_activation_key_fence)
 AND NOT EXISTS(SELECT FROM beta.pre_activation_key_review q JOIN beta.cutover_final f USING(operation))
 AND NOT EXISTS(SELECT FROM beta.pre_activation_key_review WHERE operation=op)
 THEN RAISE EXCEPTION 'exact key replacement review required' USING ERRCODE='42501'; END IF;
 PERFORM beta.commit_cutover_reviewed(op,plan_digest,intent_digest);
END $$;
GRANT EXECUTE ON FUNCTION beta.commit_cutover(uuid,text,text) TO personal_cutover_executor;
GRANT EXECUTE ON FUNCTION beta.review_key_replacement(uuid,text,text,text) TO personal_cutover_reviewer;

ALTER FUNCTION beta.cutover_runtime_binding(text,uuid,text) RENAME TO cutover_binding_reviewed;
REVOKE EXECUTE ON FUNCTION beta.cutover_binding_reviewed(text,uuid,text) FROM personal_gateway;
CREATE FUNCTION beta.cutover_runtime_binding(pin text, op uuid, final_digest text)
RETURNS boolean LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT beta.cutover_binding_reviewed(pin,op,final_digest)
 AND NOT EXISTS(SELECT FROM beta.pre_activation_key_fence WHERE prior_operation=op)
 AND (NOT EXISTS(SELECT FROM beta.pre_activation_key_fence)
      OR EXISTS(SELECT FROM beta.pre_activation_key_review q JOIN beta.cutover_final f USING(operation)))
$$;
GRANT EXECUTE ON FUNCTION beta.cutover_runtime_binding(text,uuid,text) TO personal_gateway;

CREATE FUNCTION beta.replacement_stream_binding(stream uuid)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT session_user IN ('personal_gateway','personal_cutover_reviewer','personal_cutover_executor')
 AND (NOT EXISTS(SELECT FROM beta.pre_activation_key_fence)
      OR EXISTS(SELECT FROM beta.pre_activation_key_review q JOIN beta.cutover_final f USING(operation)
                WHERE q.new_stream=stream))
$$;
GRANT EXECUTE ON FUNCTION beta.replacement_stream_binding(uuid) TO personal_gateway,personal_cutover_reviewer,personal_cutover_executor;
COMMIT;
