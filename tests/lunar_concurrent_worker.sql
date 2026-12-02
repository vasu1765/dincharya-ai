SET SESSION AUTHORIZATION personal_worker;
SELECT beta.acquire();
BEGIN;
SET LOCAL lock_timeout='10s';
SELECT beta.roll_forward();
SELECT pg_sleep(0.2);
COMMIT;
SELECT beta.roll_forward();
