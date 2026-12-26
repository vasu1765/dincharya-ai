-- The separately provisioned backup login needs to archive even transient tables.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
SET LOCAL ROLE personal_executor;
GRANT SELECT ON beta.recovery_enable_in_progress TO personal_backup;
COMMIT;
