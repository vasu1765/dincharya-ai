-- Verify representative legacy rows and identities, then return the unbound cluster to its empty beta-table baseline.
BEGIN;
SET LOCAL TIME ZONE 'UTC';
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR inet_server_addr() IS NOT NULL
    OR EXISTS(SELECT FROM beta.authority) OR (SELECT count(*) FROM beta.proposal)<>2
    OR (SELECT count(*) FROM beta.occurrence)<>2 OR (SELECT count(*) FROM beta.slot)<>2
    OR (SELECT count(*) FROM beta.lunar_schedule)<>1
    OR EXISTS(SELECT FROM beta.proposal WHERE gregorian IS NOT NULL)
    OR to_regprocedure('beta.ui_gregorian_occurrence_draft(bigint,bigint,bigint,uuid,date,time,date,time)') IS NULL
    OR (SELECT count(*) FROM uat_recurrence_upgrade.witness)<>4
    OR EXISTS(SELECT FROM uat_recurrence_upgrade.witness w
         JOIN uat_recurrence_upgrade.rows r USING(label)
         WHERE w.digest IS DISTINCT FROM encode(sha256(convert_to(r.body,'UTF8')),'hex'))
 THEN RAISE EXCEPTION 'legacy recurrence upgrade witness differs'; END IF;
END $$;
UPDATE uat_recurrence_upgrade.witness SET verified=true;
DROP VIEW uat_recurrence_upgrade.rows;
DELETE FROM beta.slot s USING beta.occurrence o WHERE s.occurrence=o.id AND o.rule IN
 ('00000000-0000-4000-8000-000000000101','00000000-0000-4000-8000-000000000102');
DELETE FROM beta.occurrence WHERE rule IN ('00000000-0000-4000-8000-000000000101','00000000-0000-4000-8000-000000000102');
DELETE FROM beta.lunar_schedule WHERE rule='00000000-0000-4000-8000-000000000102';
DELETE FROM beta.proposal WHERE id IN ('00000000-0000-4000-8000-000000000101','00000000-0000-4000-8000-000000000102');
COMMIT;
