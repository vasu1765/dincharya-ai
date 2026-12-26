BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int / 10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
SET LOCAL ROLE personal_executor;

CREATE FUNCTION beta.valid_preferences(settings jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,pg_temp AS $$
DECLARE field text; value jsonb; offsets integer[];
BEGIN
 IF jsonb_typeof(settings) IS DISTINCT FROM 'object' OR octet_length(settings::text)>8192 THEN RETURN false; END IF;
 FOR field,value IN SELECT e.key,e.value FROM jsonb_each(settings) e LOOP
   IF NOT (CASE field
      WHEN 'language' THEN value IN ('"en"','"hi"','"hinglish"')
      WHEN 'location' THEN value='"delhi"'
      WHEN 'timezone' THEN value='"Asia/Kolkata"'
      WHEN 'lunar_convention' THEN value IN ('"amanta"','"purnimanta"','null')
      WHEN 'intercalation' THEN value IN ('"ordinary"','"adhika"','"both"','null')
      WHEN 'repeat_policy' THEN value IN ('"review"','"first"','"last"')
      WHEN 'birth_basis' THEN value IN ('"instant"','"sunrise"','null')
      WHEN 'observance_preferences' THEN value IN ('{}','null')
      WHEN 'default_duration' THEN value='null' OR
        CASE WHEN value::text ~ '^[0-9]{1,4}$' THEN value::text::integer BETWEEN 1 AND 1440 ELSE false END
      WHEN 'reminder_offsets' THEN jsonb_typeof(value)='array'
      ELSE false END) THEN RETURN false;
   END IF;
   IF field='reminder_offsets' THEN
     IF jsonb_array_length(value)>9 OR EXISTS(SELECT FROM jsonb_array_elements(value) x WHERE x::text !~ '^[0-9]{1,5}$')
     THEN RETURN false; END IF;
     SELECT array_agg(x::text::integer) INTO offsets FROM jsonb_array_elements(value) x;
     IF EXISTS(SELECT FROM unnest(offsets) n WHERE n>10080)
        OR value<>(SELECT coalesce(jsonb_agg(n ORDER BY n),'[]') FROM (SELECT DISTINCT unnest(offsets) n) ordered)
     THEN RETURN false; END IF;
   END IF;
 END LOOP;
 RETURN true;
END $$;

-- Revision zero is a virtual empty snapshot. The epoch fences attempts across restores.
CREATE TABLE beta.preference_revision (
 epoch uuid NOT NULL, revision bigint NOT NULL CHECK(revision>0),
 schema_version integer NOT NULL DEFAULT 1 CHECK(schema_version=1),
 settings jsonb NOT NULL CHECK(beta.valid_preferences(settings)),
 PRIMARY KEY(epoch,revision)
);
CREATE TABLE beta.preference_head (
 epoch uuid PRIMARY KEY, revision bigint NOT NULL,
 FOREIGN KEY(epoch,revision) REFERENCES beta.preference_revision
);
CREATE TABLE beta.preference_change (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), epoch uuid NOT NULL,
 request bigint UNIQUE NOT NULL CHECK(request>0), expected bigint NOT NULL CHECK(expected>=0),
 prior jsonb NOT NULL CHECK(beta.valid_preferences(prior)),
 desired jsonb NOT NULL CHECK(beta.valid_preferences(desired)),
 desired_digest text NOT NULL CHECK(desired_digest=encode(sha256(convert_to(desired::text,'UTF8')),'hex')),
 preview uuid UNIQUE NOT NULL REFERENCES beta.ui_call,
 expires timestamptz NOT NULL, outcome text CHECK(outcome IN ('applied','rejected','expired','stale'))
);
CREATE TABLE beta.proposal_preference (
 proposal uuid PRIMARY KEY REFERENCES beta.proposal,
 epoch uuid NOT NULL, revision bigint NOT NULL CHECK(revision>=0)
);
CREATE TRIGGER preference_revision_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON beta.preference_revision
 FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
CREATE TRIGGER proposal_preference_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON beta.proposal_preference
 FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();

CREATE FUNCTION beta.ui_preferences(actor bigint,bot_id bigint,req bigint)
RETURNS TABLE(owner_epoch uuid,preference_revision bigint,settings jsonb)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; rev bigint;
BEGIN
 ep:=beta.ui_owner(actor,bot_id);
 SELECT b.revision INTO rev FROM beta.proposal_preference b JOIN beta.proposal p ON p.id=b.proposal
 WHERE b.epoch=ep AND p.request_id=req;
 IF NOT FOUND THEN SELECT c.expected INTO rev FROM beta.preference_change c WHERE c.epoch=ep AND c.request=req; END IF;
 IF NOT FOUND THEN SELECT h.revision INTO rev FROM beta.preference_head h WHERE h.epoch=ep; END IF;
 RETURN QUERY SELECT ep,coalesce(rev,0),coalesce(r.settings,'{}')
 FROM (SELECT 1) placeholder LEFT JOIN beta.preference_revision r ON r.epoch=ep AND r.revision=rev;
END $$;

CREATE FUNCTION beta.ui_draft_preference(actor bigint,bot_id bigint,req bigint,expected bigint,desired_arg jsonb)
RETURNS TABLE(change_id uuid,ticket uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; c beta.preference_change; t uuid; new_id uuid; prior_arg jsonb;
BEGIN
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO c FROM beta.preference_change WHERE request=req;
 IF FOUND THEN
   IF (c.epoch,c.expected,c.desired) IS DISTINCT FROM (ep,expected,desired_arg)
   THEN RAISE EXCEPTION 'preference request mismatch'; END IF;
   RETURN QUERY SELECT c.id,NULL::uuid;
   RETURN;
 END IF;
 SELECT p.settings INTO prior_arg FROM beta.ui_preferences(actor,bot_id,NULL) p WHERE p.preference_revision=expected;
 IF NOT FOUND OR NOT beta.valid_preferences(desired_arg) OR prior_arg=desired_arg THEN RETURN; END IF;
 t:=beta.ui_reply(actor,bot_id,req);
 IF t IS NULL THEN RETURN; END IF;
 INSERT INTO beta.preference_change(epoch,request,expected,prior,desired,desired_digest,preview,expires)
 VALUES(ep,req,expected,prior_arg,desired_arg,encode(sha256(convert_to(desired_arg::text,'UTF8')),'hex'),t,clock_timestamp()+interval '15 minutes') RETURNING id INTO new_id;
 RETURN QUERY SELECT new_id,t;
END $$;

CREATE FUNCTION beta.ui_decide_preference(actor bigint,bot_id bigint,change_arg uuid,origin bigint,accept boolean)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; c beta.preference_change; rev bigint; outcome_arg text;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO c FROM beta.preference_change WHERE id=change_arg AND epoch=ep FOR UPDATE;
 IF NOT FOUND OR accept IS NULL OR NOT EXISTS(SELECT FROM beta.ui_call u WHERE u.id=c.preview
    AND u.epoch=ep AND u.method='sendMessage' AND u.state='received' AND u.chat=actor AND u.message=origin)
 THEN RETURN NULL; END IF;
 IF c.outcome IS NOT NULL THEN RETURN c.outcome; END IF;
 SELECT revision INTO rev FROM beta.preference_head WHERE epoch=ep FOR UPDATE;
 outcome_arg:=CASE WHEN c.expires<=clock_timestamp() THEN 'expired'
   WHEN NOT accept THEN 'rejected' WHEN coalesce(rev,0)<>c.expected THEN 'stale' ELSE 'applied' END;
 IF outcome_arg='applied' THEN
   INSERT INTO beta.preference_revision(epoch,revision,settings) VALUES(ep,c.expected+1,c.desired);
   INSERT INTO beta.preference_head VALUES(ep,c.expected+1)
   ON CONFLICT(epoch) DO UPDATE SET revision=excluded.revision;
 END IF;
 UPDATE beta.preference_change SET outcome=outcome_arg WHERE id=c.id;
 RETURN outcome_arg;
END $$;

CREATE FUNCTION beta.ui_bind_preferences(actor bigint,bot_id bigint,req bigint,proposal_arg uuid,revision_arg bigint)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; saved bigint;
BEGIN
 ep:=beta.ui_owner(actor,bot_id);
 IF NOT EXISTS(SELECT FROM beta.proposal p WHERE p.id=proposal_arg AND p.epoch=ep AND p.request_id=req)
 THEN RAISE EXCEPTION 'foreign scheduling proposal'; END IF;
 SELECT b.revision INTO saved FROM beta.proposal_preference b WHERE b.proposal=proposal_arg AND b.epoch=ep;
 IF NOT FOUND THEN
   SELECT p.preference_revision INTO saved FROM beta.ui_preferences(actor,bot_id,NULL) p;
   IF saved IS DISTINCT FROM revision_arg THEN RAISE EXCEPTION 'preferences changed before preview'; END IF;
   IF NOT EXISTS(SELECT FROM beta.proposal p JOIN beta.ui_call u ON p.id=u.proposal
       WHERE p.id=proposal_arg AND p.state='pending' AND u.method='sendMessage' AND u.state='reserved')
   THEN RAISE EXCEPTION 'preference binding requires a new preview'; END IF;
   INSERT INTO beta.proposal_preference VALUES(proposal_arg,ep,revision_arg);
 ELSIF saved IS DISTINCT FROM revision_arg THEN RAISE EXCEPTION 'preference replay mismatch';
 END IF;
END $$;

GRANT EXECUTE ON FUNCTION beta.ui_preferences(bigint,bigint,bigint),beta.ui_draft_preference(bigint,bigint,bigint,bigint,jsonb),
 beta.ui_decide_preference(bigint,bigint,uuid,bigint,boolean),beta.ui_bind_preferences(bigint,bigint,bigint,uuid,bigint) TO personal_gateway;
GRANT SELECT ON beta.preference_revision,beta.preference_head,beta.preference_change,beta.proposal_preference TO personal_backup;
COMMIT;
