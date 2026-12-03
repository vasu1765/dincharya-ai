-- CAL-003B: run two sessions concurrently after lun.race_v1 expires unpublished.
-- Exactly one AUTHORIZED notice is allowed; the other must be STALE.
SET SESSION AUTHORIZATION personal_lunar_reviewer;
DO $$ DECLARE message text; BEGIN
 BEGIN
  PERFORM beta.authorize_qualified_lunar(current_setting('lun.race_qualification'),
    current_setting('lun.race_qualification_sha'),clock_timestamp()+interval '1 hour');
  RAISE NOTICE 'LUNAR_AUTHORIZATION_RACE=AUTHORIZED';
 EXCEPTION WHEN raise_exception THEN
  GET STACKED DIAGNOSTICS message=MESSAGE_TEXT;
  IF message<>'current lunar authorization is still valid' THEN RAISE; END IF;
  RAISE NOTICE 'LUNAR_AUTHORIZATION_RACE=STALE';
 END;
END $$;
RESET SESSION AUTHORIZATION;
