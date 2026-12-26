-- Assert grant fencing independently of the global restore disable switch.
BEGIN;
UPDATE beta.authority SET epoch=gen_random_uuid();
SELECT set_config('j.probe_epoch',(SELECT epoch::text FROM beta.authority),true);
SET SESSION AUTHORIZATION personal_journal_attestor;
SELECT beta.attest_journal_intent('00000000-0000-0000-0000-000000000005','profile_publication',
 current_setting('j.probe_epoch')::uuid,repeat('5',64),current_setting('j.publish_body'),
 encode(sha256(convert_to(current_setting('j.publish_body'),'UTF8')),'hex'));
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION personal_lunar_publisher;
DO $$ DECLARE message text; BEGIN
 BEGIN
  PERFORM beta.journal_publish_lunar('00000000-0000-0000-0000-000000000005',
   current_setting('lun.left_profile'),current_setting('lun.left_profile_sha'),current_setting('lun.left_qualification_sha'),1);
  RAISE EXCEPTION 'old grant epoch authorized publication' USING ERRCODE='P9999';
 EXCEPTION WHEN insufficient_privilege THEN
  GET STACKED DIAGNOSTICS message=MESSAGE_TEXT;
  IF message<>'publication grant belongs to a different authority epoch' THEN RAISE; END IF;
 END;
END $$;
RESET SESSION AUTHORIZATION;
ROLLBACK;

-- Legacy receipts, final negative authority, pending previews, and an in-flight lease.
UPDATE beta.slot SET state='sent',chat=101,message=2001 WHERE minutes=0;
INSERT INTO beta.slot(occurrence,minutes,due,state,attempts,lease,deadline)
 SELECT id,15,now(),'sending',1,gen_random_uuid(),now()+interval '1 minute' FROM beta.occurrence;
INSERT INTO beta.slot(occurrence,minutes,due)
 SELECT id,30,now() FROM beta.occurrence;
SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.acquire();
SELECT proposal AS pending, ticket FROM beta.ui_draft_v2(101,102,1902,'Restore pending fixture','once',
 current_date+8,'10:00',ARRAY[0],60) \gset
SELECT beta.ui_finish(101,102,:'ticket',true,1902);
SELECT change_id,ticket FROM beta.ui_draft_preference(101,102,1903,0,'{"language":"en"}') \gset
SELECT beta.ui_finish(101,102,:'ticket',true,1903);
SELECT set_config('j.pref_body',beta.journal_preference_binding(101,102,:'change_id',1903,true)::text,false);
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION personal_journal_attestor;
SELECT beta.attest_journal_intent('00000000-0000-0000-0000-000000000005','preference_change',
 current_setting('j.epoch')::uuid,repeat('5',64),current_setting('j.pref_body'),
 encode(sha256(convert_to(current_setting('j.pref_body'),'UTF8')),'hex'));
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.journal_decide_preference('00000000-0000-0000-0000-000000000005',101,102,:'change_id',1903,true);
SELECT change_id,ticket FROM beta.ui_draft_preference(101,102,1904,1,'{"language":"hi"}') \gset
SELECT beta.ui_finish(101,102,:'ticket',true,1904);
SELECT pg_advisory_unlock(943821,1);
RESET SESSION AUTHORIZATION;

\! pg_dump -U postgres -d dincharya_personal_candidate -Fc --file=/tmp/recovery-before-activity-fence.dump
\if :SHELL_ERROR
SELECT 1/0;
\endif
SELECT beta.fence_restore();
DO $$ BEGIN
 IF EXISTS(SELECT FROM beta.authority WHERE enabled OR epoch=current_setting('j.epoch')::uuid)
 OR (SELECT count(*) FROM beta.recovery_epoch_fence WHERE prior_epoch=current_setting('j.epoch')::uuid)<>1
 OR (SELECT count(*) FROM beta.proposal WHERE state='expired' AND request_id=1902)<>1
 OR (SELECT count(*) FROM beta.preference_change WHERE outcome='expired' AND request=1904)<>1
 OR (SELECT count(*) FROM beta.preference_revision)<>1
 OR (SELECT count(*) FROM beta.journal_operation)<>5
 OR (SELECT count(*) FROM beta.ui_call WHERE state='received' AND message=1901)<>1
 OR (SELECT count(*) FROM beta.lunar_profile_withdrawal)<>1
 OR EXISTS(SELECT FROM beta.occurrence WHERE enabled)
 OR (SELECT count(*) FROM beta.slot WHERE state='sent' AND message=2001)<>1
 OR (SELECT count(*) FROM beta.slot WHERE state='uncertain' AND lease IS NULL)<>1
 OR (SELECT count(*) FROM beta.slot WHERE state='cancelled')<>1
 THEN RAISE EXCEPTION 'restore fence counts'; END IF;
 BEGIN
  UPDATE beta.authority SET enabled=true;
  RAISE EXCEPTION 'unreviewed recovery activation' USING ERRCODE='P9999';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
END $$;

SET SESSION AUTHORIZATION personal_gateway;
DO $$ BEGIN
 IF beta.acquire() THEN RAISE EXCEPTION 'gateway became active after restore'; END IF;
END $$;
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION personal_worker;
DO $$ BEGIN
 IF beta.acquire() THEN RAISE EXCEPTION 'worker became active after restore'; END IF;
END $$;
RESET SESSION AUTHORIZATION;
GRANT personal_lunar_test_authority TO personal_lunar_publisher;
SET SESSION AUTHORIZATION personal_lunar_publisher;
DO $$ DECLARE message text; BEGIN
 BEGIN
  PERFORM beta.admit_synthetic_lunar('{}',repeat('1',64),repeat('2',64));
  RAISE EXCEPTION 'test membership bypassed restore fence' USING ERRCODE='P9999';
 EXCEPTION WHEN insufficient_privilege THEN
  GET STACKED DIAGNOSTICS message=MESSAGE_TEXT;
  IF message<>'synthetic admission fenced during recovery' THEN RAISE; END IF;
 END;
END $$;
RESET SESSION AUTHORIZATION;
