-- Preserve authenticated negative authority even if the older dump lacks the profile.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
SET LOCAL ROLE personal_executor;
CREATE TABLE beta.recovery_withdrawal (
 profile text PRIMARY KEY CHECK(profile~'^[0-9a-f]{64}$'),
 operation uuid NOT NULL UNIQUE,
 record_sha256 text NOT NULL UNIQUE CHECK(record_sha256~'^[0-9a-f]{64}$'),
 epoch uuid NOT NULL REFERENCES beta.recovery_epoch_fence
);
CREATE TRIGGER recovery_withdrawal_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON beta.recovery_withdrawal
 FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
GRANT SELECT ON beta.recovery_withdrawal TO personal_backup;

CREATE FUNCTION beta.attest_recovery_withdrawal(ep uuid, checkpoint_epoch uuid, profile_arg text,
 op uuid, record_sha text) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE inserted boolean;
BEGIN
 IF session_user<>'personal_journal_attestor' THEN
  RAISE EXCEPTION 'journal attestor required' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 IF NOT EXISTS(SELECT FROM beta.authority a JOIN beta.recovery_epoch_fence f USING(epoch)
    WHERE a.epoch=ep AND NOT a.enabled AND f.prior_epoch=checkpoint_epoch FOR SHARE OF a)
 THEN RAISE EXCEPTION 'exact disabled recovery epoch required' USING ERRCODE='42501'; END IF;
 INSERT INTO beta.recovery_withdrawal VALUES(profile_arg,op,record_sha,ep)
 ON CONFLICT(profile) DO NOTHING;
 inserted:=FOUND;
 IF NOT EXISTS(SELECT FROM beta.recovery_withdrawal r WHERE r.profile=profile_arg
   AND r.operation=op AND r.record_sha256=record_sha)
 THEN RAISE EXCEPTION 'conflicting recovery tombstone'; END IF;
 INSERT INTO beta.lunar_profile_withdrawal(profile)
  SELECT digest FROM beta.lunar_profile WHERE digest=profile_arg ON CONFLICT DO NOTHING;
 RETURN inserted;
END $$;
GRANT EXECUTE ON FUNCTION beta.attest_recovery_withdrawal(uuid,uuid,text,uuid,text) TO personal_journal_attestor;

-- This guard applies to any future reactivation design. It also covers profiles
-- missing entirely from the restored backup.
CREATE FUNCTION beta.deny_tombstoned_lunar_profile() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE profile_arg text;
BEGIN
 profile_arg:=CASE WHEN TG_TABLE_NAME='lunar_profile' THEN to_jsonb(NEW)->>'digest'
                  ELSE to_jsonb(NEW)->>'profile_digest' END;
 IF EXISTS(SELECT FROM beta.recovery_withdrawal WHERE profile=profile_arg) THEN
  RAISE EXCEPTION 'reconciled withdrawal forbids positive authority' USING ERRCODE='42501';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER lunar_profile_recovery_tombstone BEFORE INSERT ON beta.lunar_profile
 FOR EACH ROW EXECUTE FUNCTION beta.deny_tombstoned_lunar_profile();
CREATE TRIGGER lunar_grant_0_recovery_tombstone BEFORE INSERT ON beta.lunar_qualification_grant
 FOR EACH ROW EXECUTE FUNCTION beta.deny_tombstoned_lunar_profile();
COMMIT;
