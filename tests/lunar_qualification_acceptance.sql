SELECT set_config('lun.legacy',digest,false) FROM beta.lunar_profile WHERE ordinal=14;
DO $$ BEGIN
 IF has_function_privilege('personal_worker','beta.claim()','EXECUTE')
 OR has_function_privilege('personal_worker','beta.claim_notice()','EXECUTE')
 OR NOT has_function_privilege('personal_worker','beta.recording_claim()','EXECUTE')
 OR has_function_privilege('personal_gateway','beta.draft_lunar_pair_scope_base(bigint,bigint,bigint,text,text,integer,text,text,text,text,text,boolean,time,integer[],integer)','EXECUTE')
 OR has_function_privilege('personal_gateway','beta.draft_generic_lunar_scope_base(bigint,bigint,bigint,text,text,boolean,time,integer[],integer)','EXECUTE')
 OR has_function_privilege('personal_worker','beta.project_generic_lunar_scope_base(beta.proposal,boolean)','EXECUTE')
 OR has_function_privilege('personal_lunar_publisher','beta.admit_synthetic_lunar_base(text,text,text)','EXECUTE')
 OR has_function_privilege('personal_gateway','beta.authorize_qualified_lunar(text,text,timestamptz)','EXECUTE')
 OR has_function_privilege('personal_gateway','beta.publish_qualified_lunar(text,text,text,integer)','EXECUTE')
 OR has_function_privilege('personal_lunar_publisher','beta.authorize_qualified_lunar(text,text,timestamptz)','EXECUTE')
 OR has_function_privilege('personal_lunar_reviewer','beta.publish_qualified_lunar(text,text,text,integer)','EXECUTE')
 OR EXISTS(SELECT FROM pg_proc p
      CROSS JOIN LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a
      WHERE a.grantee=0 AND a.privilege_type='EXECUTE' AND p.oid IN (
        'beta.publish_qualified_lunar(text,text,text,integer)'::regprocedure,
        'beta.ui_draft_generic_lunar(bigint,bigint,bigint,text,text,boolean,time,integer[],integer)'::regprocedure,
        'beta.ui_draft_lunar_pair(bigint,bigint,bigint,text,text,integer,text,text,text,text,text,boolean,time,integer[],integer)'::regprocedure))
 OR has_table_privilege('personal_lunar_publisher','beta.lunar_qualification_grant','INSERT')
 OR has_table_privilege('personal_lunar_publisher','beta.lunar_profile_scope','INSERT')
 OR NOT has_table_privilege('personal_backup','beta.lunar_profile_scope','SELECT')
 OR (SELECT count(*) FROM beta.lunar_profile_scope WHERE scope='synthetic')<>2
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
       current_setting('lun.missing_profile_sha'),current_setting('lun.missing_qualification_sha'),1);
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
DO $$ BEGIN
 BEGIN
  PERFORM beta.authorize_qualified_lunar(current_setting('lun.left_qualification'),
      current_setting('lun.left_qualification_sha'),now()+interval '1 hour');
  RAISE EXCEPTION 'active grant superseded' USING ERRCODE='P9999';
 EXCEPTION WHEN raise_exception THEN NULL;
 END;
END $$;
RESET SESSION AUTHORIZATION;
SELECT pg_sleep(1.05);

SET SESSION AUTHORIZATION personal_lunar_publisher;
DO $$
DECLARE modified text:=replace(current_setting('lun.left_profile'),'"status":"skipped"','"status":"guarded"');
BEGIN
 BEGIN
   PERFORM beta.publish_qualified_lunar(modified,encode(sha256(convert_to(modified,'UTF8')),'hex'),
       current_setting('lun.left_qualification_sha'),1);
   RAISE EXCEPTION 'altered forecast accepted' USING ERRCODE='P9999';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
 BEGIN
   PERFORM beta.publish_qualified_lunar(current_setting('lun.left_profile'),
       current_setting('lun.left_profile_sha'),current_setting('lun.right_qualification_sha'),1);
   RAISE EXCEPTION 'cross-grant substitution accepted' USING ERRCODE='P9999';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
 BEGIN
   PERFORM beta.publish_qualified_lunar(current_setting('lun.timeout_profile'),
       current_setting('lun.timeout_profile_sha'),current_setting('lun.timeout_qualification_sha'),1);
   RAISE EXCEPTION 'expired authorization accepted' USING ERRCODE='P9999';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
END $$;
RESET SESSION AUTHORIZATION;

SET SESSION AUTHORIZATION personal_lunar_reviewer;
DO $$
DECLARE changed text:=regexp_replace(current_setting('lun.timeout_qualification'),
 '("candidate_sha256":")[0-9a-f]{64}','\1'||repeat('0',64));
BEGIN
 BEGIN
  PERFORM beta.authorize_qualified_lunar(changed,encode(sha256(convert_to(changed,'UTF8')),'hex'),
      now()+interval '1 hour');
  RAISE EXCEPTION 'different reviewed bytes reauthorized' USING ERRCODE='P9999';
 EXCEPTION WHEN raise_exception THEN NULL;
 END;
END $$;
SELECT beta.authorize_qualified_lunar(current_setting('lun.timeout_qualification'),
 current_setting('lun.timeout_qualification_sha'),now()+interval '1 hour') AS timeout_version \gset
SELECT set_config('lun.timeout_version',:'timeout_version',false);
RESET SESSION AUTHORIZATION;

SET SESSION AUTHORIZATION personal_lunar_publisher;
DO $$ BEGIN
 BEGIN
  PERFORM beta.publish_qualified_lunar(current_setting('lun.timeout_profile'),
      current_setting('lun.timeout_profile_sha'),current_setting('lun.timeout_qualification_sha'),1);
  RAISE EXCEPTION 'stale grant version accepted' USING ERRCODE='P9999';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
 BEGIN
  PERFORM beta.publish_qualified_lunar(current_setting('lun.timeout_profile'),
      current_setting('lun.timeout_profile_sha'),current_setting('lun.left_qualification_sha'),1);
  RAISE EXCEPTION 'reauthorized profile used another grant' USING ERRCODE='P9999';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
END $$;
SELECT beta.publish_qualified_lunar(current_setting('lun.timeout_profile'),
  current_setting('lun.timeout_profile_sha'),current_setting('lun.timeout_qualification_sha'),
  current_setting('lun.timeout_version')::integer);
SELECT beta.publish_qualified_lunar(current_setting('lun.left_profile'),
  current_setting('lun.left_profile_sha'),current_setting('lun.left_qualification_sha'),1);
SELECT beta.publish_qualified_lunar(current_setting('lun.right_profile'),
  current_setting('lun.right_profile_sha'),current_setting('lun.right_qualification_sha'),1);
DO $$ BEGIN
 BEGIN
   PERFORM beta.publish_qualified_lunar(current_setting('lun.left_profile'),
       current_setting('lun.left_profile_sha'),current_setting('lun.left_qualification_sha'),1);
   RAISE EXCEPTION 'publication replay accepted' USING ERRCODE='P9999';
 EXCEPTION WHEN raise_exception THEN NULL;
 END;
END $$;
RESET SESSION AUTHORIZATION;

SET SESSION AUTHORIZATION personal_lunar_reviewer;
DO $$ BEGIN
 BEGIN
  PERFORM beta.authorize_qualified_lunar(current_setting('lun.timeout_qualification'),
      current_setting('lun.timeout_qualification_sha'),now()+interval '1 hour');
  RAISE EXCEPTION 'published profile reauthorized' USING ERRCODE='P9999';
 EXCEPTION WHEN raise_exception THEN NULL;
 END;
END $$;
RESET SESSION AUTHORIZATION;
DO $$ BEGIN
 IF (SELECT count(*) FROM beta.lunar_qualification_grant
     WHERE profile_digest=current_setting('lun.timeout_profile_sha'))<>2
 OR (SELECT max(authorization_version) FROM beta.lunar_qualification_grant
     WHERE profile_digest=current_setting('lun.timeout_profile_sha'))<>2
 THEN RAISE EXCEPTION 'append-only grant history missing'; END IF;
END $$;

REVOKE personal_lunar_test_authority FROM personal_gateway;
SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.acquire();
DO $$
DECLARE rec record; outcome text;
BEGIN
 BEGIN
   PERFORM beta.publish_qualified_lunar(current_setting('lun.missing_profile'),
       current_setting('lun.missing_profile_sha'),current_setting('lun.missing_qualification_sha'),1);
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
       current_setting('lun.right_profile_sha'),current_setting('lun.right_qualification_sha'),1);
   RAISE EXCEPTION 'withdrawn profile resurrected' USING ERRCODE='P9999';
 EXCEPTION WHEN raise_exception THEN NULL;
 END;
END $$;
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION personal_lunar_reviewer;
DO $$ BEGIN
 BEGIN
  PERFORM beta.authorize_qualified_lunar(current_setting('lun.right_qualification'),
      current_setting('lun.right_qualification_sha'),now()+interval '1 hour');
  RAISE EXCEPTION 'withdrawn profile reauthorized' USING ERRCODE='P9999';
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

GRANT personal_lunar_test_authority TO personal_gateway;
-- Both profiles must be individually eligible for these negative pair controls.
SET SESSION AUTHORIZATION personal_lunar_reviewer;
SELECT beta.authorize_qualified_lunar(current_setting('lun.incompatible_qualification'),
 current_setting('lun.incompatible_qualification_sha'),now()+interval '1 hour');
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION personal_lunar_publisher;
SELECT beta.publish_qualified_lunar(current_setting('lun.incompatible_profile'),
 current_setting('lun.incompatible_profile_sha'),current_setting('lun.incompatible_qualification_sha'),1);
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.acquire();
DO $$ BEGIN
 IF (SELECT count(*) FROM beta.ui_matching_lunar_profiles(101,102,'monthly',11,
      NULL,'purnimanta','ordinary','review','explicit_rule','06:00'))<>1
 OR (SELECT profile_digest FROM beta.ui_matching_lunar_profiles(101,102,'monthly',26,
      NULL,'purnimanta','ordinary','review','explicit_rule','06:00'))
      IS DISTINCT FROM current_setting('lun.incompatible_profile_sha')
 OR EXISTS(SELECT FROM beta.ui_draft_lunar_pair(101,102,1703,'Incompatible provenance pair',
       'monthly',11,NULL,'purnimanta','ordinary','review','explicit_rule',false,'06:00',ARRAY[0],60))
 THEN RAISE EXCEPTION 'incompatible pair fence or eligibility control failed'; END IF;
END $$;
SELECT pg_advisory_unlock(943821,1);
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION personal_lunar_publisher;
DO $$ BEGIN
 IF NOT beta.withdraw_synthetic_lunar(current_setting('lun.incompatible_profile_sha')) THEN
  RAISE EXCEPTION 'incompatible fixture withdrawal failed';
 END IF;
END $$;
SELECT beta.admit_synthetic_lunar(current_setting('lun.synthetic_partner'),
 current_setting('lun.synthetic_partner_sha'),current_setting('lun.synthetic_source_sha'));
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.acquire();
DO $$ BEGIN
 IF (SELECT profile_digest FROM beta.ui_matching_lunar_profiles(101,102,'monthly',26,
      NULL,'purnimanta','ordinary','review','explicit_rule','06:00'))
      IS DISTINCT FROM current_setting('lun.synthetic_partner_sha')
 OR EXISTS(SELECT FROM beta.ui_draft_lunar_pair(101,102,1704,'Mixed eligible pair',
       'monthly',11,NULL,'purnimanta','ordinary','review','explicit_rule',false,'06:00',ARRAY[0],60))
 THEN RAISE EXCEPTION 'mixed pair fence or eligibility control failed'; END IF;
END $$;
SELECT pg_advisory_unlock(943821,1);
RESET SESSION AUTHORIZATION;

-- Preserve a pending synthetic approval before removing disposable authority.
SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.acquire();
DO $$ DECLARE rec record; BEGIN
 SELECT * INTO STRICT rec FROM beta.ui_draft_generic_lunar(101,102,1700,'Synthetic live fence',
   current_setting('lun.legacy'),false,'07:00',ARRAY[0],60);
 PERFORM beta.ui_finish(101,102,rec.ticket,true,1700);
 PERFORM set_config('lun.synthetic_pending',rec.proposal::text,false);
END $$;
SELECT pg_advisory_unlock(943821,1);
RESET SESSION AUTHORIZATION;

REVOKE personal_lunar_test_authority FROM personal_lunar_publisher,personal_gateway,personal_worker;
SET SESSION AUTHORIZATION personal_lunar_publisher;
DO $$ DECLARE blocked boolean:=false; BEGIN
 BEGIN
  PERFORM beta.admit_synthetic_lunar('{}',repeat('0',64),repeat('1',64));
 EXCEPTION WHEN insufficient_privilege THEN blocked:=true;
 END;
 IF NOT blocked THEN RAISE EXCEPTION 'synthetic admission escaped test authority'; END IF;
END $$;
RESET SESSION AUTHORIZATION;

SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.acquire();
DO $$ DECLARE outcome text; BEGIN
 IF EXISTS(SELECT FROM beta.ui_matching_lunar_profiles(101,102,'monthly',14,
       NULL,'purnimanta','ordinary','review','explicit_rule','07:00'))
 OR NOT EXISTS(SELECT FROM beta.ui_matching_lunar_profiles(101,102,'monthly',11,
       NULL,'purnimanta','ordinary','review','explicit_rule','06:00'))
 OR EXISTS(SELECT FROM beta.ui_draft_generic_lunar(101,102,1701,'Synthetic deployment draft',
       current_setting('lun.legacy'),false,'07:00',ARRAY[0],60))
 OR EXISTS(SELECT FROM beta.ui_draft_lunar_pair(101,102,1702,'Mixed scope pair',
       'monthly',11,NULL,'purnimanta','ordinary','review','explicit_rule',false,'06:00',ARRAY[0],60))
 THEN RAISE EXCEPTION 'synthetic or mixed deployment lookup/draft accepted'; END IF;
 SELECT status INTO STRICT outcome FROM beta.ui_decide(101,102,current_setting('lun.synthetic_pending')::uuid,1700,true);
 IF outcome<>'expired' THEN RAISE EXCEPTION 'synthetic deployment approval accepted'; END IF;
END $$;
SELECT pg_advisory_unlock(943821,1);
RESET SESSION AUTHORIZATION;

UPDATE beta.slot s SET due=now() FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule
 WHERE s.occurrence=o.id AND p.request_id=1401 AND s.state='pending';
SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.acquire();
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION personal_worker;
SELECT beta.acquire();
DO $$ DECLARE claimed bigint; BEGIN
 IF NOT beta.recording_ready() THEN RAISE EXCEPTION 'worker fixture was not ready to claim'; END IF;
 SELECT count(*) INTO claimed FROM beta.recording_claim();
 IF claimed<>0 THEN RAISE EXCEPTION 'live worker claimed synthetic delivery'; END IF;
 PERFORM beta.roll_forward();
END $$;
SELECT pg_advisory_unlock(943821,2);
RESET SESSION AUTHORIZATION;
DO $$ DECLARE blocked boolean:=false; BEGIN
 IF EXISTS(SELECT FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule
           WHERE p.request_id IN (1401,1700) AND o.enabled)
 OR EXISTS(SELECT FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence
           JOIN beta.proposal p ON p.id=o.rule WHERE p.request_id=1401 AND s.state IN ('pending','sending'))
 OR EXISTS(SELECT FROM beta.proposal WHERE request_id IN (1701,1702,1703,1704))
 OR EXISTS(SELECT FROM beta.lunar_rule_member m JOIN beta.lunar_profile_scope s ON s.profile=m.profile
           GROUP BY m.rule HAVING count(DISTINCT s.scope)>1)
 THEN RAISE EXCEPTION 'synthetic projection/delivery or mixed-pair fence failed'; END IF;
 BEGIN
  UPDATE beta.lunar_profile_scope SET scope='qualified' WHERE profile=current_setting('lun.legacy');
 EXCEPTION WHEN raise_exception THEN blocked:=true;
 END;
 IF NOT blocked THEN RAISE EXCEPTION 'typed profile scope was mutable'; END IF;
 IF pg_get_functiondef('beta.authorize_qualified_lunar(text,text,timestamptz)'::regprocedure)
      NOT LIKE '%pg_advisory_xact_lock(18890421)%'
 OR pg_get_functiondef('beta.publish_qualified_lunar(text,text,text,integer)'::regprocedure)
      NOT LIKE '%pg_advisory_xact_lock(18890421)%'
 OR pg_get_functiondef('beta.withdraw_synthetic_lunar(text)'::regprocedure)
      NOT LIKE '%pg_advisory_xact_lock(18890421)%'
 THEN RAISE EXCEPTION 'publication advisory lock coverage missing'; END IF;
END $$;

-- Exercise the trigger with its owning role, independently of restricted ACLs.
SET ROLE personal_executor;
DO $$
DECLARE statement text; message text;
BEGIN
 FOREACH statement IN ARRAY ARRAY[
   'UPDATE beta.lunar_qualification_grant SET expires_at=expires_at',
   'DELETE FROM beta.lunar_qualification_grant',
   'TRUNCATE beta.lunar_qualification_grant'
 ] LOOP
  BEGIN
   EXECUTE statement;
   RAISE EXCEPTION 'qualification grant mutation succeeded' USING ERRCODE='P9999';
  EXCEPTION WHEN raise_exception THEN
   GET STACKED DIAGNOSTICS message=MESSAGE_TEXT;
   IF message<>'immutable lunar evidence or occurrence binding' THEN RAISE; END IF;
  END;
 END LOOP;
END $$;
RESET ROLE;
