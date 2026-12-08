-- EXPERIMENTAL STAGE 1 -- NOT EXECUTED. Effective role privileges and EXECUTE grants.
-- Catalogue reads only. Superuser connection required.
--   psql -X -v ON_ERROR_STOP=1 -d <database> -f 10_role_privileges.sql
--
-- "Effective" means has_table_privilege / has_any_column_privilege / has_function_privilege, which
-- include PUBLIC grants, role inheritance and column-level grants. Superusers and the owner role
-- (with its members) are excluded from the app-role sets and examined in 50_admin_maintenance_paths.sql.

\set ON_ERROR_STOP on
\ir ../../../database/experimental/stage1/locks/helpers.sql

BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

-- Installed-definition gate first (see helpers.sql). A compat-modified database fails here.
SELECT pg_temp.lk_gate('10_role_privileges');

-- LK-PRIV-01: shape of the table the checks assume.
SELECT pg_temp.lk_label('LK-PRIV-01',
 (SELECT c.relkind = 'r' AND NOT c.relrowsecurity AND NOT c.relispartition
   AND NOT EXISTS (SELECT 1 FROM pg_inherits i WHERE i.inhparent = c.oid OR i.inhrelid = c.oid)
  FROM pg_class c WHERE c.oid = 'beta.occurrence'::regclass),
 'beta.occurrence is a plain table: no RLS, not partitioned, no inheritance children or parents');

-- LK-PRIV-02: the owner is a non-superuser NOLOGIN role and owns schema beta.
SELECT pg_temp.lk_label('LK-PRIV-02',
 (SELECT NOT r.rolsuper AND NOT r.rolcanlogin AND NOT r.rolbypassrls
    AND r.oid = (SELECT nspowner FROM pg_namespace WHERE nspname = 'beta')
  FROM pg_class c JOIN pg_roles r ON r.oid = c.relowner WHERE c.oid = 'beta.occurrence'::regclass),
 'owner of beta.occurrence = owner of schema beta, NOLOGIN, not superuser, not BYPASSRLS');

-- LK-PRIV-03: PUBLIC holds no write privilege on beta.occurrence.
SELECT pg_temp.lk_label('LK-PRIV-03',
 NOT EXISTS (
  SELECT 1 FROM pg_class c, aclexplode(coalesce(c.relacl, acldefault('r', c.relowner))) a
  WHERE c.oid = 'beta.occurrence'::regclass AND a.grantee = 0
  AND a.privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE')),
 'PUBLIC has no INSERT/UPDATE/DELETE/TRUNCATE on beta.occurrence');

-- LK-PRIV-04: no application role can write beta.occurrence directly.
-- Includes column-level grants (has_any_column_privilege). Members of the owner role are reported
-- by LK-ADM-01, not here.
SELECT pg_temp.lk_label('LK-PRIV-04',
 NOT EXISTS (
  SELECT 1 FROM pg_roles r, pg_class c
  WHERE c.oid = 'beta.occurrence'::regclass AND r.rolname !~ '^pg_' AND NOT r.rolsuper
  AND NOT pg_has_role(r.oid, c.relowner, 'MEMBER')
  AND (has_any_column_privilege(r.oid, c.oid, 'INSERT') OR has_any_column_privilege(r.oid, c.oid, 'UPDATE')
       OR has_table_privilege(r.oid, c.oid, 'DELETE') OR has_table_privilege(r.oid, c.oid, 'TRUNCATE'))),
 'no non-owner, non-superuser role has INSERT/UPDATE (table or column), DELETE or TRUNCATE on beta.occurrence; offenders: ' ||
 coalesce((SELECT string_agg(r.rolname, ', ' ORDER BY r.rolname) FROM pg_roles r, pg_class c
  WHERE c.oid = 'beta.occurrence'::regclass AND r.rolname !~ '^pg_' AND NOT r.rolsuper
  AND NOT pg_has_role(r.oid, c.relowner, 'MEMBER')
  AND (has_any_column_privilege(r.oid, c.oid, 'INSERT') OR has_any_column_privilege(r.oid, c.oid, 'UPDATE')
       OR has_table_privilege(r.oid, c.oid, 'DELETE') OR has_table_privilege(r.oid, c.oid, 'TRUNCATE'))), 'none'));

-- LK-PRIV-05: the two runtime roles named by the lock design, checked explicitly (not only by the set above).
DO $d$
DECLARE r text; v text; ok boolean;
BEGIN
 FOREACH r IN ARRAY ARRAY['personal_gateway', 'personal_worker'] LOOP
  PERFORM pg_temp.lk_label('LK-PRIV-05[' || r || ']:exists', to_regrole(r) IS NOT NULL, 'role ' || r || ' exists');
  PERFORM pg_temp.lk_label('LK-PRIV-05[' || r || ']:dml',
   NOT (has_table_privilege(r, 'beta.occurrence', 'INSERT') OR has_table_privilege(r, 'beta.occurrence', 'UPDATE')
        OR has_table_privilege(r, 'beta.occurrence', 'DELETE') OR has_table_privilege(r, 'beta.occurrence', 'TRUNCATE')
        OR has_any_column_privilege(r, 'beta.occurrence', 'INSERT') OR has_any_column_privilege(r, 'beta.occurrence', 'UPDATE')),
   r || ' cannot write beta.occurrence directly (has_table_privilege and has_any_column_privilege)');
  PERFORM pg_temp.lk_label('LK-PRIV-05[' || r || ']:attrs',
   (SELECT NOT rolsuper AND NOT rolbypassrls AND NOT rolcreaterole AND NOT rolcreatedb FROM pg_roles WHERE rolname = r),
   r || ' is not superuser/BYPASSRLS/CREATEROLE/CREATEDB');
  PERFORM pg_temp.lk_label('LK-PRIV-05[' || r || ']:notowner',
   NOT pg_has_role(r, (SELECT relowner FROM pg_class WHERE oid = 'beta.occurrence'::regclass), 'MEMBER'),
   r || ' is not a member of the occurrence owner role');
 END LOOP;
END $d$;

-- LK-PRIV-06: nobody but the owner can create objects in schema beta (cannot install a shadow function).
SELECT pg_temp.lk_label('LK-PRIV-06',
 NOT EXISTS (SELECT 1 FROM pg_roles r, pg_namespace n
  WHERE n.nspname = 'beta' AND r.rolname !~ '^pg_' AND NOT r.rolsuper
  AND NOT pg_has_role(r.oid, n.nspowner, 'MEMBER') AND has_schema_privilege(r.oid, n.oid, 'CREATE')),
 'no non-owner, non-superuser role has CREATE on schema beta');
SELECT pg_temp.lk_label('LK-PRIV-06b',
 NOT EXISTS (SELECT 1 FROM pg_namespace n, aclexplode(coalesce(n.nspacl, acldefault('n', n.nspowner))) a
  WHERE n.nspname = 'beta' AND a.grantee = 0 AND a.privilege_type = 'CREATE'),
 'PUBLIC has no CREATE on schema beta');

-- LK-PRIV-10: PUBLIC EXECUTE on every inventoried writer (default PostgreSQL behaviour is PUBLIC EXECUTE).
DO $d$
DECLARE w record; p record;
BEGIN
 FOR w IN SELECT sig FROM pg_temp.lk_writer ORDER BY sig LOOP
  SELECT * INTO STRICT p FROM pg_proc WHERE oid = to_regprocedure(w.sig)::oid;
  PERFORM pg_temp.lk_label('LK-PRIV-10[' || w.sig || ']',
   NOT EXISTS (SELECT 1 FROM aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a
               WHERE a.grantee = 0 AND a.privilege_type = 'EXECUTE'),
   'PUBLIC has no EXECUTE');
 END LOOP;
END $d$;

-- LK-PRIV-11: the complete effective EXECUTE set per writer equals the declared expectation.
DO $d$
DECLARE w record; p record; actual text[]; wanted text[];
BEGIN
 FOR w IN SELECT sig, expect_exec FROM pg_temp.lk_writer ORDER BY sig LOOP
  SELECT * INTO STRICT p FROM pg_proc WHERE oid = to_regprocedure(w.sig)::oid;
  SELECT coalesce(array_agg(r.rolname::text ORDER BY r.rolname), ARRAY[]::text[]) INTO actual
   FROM pg_roles r
   WHERE r.rolname !~ '^pg_' AND NOT r.rolsuper AND NOT pg_has_role(r.oid, p.proowner, 'MEMBER')
   AND has_function_privilege(r.oid, p.oid, 'EXECUTE');
  SELECT coalesce(array_agg(x::text ORDER BY x), ARRAY[]::text[]) INTO wanted FROM unnest(w.expect_exec) x;
  PERFORM pg_temp.lk_label('LK-PRIV-11[' || w.sig || ']', actual = wanted,
   'effective EXECUTE roles=' || array_to_string(actual, ',') || ' expected=' || array_to_string(wanted, ','));
 END LOOP;
END $d$;

-- LK-PRIV-12: ownership, SECURITY DEFINER flag and pinned search_path of the installed definitions.
DO $d$
DECLARE w record; p record; occ_owner oid := (SELECT relowner FROM pg_class WHERE oid = 'beta.occurrence'::regclass);
BEGIN
 FOR w IN SELECT sig, expect_secdef FROM pg_temp.lk_writer ORDER BY sig LOOP
  SELECT * INTO STRICT p FROM pg_proc WHERE oid = to_regprocedure(w.sig)::oid;
  PERFORM pg_temp.lk_label('LK-PRIV-12[' || w.sig || ']:owner', p.proowner = occ_owner,
   'function owner = occurrence owner (' || pg_get_userbyid(p.proowner) || ')');
  IF w.expect_secdef IS NOT NULL THEN
   PERFORM pg_temp.lk_label('LK-PRIV-12[' || w.sig || ']:secdef', p.prosecdef = w.expect_secdef,
    'prosecdef=' || p.prosecdef || ' expected=' || w.expect_secdef);
  END IF;
  IF p.prosecdef THEN
   PERFORM pg_temp.lk_label('LK-PRIV-12[' || w.sig || ']:search_path',
    EXISTS (SELECT 1 FROM unnest(p.proconfig) c WHERE c ~ '^search_path=pg_catalog,\s*pg_temp$'),
    'SECURITY DEFINER with search_path pinned to pg_catalog, pg_temp');
  END IF;
 END LOOP;
END $d$;

-- LK-PRIV-13: default privileges. A function created later by the owner must not be PUBLIC-executable.
SELECT pg_temp.lk_label('LK-PRIV-13',
 NOT EXISTS (SELECT 1 FROM pg_default_acl d, aclexplode(d.defaclacl) a
  WHERE d.defaclobjtype = 'f' AND a.grantee = 0 AND a.privilege_type = 'EXECUTE'),
 'no pg_default_acl entry grants EXECUTE on functions to PUBLIC');
SELECT pg_temp.lk_label('LK-PRIV-13b',
 EXISTS (SELECT 1 FROM pg_default_acl d
  WHERE d.defaclobjtype = 'f' AND d.defaclrole = (SELECT relowner FROM pg_class WHERE oid = 'beta.occurrence'::regclass)),
 'the owner role has an explicit function default ACL (0001:18 ALTER DEFAULT PRIVILEGES REVOKE EXECUTE FROM PUBLIC)');

-- LK-PRIV-90: evidence listing of what each runtime role can run, for the report. INFO only.
DO $d$
DECLARE r record;
BEGIN
 FOR r IN SELECT rolname, oid FROM pg_roles WHERE rolname ~ '^personal_' ORDER BY rolname LOOP
  PERFORM pg_temp.lk_info('LK-PRIV-90', r.rolname || ' can EXECUTE: ' || coalesce((
   SELECT string_agg(w.sig, '; ' ORDER BY w.sig) FROM pg_temp.lk_writer w
   WHERE has_function_privilege(r.oid, to_regprocedure(w.sig)::oid, 'EXECUTE')), 'none of the inventoried writers'));
 END LOOP;
END $d$;

-- LK-PRIV-91: advisory-lock functions are not privileged. pg_advisory_xact_lock(bigint) is PUBLIC-executable
-- by default, so any role that can connect can take or hold key 18890421 and stall every writer (availability,
-- not correctness). INFO only; revoking it is a design decision outside this experiment.
DO $d$
DECLARE r record; ok text;
BEGIN
 FOR r IN SELECT rolname, oid FROM pg_roles WHERE rolname ~ '^personal_' AND NOT rolsuper ORDER BY rolname LOOP
  ok := CASE WHEN has_function_privilege(r.oid, 'pg_catalog.pg_advisory_xact_lock(bigint)'::regprocedure::oid, 'EXECUTE')
             THEN 'CAN' ELSE 'cannot' END;
  PERFORM pg_temp.lk_info('LK-PRIV-91', r.rolname || ' ' || ok || ' execute pg_advisory_xact_lock(bigint)');
 END LOOP;
END $d$;
ROLLBACK;
