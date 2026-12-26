-- Synthetic-only transport reservation. Real receipt custody remains separate.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
CREATE ROLE personal_journal_delivery_test NOLOGIN;
SET LOCAL ROLE personal_executor;
CREATE TABLE beta.journal_delivery_reservation(
 operation uuid PRIMARY KEY,
 lease uuid NOT NULL UNIQUE,
 epoch uuid NOT NULL,
 rule uuid NOT NULL,
 starts timestamptz NOT NULL,
 minutes integer NOT NULL CHECK(minutes BETWEEN 0 AND 10080),
 attempt integer NOT NULL CHECK(attempt BETWEEN 1 AND 5),
 intent_sha256 text NOT NULL UNIQUE CHECK(intent_sha256~'^[0-9a-f]{64}$'),
 UNIQUE(rule,starts,minutes,attempt)
);
CREATE TABLE beta.journal_delivery_outcome(
 operation uuid PRIMARY KEY REFERENCES beta.journal_delivery_reservation,
 outcome text NOT NULL CHECK(outcome IN ('sent','rejected','uncertain')),
 receipt_sha256 text NOT NULL CHECK(receipt_sha256~'^[0-9a-f]{64}$'),
 chat bigint REFERENCES beta.authority(recipient),
 message bigint,
 CHECK((outcome='sent' AND chat IS NOT NULL AND message IS NOT NULL AND message>0)
       OR (outcome<>'sent' AND chat IS NULL AND message IS NULL))
);
CREATE TRIGGER journal_delivery_reservation_immutable BEFORE UPDATE OR DELETE OR TRUNCATE
 ON beta.journal_delivery_reservation FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
CREATE TRIGGER journal_delivery_outcome_immutable BEFORE UPDATE OR DELETE OR TRUNCATE
 ON beta.journal_delivery_outcome FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
GRANT SELECT ON beta.journal_delivery_reservation,beta.journal_delivery_outcome TO personal_backup;

CREATE FUNCTION beta.require_delivery_test(role_arg name) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF session_user<>role_arg OR NOT pg_has_role(session_user,'personal_journal_delivery_test','MEMBER') THEN
  RAISE EXCEPTION 'isolated journal delivery test identity required' USING ERRCODE='42501';
 END IF;
END $$;

CREATE FUNCTION beta.journal_test_claim() RETURNS TABLE(epoch uuid,rule_id uuid,starts timestamptz,
 minutes integer,lease uuid,attempt integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE leased record;
BEGIN
 PERFORM beta.require_delivery_test('personal_worker');
 SELECT * INTO leased FROM beta.recording_claim();
 IF NOT FOUND THEN RETURN; END IF;
 RETURN QUERY SELECT a.epoch,o.rule,o.starts,s.minutes,s.lease,s.attempts
 FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence CROSS JOIN beta.authority a
 WHERE a.enabled AND s.id=leased.slot_id AND s.lease=leased.token;
END $$;

CREATE FUNCTION beta.journal_test_reserve(op uuid,ep uuid,rule_arg uuid,start_arg timestamptz,
 offset_arg integer,lease_arg uuid,attempt_arg integer,intent_sha text) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM beta.require_delivery_test('personal_journal_attestor');
 PERFORM pg_advisory_xact_lock(18890421);
 IF NOT EXISTS(SELECT FROM beta.authority a CROSS JOIN beta.occurrence o JOIN beta.slot s ON s.occurrence=o.id
   WHERE a.enabled AND a.epoch=ep AND o.rule=rule_arg AND o.starts=start_arg AND s.minutes=offset_arg
   AND s.lease=lease_arg AND s.attempts=attempt_arg AND s.state='sending' AND s.deadline>clock_timestamp())
 THEN RETURN false; END IF;
 INSERT INTO beta.journal_delivery_reservation VALUES(op,lease_arg,ep,rule_arg,start_arg,offset_arg,attempt_arg,intent_sha)
 ON CONFLICT DO NOTHING;
 RETURN FOUND;
END $$;

CREATE FUNCTION beta.journal_test_attest_outcome(op uuid,ep uuid,verdict text,receipt_sha text,
 chat_arg bigint,message_arg bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM beta.require_delivery_test('personal_journal_attestor');
 PERFORM pg_advisory_xact_lock(18890421);
 IF NOT EXISTS(SELECT FROM beta.journal_delivery_reservation r JOIN beta.authority a ON a.epoch=r.epoch
   WHERE a.enabled AND r.epoch=ep AND r.operation=op) THEN
  RAISE EXCEPTION 'exact journal delivery reservation required' USING ERRCODE='42501';
 END IF;
 INSERT INTO beta.journal_delivery_outcome VALUES(op,verdict,receipt_sha,chat_arg,message_arg)
 ON CONFLICT DO NOTHING;
 IF NOT EXISTS(SELECT FROM beta.journal_delivery_outcome o WHERE o.operation=op
   AND (o.outcome,o.receipt_sha256,o.chat,o.message) IS NOT DISTINCT FROM (verdict,receipt_sha,chat_arg,message_arg))
 THEN RAISE EXCEPTION 'conflicting durable delivery outcome'; END IF;
END $$;

CREATE FUNCTION beta.journal_test_finish(op uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE target record;
BEGIN
 PERFORM beta.require_delivery_test('personal_worker');
 IF NOT beta.owned('personal_worker') THEN RAISE EXCEPTION 'worker fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 SELECT s.id,r.lease,v.outcome,v.chat,v.message INTO STRICT target
 FROM beta.journal_delivery_reservation r JOIN beta.journal_delivery_outcome v USING(operation)
 JOIN beta.authority a ON a.epoch=r.epoch JOIN beta.occurrence o ON (o.rule,o.starts)=(r.rule,r.starts)
 JOIN beta.slot s ON s.occurrence=o.id AND s.minutes=r.minutes
 WHERE a.enabled AND r.operation=op AND s.attempts=r.attempt AND s.lease=r.lease
 FOR SHARE OF a;
 RETURN beta.finish(target.id,target.lease,CASE WHEN target.outcome='rejected' THEN 'not_accepted'
        ELSE target.outcome END,target.chat,target.message);
END $$;

CREATE FUNCTION beta.journal_test_quarantine(ep uuid,lease_arg uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM beta.require_delivery_test('personal_worker');
 IF NOT beta.owned('personal_worker') THEN RAISE EXCEPTION 'worker fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 UPDATE beta.slot s SET state='uncertain',lease=NULL,deadline=NULL
 WHERE s.state='sending' AND s.lease=lease_arg AND EXISTS(SELECT FROM beta.authority a WHERE a.epoch=ep);
 RETURN FOUND;
END $$;

-- The recovery candidate's worker requires the journal path. The underlying
-- claim and finish functions retain their existing safeguards for the wrappers.
REVOKE EXECUTE ON FUNCTION beta.recording_claim(),beta.finish(bigint,uuid,text,bigint,bigint) FROM personal_worker;
GRANT EXECUTE ON FUNCTION beta.journal_test_claim(),beta.journal_test_finish(uuid),
 beta.journal_test_quarantine(uuid,uuid) TO personal_worker;
GRANT EXECUTE ON FUNCTION beta.journal_test_reserve(uuid,uuid,uuid,timestamptz,integer,uuid,integer,text),
 beta.journal_test_attest_outcome(uuid,uuid,text,text,bigint,bigint) TO personal_journal_attestor;
COMMIT;
