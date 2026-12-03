INSERT INTO beta.authority(singleton,recipient,bot,enabled,lookback)
 VALUES(true,101,102,true,interval '5 minutes');
SELECT set_config('j.epoch',(SELECT epoch::text FROM beta.authority),false);
SELECT set_config('j.expiry',to_char(date_trunc('second',now()+interval '1 hour') AT TIME ZONE 'UTC',
 'YYYY-MM-DD"T"HH24:MI:SS"Z"'),false);
SELECT set_config('j.grant_body',jsonb_build_object(
 'object',jsonb_build_object('profile_sha256',current_setting('lun.left_profile_sha'),
 'qualification_sha256',current_setting('lun.left_qualification_sha'),'authorization_version',1),
 'evidence',jsonb_build_object('candidate_sha256',current_setting('lun.left_qualification')::jsonb->>'candidate_sha256',
 'expires_at',current_setting('j.expiry')))::text,false);

DO $$ BEGIN
 IF has_function_privilege('personal_gateway','beta.ui_decide(bigint,bigint,uuid,bigint,boolean)','EXECUTE')
 OR has_function_privilege('personal_gateway','beta.ui_decide_v2(bigint,bigint,uuid,bigint,boolean)','EXECUTE')
 OR has_function_privilege('personal_lunar_reviewer','beta.authorize_qualified_lunar_unbound(text,text,timestamptz)','EXECUTE')
 OR has_function_privilege('personal_lunar_publisher','beta.publish_qualified_lunar_unbound(text,text,text,integer)','EXECUTE')
 OR has_function_privilege('personal_lunar_publisher','beta.withdraw_lunar_unbound(text)','EXECUTE')
 OR has_function_privilege('personal_gateway','beta.attest_journal_intent(uuid,text,uuid,text,text,text)','EXECUTE')
 OR has_function_privilege('personal_journal_attestor','beta.journal_decide(uuid,bigint,bigint,uuid,bigint,boolean)','EXECUTE')
 OR NOT has_table_privilege('personal_backup','beta.journal_operation','SELECT')
 OR NOT has_table_privilege('personal_backup','beta.journal_intent','SELECT')
 THEN RAISE EXCEPTION 'journal privilege separation failed'; END IF;
END $$;

SET SESSION AUTHORIZATION personal_lunar_reviewer;
DO $$ BEGIN
 BEGIN
  PERFORM beta.journal_authorize_lunar('00000000-0000-0000-0000-000000000001',
     current_setting('lun.left_qualification'),current_setting('lun.left_qualification_sha'),1,current_setting('j.expiry'));
  RAISE EXCEPTION 'unattested mutation accepted' USING ERRCODE='P9999';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
END $$;
RESET SESSION AUTHORIZATION;

SET SESSION AUTHORIZATION personal_journal_attestor;
DO $$
DECLARE binding text:=current_setting('j.grant_body');
BEGIN
 FOR n IN 1..2 LOOP
  PERFORM beta.attest_journal_intent('00000000-0000-0000-0000-000000000001',
   'grant_authorization',current_setting('j.epoch')::uuid,repeat('1',64),binding,
   encode(sha256(convert_to(binding,'UTF8')),'hex'));
 END LOOP;
 BEGIN
  PERFORM beta.attest_journal_intent('00000000-0000-0000-0000-000000000001',
   'grant_authorization',current_setting('j.epoch')::uuid,repeat('2',64),binding,
   encode(sha256(convert_to(binding,'UTF8')),'hex'));
  RAISE EXCEPTION 'conflicting immutable operation accepted' USING ERRCODE='P9999';
 EXCEPTION WHEN raise_exception THEN NULL;
 END;
END $$;
RESET SESSION AUTHORIZATION;

BEGIN;
SET SESSION AUTHORIZATION personal_lunar_reviewer;
SELECT beta.journal_authorize_lunar('00000000-0000-0000-0000-000000000001',
 current_setting('lun.left_qualification'),current_setting('lun.left_qualification_sha'),1,current_setting('j.expiry'));
RESET SESSION AUTHORIZATION;
ROLLBACK;
DO $$ BEGIN
 IF (SELECT count(*) FROM beta.journal_intent)<>1 OR EXISTS(SELECT FROM beta.journal_operation)
 OR EXISTS(SELECT FROM beta.lunar_qualification_grant) THEN RAISE EXCEPTION 'partial rollback'; END IF;
END $$;

SET SESSION AUTHORIZATION personal_lunar_reviewer;
DO $$ BEGIN
 BEGIN
  PERFORM beta.journal_authorize_lunar('00000000-0000-0000-0000-000000000001',
     current_setting('lun.left_qualification'),current_setting('lun.left_qualification_sha'),2,current_setting('j.expiry'));
  RAISE EXCEPTION 'changed object accepted' USING ERRCODE='P9999';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
END $$;
SELECT beta.journal_authorize_lunar('00000000-0000-0000-0000-000000000001',
 current_setting('lun.left_qualification'),current_setting('lun.left_qualification_sha'),1,current_setting('j.expiry'));
DO $$ BEGIN
 BEGIN
  PERFORM beta.journal_authorize_lunar('00000000-0000-0000-0000-000000000001',
   current_setting('lun.left_qualification'),current_setting('lun.left_qualification_sha'),1,current_setting('j.expiry'));
  RAISE EXCEPTION 'replay accepted' USING ERRCODE='P9999';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
END $$;
RESET SESSION AUTHORIZATION;

SET SESSION AUTHORIZATION personal_journal_attestor;
DO $$ BEGIN
 IF beta.journal_operation_outcome('00000000-0000-0000-0000-000000000001',
 current_setting('j.epoch')::uuid,repeat('1',64)) IS DISTINCT FROM '1'
 OR beta.journal_operation_outcome('00000000-0000-0000-0000-000000000001',
 current_setting('j.epoch')::uuid,repeat('2',64)) IS NOT NULL THEN
  RAISE EXCEPTION 'database reconciliation digest mismatch';
 END IF;
END $$;
RESET SESSION AUTHORIZATION;

-- Retain this disposable database image for the native restore follow-up.
\! pg_dump -U postgres -d dincharya_personal_candidate -Fc --file=/tmp/recovery-before-publication.dump
\if :SHELL_ERROR
SELECT 1/0;
\endif

SELECT set_config('j.publish_body',jsonb_build_object(
 'object',jsonb_build_object('profile_sha256',current_setting('lun.left_profile_sha'),
 'qualification_sha256',current_setting('lun.left_qualification_sha'),'authorization_version',1),
 'evidence','{}'::jsonb)::text,false);
SELECT set_config('j.withdraw_body',jsonb_build_object(
 'object',jsonb_build_object('profile_sha256',current_setting('lun.left_profile_sha')),
 'evidence',jsonb_build_object('reason_sha256',repeat('4',64)))::text,false);
SET SESSION AUTHORIZATION personal_journal_attestor;
SELECT beta.attest_journal_intent('00000000-0000-0000-0000-000000000002','profile_publication',
 current_setting('j.epoch')::uuid,repeat('2',64),current_setting('j.publish_body'),
 encode(sha256(convert_to(current_setting('j.publish_body'),'UTF8')),'hex'));
SELECT beta.attest_journal_intent('00000000-0000-0000-0000-000000000003','profile_withdrawal',
 current_setting('j.epoch')::uuid,repeat('3',64),current_setting('j.withdraw_body'),
 encode(sha256(convert_to(current_setting('j.withdraw_body'),'UTF8')),'hex'));
RESET SESSION AUTHORIZATION;

SET SESSION AUTHORIZATION personal_lunar_publisher;
SELECT beta.journal_publish_lunar('00000000-0000-0000-0000-000000000002',
 current_setting('lun.left_profile'),current_setting('lun.left_profile_sha'),
 current_setting('lun.left_qualification_sha'),1);
RESET SESSION AUTHORIZATION;
\! pg_dump -U postgres -d dincharya_personal_candidate -Fc --file=/tmp/recovery-before-withdrawal.dump
\if :SHELL_ERROR
SELECT 1/0;
\endif
SET SESSION AUTHORIZATION personal_lunar_publisher;
SELECT beta.journal_withdraw_lunar('00000000-0000-0000-0000-000000000003',
 current_setting('lun.left_profile_sha'),repeat('4',64));
RESET SESSION AUTHORIZATION;

SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.acquire();
SELECT proposal, ticket FROM beta.ui_draft_v2(101,102,1901,'Journal approval fixture','once',
 current_date+7,'10:00',ARRAY[0],60) \gset
SELECT beta.ui_finish(101,102,:'ticket',true,1901);
SELECT set_config('j.proposal',:'proposal',false);
SELECT set_config('j.approval_body',beta.journal_approval_binding(101,102,:'proposal',1901,true)::text,false);
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION personal_journal_attestor;
SELECT beta.attest_journal_intent('00000000-0000-0000-0000-000000000004','approval_consumption',
 current_setting('j.epoch')::uuid,repeat('4',64),current_setting('j.approval_body'),
 encode(sha256(convert_to(current_setting('j.approval_body'),'UTF8')),'hex'));
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION personal_gateway;
DO $$ BEGIN
 BEGIN
  PERFORM beta.journal_decide('00000000-0000-0000-0000-000000000004',101,102,
   current_setting('j.proposal')::uuid,1901,false);
  RAISE EXCEPTION 'changed approval decision accepted' USING ERRCODE='P9999';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
END $$;
SELECT * FROM beta.journal_decide('00000000-0000-0000-0000-000000000004',101,102,:'proposal',1901,true);
SELECT pg_advisory_unlock(943821,1);
RESET SESSION AUTHORIZATION;

DO $$ BEGIN
 IF (SELECT count(*) FROM beta.journal_intent)<>4 OR (SELECT count(*) FROM beta.journal_operation)<>4
 OR (SELECT count(*) FROM beta.lunar_profile)<>1 OR (SELECT count(*) FROM beta.lunar_profile_withdrawal)<>1
 OR (SELECT count(*) FROM beta.proposal WHERE request_id=1901 AND state='active')<>1
 OR (SELECT count(*) FROM beta.slot)<>1 THEN RAISE EXCEPTION 'journal authority final counts'; END IF;
END $$;
