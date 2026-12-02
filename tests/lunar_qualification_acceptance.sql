DO $$ BEGIN
 IF has_function_privilege('personal_gateway','beta.authorize_qualified_lunar(text,text,timestamptz)','EXECUTE')
 OR has_function_privilege('personal_gateway','beta.publish_qualified_lunar(text,text,text)','EXECUTE')
 OR has_function_privilege('personal_lunar_publisher','beta.authorize_qualified_lunar(text,text,timestamptz)','EXECUTE')
 OR has_function_privilege('personal_lunar_reviewer','beta.publish_qualified_lunar(text,text,text)','EXECUTE')
 OR has_table_privilege('personal_lunar_publisher','beta.lunar_qualification_grant','INSERT')
 THEN RAISE EXCEPTION 'lunar authority separation failure'; END IF;
END $$;

SET SESSION AUTHORIZATION personal_lunar_publisher;
DO $$ BEGIN
 BEGIN
   PERFORM beta.authorize_qualified_lunar(current_setting('lun.left_qualification'),
       current_setting('lun.left_qualification_sha'),now()+interval '1 hour');
   RAISE EXCEPTION 'publisher authorized its own publication' USING ERRCODE='P9999';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
 BEGIN
   PERFORM beta.publish_qualified_lunar(current_setting('lun.missing_profile'),
       current_setting('lun.missing_profile_sha'),current_setting('lun.missing_qualification_sha'));
   RAISE EXCEPTION 'publication without a grant accepted' USING ERRCODE='P9999';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
END $$;
RESET SESSION AUTHORIZATION;

SET SESSION AUTHORIZATION personal_lunar_reviewer;
DO $$
DECLARE partial_review text:=replace(current_setting('lun.missing_qualification'),'"direct"','"partial"');
BEGIN
 BEGIN
   PERFORM beta.authorize_qualified_lunar(partial_review,encode(sha256(convert_to(partial_review,'UTF8')),'hex'),
       now()+interval '1 hour');
   RAISE EXCEPTION 'partial evidence authorized' USING ERRCODE='P9999';
 EXCEPTION WHEN raise_exception THEN NULL;
 END;
 BEGIN
   PERFORM beta.authorize_qualified_lunar(current_setting('lun.missing_qualification'),
       current_setting('lun.missing_qualification_sha'),now()-interval '1 hour');
   RAISE EXCEPTION 'expired grant accepted' USING ERRCODE='P9999';
 EXCEPTION WHEN raise_exception THEN NULL;
 END;
END $$;
SELECT beta.authorize_qualified_lunar(current_setting('lun.left_qualification'),
  current_setting('lun.left_qualification_sha'),now()+interval '1 hour');
SELECT beta.authorize_qualified_lunar(current_setting('lun.right_qualification'),
  current_setting('lun.right_qualification_sha'),now()+interval '1 hour');
SELECT beta.authorize_qualified_lunar(current_setting('lun.timeout_qualification'),
  current_setting('lun.timeout_qualification_sha'),clock_timestamp()+interval '1 second');
RESET SESSION AUTHORIZATION;
SELECT pg_sleep(1.05);

SET SESSION AUTHORIZATION personal_lunar_publisher;
DO $$
DECLARE modified text:=replace(current_setting('lun.left_profile'),'"status":"skipped"','"status":"guarded"');
BEGIN
 BEGIN
   PERFORM beta.publish_qualified_lunar(modified,encode(sha256(convert_to(modified,'UTF8')),'hex'),
       current_setting('lun.left_qualification_sha'));
   RAISE EXCEPTION 'altered forecast accepted' USING ERRCODE='P9999';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
 BEGIN
   PERFORM beta.publish_qualified_lunar(current_setting('lun.timeout_profile'),
       current_setting('lun.timeout_profile_sha'),current_setting('lun.timeout_qualification_sha'));
   RAISE EXCEPTION 'expired authorization accepted' USING ERRCODE='P9999';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
END $$;
SELECT beta.publish_qualified_lunar(current_setting('lun.left_profile'),
  current_setting('lun.left_profile_sha'),current_setting('lun.left_qualification_sha'));
SELECT beta.publish_qualified_lunar(current_setting('lun.right_profile'),
  current_setting('lun.right_profile_sha'),current_setting('lun.right_qualification_sha'));
DO $$ BEGIN
 BEGIN
   PERFORM beta.publish_qualified_lunar(current_setting('lun.left_profile'),
       current_setting('lun.left_profile_sha'),current_setting('lun.left_qualification_sha'));
   RAISE EXCEPTION 'publication replay accepted' USING ERRCODE='P9999';
 EXCEPTION WHEN raise_exception THEN NULL;
 END;
END $$;
RESET SESSION AUTHORIZATION;

SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.acquire();
DO $$
DECLARE rec record; outcome text;
BEGIN
 BEGIN
   PERFORM beta.publish_qualified_lunar(current_setting('lun.missing_profile'),
       current_setting('lun.missing_profile_sha'),current_setting('lun.missing_qualification_sha'));
   RAISE EXCEPTION 'gateway published a profile' USING ERRCODE='P9999';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
 SELECT profile_digest INTO STRICT outcome FROM beta.ui_matching_lunar_profiles(
   101,102,'monthly',11,NULL,'purnimanta','ordinary','review','explicit_rule','06:00');
 IF outcome IS DISTINCT FROM current_setting('lun.left_profile_sha') THEN
   RAISE EXCEPTION 'qualified profile unavailable to gateway';
 END IF;
 SELECT * INTO STRICT rec FROM beta.ui_draft_lunar_pair(101,102,1601,'Qualified fixture pair',
   'monthly',11,NULL,'purnimanta','ordinary','review','explicit_rule',false,'06:00',ARRAY[0],60);
 IF NOT beta.ui_finish(101,102,rec.ticket,true,1601) THEN RAISE EXCEPTION 'fixture preview receipt'; END IF;
 SELECT status INTO STRICT outcome FROM beta.ui_decide(101,102,rec.proposal,1601,true);
 IF outcome IS DISTINCT FROM 'active' THEN RAISE EXCEPTION 'qualified pair did not activate'; END IF;
END $$;
SELECT pg_advisory_unlock(943821,1);
RESET SESSION AUTHORIZATION;
DO $$ BEGIN
 IF (SELECT count(*) FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule WHERE p.request_id=1601)<>2
 OR (SELECT count(*) FROM beta.lunar_forecast f WHERE f.profile IN
     (current_setting('lun.left_profile_sha'),current_setting('lun.right_profile_sha')) AND f.disposition='skipped')<>2
 THEN RAISE EXCEPTION 'qualified pair or withheld forecast count mismatch'; END IF;
END $$;

SET SESSION AUTHORIZATION personal_lunar_publisher;
DO $$ BEGIN
 IF NOT beta.withdraw_synthetic_lunar(current_setting('lun.right_profile_sha')) THEN
   RAISE EXCEPTION 'qualified withdrawal failed';
 END IF;
 BEGIN
   PERFORM beta.publish_qualified_lunar(current_setting('lun.right_profile'),
       current_setting('lun.right_profile_sha'),current_setting('lun.right_qualification_sha'));
   RAISE EXCEPTION 'withdrawn profile resurrected' USING ERRCODE='P9999';
 EXCEPTION WHEN raise_exception THEN NULL;
 END;
END $$;
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION personal_worker;
SELECT beta.acquire();
SELECT beta.roll_forward();
SELECT pg_advisory_unlock(943821,2);
RESET SESSION AUTHORIZATION;
DO $$ BEGIN
 IF EXISTS(SELECT FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule WHERE p.request_id=1601 AND o.enabled)
 OR EXISTS(SELECT FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence
           JOIN beta.proposal p ON p.id=o.rule WHERE p.request_id=1601 AND s.state<>'cancelled')
 OR (SELECT count(*) FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule
              WHERE p.request_id=1401 AND o.enabled)<>1
 THEN RAISE EXCEPTION 'withdrawal fencing or legacy compatibility failure'; END IF;
END $$;
