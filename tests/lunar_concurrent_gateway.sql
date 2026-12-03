SELECT id AS proposal FROM beta.proposal WHERE request_id=903 \gset
SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.acquire();
BEGIN;
SET LOCAL lock_timeout='10s';
SELECT status FROM beta.ui_decide(101,102,:'proposal',903,true);
SELECT pg_sleep(0.2);
COMMIT;
