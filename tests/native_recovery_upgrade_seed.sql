INSERT INTO beta.authority(singleton,recipient,bot,enabled,lookback)
 VALUES(true,101,102,true,interval '5 minutes');
SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.acquire();

SELECT proposal,ticket FROM beta.ui_draft_v2(101,102,25001,'Legacy civil','once',
 (now() AT TIME ZONE 'Asia/Kolkata')::date+2,'02:00',ARRAY[0,15],NULL) \gset
SELECT beta.ui_finish(101,102,:'ticket',true,25001);
SELECT status FROM beta.ui_decide_v2(101,102,:'proposal',25001,true);

SELECT proposal,ticket FROM beta.ui_draft_v2(101,102,25002,'Legacy duration','weekly',
 (now() AT TIME ZONE 'Asia/Kolkata')::date+3,'03:00',ARRAY[0,30],75) \gset
SELECT beta.ui_finish(101,102,:'ticket',true,25002);
SELECT status FROM beta.ui_decide_v2(101,102,:'proposal',25002,true);

SELECT proposal,ticket FROM beta.ui_draft_v2(101,102,25003,'Legacy pending','once',
 (now() AT TIME ZONE 'Asia/Kolkata')::date+2,'04:00',ARRAY[]::integer[],NULL) \gset
SELECT beta.ui_finish(101,102,:'ticket',true,25003);
SELECT change_id,ticket FROM beta.ui_draft_preference(101,102,25004,0,'{"default_duration":45}') \gset
SELECT beta.ui_finish(101,102,:'ticket',true,25004);
SELECT beta.ui_decide_preference(101,102,:'change_id',25004,true);
SELECT pg_advisory_unlock(943821,1);
RESET SESSION AUTHORIZATION;

UPDATE beta.slot s SET state='sending', attempts=1,lease=gen_random_uuid(),deadline=now()+interval '1 minute'
 FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule WHERE s.occurrence=o.id AND p.request_id=25001;
UPDATE beta.slot SET state='sent',chat=101,message=25006,lease=NULL,deadline=NULL WHERE minutes=0 AND state='sending';
UPDATE beta.slot SET state='uncertain',lease=NULL,deadline=NULL WHERE state='sending';

SET SESSION AUTHORIZATION personal_lunar_reviewer;
SELECT beta.authorize_qualified_lunar(current_setting('lun.left_qualification'),
 current_setting('lun.left_qualification_sha'),now()+interval '1 hour');
SELECT beta.authorize_qualified_lunar(current_setting('lun.right_qualification'),
 current_setting('lun.right_qualification_sha'),now()+interval '1 hour');
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION personal_lunar_publisher;
SELECT beta.publish_qualified_lunar(current_setting('lun.left_profile'),current_setting('lun.left_profile_sha'),
 current_setting('lun.left_qualification_sha'),1);
SELECT beta.withdraw_synthetic_lunar(current_setting('lun.left_profile_sha'));
RESET SESSION AUTHORIZATION;

DO $$ BEGIN
 IF (SELECT count(*) FROM beta.proposal WHERE state='active')<>2
 OR (SELECT count(*) FROM beta.proposal WHERE state='pending')<>1
 OR (SELECT count(*) FROM beta.occurrence WHERE enabled)<3
 OR (SELECT count(*) FROM beta.preference_revision)<>1
 OR (SELECT count(*) FROM beta.slot WHERE state='sent')<>1
 OR (SELECT count(*) FROM beta.slot WHERE state='uncertain')<>1
 OR NOT EXISTS(SELECT FROM beta.slot WHERE state='pending')
 OR (SELECT count(*) FROM beta.attempt)<>2
 OR (SELECT count(*) FROM beta.lunar_profile_withdrawal)<>1
 OR (SELECT count(*) FROM beta.lunar_qualification_grant)<>2
 THEN RAISE EXCEPTION 'unexpected populated baseline'; END IF;
END $$;
