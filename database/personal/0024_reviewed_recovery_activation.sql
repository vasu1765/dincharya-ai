-- Manual synthetic activation, behind distinct witness and operator roles.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
CREATE ROLE personal_recovery_activation_test NOLOGIN;
SET LOCAL ROLE personal_executor;
CREATE TABLE beta.recovery_burned_request (
 request_id bigint PRIMARY KEY CHECK(request_id>0),
 epoch uuid NOT NULL REFERENCES beta.recovery_epoch_fence
);
CREATE TABLE beta.recovery_activation_review (
 epoch uuid PRIMARY KEY REFERENCES beta.recovery_epoch_fence,
 generation integer NOT NULL CHECK(generation>=2),
 archive_sha256 text NOT NULL CHECK(archive_sha256~'^[0-9a-f]{64}$'),
 checkpoint_sha256 text NOT NULL CHECK(checkpoint_sha256~'^[0-9a-f]{64}$'),
 tip_sha256 text NOT NULL CHECK(tip_sha256~'^[0-9a-f]{64}$'),
 activation_sha256 text UNIQUE NOT NULL CHECK(activation_sha256~'^[0-9a-f]{64}$'),
 plan_text text NOT NULL CHECK(octet_length(plan_text) BETWEEN 2 AND 262144 AND plan_text IS JSON OBJECT WITH UNIQUE KEYS),
 plan_sha256 text NOT NULL CHECK(plan_sha256=encode(sha256(convert_to(plan_text,'UTF8')),'hex')),
 owner_sha256 text UNIQUE NOT NULL CHECK(owner_sha256~'^[0-9a-f]{64}$'),
 expires timestamptz NOT NULL CHECK(isfinite(expires))
);
CREATE TABLE beta.recovery_activation_commit (
 epoch uuid PRIMARY KEY REFERENCES beta.recovery_activation_review,
 activation_xid xid8 NOT NULL,
 committed_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TRIGGER burned_request_immutable BEFORE UPDATE OR DELETE OR TRUNCATE
 ON beta.recovery_burned_request FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
CREATE TRIGGER activation_review_immutable BEFORE UPDATE OR DELETE OR TRUNCATE
 ON beta.recovery_activation_review FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
CREATE TRIGGER activation_commit_immutable BEFORE UPDATE OR DELETE OR TRUNCATE
 ON beta.recovery_activation_commit FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
GRANT SELECT ON beta.recovery_burned_request,beta.recovery_activation_review,beta.recovery_activation_commit TO personal_backup;

CREATE FUNCTION beta.reject_restored_request() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE req bigint;
BEGIN
 req:=CASE WHEN TG_TABLE_NAME='proposal' THEN (to_jsonb(NEW)->>'request_id')::bigint
           ELSE (to_jsonb(NEW)->>'request')::bigint END;
 IF EXISTS(SELECT FROM beta.recovery_burned_request WHERE request_id=req) THEN
  RAISE EXCEPTION 'restored request was already consumed' USING ERRCODE='42501'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER proposal_recovered_request BEFORE INSERT ON beta.proposal
 FOR EACH ROW EXECUTE FUNCTION beta.reject_restored_request();
CREATE TRIGGER preference_recovered_request BEFORE INSERT ON beta.preference_change
 FOR EACH ROW EXECUTE FUNCTION beta.reject_restored_request();

CREATE OR REPLACE FUNCTION beta.require_recovery_disabled() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF NEW.enabled AND EXISTS(SELECT FROM beta.recovery_epoch_fence) THEN
  IF TG_OP='UPDATE' AND OLD.enabled AND OLD.epoch=NEW.epoch THEN RETURN NEW; END IF;
  IF NOT EXISTS(SELECT FROM beta.recovery_activation_commit
                WHERE epoch=NEW.epoch AND activation_xid=pg_current_xact_id()) THEN
   RAISE EXCEPTION 'restored authority requires reviewed recovery activation' USING ERRCODE='42501';
  END IF;
 END IF;
 RETURN NEW;
END $$;

CREATE FUNCTION beta.check_activation_plan(ep uuid,p jsonb) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF NOT beta.lunar_json_fields(p,ARRAY['withdrawals','sent_operations','burned_requests'])
 OR jsonb_typeof(p->'withdrawals') IS DISTINCT FROM 'array'
 OR jsonb_typeof(p->'sent_operations') IS DISTINCT FROM 'array'
 OR jsonb_typeof(p->'burned_requests') IS DISTINCT FROM 'array'
 THEN RAISE EXCEPTION 'invalid recovery activation plan' USING ERRCODE='42501'; END IF;
 IF NOT EXISTS(SELECT FROM beta.authority a JOIN beta.recovery_epoch_fence f USING(epoch)
               WHERE a.epoch=ep AND NOT a.enabled FOR UPDATE OF a)
 OR EXISTS(SELECT FROM beta.occurrence WHERE enabled AND starts>clock_timestamp())
 OR EXISTS(SELECT FROM beta.slot WHERE state IN ('pending','sending'))
 OR EXISTS(SELECT FROM jsonb_array_elements_text(p->'withdrawals') expected(profile)
    WHERE NOT EXISTS(SELECT FROM beta.recovery_withdrawal r WHERE r.profile=expected.profile))
 OR EXISTS(SELECT FROM jsonb_array_elements_text(p->'sent_operations') expected(op)
    WHERE NOT EXISTS(
       SELECT FROM beta.recovered_delivery_resolution r JOIN beta.recovered_delivery_evidence e USING(operation)
          JOIN beta.slot s ON s.id=r.slot
          WHERE r.operation=expected.op::uuid AND e.epoch=ep AND s.state='sent'
       UNION ALL
       SELECT FROM beta.journal_delivery_outcome o JOIN beta.journal_delivery_reservation j USING(operation)
          JOIN beta.occurrence c ON (c.rule,c.starts)=(j.rule,j.starts)
          JOIN beta.slot s ON s.occurrence=c.id AND s.minutes=j.minutes
          WHERE o.operation=expected.op::uuid AND o.outcome='sent' AND s.state='sent'
            AND (s.chat,s.message)=(o.chat,o.message)))
 THEN RAISE EXCEPTION 'recovery plan is incomplete or future work remains enabled' USING ERRCODE='42501'; END IF;
END $$;

CREATE FUNCTION beta.attest_recovery_activation(ep uuid,gen integer,archive text,checkpoint text,tip text,
 activation text,plan_arg text,plan_sha text,owner_sha text,expires_arg timestamptz) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF session_user<>'personal_journal_attestor'
 OR NOT pg_has_role(session_user,'personal_recovery_activation_test','MEMBER') THEN
  RAISE EXCEPTION 'synthetic recovery witness required' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 IF expires_arg IS NULL OR expires_arg<=clock_timestamp() OR expires_arg>clock_timestamp()+interval '1 hour'
 THEN RAISE EXCEPTION 'invalid recovery activation expiry' USING ERRCODE='42501'; END IF;
 PERFORM beta.check_activation_plan(ep,plan_arg::jsonb);
 INSERT INTO beta.recovery_activation_review VALUES(ep,gen,archive,checkpoint,tip,activation,plan_arg,plan_sha,owner_sha,expires_arg)
 ON CONFLICT(epoch) DO NOTHING;
 IF NOT EXISTS(SELECT FROM beta.recovery_activation_review r WHERE r.epoch=ep
   AND (r.generation,r.archive_sha256,r.checkpoint_sha256,r.tip_sha256,r.activation_sha256,
        r.plan_text,r.plan_sha256,r.owner_sha256,r.expires)=
       (gen,archive,checkpoint,tip,activation,plan_arg,plan_sha,owner_sha,expires_arg))
 THEN RAISE EXCEPTION 'activation attestation differs from immutable review' USING ERRCODE='42501'; END IF;
END $$;

CREATE FUNCTION beta.activate_recovered_epoch(ep uuid,gen integer,activation text,owner_sha text)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE r beta.recovery_activation_review;
BEGIN
 IF session_user<>'personal_operator'
 OR NOT pg_has_role(session_user,'personal_recovery_activation_test','MEMBER') THEN
  RAISE EXCEPTION 'synthetic recovery operator required' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 SELECT * INTO r FROM beta.recovery_activation_review WHERE epoch=ep AND generation=gen
   AND activation_sha256=activation AND owner_sha256=owner_sha AND expires>clock_timestamp();
 IF NOT FOUND OR EXISTS(SELECT FROM beta.recovery_activation_commit WHERE epoch=ep)
 THEN RAISE EXCEPTION 'invalid or consumed recovery activation' USING ERRCODE='42501'; END IF;
 PERFORM beta.check_activation_plan(ep,r.plan_text::jsonb);
 IF r.expires<=clock_timestamp() THEN RAISE EXCEPTION 'expired recovery activation' USING ERRCODE='42501'; END IF;
 INSERT INTO beta.recovery_burned_request
 SELECT value::bigint,ep FROM jsonb_array_elements_text(r.plan_text::jsonb->'burned_requests')
 ON CONFLICT(request_id) DO NOTHING;
 INSERT INTO beta.recovery_activation_commit VALUES(ep,pg_current_xact_id(),clock_timestamp());
 UPDATE beta.authority SET enabled=true WHERE epoch=ep;
 RETURN true;
END $$;
GRANT EXECUTE ON FUNCTION beta.attest_recovery_activation(uuid,integer,text,text,text,text,text,text,text,timestamptz)
 TO personal_journal_attestor;
GRANT EXECUTE ON FUNCTION beta.activate_recovered_epoch(uuid,integer,text,text) TO personal_operator;
COMMIT;
