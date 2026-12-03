SET SESSION AUTHORIZATION personal_lunar_reviewer;
DO $$ DECLARE message text; BEGIN
 BEGIN
  PERFORM beta.authorize_qualified_lunar(current_setting('lun.race_qualification'),
     current_setting('lun.race_qualification_sha'),clock_timestamp()+interval '1 second');
  RAISE EXCEPTION 'authorization expired under lock but committed' USING ERRCODE='P9999';
 EXCEPTION WHEN raise_exception THEN
  GET STACKED DIAGNOSTICS message=MESSAGE_TEXT;
  IF message<>'lunar authorization expired while waiting for publication lock' THEN RAISE; END IF;
 END;
END $$;
RESET SESSION AUTHORIZATION;
DO $$ BEGIN
 IF EXISTS (SELECT FROM beta.lunar_qualification_grant
            WHERE profile_digest=current_setting('lun.race_profile_sha')) THEN
  RAISE EXCEPTION 'expired authorization left a grant';
 END IF;
END $$;
