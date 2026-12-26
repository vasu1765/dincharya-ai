-- Run after each CAL-003B race. Set lun.race_published to 0 after the
-- authorization race and to 1 after the publication race.
DO $$ BEGIN
 IF (SELECT count(*) FROM beta.lunar_qualification_grant
     WHERE profile_digest=current_setting('lun.race_profile_sha')
     AND authorization_version=2)<>1
 OR (SELECT count(*) FROM beta.lunar_profile
     WHERE digest=current_setting('lun.race_profile_sha'))
     <>current_setting('lun.race_published')::integer
 OR EXISTS(SELECT FROM beta.lunar_qualification_grant
     WHERE profile_digest=current_setting('lun.race_profile_sha') AND authorization_version>2)
 THEN RAISE EXCEPTION 'lunar authorization/publication race was not atomic'; END IF;
END $$;
DO $$
DECLARE target_profile text:=current_setting('lun.race_profile_sha');
        published integer:=current_setting('lun.race_published')::integer;
BEGIN
 IF (SELECT count(*) FROM beta.lunar_qualification_grant WHERE profile_digest=target_profile)<>2
 OR (SELECT count(*) FROM beta.lunar_forecast WHERE lunar_forecast.profile=target_profile)<>3*published
 OR EXISTS(SELECT FROM beta.lunar_rule_member WHERE lunar_rule_member.profile=target_profile)
 THEN RAISE EXCEPTION 'race grant, forecast or scheduling row count mismatch'; END IF;
END $$;
