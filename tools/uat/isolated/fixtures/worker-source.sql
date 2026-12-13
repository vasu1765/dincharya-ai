-- Synthetic archive source only. The launcher applies this after the pinned chain
-- in a fresh isolated cluster while the gateway and worker roles are parked.
BEGIN;
SET LOCAL lock_timeout = '12s';
SET LOCAL statement_timeout = '25s';
SET LOCAL TIME ZONE 'UTC';
DO $$
BEGIN
 IF current_database() <> 'dincharya_personal_candidate'
 OR current_setting('server_version_num') <> '170011'
 OR inet_server_addr() IS NOT NULL OR current_setting('listen_addresses') <> ''
 OR EXISTS (SELECT FROM pg_roles WHERE rolname IN ('personal_gateway','personal_worker') AND rolcanlogin)
 OR EXISTS (SELECT FROM pg_stat_activity WHERE datname=current_database() AND pid<>pg_backend_pid())
 OR EXISTS (SELECT FROM beta.authority) OR EXISTS (SELECT FROM beta.live_release)
 OR EXISTS (SELECT FROM beta.proposal) OR EXISTS (SELECT FROM beta.occurrence)
 OR EXISTS (SELECT FROM beta.slot) OR EXISTS (SELECT FROM beta.cutover_release)
 OR clock_timestamp() <= '2026-01-01 03:35:00+00'::timestamptz
 THEN RAISE EXCEPTION 'fresh parked worker fixture required'; END IF;
END $$;

SET LOCAL ROLE personal_executor;
INSERT INTO beta.authority(singleton, recipient, bot, enabled, lookback, epoch)
 VALUES (true, 900000000101, 900000000102, true, interval '5 minutes',
         '8aac5f5b-b9e1-4bdd-af63-95d80e3656cf');
INSERT INTO beta.live_release(epoch, digest, profile, opens, closes, started)
 SELECT epoch, encode(sha256(convert_to('UAT worker source legacy daily release','UTF8')),'hex'),
        'daily', '2025-12-29 00:00:00+00', '2026-01-05 00:00:00+00', true
 FROM beta.authority;
INSERT INTO beta.proposal(id, request_id, epoch, expires, title, frequency, starts, at_time, offsets, state)
 SELECT '1d06e29d-5122-41c1-b914-bbd8422d082f', 1, epoch, '2025-12-31 03:30:00+00',
        'UAT Archived Missed', 'once', date '2026-01-01', time '09:00', ARRAY[0], 'active'
 FROM beta.authority;
WITH archived AS (
 INSERT INTO beta.occurrence(rule, starts)
 VALUES ('1d06e29d-5122-41c1-b914-bbd8422d082f', '2026-01-01 03:30:00+00')
 RETURNING id, starts
)
INSERT INTO beta.slot(occurrence, minutes, due) SELECT id, 0, starts FROM archived;
RESET ROLE;
ALTER ROLE personal_backup LOGIN;
COMMIT;
