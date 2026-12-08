-- EXPERIMENTAL STAGE 1 -- NOT EXECUTED. Default transaction isolation per runtime role.
-- Catalogue reads only (pg_db_role_setting, pg_settings, pg_file_settings). Superuser required.
--   psql -X -v ON_ERROR_STOP=1 -d <database> -f 30_isolation_defaults.sql
--
-- The writer correctness argument (advisory lock + row locks + ON CONFLICT DO NOTHING) was made for
-- READ COMMITTED. This file derives, for each personal_* role, the value PostgreSQL would apply at
-- login, using the documented precedence: (database,role) > role > database > server.
-- What it cannot see: options supplied by the client at connect time (PGOPTIONS, libpq options=),
-- or SET SESSION CHARACTERISTICS issued by the application. Those need a native check in a real
-- runtime session (README scenario S7).

\set ON_ERROR_STOP on
\ir ../../../database/experimental/stage1/locks/helpers.sql

BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';
SELECT pg_temp.lk_gate('30_isolation_defaults');

-- Server-level baseline: configuration files (including postgresql.auto.conf) else boot value.
-- The checking session's own value is not used when it came from a role or database setting.
CREATE OR REPLACE FUNCTION pg_temp.lk_server_isolation() RETURNS text LANGUAGE sql AS $f$
 SELECT coalesce(
  (SELECT setting FROM pg_file_settings WHERE name = 'default_transaction_isolation' AND applied
    ORDER BY seqno DESC LIMIT 1),
  (SELECT CASE WHEN source IN ('default', 'configuration file', 'command line', 'environment variable', 'override')
               THEN setting END FROM pg_settings WHERE name = 'default_transaction_isolation'),
  (SELECT boot_val FROM pg_settings WHERE name = 'default_transaction_isolation'))
$f$;

CREATE OR REPLACE FUNCTION pg_temp.lk_role_isolation(role_name name) RETURNS text LANGUAGE sql AS $f$
 SELECT coalesce(
  (SELECT (regexp_match(c, '^default_transaction_isolation=(.*)$'))[1]
   FROM pg_db_role_setting s, unnest(s.setconfig) c
   WHERE s.setrole IN (0, (SELECT oid FROM pg_roles WHERE rolname = role_name))
   AND s.setdatabase IN (0, (SELECT oid FROM pg_database WHERE datname = current_database()))
   AND c ~ '^default_transaction_isolation='
   ORDER BY (CASE WHEN s.setrole <> 0 AND s.setdatabase <> 0 THEN 4 WHEN s.setrole <> 0 THEN 3
                  WHEN s.setdatabase <> 0 THEN 2 ELSE 1 END) DESC
   LIMIT 1),
  pg_temp.lk_server_isolation())
$f$;

SELECT pg_temp.lk_label('LK-ISO-01', pg_temp.lk_server_isolation() IS NOT NULL,
 'server-level default_transaction_isolation resolved to ' || coalesce(pg_temp.lk_server_isolation(), 'NULL'));

-- LK-ISO-02: per role. Roles that never log in (group roles) still get a row, because a later ALTER ROLE
-- LOGIN would make the setting live; the value must be read committed regardless.
DO $d$
DECLARE r record; v text;
BEGIN
 FOR r IN SELECT rolname, rolcanlogin FROM pg_roles WHERE rolname ~ '^personal_' ORDER BY rolname LOOP
  v := pg_temp.lk_role_isolation(r.rolname);
  PERFORM pg_temp.lk_label('LK-ISO-02[' || r.rolname || ']', lower(v) = 'read committed',
   'effective default_transaction_isolation=' || coalesce(v, 'NULL') || ' (login=' || r.rolcanlogin || ')');
 END LOOP;
END $d$;

-- LK-ISO-03: the runtime roles named by the design are present in that loop.
SELECT pg_temp.lk_label('LK-ISO-03',
 (SELECT count(*) FROM pg_roles WHERE rolname IN ('personal_gateway', 'personal_worker', 'personal_operator')) = 3,
 'personal_gateway, personal_worker and personal_operator exist and were evaluated');

-- LK-ISO-04: no writer function pins an isolation level through its own proconfig.
SELECT pg_temp.lk_label('LK-ISO-04',
 NOT EXISTS (SELECT 1 FROM pg_temp.lk_writer w JOIN pg_proc p ON p.oid = to_regprocedure(w.sig)::oid,
              unnest(coalesce(p.proconfig, ARRAY[]::text[])) c WHERE c ~* 'isolation'),
 'no inventoried writer sets an isolation level in proconfig');

-- LK-ISO-05: no per-role/per-database override sets read-only mode or replication role for runtime roles.
SELECT pg_temp.lk_label('LK-ISO-05',
 NOT EXISTS (SELECT 1 FROM pg_db_role_setting s, unnest(s.setconfig) c
  WHERE c ~ '^(default_transaction_read_only|session_replication_role|default_transaction_deferrable)='),
 'no pg_db_role_setting entry for default_transaction_read_only, session_replication_role or default_transaction_deferrable');

-- LK-ISO-90: evidence. Every pg_db_role_setting entry, because lock_timeout, deadlock_timeout and
-- statement_timeout overrides change how a queued waiter behaves. INFO only.
DO $d$
DECLARE s record;
BEGIN
 FOR s IN SELECT coalesce(r.rolname, '<all roles>') AS rn, coalesce(d.datname, '<all databases>') AS dn, c
          FROM pg_db_role_setting x LEFT JOIN pg_roles r ON r.oid = x.setrole LEFT JOIN pg_database d ON d.oid = x.setdatabase,
          unnest(x.setconfig) c ORDER BY 1, 2, 3 LOOP
  PERFORM pg_temp.lk_info('LK-ISO-90', s.rn || ' @ ' || s.dn || ': ' || s.c);
 END LOOP;
 PERFORM pg_temp.lk_info('LK-ISO-90', 'checking-session deadlock_timeout=' || current_setting('deadlock_timeout')
  || ' (a runtime role may differ; see the pg_db_role_setting lines above)');
END $d$;
ROLLBACK;
