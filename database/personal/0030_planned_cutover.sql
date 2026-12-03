-- Planned release renewal keeps the scheduling epoch and immutable legacy history.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
CREATE ROLE personal_cutover_reviewer NOLOGIN;
CREATE ROLE personal_cutover_executor NOLOGIN;
GRANT CONNECT ON DATABASE dincharya_personal_candidate TO personal_cutover_reviewer,personal_cutover_executor;
GRANT USAGE ON SCHEMA beta TO personal_cutover_reviewer,personal_cutover_executor;
GRANT EXECUTE ON FUNCTION pg_catalog.pg_control_system() TO personal_executor;
SET LOCAL ROLE personal_executor;

CREATE TABLE beta.cutover_review(
 operation uuid PRIMARY KEY,
 plan jsonb NOT NULL,
 plan_sha text NOT NULL UNIQUE,
 intent_sha text NOT NULL UNIQUE
);
CREATE TABLE beta.cutover_release(
 operation uuid PRIMARY KEY REFERENCES beta.cutover_review,
 generation bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
 epoch uuid NOT NULL,
 prior_digest text NOT NULL UNIQUE,
 digest text NOT NULL UNIQUE,
 opens timestamptz NOT NULL,
 closes timestamptz NOT NULL,
 archive_sha256 text NOT NULL UNIQUE,
 initial_cursor bigint NOT NULL
);
CREATE TABLE beta.cutover_cancel(
 operation uuid PRIMARY KEY,
 plan_sha text NOT NULL,
 intent_sha text NOT NULL
);
CREATE TABLE beta.cutover_final(
 operation uuid PRIMARY KEY REFERENCES beta.cutover_release,
 final_sha text NOT NULL UNIQUE
);
CREATE TABLE beta.cutover_progress(
 operation uuid PRIMARY KEY REFERENCES beta.cutover_final,
 started boolean NOT NULL DEFAULT false,
 cursor_id bigint NOT NULL
);
CREATE TRIGGER cutover_review_immutable BEFORE UPDATE OR DELETE OR TRUNCATE
 ON beta.cutover_review FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
CREATE TRIGGER cutover_release_immutable BEFORE UPDATE OR DELETE OR TRUNCATE
 ON beta.cutover_release FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
CREATE TRIGGER cutover_final_immutable BEFORE UPDATE OR DELETE OR TRUNCATE
 ON beta.cutover_final FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
CREATE TRIGGER cutover_cancel_immutable BEFORE UPDATE OR DELETE OR TRUNCATE
 ON beta.cutover_cancel FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
GRANT SELECT ON beta.cutover_review,beta.cutover_release,beta.cutover_final,beta.cutover_progress,beta.cutover_cancel TO personal_backup;
GRANT SELECT ON SEQUENCE beta.cutover_release_generation_seq TO personal_backup;

CREATE FUNCTION beta.cutover_baseline() RETURNS jsonb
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
  AND tablename NOT IN ('cutover_review','cutover_cancel') ORDER BY tablename LOOP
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

CREATE FUNCTION beta.review_cutover(op uuid, raw text, plan_digest text, intent_digest text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE p jsonb:=raw::jsonb;
BEGIN
 IF session_user<>'personal_cutover_reviewer' OR op IS NULL
 OR plan_digest IS DISTINCT FROM encode(sha256(convert_to(raw,'UTF8')),'hex')
 OR intent_digest IS NULL OR intent_digest !~ '^[0-9a-f]{64}$'
 OR jsonb_typeof(p) IS DISTINCT FROM 'object'
 OR NOT p ?& ARRAY['baseline','archive_sha256','restore_proof_sha256','approval_sha256','revision','opens','closes','expires']
 OR p - ARRAY['baseline','archive_sha256','restore_proof_sha256','approval_sha256','revision','opens','closes','expires'] <> '{}'::jsonb
 OR coalesce(p->>'archive_sha256','') !~ '^[0-9a-f]{64}$'
 OR coalesce(p->>'restore_proof_sha256','') !~ '^[0-9a-f]{64}$'
 OR coalesce(p->>'approval_sha256','') !~ '^[0-9a-f]{64}$'
 OR coalesce(p->>'revision','') !~ '^[0-9a-f]{40}$'
 OR coalesce(p->>'opens','') !~ '^[0-9]{10}$'
 OR coalesce(p->>'closes','') !~ '^[0-9]{10}$'
 OR coalesce(p->>'expires','') !~ '^[0-9]{10}$'
 OR (p->>'closes')::bigint-(p->>'opens')::bigint<>604800
 OR to_timestamp((p->>'expires')::bigint)<=clock_timestamp()
 OR (p->>'expires')::bigint>(p->>'opens')::bigint
 OR EXISTS(SELECT FROM beta.cutover_cancel WHERE operation=op)
 OR p->'baseline' IS DISTINCT FROM beta.cutover_baseline()
 THEN RAISE EXCEPTION 'invalid cutover review' USING ERRCODE='42501'; END IF;
 INSERT INTO beta.cutover_review VALUES(op,p,plan_digest,intent_digest)
 ON CONFLICT(operation) DO NOTHING;
 IF NOT EXISTS(SELECT FROM beta.cutover_review WHERE operation=op AND plan_sha=plan_digest AND intent_sha=intent_digest)
 THEN RAISE EXCEPTION 'conflicting review' USING ERRCODE='42501'; END IF;
END $$;

CREATE FUNCTION beta.commit_cutover(op uuid, plan_digest text, intent_digest text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE p jsonb; baseline jsonb;
BEGIN
 IF session_user<>'personal_cutover_executor' THEN
  RAISE EXCEPTION 'scoped cutover executor required' USING ERRCODE='42501'; END IF;
 IF NOT pg_try_advisory_xact_lock(943821,1) OR NOT pg_try_advisory_xact_lock(943821,2)
 OR NOT pg_try_advisory_xact_lock(18890421) THEN
  RAISE EXCEPTION 'gateway, worker or authority mutation active' USING ERRCODE='42501'; END IF;
 IF EXISTS(SELECT FROM pg_stat_activity WHERE datname=current_database() AND usename IN ('personal_worker','personal_gateway'))
 OR EXISTS(SELECT FROM beta.slot WHERE state='sending')
 OR EXISTS(SELECT FROM beta.ui_call WHERE state='reserved') THEN
  RAISE EXCEPTION 'runtime connections or unsettled sends require inspection' USING ERRCODE='42501'; END IF;
 SELECT plan INTO STRICT p FROM beta.cutover_review
 WHERE operation=op AND plan_sha=plan_digest AND intent_sha=intent_digest;
 IF to_timestamp((p->>'expires')::bigint)<=clock_timestamp()
 OR EXISTS(SELECT FROM beta.cutover_cancel WHERE operation=op)
 OR EXISTS(SELECT FROM beta.cutover_release WHERE operation=op OR digest=p->>'approval_sha256'
           OR archive_sha256=p->>'archive_sha256')
 OR EXISTS(SELECT FROM beta.live_release WHERE digest=p->>'approval_sha256')
 THEN RAISE EXCEPTION 'expired or consumed cutover' USING ERRCODE='42501'; END IF;
 baseline:=beta.cutover_baseline();
 IF p->'baseline' IS DISTINCT FROM baseline
 OR to_timestamp((p->>'expires')::bigint)<=clock_timestamp()
 THEN RAISE EXCEPTION 'stale cutover baseline' USING ERRCODE='42501'; END IF;
 PERFORM set_config('synchronous_commit','on',true);
 INSERT INTO beta.cutover_release(operation,epoch,prior_digest,digest,opens,closes,archive_sha256,initial_cursor)
 VALUES(op,(baseline->>'epoch')::uuid,baseline->>'prior_digest',p->>'approval_sha256',
 to_timestamp((p->>'opens')::bigint),to_timestamp((p->>'closes')::bigint),p->>'archive_sha256',(baseline->>'cursor')::bigint);
END $$;

CREATE FUNCTION beta.cancel_cutover(op uuid, raw text, plan_digest text, intent_digest text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE p jsonb:=raw::jsonb;
BEGIN
 IF session_user<>'personal_cutover_reviewer'
 OR plan_digest IS DISTINCT FROM encode(sha256(convert_to(raw,'UTF8')),'hex')
 OR intent_digest IS NULL OR intent_digest !~ '^[0-9a-f]{64}$'
 OR p->'baseline'->>'system' IS DISTINCT FROM (SELECT system_identifier::text FROM pg_control_system())
 OR p->'baseline'->>'database_oid' IS DISTINCT FROM (SELECT oid::text FROM pg_database WHERE datname=current_database())
 THEN RAISE EXCEPTION 'exact target and scoped reviewer required' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 IF EXISTS(SELECT FROM beta.cutover_release WHERE operation=op)
 OR EXISTS(SELECT FROM beta.cutover_review WHERE operation=op
           AND (plan_sha,intent_sha) IS DISTINCT FROM (plan_digest,intent_digest))
 THEN RAISE EXCEPTION 'committed or mismatched cutover' USING ERRCODE='42501'; END IF;
 PERFORM set_config('synchronous_commit','on',true);
 INSERT INTO beta.cutover_cancel VALUES(op,plan_digest,intent_digest) ON CONFLICT(operation) DO NOTHING;
 IF NOT EXISTS(SELECT FROM beta.cutover_cancel WHERE operation=op AND plan_sha=plan_digest AND intent_sha=intent_digest)
 THEN RAISE EXCEPTION 'conflicting cutover cancellation' USING ERRCODE='42501'; END IF;
END $$;

CREATE FUNCTION beta.cutover_committed(op uuid, plan_digest text, intent_digest text)
RETURNS boolean LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT session_user IN ('personal_cutover_reviewer','personal_cutover_executor') AND EXISTS(
 SELECT FROM beta.cutover_release r JOIN beta.cutover_review q USING(operation)
 WHERE q.operation=op AND q.plan_sha=plan_digest AND q.intent_sha=intent_digest
 AND q.plan->'baseline'->>'system'=(SELECT system_identifier::text FROM pg_control_system())
 AND q.plan->'baseline'->>'database_oid'=(SELECT oid::text FROM pg_database WHERE datname=current_database()))
$$;

CREATE FUNCTION beta.finalize_cutover(op uuid, plan_digest text, intent_digest text, final_digest text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF session_user<>'personal_cutover_reviewer' OR NOT beta.cutover_committed(op,plan_digest,intent_digest)
 OR final_digest IS NULL OR final_digest !~ '^[0-9a-f]{64}$' THEN
  RAISE EXCEPTION 'exact committed cutover required' USING ERRCODE='42501'; END IF;
 PERFORM set_config('synchronous_commit','on',true);
 INSERT INTO beta.cutover_final VALUES(op,final_digest) ON CONFLICT(operation) DO NOTHING;
 IF NOT EXISTS(SELECT FROM beta.cutover_final WHERE operation=op AND final_sha=final_digest) THEN
  RAISE EXCEPTION 'conflicting final evidence' USING ERRCODE='42501'; END IF;
 INSERT INTO beta.cutover_progress SELECT operation,false,initial_cursor FROM beta.cutover_release WHERE operation=op
 ON CONFLICT(operation) DO NOTHING;
END $$;

CREATE FUNCTION beta.cutover_runtime_binding(pin text, op uuid, final_digest text)
RETURNS boolean LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT session_user='personal_gateway' AND beta.journal_runtime_epoch() IS NOT NULL AND EXISTS(
 SELECT FROM beta.cutover_release r JOIN beta.cutover_final f USING(operation)
 JOIN beta.cutover_review q USING(operation) WHERE r.operation=op AND r.digest=pin AND f.final_sha=final_digest
 AND r.epoch=beta.journal_runtime_epoch()
 AND r.generation=(SELECT max(generation) FROM beta.cutover_release WHERE epoch=r.epoch)
 AND q.plan->'baseline'->>'system'=(SELECT system_identifier::text FROM pg_control_system())
 AND q.plan->'baseline'->>'database_oid'=(SELECT oid::text FROM pg_database WHERE datname=current_database()))
$$;

CREATE OR REPLACE FUNCTION beta.journal_live_gate(actor bigint,bot_arg bigint,pin text,mode text,op text,next_id bigint)
RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; r beta.cutover_release; progress beta.cutover_progress;
BEGIN
 IF session_user<>'personal_gateway' OR beta.journal_runtime_epoch() IS NULL
 THEN RAISE EXCEPTION 'scoped journal gateway required' USING ERRCODE='42501'; END IF;
 ep:=beta.ui_owner(actor,bot_arg);
 SELECT * INTO r FROM beta.cutover_release WHERE epoch=ep ORDER BY generation DESC LIMIT 1;
 IF NOT FOUND AND mode='bounded' THEN RETURN beta.live_gate(actor,bot_arg,pin,mode,op,next_id); END IF;
 IF r.digest IS DISTINCT FROM pin OR pin IS NULL OR mode IS DISTINCT FROM 'daily'
 OR NOT (clock_timestamp()>=r.opens AND clock_timestamp()<r.closes)
 OR NOT beta.cutover_runtime_binding(pin,r.operation,(SELECT final_sha FROM beta.cutover_final WHERE operation=r.operation))
 THEN RAISE EXCEPTION 'exact finalized daily authorization required' USING ERRCODE='42501'; END IF;
 SELECT * INTO STRICT progress FROM beta.cutover_progress WHERE operation=r.operation FOR UPDATE;
 IF op='start' THEN
  UPDATE beta.cutover_progress SET started=true WHERE operation=r.operation;
 ELSIF NOT progress.started THEN RAISE EXCEPTION 'release disabled';
 ELSIF op='ack' AND next_id>=progress.cursor_id AND next_id>0 THEN
  UPDATE beta.cutover_progress SET cursor_id=next_id WHERE operation=r.operation;
 ELSIF op IS NULL OR op NOT IN ('check','sendMessage','editMessageText','answerCallbackQuery','reminder') THEN
  RAISE EXCEPTION 'invalid release operation';
 END IF;
 RETURN progress.cursor_id;
END $$;

GRANT EXECUTE ON FUNCTION beta.cutover_baseline() TO personal_backup,personal_cutover_reviewer,personal_cutover_executor;
GRANT EXECUTE ON FUNCTION beta.review_cutover(uuid,text,text,text),beta.finalize_cutover(uuid,text,text,text),
 beta.cancel_cutover(uuid,text,text,text)
 TO personal_cutover_reviewer;
GRANT EXECUTE ON FUNCTION beta.commit_cutover(uuid,text,text) TO personal_cutover_executor;
GRANT EXECUTE ON FUNCTION beta.cutover_committed(uuid,text,text) TO personal_cutover_reviewer,personal_cutover_executor;
GRANT EXECUTE ON FUNCTION beta.cutover_runtime_binding(text,uuid,text) TO personal_gateway;
COMMIT;
