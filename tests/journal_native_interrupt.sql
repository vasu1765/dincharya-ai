SELECT set_config('interrupt.epoch',(SELECT epoch::text FROM beta.authority),false);
SELECT set_config('interrupt.expiry',to_char(date_trunc('second',now()+interval '1 hour') AT TIME ZONE 'UTC',
 'YYYY-MM-DD"T"HH24:MI:SS"Z"'),false);
SELECT set_config('interrupt.binding',jsonb_build_object(
 'object',jsonb_build_object('profile_sha256',current_setting('lun.right_profile_sha'),
 'qualification_sha256',current_setting('lun.right_qualification_sha'),'authorization_version',1),
 'evidence',jsonb_build_object('candidate_sha256',current_setting('lun.right_qualification')::jsonb->>'candidate_sha256',
 'expires_at',current_setting('interrupt.expiry')))::text,false);
SET SESSION AUTHORIZATION personal_journal_attestor;
SELECT beta.attest_journal_intent('00000000-0000-0000-0000-000000000021','grant_authorization',
 current_setting('interrupt.epoch')::uuid,repeat('e',64),current_setting('interrupt.binding'),
 encode(sha256(convert_to(current_setting('interrupt.binding'),'UTF8')),'hex'));
RESET SESSION AUTHORIZATION;
BEGIN;
SET LOCAL application_name='dincharya_journal_interrupt';
SET SESSION AUTHORIZATION personal_lunar_reviewer;
SELECT beta.journal_authorize_lunar('00000000-0000-0000-0000-000000000021',
 current_setting('lun.right_qualification'),current_setting('lun.right_qualification_sha'),1,current_setting('interrupt.expiry'));
SELECT pg_sleep(15);
RESET SESSION AUTHORIZATION;
COMMIT;
