-- Require a separately attested durable intent for scoped authority mutations.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
CREATE ROLE personal_journal_attestor NOLOGIN;
GRANT CONNECT ON DATABASE dincharya_personal_candidate TO personal_journal_attestor;
GRANT USAGE ON SCHEMA beta TO personal_journal_attestor;
SET LOCAL ROLE personal_executor;

CREATE TABLE beta.journal_intent (
 operation uuid PRIMARY KEY CHECK(operation<>'00000000-0000-0000-0000-000000000000'),
 event text NOT NULL CHECK(event IN ('grant_authorization','profile_publication','profile_withdrawal','approval_consumption')),
 epoch uuid NOT NULL,
 intent_sha256 text NOT NULL UNIQUE CHECK(intent_sha256~'^[0-9a-f]{64}$'),
 binding_text text NOT NULL CHECK(octet_length(binding_text) BETWEEN 2 AND 4096 AND binding_text IS JSON OBJECT WITH UNIQUE KEYS),
 object_sha256 text NOT NULL CHECK(object_sha256~'^[0-9a-f]{64}$'
   AND object_sha256=encode(sha256(convert_to(binding_text,'UTF8')),'hex'))
);
CREATE TABLE beta.journal_operation (
 operation uuid PRIMARY KEY REFERENCES beta.journal_intent,
 outcome text NOT NULL CHECK(length(outcome) BETWEEN 1 AND 32)
);
CREATE TRIGGER journal_intent_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON beta.journal_intent
 FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
CREATE TRIGGER journal_operation_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON beta.journal_operation
 FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
GRANT SELECT ON beta.journal_intent,beta.journal_operation TO personal_backup;

CREATE FUNCTION beta.attest_journal_intent(op uuid, kind text, ep uuid, record_sha text,
 binding_arg text, binding_sha text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF session_user<>'personal_journal_attestor' THEN
  RAISE EXCEPTION 'journal attestor required' USING ERRCODE='42501';
 END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 IF NOT EXISTS(SELECT FROM beta.authority WHERE enabled AND epoch=ep FOR SHARE) THEN
  RAISE EXCEPTION 'journal intent authority epoch unavailable' USING ERRCODE='42501';
 END IF;
 INSERT INTO beta.journal_intent VALUES(op,kind,ep,record_sha,binding_arg,binding_sha)
 ON CONFLICT(operation) DO NOTHING;
 IF NOT EXISTS(SELECT FROM beta.journal_intent j WHERE j.operation=op
   AND (j.event,j.epoch,j.intent_sha256,j.binding_text,j.object_sha256)=
       (kind,ep,record_sha,binding_arg,binding_sha)) THEN
  RAISE EXCEPTION 'conflicting immutable journal intent';
 END IF;
END $$;

CREATE FUNCTION beta.journal_operation_outcome(op uuid, ep uuid, record_sha text) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT m.outcome FROM beta.journal_intent i JOIN beta.journal_operation m USING(operation)
 WHERE session_user='personal_journal_attestor' AND i.operation=op AND i.epoch=ep AND i.intent_sha256=record_sha
$$;

CREATE FUNCTION beta.require_journal_intent(op uuid, kind text, expected_binding jsonb) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 IF NOT EXISTS(SELECT FROM beta.journal_intent j JOIN beta.authority a ON a.epoch=j.epoch
      WHERE a.enabled AND j.operation=op AND j.event=kind AND j.binding_text::jsonb=expected_binding
      FOR SHARE OF a)
 OR EXISTS(SELECT FROM beta.journal_operation m WHERE m.operation=op)
 THEN RAISE EXCEPTION 'fresh exact journal intent required' USING ERRCODE='42501'; END IF;
END $$;

ALTER FUNCTION beta.authorize_qualified_lunar(text,text,timestamptz) RENAME TO authorize_qualified_lunar_unbound;
ALTER FUNCTION beta.publish_qualified_lunar(text,text,text,integer) RENAME TO publish_qualified_lunar_unbound;
ALTER FUNCTION beta.withdraw_synthetic_lunar(text) RENAME TO withdraw_lunar_unbound;
REVOKE EXECUTE ON FUNCTION beta.authorize_qualified_lunar_unbound(text,text,timestamptz) FROM personal_lunar_reviewer;
REVOKE EXECUTE ON FUNCTION beta.publish_qualified_lunar_unbound(text,text,text,integer),
 beta.withdraw_lunar_unbound(text) FROM personal_lunar_publisher;
REVOKE EXECUTE ON FUNCTION beta.ui_decide(bigint,bigint,uuid,bigint,boolean),
 beta.ui_decide_v2(bigint,bigint,uuid,bigint,boolean) FROM personal_gateway;

CREATE FUNCTION beta.journal_authorize_lunar(op uuid, qualification text, qualification_sha text,
 version_arg integer, expires_text text) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE q jsonb:=qualification::jsonb; v integer;
BEGIN
 PERFORM beta.require_journal_intent(op,'grant_authorization',jsonb_build_object(
   'object',jsonb_build_object('profile_sha256',q->>'profile_sha256','qualification_sha256',qualification_sha,
     'authorization_version',version_arg),
   'evidence',jsonb_build_object('candidate_sha256',q->>'candidate_sha256','expires_at',expires_text)));
 v:=beta.authorize_qualified_lunar_unbound(qualification,qualification_sha,expires_text::timestamptz);
 IF v IS DISTINCT FROM version_arg THEN RAISE EXCEPTION 'journal authorization version mismatch'; END IF;
 INSERT INTO beta.journal_operation VALUES(op,v::text);
 RETURN v;
END $$;

CREATE FUNCTION beta.journal_publish_lunar(op uuid, artifact text, profile_sha text, qualification_sha text,
 version_arg integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM beta.require_journal_intent(op,'profile_publication',jsonb_build_object(
   'object',jsonb_build_object('profile_sha256',profile_sha,'qualification_sha256',qualification_sha,
     'authorization_version',version_arg),'evidence','{}'::jsonb));
 PERFORM beta.publish_qualified_lunar_unbound(artifact,profile_sha,qualification_sha,version_arg);
 INSERT INTO beta.journal_operation VALUES(op,'published');
END $$;

CREATE FUNCTION beta.journal_withdraw_lunar(op uuid, profile_sha text, reason_sha text) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM beta.require_journal_intent(op,'profile_withdrawal',jsonb_build_object(
   'object',jsonb_build_object('profile_sha256',profile_sha),
   'evidence',jsonb_build_object('reason_sha256',reason_sha)));
 IF NOT beta.withdraw_lunar_unbound(profile_sha) THEN
  RAISE EXCEPTION 'profile was already withdrawn';
 END IF;
 INSERT INTO beta.journal_operation VALUES(op,'withdrawn');
 RETURN true;
END $$;

CREATE FUNCTION beta.journal_approval_binding(actor bigint,bot_id bigint,p uuid,origin bigint,accept boolean)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; binding jsonb;
BEGIN
 ep:=beta.ui_owner(actor,bot_id);
 SELECT jsonb_build_object('object',jsonb_build_object('proposal_id',r.id,'revision',r.revision,
          'decision',CASE WHEN accept THEN 'accept' ELSE 'reject' END),
        'evidence',jsonb_build_object('request_id',r.request_id,'receipt_sha256',
          encode(sha256(convert_to(concat_ws(':','preview-v1',c.id,c.chat,c.message),'UTF8')),'hex')))
 INTO STRICT binding
 FROM beta.proposal r JOIN beta.ui_call c ON c.proposal=r.id AND c.epoch=r.epoch
 WHERE r.id=p AND r.epoch=ep AND r.state='pending' AND accept IS NOT NULL
 AND c.method='sendMessage' AND c.state='received' AND c.chat=actor AND c.message=origin;
 RETURN binding;
END $$;

CREATE FUNCTION beta.journal_decide(op uuid,actor bigint,bot_id bigint,p uuid,origin bigint,accept boolean)
RETURNS TABLE(status text,method text,ticket uuid,title text,day date,tod time,duration_minutes integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE response record;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 PERFORM beta.require_journal_intent(op,'approval_consumption',beta.journal_approval_binding(actor,bot_id,p,origin,accept));
 SELECT * INTO STRICT response FROM beta.ui_decide_v2(actor,bot_id,p,origin,accept);
 INSERT INTO beta.journal_operation VALUES(op,response.status);
 RETURN QUERY SELECT response.status,response.method,response.ticket,response.title,response.day,response.tod,response.duration_minutes;
END $$;

GRANT EXECUTE ON FUNCTION beta.attest_journal_intent(uuid,text,uuid,text,text,text),
 beta.journal_operation_outcome(uuid,uuid,text) TO personal_journal_attestor;
GRANT EXECUTE ON FUNCTION beta.journal_authorize_lunar(uuid,text,text,integer,text) TO personal_lunar_reviewer;
GRANT EXECUTE ON FUNCTION beta.journal_publish_lunar(uuid,text,text,text,integer),
 beta.journal_withdraw_lunar(uuid,text,text) TO personal_lunar_publisher;
GRANT EXECUTE ON FUNCTION beta.journal_approval_binding(bigint,bigint,uuid,bigint,boolean),
 beta.journal_decide(uuid,bigint,bigint,uuid,bigint,boolean) TO personal_gateway;
COMMIT;
