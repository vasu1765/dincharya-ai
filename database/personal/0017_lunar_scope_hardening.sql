-- Typed lunar scope and explicit disposable test authority. No membership is seeded.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
CREATE ROLE personal_lunar_test_authority NOLOGIN;
SET LOCAL ROLE personal_executor;

CREATE TABLE beta.lunar_profile_scope (
 profile text PRIMARY KEY REFERENCES beta.lunar_profile,
 scope text NOT NULL CHECK(scope IN ('synthetic','qualified'))
);
INSERT INTO beta.lunar_profile_scope
 SELECT digest,artifact::jsonb->>'scope' FROM beta.lunar_profile;
CREATE FUNCTION beta.bind_lunar_profile_scope() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 INSERT INTO beta.lunar_profile_scope VALUES(NEW.digest,NEW.artifact::jsonb->>'scope');
 RETURN NEW;
END $$;
CREATE TRIGGER bind_lunar_profile_scope AFTER INSERT ON beta.lunar_profile
 FOR EACH ROW EXECUTE FUNCTION beta.bind_lunar_profile_scope();
CREATE TRIGGER lunar_scope_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON beta.lunar_profile_scope
 FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
GRANT SELECT ON beta.lunar_profile_scope TO personal_backup;

-- Membership is granted only by disposable test harnesses. Production roles
-- have no synthetic authority even if an application setting claims otherwise.
CREATE FUNCTION beta.lunar_test_authority() RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT pg_has_role(session_user,'personal_lunar_test_authority','MEMBER')
$$;
CREATE FUNCTION beta.lunar_profile_allowed(profile_arg text) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT EXISTS(SELECT FROM beta.lunar_profile_scope s WHERE s.profile=profile_arg
  AND (s.scope='qualified' OR beta.lunar_test_authority()))
$$;
CREATE FUNCTION beta.lunar_rule_allowed(rule_arg uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT NOT EXISTS(SELECT FROM beta.lunar_rule_member m WHERE m.rule=rule_arg
  AND NOT beta.lunar_profile_allowed(m.profile))
$$;

ALTER FUNCTION beta.admit_synthetic_lunar(text,text,text) RENAME TO admit_synthetic_lunar_base;
REVOKE ALL ON FUNCTION beta.admit_synthetic_lunar_base(text,text,text) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION beta.admit_synthetic_lunar_base(text,text,text) FROM personal_lunar_publisher;
CREATE FUNCTION beta.admit_synthetic_lunar(artifact_arg text,reviewed_digest text,source_digest text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF session_user<>'personal_lunar_publisher' OR NOT beta.lunar_test_authority()
 THEN RAISE EXCEPTION 'isolated lunar test authority required' USING ERRCODE='42501'; END IF;
 PERFORM beta.admit_synthetic_lunar_base(artifact_arg,reviewed_digest,source_digest);
END $$;
REVOKE ALL ON FUNCTION beta.admit_synthetic_lunar(text,text,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.admit_synthetic_lunar(text,text,text) TO personal_lunar_publisher;

CREATE OR REPLACE FUNCTION beta.ui_matching_lunar_profiles(actor bigint,bot_id bigint,frequency_arg text,ordinal_arg integer,
 month_arg text,convention_arg text,intercalation_arg text,repeated_arg text,birth_basis_arg text,tod time)
RETURNS TABLE(profile_digest text) LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM beta.ui_owner(actor,bot_id);
 IF tod IS NULL OR frequency_arg NOT IN ('monthly','annual') OR ordinal_arg NOT BETWEEN 1 AND 30
 THEN RAISE EXCEPTION 'invalid lunar lookup'; END IF;
 RETURN QUERY SELECT p.digest FROM beta.lunar_profile p
 WHERE p.frequency=frequency_arg AND p.ordinal=ordinal_arg AND p.month IS NOT DISTINCT FROM month_arg
 AND p.convention=convention_arg AND p.intercalation=intercalation_arg
 AND p.repeated=repeated_arg AND p.birth_basis=birth_basis_arg
 AND beta.lunar_profile_allowed(p.digest)
 AND NOT EXISTS(SELECT FROM beta.lunar_profile_withdrawal w WHERE w.profile=p.digest)
 AND EXISTS(SELECT FROM beta.lunar_forecast f WHERE f.profile=p.digest AND f.selected_day IS NOT NULL
   AND f.selected_day<=(now() AT TIME ZONE 'Asia/Kolkata')::date+400
   AND (f.selected_day+tod) AT TIME ZONE 'Asia/Kolkata'>clock_timestamp())
 ORDER BY p.digest LIMIT 2;
END $$;
REVOKE ALL ON FUNCTION beta.ui_matching_lunar_profiles(bigint,bigint,text,integer,text,text,text,text,text,time) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.ui_matching_lunar_profiles(bigint,bigint,text,integer,text,text,text,text,text,time) TO personal_gateway;

ALTER FUNCTION beta.ui_draft_generic_lunar(bigint,bigint,bigint,text,text,boolean,time,integer[],integer)
 RENAME TO draft_generic_lunar_scope_base;
REVOKE ALL ON FUNCTION beta.draft_generic_lunar_scope_base(bigint,bigint,bigint,text,text,boolean,time,integer[],integer) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION beta.draft_generic_lunar_scope_base(bigint,bigint,bigint,text,text,boolean,time,integer[],integer)
 FROM personal_gateway;
CREATE FUNCTION beta.ui_draft_generic_lunar(actor bigint,bot_id bigint,req bigint,title_arg text,
 profile_arg text,automatic_arg boolean,tod time,offs integer[],duration integer)
RETURNS TABLE(proposal uuid,ticket uuid,first_day date,end_day date,description text,withheld bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 IF NOT beta.lunar_profile_allowed(profile_arg) OR EXISTS(
    SELECT FROM beta.proposal p JOIN beta.lunar_rule_member m ON m.rule=p.id
    WHERE p.request_id=req AND NOT beta.lunar_profile_allowed(m.profile))
 THEN RETURN; END IF;
 RETURN QUERY SELECT * FROM beta.draft_generic_lunar_scope_base(actor,bot_id,req,title_arg,profile_arg,
                                                              automatic_arg,tod,offs,duration);
END $$;
REVOKE ALL ON FUNCTION beta.ui_draft_generic_lunar(bigint,bigint,bigint,text,text,boolean,time,integer[],integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.ui_draft_generic_lunar(bigint,bigint,bigint,text,text,boolean,time,integer[],integer)
 TO personal_gateway;

ALTER FUNCTION beta.ui_draft_lunar_pair(bigint,bigint,bigint,text,text,integer,text,text,text,text,text,boolean,time,integer[],integer)
 RENAME TO draft_lunar_pair_scope_base;
REVOKE ALL ON FUNCTION beta.draft_lunar_pair_scope_base(bigint,bigint,bigint,text,text,integer,text,text,text,text,text,boolean,time,integer[],integer) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION beta.draft_lunar_pair_scope_base(bigint,bigint,bigint,text,text,integer,text,text,text,text,text,boolean,time,integer[],integer)
 FROM personal_gateway;
CREATE FUNCTION beta.ui_draft_lunar_pair(actor bigint,bot_id bigint,req bigint,title_arg text,
 freq text,tithi integer,month_arg text,convention_arg text,kind text,repeat_arg text,basis text,
 automatic_arg boolean,tod time,offs integer[],duration integer)
RETURNS TABLE(proposal uuid,ticket uuid,shukla_day date,krishna_day date,
 coverage_start date,coverage_end date,withheld bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 IF EXISTS(SELECT FROM beta.proposal p JOIN beta.lunar_rule_member m ON m.rule=p.id
           WHERE p.request_id=req AND NOT beta.lunar_profile_allowed(m.profile))
 THEN RETURN; END IF;
 RETURN QUERY SELECT * FROM beta.draft_lunar_pair_scope_base(actor,bot_id,req,title_arg,freq,tithi,
    month_arg,convention_arg,kind,repeat_arg,basis,automatic_arg,tod,offs,duration);
END $$;
REVOKE ALL ON FUNCTION beta.ui_draft_lunar_pair(bigint,bigint,bigint,text,text,integer,text,text,text,text,text,boolean,time,integer[],integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.ui_draft_lunar_pair(bigint,bigint,bigint,text,text,integer,text,text,text,text,text,boolean,time,integer[],integer)
 TO personal_gateway;

ALTER FUNCTION beta.project_generic_lunar(beta.proposal,boolean) RENAME TO project_generic_lunar_scope_base;
REVOKE ALL ON FUNCTION beta.project_generic_lunar_scope_base(beta.proposal,boolean) FROM PUBLIC;
CREATE FUNCTION beta.project_generic_lunar(p beta.proposal,rolling boolean) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF NOT beta.lunar_rule_allowed(p.id) THEN
  IF NOT rolling THEN RAISE EXCEPTION 'lunar profile lacks deployment authority' USING ERRCODE='P2001'; END IF;
  UPDATE beta.slot s SET state='cancelled' FROM beta.occurrence o
   WHERE s.occurrence=o.id AND o.rule=p.id AND s.state='pending';
  UPDATE beta.occurrence o SET enabled=false WHERE o.rule=p.id AND o.enabled AND o.starts>clock_timestamp();
  RETURN;
 END IF;
 PERFORM beta.project_generic_lunar_scope_base(p,rolling);
END $$;
REVOKE ALL ON FUNCTION beta.project_generic_lunar(beta.proposal,boolean) FROM PUBLIC;

-- Existing synthetic slots are never selected by a live worker. A disposable
-- worker may process them only while it holds the explicit test membership.
CREATE OR REPLACE FUNCTION beta.claim() RETURNS TABLE(slot_id bigint,token uuid,recipient bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE a beta.authority;
BEGIN
 IF NOT beta.owned('personal_worker') THEN RAISE EXCEPTION 'worker fenced'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 SELECT * INTO STRICT a FROM beta.authority WHERE enabled FOR SHARE;
 UPDATE beta.slot SET state='uncertain',lease=NULL,deadline=NULL WHERE state='sending' AND deadline<=clock_timestamp();
 UPDATE beta.slot SET state='cancelled' WHERE state='pending' AND due<now()-a.lookback;
 IF EXISTS(SELECT 1 FROM beta.slot WHERE state='sending') THEN RETURN; END IF;
 RETURN QUERY WITH picked AS (
 SELECT s.id FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence
 WHERE s.state='pending' AND s.due<=now() AND (s.retry_after IS NULL OR s.retry_after<=now())
 AND beta.lunar_rule_allowed(o.rule)
 ORDER BY s.due,s.id LIMIT 1 FOR UPDATE OF s SKIP LOCKED)
 UPDATE beta.slot s SET state='sending',attempts=attempts+1,lease=gen_random_uuid(),deadline=clock_timestamp()+interval '2 minutes'
 FROM picked WHERE s.id=picked.id RETURNING s.id,s.lease,a.recipient;
END $$;
REVOKE ALL ON FUNCTION beta.claim() FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION beta.claim() FROM personal_worker;
COMMIT;
