-- CAL-003B: run two sessions concurrently with one current exact grant version.
-- Exactly one PUBLISHED notice is allowed; the other must be REPLAY.
SET SESSION AUTHORIZATION personal_lunar_publisher;
DO $$ DECLARE message text; BEGIN
 BEGIN
  PERFORM beta.publish_qualified_lunar(current_setting('lun.race_profile'),
    current_setting('lun.race_profile_sha'),current_setting('lun.race_qualification_sha'),
    current_setting('lun.race_version')::integer);
  RAISE NOTICE 'LUNAR_PUBLICATION_RACE=PUBLISHED';
 EXCEPTION WHEN raise_exception THEN
  GET STACKED DIAGNOSTICS message=MESSAGE_TEXT;
  IF message<>'lunar publication replay or withdrawn profile' THEN RAISE; END IF;
  RAISE NOTICE 'LUNAR_PUBLICATION_RACE=REPLAY';
 END;
END $$;
RESET SESSION AUTHORIZATION;
