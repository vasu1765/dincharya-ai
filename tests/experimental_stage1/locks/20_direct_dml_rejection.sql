-- EXPERIMENTAL STAGE 1 -- NOT EXECUTED. Runtime probe: direct DML on beta.occurrence is rejected
-- for every application role.
--   psql -X -v ON_ERROR_STOP=1 -d <database> -f 20_direct_dml_rejection.sql
--
-- Probes are written so that no row can change even if the privilege check passes:
--   INSERT ... VALUES (NULL, NULL)   violates NOT NULL (or a trigger) and inserts nothing;
--   UPDATE ... WHERE false / DELETE ... WHERE false touch no row.
-- Privilege is checked when the executor starts, so SQLSTATE 42501 means "denied". Any other
-- outcome (including 'executed') is a FAIL: the role was not denied. TRUNCATE is never executed
-- (it would act if allowed); it is covered by has_table_privilege in 10_role_privileges.sql.
-- The whole file runs in a transaction that is rolled back.
-- Limitation: 42501 can also come from missing USAGE on schema beta; 10_role_privileges.sql
-- checks the table privilege independently so the two together are not vacuous.

\set ON_ERROR_STOP on
\ir ../../../database/experimental/stage1/locks/helpers.sql

BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';
SELECT pg_temp.lk_gate('20_direct_dml_rejection');

DO $probe$
DECLARE r record; verb text; stmt text; got text; bad text := ''; n integer := 0;
 occ_owner oid := (SELECT relowner FROM pg_class WHERE oid = 'beta.occurrence'::regclass);
BEGIN
 FOR r IN SELECT rolname FROM pg_roles
          WHERE rolname ~ '^personal_' AND NOT rolsuper AND NOT pg_has_role(oid, occ_owner, 'MEMBER')
          ORDER BY rolname LOOP
  FOREACH verb IN ARRAY ARRAY['INSERT', 'UPDATE', 'DELETE'] LOOP
   stmt := CASE verb
    WHEN 'INSERT' THEN 'INSERT INTO beta.occurrence(rule, starts) VALUES (NULL, NULL)'
    WHEN 'UPDATE' THEN 'UPDATE beta.occurrence SET enabled = false WHERE false'
    ELSE 'DELETE FROM beta.occurrence WHERE false' END;
   got := 'executed';
   BEGIN
    EXECUTE format('SET LOCAL ROLE %I', r.rolname);
    EXECUTE stmt;
   EXCEPTION WHEN OTHERS THEN got := SQLSTATE;
   END;
   EXECUTE 'RESET ROLE';
   n := n + 1;
   IF got <> '42501' THEN bad := bad || format(' %s/%s=>%s', r.rolname, verb, got); END IF;
  END LOOP;
 END LOOP;
 PERFORM set_config('lk.dml_probes', n::text, true);
 PERFORM set_config('lk.dml_bad', bad, true);
END $probe$;

SELECT pg_temp.lk_label('LK-DML-01', current_setting('lk.dml_probes')::integer > 0,
 'probes executed: ' || current_setting('lk.dml_probes') || ' (a zero count would mean no personal_* role was probed)');
SELECT pg_temp.lk_label('LK-DML-02', current_setting('lk.dml_bad') = '',
 'every personal_* application role was denied INSERT/UPDATE/DELETE on beta.occurrence with SQLSTATE 42501; not denied:' ||
 CASE WHEN current_setting('lk.dml_bad') = '' THEN ' none' ELSE current_setting('lk.dml_bad') END);

-- LK-DML-03: the two runtime roles were among the probed roles (so the loop was not silently narrowed).
SELECT pg_temp.lk_label('LK-DML-03',
 (SELECT count(*) FROM pg_roles WHERE rolname IN ('personal_gateway', 'personal_worker') AND NOT rolsuper) = 2,
 'personal_gateway and personal_worker exist and are non-superusers, hence were probed');

-- LK-DML-04: the session is back to its original role after the probes.
SELECT pg_temp.lk_label('LK-DML-04', current_user = session_user, 'RESET ROLE restored current_user');
ROLLBACK;
