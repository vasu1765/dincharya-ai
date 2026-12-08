-- EXPERIMENTAL STAGE 1 -- NOT EXECUTED. Administrative and maintenance paths to beta.occurrence and
-- to the installed writer definitions, and how each is detected.
--   psql -X -v ON_ERROR_STOP=1 -d <database> -f 50_admin_maintenance_paths.sql
--
-- Paths that bypass the advisory lock BY DESIGN of PostgreSQL ownership (not closed by any trigger):
--   P1 superuser DML on beta.occurrence;
--   P2 owner role (personal_executor) DML, reachable by any member via SET ROLE;
--   P3 CREATE OR REPLACE of a writer by the owner or a superuser, exactly what
--      scripts/daily-feedback-compat.sql does (it runs SET LOCAL ROLE personal_executor);
--   P4 ALTER TABLE ... DISABLE TRIGGER, or session_replication_role = replica.
-- Detection here is by state (who holds the capability, what is installed). Detection of an
-- EVENT that already happened (a past maintenance UPDATE) is not possible from the catalogue and
-- is listed as open in the README.

\set ON_ERROR_STOP on
\ir ../../../database/experimental/stage1/locks/helpers.sql

BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';
-- A database touched by the compatibility script fails here, before anything else is reported.
SELECT pg_temp.lk_gate('50_admin_maintenance_paths');

-- LK-ADM-01 (P2, P3): no non-superuser role other than the owner can assume the owner role.
SELECT pg_temp.lk_label('LK-ADM-01',
 NOT EXISTS (SELECT 1 FROM pg_roles r, pg_class c
  WHERE c.oid = 'beta.occurrence'::regclass AND r.oid <> c.relowner AND NOT r.rolsuper
  AND pg_has_role(r.oid, c.relowner, 'MEMBER')),
 'members of the occurrence owner role other than superusers: ' || coalesce((
  SELECT string_agg(r.rolname, ', ' ORDER BY r.rolname) FROM pg_roles r, pg_class c
  WHERE c.oid = 'beta.occurrence'::regclass AND r.oid <> c.relowner AND NOT r.rolsuper
  AND pg_has_role(r.oid, c.relowner, 'MEMBER')), 'none'));

-- LK-ADM-02: the owner role cannot log in, so owner DML / owner redefinition needs a superuser or a member.
SELECT pg_temp.lk_label('LK-ADM-02',
 (SELECT NOT r.rolcanlogin FROM pg_class c JOIN pg_roles r ON r.oid = c.relowner WHERE c.oid = 'beta.occurrence'::regclass),
 'occurrence owner role is NOLOGIN');

-- LK-ADM-03 (P1): superusers are the remaining unguarded writers. Listed, not asserted.
DO $d$
BEGIN
 PERFORM pg_temp.lk_info('LK-ADM-03', 'roles that bypass every privilege check (P1): ' ||
  coalesce((SELECT string_agg(rolname, ', ' ORDER BY rolname) FROM pg_roles WHERE rolsuper), 'none'));
END $d$;

-- LK-ADM-04 (P4): triggers are enabled, no role or database setting switches replication role,
-- and the checking session itself runs as origin.
SELECT pg_temp.lk_label('LK-ADM-04',
 NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgrelid = 'beta.occurrence'::regclass AND NOT tgisinternal AND tgenabled <> 'O')
 AND NOT EXISTS (SELECT 1 FROM pg_db_role_setting s, unnest(s.setconfig) c WHERE c ~ '^session_replication_role=')
 AND current_setting('session_replication_role') = 'origin',
 'occurrence triggers enabled; no session_replication_role override in pg_db_role_setting');

-- LK-ADM-05 (P3): compatibility-script fingerprints in the INSTALLED catalogue.
-- Fingerprint 1: roll_forward lock-first (already enforced by the gate; restated so the report names it).
SELECT pg_temp.lk_label('LK-ADM-05a',
 pg_temp.lk_lock_first(pg_get_functiondef('beta.roll_forward()'::regprocedure::oid)) = 'OK',
 'installed roll_forward is lock-first: not in the state scripts/daily-feedback-compat.sql leaves behind');
-- Fingerprint 2: the compat script also replaces beta.ui_rules(bigint,bigint) with a body that selects
-- only (id, title, frequency) from active proposals. That exact shape must not be installed.
DO $d$
DECLARE fn regprocedure := to_regprocedure('beta.ui_rules(bigint,bigint)'); src text;
BEGIN
 PERFORM pg_temp.lk_label('LK-ADM-05b:present', fn IS NOT NULL, 'beta.ui_rules(bigint,bigint) is installed');
 SELECT prosrc INTO src FROM pg_proc WHERE oid = fn::oid;
 PERFORM pg_temp.lk_label('LK-ADM-05b',
  regexp_replace(lower(pg_temp.lk_strip(src)), '\s+', ' ', 'g')
   NOT LIKE '%select p.id,p.title,p.frequency from beta.proposal p where p.epoch=ep and p.state=''active''%',
  'installed beta.ui_rules does not have the compat-script body');
END $d$;

-- LK-ADM-06: would the compat script's own gate admit this database right now? INFO: if yes, the only
-- thing standing between the database and the lock-free roll_forward is that nobody runs the script,
-- and the installed-definition check above.
DO $d$
DECLARE gate_ok boolean;
BEGIN
 gate_ok := current_database() = 'dincharya_personal_candidate'
  AND to_regclass('beta.lunar_schedule') IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM pg_stat_activity WHERE datname = current_database() AND usename IN ('personal_gateway', 'personal_worker'))
  AND NOT EXISTS (SELECT 1 FROM pg_locks WHERE locktype = 'advisory' AND classid = 943821 AND objsubid = 2
      AND database = (SELECT oid FROM pg_database WHERE datname = current_database()) AND granted);
 PERFORM pg_temp.lk_info('LK-ADM-06', 'compat-script gate would currently admit this database: ' || gate_ok ||
  ' (database=' || current_database() || ', beta.lunar_schedule=' || coalesce(to_regclass('beta.lunar_schedule')::text, 'absent') || ')');
END $d$;

-- LK-ADM-07: detection capability for events that already happened. INFO only.
DO $d$
DECLARE t record;
BEGIN
 PERFORM pg_temp.lk_info('LK-ADM-07', 'track_functions=' || current_setting('track_functions') ||
  ' log_statement=' || current_setting('log_statement') ||
  ' pg_stat_statements installed=' || EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_stat_statements') ||
  ' event triggers=' || (SELECT count(*) FROM pg_event_trigger));
 FOR t IN SELECT n_tup_ins, n_tup_upd, n_tup_del, n_tup_hot_upd FROM pg_stat_user_tables WHERE relid = 'beta.occurrence'::regclass LOOP
  PERFORM pg_temp.lk_info('LK-ADM-07', 'beta.occurrence cumulative tuple counters ins=' || t.n_tup_ins || ' upd=' || t.n_tup_upd
   || ' del=' || t.n_tup_del || ' (cannot be attributed to a writer; compare before/after a harness window)');
 END LOOP;
END $d$;
ROLLBACK;
