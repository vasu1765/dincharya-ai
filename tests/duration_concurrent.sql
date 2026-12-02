-- Exercise the storage arbiter without the application advisory lock. Each
-- fixture session owns a different rule and attempts an overlapping block.
BEGIN;
SET LOCAL lock_timeout='10 seconds';
SELECT beta.materialize_candidate(p,(p.starts+p.at_time) AT TIME ZONE 'Asia/Kolkata',true)
FROM beta.proposal p WHERE p.request_id=:request;
SELECT pg_sleep(0.2);
COMMIT;
