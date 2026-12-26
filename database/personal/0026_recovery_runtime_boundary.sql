-- Short-lived enable authority and separately provisioned runtime capabilities.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
CREATE ROLE personal_journal_runtime NOLOGIN;
SET LOCAL ROLE personal_executor;

-- No row in this table can survive a successful or rolled-back activation.
-- A persisted xid from a restored snapshot is not an enable permit.
CREATE TABLE beta.recovery_enable_in_progress (
 epoch uuid PRIMARY KEY REFERENCES beta.recovery_activation_commit
);
CREATE OR REPLACE FUNCTION beta.require_recovery_disabled() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF NEW.enabled AND EXISTS(SELECT FROM beta.recovery_epoch_fence) THEN
  IF TG_OP='UPDATE' AND OLD.enabled AND OLD.epoch=NEW.epoch THEN RETURN NEW; END IF;
  IF NOT EXISTS(SELECT FROM beta.recovery_enable_in_progress WHERE epoch=NEW.epoch) THEN
   RAISE EXCEPTION 'restored authority requires reviewed recovery activation' USING ERRCODE='42501';
  END IF;
 END IF;
 RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION beta.activate_recovered_epoch(ep uuid,gen integer,activation text,owner_sha text)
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
 INSERT INTO beta.recovery_enable_in_progress VALUES(ep);
 UPDATE beta.authority SET enabled=true WHERE epoch=ep;
 DELETE FROM beta.recovery_enable_in_progress WHERE epoch=ep;
 RETURN true;
END $$;

-- Upgraded runtime discovery happens before a client may touch transport.
CREATE FUNCTION beta.journal_runtime_epoch() RETURNS uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
 SELECT epoch FROM beta.authority WHERE enabled
 AND session_user IN ('personal_gateway','personal_worker','personal_journal_attestor','personal_operator')
 AND pg_has_role(session_user,'personal_journal_runtime','MEMBER')
$$;
GRANT EXECUTE ON FUNCTION beta.journal_runtime_epoch()
 TO personal_gateway,personal_worker,personal_journal_attestor,personal_operator;

CREATE OR REPLACE FUNCTION beta.require_delivery_test(role_arg name) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF session_user<>role_arg OR NOT (pg_has_role(session_user,'personal_journal_delivery_test','MEMBER')
                                   OR pg_has_role(session_user,'personal_journal_runtime','MEMBER')) THEN
  RAISE EXCEPTION 'scoped journal delivery identity required' USING ERRCODE='42501';
 END IF;
END $$;

CREATE FUNCTION beta.journal_reminder_body(ep uuid,r uuid,start_arg timestamptz,off_arg integer,lease_arg uuid)
RETURNS TABLE(recipient bigint,title text) LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF NOT beta.owned('personal_worker') OR NOT pg_has_role(session_user,'personal_journal_runtime','MEMBER')
 THEN RAISE EXCEPTION 'scoped journal worker required' USING ERRCODE='42501'; END IF;
 RETURN QUERY SELECT a.recipient,p.title FROM beta.authority a
 JOIN beta.proposal p ON p.epoch=a.epoch JOIN beta.occurrence o ON o.rule=p.id
 JOIN beta.slot s ON s.occurrence=o.id JOIN beta.journal_delivery_reservation j ON j.lease=s.lease
 WHERE a.enabled AND a.epoch=ep AND p.id=r AND o.starts=start_arg AND s.minutes=off_arg
 AND p.state='active' AND o.enabled AND beta.lunar_rule_allowed(p.id)
 AND s.state='sending' AND s.lease=lease_arg AND s.deadline>clock_timestamp()
 AND (j.epoch,j.rule,j.starts,j.minutes,j.attempt)=(ep,r,start_arg,off_arg,s.attempts);
END $$;
GRANT EXECUTE ON FUNCTION beta.journal_reminder_body(uuid,uuid,timestamptz,integer,uuid) TO personal_worker;

CREATE FUNCTION beta.journal_live_gate(actor bigint,bot_arg bigint,pin text,mode text,op text,next_id bigint)
RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF session_user<>'personal_gateway' OR beta.journal_runtime_epoch() IS NULL
 THEN RAISE EXCEPTION 'scoped journal gateway required' USING ERRCODE='42501'; END IF;
 RETURN beta.live_gate(actor,bot_arg,pin,mode,op,next_id);
END $$;
REVOKE EXECUTE ON FUNCTION beta.live_gate(bigint,bigint,text,text,text,bigint) FROM personal_gateway;
GRANT EXECUTE ON FUNCTION beta.journal_live_gate(bigint,bigint,text,text,text,bigint) TO personal_gateway;

-- Keep WAL commits synchronous through the transaction boundary. A function's
-- SET clause alone would reset synchronous_commit when that function returns.
CREATE FUNCTION beta.journal_force_sync() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM set_config('synchronous_commit','on',true);
 RETURN NULL;
END $$;
DO $$ DECLARE target text; BEGIN
 FOREACH target IN ARRAY ARRAY['authority','journal_intent','journal_operation','slot',
   'journal_delivery_reservation','journal_delivery_outcome','recovery_epoch_fence','recovery_withdrawal',
   'recovered_delivery_evidence','recovered_delivery_permit','recovered_delivery_resolution',
   'recovery_activation_review','recovery_activation_commit','live_release','ui_call'] LOOP
  EXECUTE format('CREATE TRIGGER journal_sync BEFORE INSERT OR UPDATE OR DELETE ON beta.%I
                  FOR EACH STATEMENT EXECUTE FUNCTION beta.journal_force_sync()',target);
 END LOOP;
END $$;

-- This earlier permit path has no journal tip binding.
REVOKE EXECUTE ON FUNCTION beta.reconcile(uuid,bigint,text,bigint,bigint,uuid,uuid,text,boolean) FROM personal_operator;
COMMIT;
