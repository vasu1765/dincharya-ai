-- Permanent recovery fence. A later reviewed migration defines activation.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
SET LOCAL ROLE personal_executor;
CREATE TABLE beta.recovery_epoch_fence (
 epoch uuid PRIMARY KEY,
 prior_epoch uuid NOT NULL UNIQUE CHECK(prior_epoch<>epoch),
 fenced_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TRIGGER recovery_epoch_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON beta.recovery_epoch_fence
 FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
GRANT SELECT ON beta.recovery_epoch_fence TO personal_backup;

CREATE FUNCTION beta.require_recovery_disabled() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF NEW.enabled AND EXISTS(SELECT FROM beta.recovery_epoch_fence) THEN
  RAISE EXCEPTION 'restored authority requires reviewed recovery activation' USING ERRCODE='42501';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER authority_restore_enable_fence BEFORE INSERT OR UPDATE ON beta.authority
 FOR EACH ROW EXECUTE FUNCTION beta.require_recovery_disabled();

CREATE OR REPLACE FUNCTION beta.fence_restore() RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE prior uuid; renewed uuid:=gen_random_uuid();
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 SELECT epoch INTO STRICT prior FROM beta.authority FOR UPDATE;
 INSERT INTO beta.recovery_epoch_fence(epoch,prior_epoch) VALUES(renewed,prior);
 UPDATE beta.authority SET enabled=false,epoch=renewed;
 UPDATE beta.proposal SET state='expired' WHERE state='pending';
 UPDATE beta.preference_change SET outcome='expired' WHERE outcome IS NULL;
 UPDATE beta.slot SET state='uncertain',lease=NULL,deadline=NULL WHERE state='sending';
 UPDATE beta.slot SET state='cancelled' WHERE state='pending';
 UPDATE beta.occurrence SET enabled=false WHERE enabled AND starts>clock_timestamp();
 UPDATE beta.ui_call SET state='uncertain' WHERE state='reserved';
END $$;
REVOKE ALL ON FUNCTION beta.fence_restore() FROM PUBLIC;

-- A legacy grant has no epoch and cannot acquire one on upgrade or restore.
ALTER TABLE beta.lunar_qualification_grant ADD COLUMN authority_epoch uuid;
CREATE FUNCTION beta.bind_grant_epoch() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 SELECT epoch INTO STRICT NEW.authority_epoch FROM beta.authority WHERE enabled FOR SHARE;
 RETURN NEW;
END $$;
CREATE TRIGGER lunar_qualification_grant_epoch BEFORE INSERT ON beta.lunar_qualification_grant
 FOR EACH ROW EXECUTE FUNCTION beta.bind_grant_epoch();

CREATE OR REPLACE FUNCTION beta.journal_publish_lunar(op uuid, artifact text, profile_sha text,
 qualification_sha text, version_arg integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM beta.require_journal_intent(op,'profile_publication',jsonb_build_object(
   'object',jsonb_build_object('profile_sha256',profile_sha,'qualification_sha256',qualification_sha,
     'authorization_version',version_arg),'evidence','{}'::jsonb));
 IF NOT EXISTS(SELECT FROM beta.lunar_qualification_grant g JOIN beta.authority a ON a.epoch=g.authority_epoch
    WHERE a.enabled AND g.qualification_digest=qualification_sha AND g.profile_digest=profile_sha
    AND g.authorization_version=version_arg)
 THEN RAISE EXCEPTION 'publication grant belongs to a different authority epoch' USING ERRCODE='42501'; END IF;
 PERFORM beta.publish_qualified_lunar_unbound(artifact,profile_sha,qualification_sha,version_arg);
 INSERT INTO beta.journal_operation VALUES(op,'published');
END $$;

-- A synthetic marker role does not override a restore fence.
ALTER FUNCTION beta.admit_synthetic_lunar(text,text,text) RENAME TO admit_synthetic_lunar_before_restore_gate;
REVOKE EXECUTE ON FUNCTION beta.admit_synthetic_lunar_before_restore_gate(text,text,text) FROM personal_lunar_publisher;
CREATE FUNCTION beta.admit_synthetic_lunar(artifact_arg text, reviewed_digest text, source_digest text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 IF EXISTS(SELECT FROM beta.recovery_epoch_fence) THEN
  RAISE EXCEPTION 'synthetic admission fenced during recovery' USING ERRCODE='42501';
 END IF;
 PERFORM beta.admit_synthetic_lunar_before_restore_gate(artifact_arg,reviewed_digest,source_digest);
END $$;
GRANT EXECUTE ON FUNCTION beta.admit_synthetic_lunar(text,text,text) TO personal_lunar_publisher;

ALTER TABLE beta.journal_intent DROP CONSTRAINT journal_intent_event_check,
 ADD CHECK(event IN ('grant_authorization','profile_publication','profile_withdrawal','approval_consumption','preference_change'));
REVOKE EXECUTE ON FUNCTION beta.ui_decide_preference(bigint,bigint,uuid,bigint,boolean) FROM personal_gateway;
CREATE FUNCTION beta.journal_preference_binding(actor bigint,bot_id bigint,p uuid,origin bigint,accept boolean)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; binding jsonb;
BEGIN
 ep:=beta.ui_owner(actor,bot_id);
 SELECT jsonb_build_object('object',jsonb_build_object('change_id',r.id,'expected_revision',r.expected,
          'decision',CASE WHEN accept THEN 'accept' ELSE 'reject' END,'settings_sha256',r.desired_digest),
        'evidence',jsonb_build_object('request_id',r.request,'receipt_sha256',
          encode(sha256(convert_to(concat_ws(':','preview-v1',c.id,c.chat,c.message),'UTF8')),'hex')))
 INTO STRICT binding
 FROM beta.preference_change r JOIN beta.ui_call c ON c.id=r.preview AND c.epoch=r.epoch
 WHERE r.id=p AND r.epoch=ep AND r.outcome IS NULL AND accept IS NOT NULL
 AND c.method='sendMessage' AND c.state='received' AND c.chat=actor AND c.message=origin;
 RETURN binding;
END $$;

CREATE FUNCTION beta.journal_decide_preference(op uuid,actor bigint,bot_id bigint,p uuid,origin bigint,accept boolean)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE result text;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 PERFORM beta.require_journal_intent(op,'preference_change',beta.journal_preference_binding(actor,bot_id,p,origin,accept));
 result:=beta.ui_decide_preference(actor,bot_id,p,origin,accept);
 INSERT INTO beta.journal_operation VALUES(op,result);
 RETURN result;
END $$;
GRANT EXECUTE ON FUNCTION beta.journal_preference_binding(bigint,bigint,uuid,bigint,boolean),
 beta.journal_decide_preference(uuid,bigint,bigint,uuid,bigint,boolean) TO personal_gateway;
COMMIT;
