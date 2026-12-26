-- Disposable native-plan fixture. Runs on the accepted prefix before e0036.
BEGIN;
SET LOCAL TIME ZONE 'UTC';
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR inet_server_addr() IS NOT NULL
    OR EXISTS(SELECT FROM beta.authority) OR EXISTS(SELECT FROM beta.proposal)
    OR to_regprocedure('beta.gregorian_dates(jsonb,date,date,integer)') IS NOT NULL
 THEN RAISE EXCEPTION 'fresh and unbound legacy schema required'; END IF;
END $$;
CREATE SCHEMA uat_recurrence_upgrade;
REVOKE ALL ON SCHEMA uat_recurrence_upgrade FROM PUBLIC;
CREATE TABLE uat_recurrence_upgrade.witness (label text PRIMARY KEY,digest text NOT NULL,verified boolean NOT NULL DEFAULT false);
INSERT INTO beta.proposal(id,request_id,epoch,expires,title,frequency,starts,at_time,offsets,state)
VALUES ('00000000-0000-4000-8000-000000000101',987001,'00000000-0000-4000-8000-000000000100',
        '2027-01-01 00:00+00','Synthetic legacy annual','yearly','2028-02-29','10:00',ARRAY[0],'active'),
       ('00000000-0000-4000-8000-000000000102',987002,'00000000-0000-4000-8000-000000000100',
        '2027-01-01 00:00+00','Synthetic legacy lunar','once','2027-11-23','10:00',ARRAY[15],'paused');
INSERT INTO beta.lunar_schedule VALUES ('00000000-0000-4000-8000-000000000102','kartika-amanta-krishna-10','ordinary',true,'sunrise','review');
INSERT INTO beta.occurrence(rule,starts,enabled)
SELECT id,(starts+at_time) AT TIME ZONE 'Asia/Kolkata',state='active' FROM beta.proposal;
INSERT INTO beta.slot(occurrence,minutes,due,state)
SELECT o.id,m,o.starts-m*interval '1 minute',CASE WHEN o.enabled THEN 'pending' ELSE 'cancelled' END FROM beta.occurrence o
 JOIN beta.proposal p ON p.id=o.rule CROSS JOIN unnest(p.offsets) m;
CREATE VIEW uat_recurrence_upgrade.rows AS
 SELECT 'proposal'::text AS label,jsonb_agg(to_jsonb(p)-'gregorian' ORDER BY p.id)::text AS body FROM beta.proposal p
 UNION ALL SELECT 'lunar_schedule',jsonb_agg(to_jsonb(p) ORDER BY p.rule)::text FROM beta.lunar_schedule p
 UNION ALL SELECT 'occurrence',jsonb_agg(to_jsonb(p) ORDER BY p.id)::text FROM beta.occurrence p
 UNION ALL SELECT 'slot',jsonb_agg(to_jsonb(p) ORDER BY p.id)::text FROM beta.slot p;
INSERT INTO uat_recurrence_upgrade.witness(label,digest)
SELECT label,encode(sha256(convert_to(body,'UTF8')),'hex') FROM uat_recurrence_upgrade.rows;
COMMIT;
