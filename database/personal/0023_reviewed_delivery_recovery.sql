-- Exact, independently reviewed receipt reconciliation in a disabled epoch.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
SET LOCAL ROLE personal_executor;
CREATE TABLE beta.recovered_delivery_evidence(
 operation uuid PRIMARY KEY,
 epoch uuid NOT NULL REFERENCES beta.recovery_epoch_fence,
 rule uuid NOT NULL,
 starts timestamptz NOT NULL CHECK(isfinite(starts)),
 minutes integer NOT NULL CHECK(minutes BETWEEN 0 AND 10080),
 journal_tip text NOT NULL CHECK(journal_tip~'^[0-9a-f]{64}$'),
 outcome_sha256 text NOT NULL UNIQUE CHECK(outcome_sha256~'^[0-9a-f]{64}$'),
 receipt_sha256 text NOT NULL CHECK(receipt_sha256~'^[0-9a-f]{64}$'),
 chat bigint NOT NULL REFERENCES beta.authority(recipient),
 message bigint NOT NULL CHECK(message>0),
 UNIQUE(rule,starts,minutes)
);
CREATE TABLE beta.recovered_delivery_permit(
 permit uuid PRIMARY KEY,
 operation uuid NOT NULL REFERENCES beta.recovered_delivery_evidence,
 review_sha256 text NOT NULL UNIQUE CHECK(review_sha256~'^[0-9a-f]{64}$'),
 binding_sha256 text NOT NULL CHECK(binding_sha256~'^[0-9a-f]{64}$'),
 expires timestamptz NOT NULL CHECK(isfinite(expires))
);
CREATE TABLE beta.recovered_delivery_resolution(
 permit uuid PRIMARY KEY REFERENCES beta.recovered_delivery_permit,
 operation uuid UNIQUE NOT NULL REFERENCES beta.recovered_delivery_evidence,
 slot bigint UNIQUE NOT NULL REFERENCES beta.slot
);
CREATE TRIGGER recovered_evidence_immutable BEFORE UPDATE OR DELETE OR TRUNCATE
 ON beta.recovered_delivery_evidence FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
CREATE TRIGGER recovered_permit_immutable BEFORE UPDATE OR DELETE OR TRUNCATE
 ON beta.recovered_delivery_permit FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
CREATE TRIGGER recovered_resolution_immutable BEFORE UPDATE OR DELETE OR TRUNCATE
 ON beta.recovered_delivery_resolution FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
GRANT SELECT ON beta.recovered_delivery_evidence,beta.recovered_delivery_permit,beta.recovered_delivery_resolution TO personal_backup;

CREATE FUNCTION beta.recovery_receipt_binding(e beta.recovered_delivery_evidence) RETURNS text
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT encode(sha256(convert_to(concat_ws('|','recovery-receipt-v1',e.operation,e.epoch,e.rule,
   to_char(e.starts AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
   e.minutes,e.journal_tip,e.outcome_sha256,e.receipt_sha256,e.chat,e.message),'UTF8')),'hex')
$$;

CREATE FUNCTION beta.attest_recovery_receipt(op uuid,ep uuid,r uuid,start_arg timestamptz,off_arg integer,
 tip text,outcome_sha text,receipt_sha text,chat_arg bigint,message_arg bigint) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE e beta.recovered_delivery_evidence;
BEGIN
 IF session_user<>'personal_journal_attestor' THEN RAISE EXCEPTION 'attestor required' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 IF NOT EXISTS(SELECT FROM beta.authority a JOIN beta.recovery_epoch_fence f USING(epoch)
 WHERE a.epoch=ep AND NOT a.enabled AND a.recipient=chat_arg FOR SHARE OF a)
 THEN RAISE EXCEPTION 'exact disabled recovery recipient and epoch required' USING ERRCODE='42501'; END IF;
 INSERT INTO beta.recovered_delivery_evidence VALUES(op,ep,r,start_arg,off_arg,tip,outcome_sha,receipt_sha,chat_arg,message_arg)
 ON CONFLICT(operation) DO NOTHING;
 SELECT * INTO STRICT e FROM beta.recovered_delivery_evidence WHERE operation=op;
 IF (e.epoch,e.rule,e.starts,e.minutes,e.journal_tip,e.outcome_sha256,e.receipt_sha256,e.chat,e.message)
 IS DISTINCT FROM (ep,r,start_arg,off_arg,tip,outcome_sha,receipt_sha,chat_arg,message_arg)
 THEN RAISE EXCEPTION 'conflicting recovered delivery evidence' USING ERRCODE='42501'; END IF;
 RETURN beta.recovery_receipt_binding(e);
END $$;

CREATE FUNCTION beta.review_recovery_receipt(permit_arg uuid,op uuid,ep uuid,binding text,
 review text,expires_arg timestamptz) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF session_user<>'personal_operator' THEN RAISE EXCEPTION 'operator review required' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 IF expires_arg IS NULL OR NOT (expires_arg>clock_timestamp() AND expires_arg<=clock_timestamp()+interval '1 hour')
 OR NOT EXISTS(SELECT FROM beta.recovered_delivery_evidence e JOIN beta.authority a USING(epoch)
       WHERE e.operation=op AND e.epoch=ep AND NOT a.enabled AND beta.recovery_receipt_binding(e)=binding)
 OR EXISTS(SELECT FROM beta.recovered_delivery_resolution WHERE operation=op)
 THEN RAISE EXCEPTION 'invalid recovery receipt review' USING ERRCODE='42501'; END IF;
 INSERT INTO beta.recovered_delivery_permit VALUES(permit_arg,op,review,binding,expires_arg);
END $$;

CREATE FUNCTION beta.apply_recovery_receipt(permit_arg uuid,op uuid,ep uuid,r uuid,start_arg timestamptz,
 off_arg integer,tip text,receipt_sha text) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE e beta.recovered_delivery_evidence; target bigint;
BEGIN
 IF session_user<>'personal_operator' THEN RAISE EXCEPTION 'operator required' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 SELECT evidence.* INTO e FROM beta.recovered_delivery_permit p
 JOIN beta.recovered_delivery_evidence evidence USING(operation)
 JOIN beta.authority a USING(epoch)
 WHERE p.permit=permit_arg AND evidence.operation=op AND evidence.epoch=ep AND NOT a.enabled
 AND (evidence.rule,evidence.starts,evidence.minutes,evidence.journal_tip,evidence.receipt_sha256)=
     (r,start_arg,off_arg,tip,receipt_sha)
 AND beta.recovery_receipt_binding(evidence)=p.binding_sha256 AND p.expires>clock_timestamp()
 FOR SHARE OF a;
 IF NOT FOUND OR EXISTS(SELECT FROM beta.recovered_delivery_resolution WHERE operation=op)
 THEN RAISE EXCEPTION 'invalid or consumed recovery receipt permit' USING ERRCODE='42501'; END IF;
 SELECT s.id INTO target FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence
 WHERE (o.rule,o.starts,s.minutes)=(e.rule,e.starts,e.minutes) AND s.state IN ('cancelled','uncertain') FOR UPDATE OF s;
 IF NOT FOUND OR NOT EXISTS(SELECT FROM beta.recovered_delivery_permit
      WHERE permit=permit_arg AND expires>clock_timestamp())
 THEN RAISE EXCEPTION 'missing slot or expired recovery receipt permit' USING ERRCODE='42501'; END IF;
 INSERT INTO beta.recovered_delivery_resolution VALUES(permit_arg,op,target);
 UPDATE beta.slot SET state='sent',chat=e.chat,message=e.message,lease=NULL,deadline=NULL WHERE id=target;
 RETURN true;
END $$;

GRANT EXECUTE ON FUNCTION beta.attest_recovery_receipt(uuid,uuid,uuid,timestamptz,integer,text,text,text,bigint,bigint)
 TO personal_journal_attestor;
GRANT EXECUTE ON FUNCTION beta.review_recovery_receipt(uuid,uuid,uuid,text,text,timestamptz),
 beta.apply_recovery_receipt(uuid,uuid,uuid,uuid,timestamptz,integer,text,text) TO personal_operator;
COMMIT;
