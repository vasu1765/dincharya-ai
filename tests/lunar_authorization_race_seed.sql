SET SESSION AUTHORIZATION personal_lunar_reviewer;
SELECT beta.authorize_qualified_lunar(current_setting('lun.race_qualification'),
 current_setting('lun.race_qualification_sha'),clock_timestamp()+interval '1 second');
RESET SESSION AUTHORIZATION;
SELECT pg_sleep(1.05);
