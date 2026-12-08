-- EXPERIMENTAL STAGE 1 -- NOT EXECUTED. Runtime probe: direct DML on beta.occurrence is rejected
-- for every application role.
--   psql -X -v ON_ERROR_STOP=1 -d <database> -f 20_direct_dml_rejection.sql
--
-- Probes use VALID synthetic inputs, so the only reason a role can fail is the privilege:
--   a synthetic beta.proposal and beta.occurrence are created first as the table owner (inside this
--   transaction, which is rolled back); INSERT uses that rule and an unused future start; UPDATE and
--   DELETE target that real row. NULL inputs are NOT used (a NOT NULL or FK failure could masquerade
--   as a denial).
-- Every probe runs in its own subtransaction (a PL/pgSQL BEGIN/EXCEPTION block is a savepoint) that
--   ALWAYS ends in a sentinel exception (SQLSTATE LK001) when the statement succeeds, which rolls the
--   statement back (the ROLLBACK TO SAVEPOINT equivalent). A success is reported as 'executed' = FAIL.
-- Only SQLSTATE 42501 (insufficient_privilege) counts as denied; any other SQLSTATE is a FAIL and is
--   printed. After each probe a fingerprint of beta.occurrence (row count, enabled count) is compared
--   with the baseline; any drift is a FAIL.
-- Owner control (LK-DML-05): the same valid INSERT/UPDATE/DELETE, run as the table owner, MUST succeed
--   (and is rolled back). If it does not, the negative results are meaningless and the file FAILS.
-- TRUNCATE is never executed (it would act if allowed); it is covered by has_table_privilege in
-- 10_role_privileges.sql. The whole file runs in a transaction that is rolled back.
-- Limitation: 42501 can also come from missing USAGE on schema beta; 10_role_privileges.sql
-- checks the table privilege independently so the two together are not vacuous.

\set ON_ERROR_STOP on
\ir ../../../database/experimental/stage1/locks/helpers.sql

BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';
SELECT pg_temp.lk_gate('20_direct_dml_rejection');

DO $probe$
DECLARE r record; verb text; stmt text; got text; msg text; bad text := ''; ctl text := ''; drift text := '';
 n integer := 0; rid uuid; occ_id bigint; base text; fp text; owner_name name;
 occ_owner oid := (SELECT relowner FROM pg_class WHERE oid = 'beta.occurrence'::regclass);
BEGIN
 owner_name := pg_get_userbyid(occ_owner);
 -- Synthetic fixtures, created as the owner; rolled back with the outer transaction.
 EXECUTE format('SET LOCAL ROLE %I', owner_name);
 INSERT INTO beta.proposal(request_id, epoch, expires, title, frequency, starts, at_time, offsets)
 VALUES (9223372036854770001, gen_random_uuid(), now() + interval '15 minutes', 'lk synthetic', 'once',
         date '2999-01-01', time '10:00', ARRAY[]::integer[]) RETURNING id INTO rid;
 INSERT INTO beta.occurrence(rule, starts) VALUES (rid, timestamptz '2999-01-01 10:00+05:30') RETURNING id INTO occ_id;
 RESET ROLE;
 base := (SELECT count(*) || '/' || count(*) FILTER (WHERE enabled) FROM beta.occurrence);

 FOREACH verb IN ARRAY ARRAY['INSERT', 'UPDATE', 'DELETE'] LOOP
  stmt := CASE verb
   WHEN 'INSERT' THEN format('INSERT INTO beta.occurrence(rule, starts) VALUES (%L, timestamptz ''2999-01-03 10:00+05:30'')', rid)
   WHEN 'UPDATE' THEN format('UPDATE beta.occurrence SET enabled = false WHERE id = %s', occ_id)
   ELSE format('DELETE FROM beta.occurrence WHERE id = %s', occ_id) END;
  -- Owner positive control.
  got := NULL;
  BEGIN
   EXECUTE format('SET LOCAL ROLE %I', owner_name);
   EXECUTE stmt;
   RAISE EXCEPTION 'lk rollback' USING ERRCODE = 'LK001';
  EXCEPTION WHEN OTHERS THEN
   got := CASE WHEN SQLSTATE = 'LK001' THEN 'executed' ELSE SQLSTATE || ' ' || left(SQLERRM, 80) END;
  END;
  RESET ROLE;
  IF got <> 'executed' THEN ctl := ctl || format(' owner/%s=>%s', verb, got); END IF;
  fp := (SELECT count(*) || '/' || count(*) FILTER (WHERE enabled) FROM beta.occurrence);
  IF fp <> base THEN drift := drift || format(' owner/%s %s->%s', verb, base, fp); END IF;
 END LOOP;

 FOR r IN SELECT rolname FROM pg_roles
          WHERE rolname ~ '^personal_' AND NOT rolsuper AND NOT pg_has_role(oid, occ_owner, 'MEMBER')
          ORDER BY rolname LOOP
  FOREACH verb IN ARRAY ARRAY['INSERT', 'UPDATE', 'DELETE'] LOOP
   stmt := CASE verb
    WHEN 'INSERT' THEN format('INSERT INTO beta.occurrence(rule, starts) VALUES (%L, timestamptz ''2999-01-03 10:00+05:30'')', rid)
    WHEN 'UPDATE' THEN format('UPDATE beta.occurrence SET enabled = false WHERE id = %s', occ_id)
    ELSE format('DELETE FROM beta.occurrence WHERE id = %s', occ_id) END;
   got := NULL;
   BEGIN
    EXECUTE format('SET LOCAL ROLE %I', r.rolname);
    EXECUTE stmt;
    RAISE EXCEPTION 'lk rollback' USING ERRCODE = 'LK001';   -- success is undone, then reported
   EXCEPTION WHEN OTHERS THEN
    got := CASE WHEN SQLSTATE = 'LK001' THEN 'executed' ELSE SQLSTATE END;
    msg := CASE WHEN SQLSTATE IN ('LK001', '42501') THEN '' ELSE ' (' || left(SQLERRM, 80) || ')' END;
   END;
   RESET ROLE;
   n := n + 1;
   IF got <> '42501' THEN bad := bad || format(' %s/%s=>%s%s', r.rolname, verb, got, msg); END IF;
   fp := (SELECT count(*) || '/' || count(*) FILTER (WHERE enabled) FROM beta.occurrence);
   IF fp <> base THEN drift := drift || format(' %s/%s %s->%s', r.rolname, verb, base, fp); END IF;
  END LOOP;
 END LOOP;
 PERFORM set_config('lk.dml_probes', n::text, true);
 PERFORM set_config('lk.dml_bad', bad, true);
 PERFORM set_config('lk.dml_ctl', ctl, true);
 PERFORM set_config('lk.dml_drift', drift, true);
END $probe$;

-- LK-DML-05: owner positive control. Placed first among the verdicts so a broken fixture is reported
-- before any negative result is trusted.
SELECT pg_temp.lk_label('LK-DML-05', current_setting('lk.dml_ctl') = '',
 'owner control: the valid synthetic INSERT/UPDATE/DELETE succeeds for the table owner (rolled back); failures:' ||
 CASE WHEN current_setting('lk.dml_ctl') = '' THEN ' none' ELSE current_setting('lk.dml_ctl') END);
SELECT pg_temp.lk_label('LK-DML-06', current_setting('lk.dml_drift') = '',
 'beta.occurrence row-count/enabled fingerprint unchanged after every probe; drift:' ||
 CASE WHEN current_setting('lk.dml_drift') = '' THEN ' none' ELSE current_setting('lk.dml_drift') END);

SELECT pg_temp.lk_label('LK-DML-01', current_setting('lk.dml_probes')::integer > 0,
 'probes executed: ' || current_setting('lk.dml_probes') || ' (a zero count would mean no personal_* role was probed)');
SELECT pg_temp.lk_label('LK-DML-02', current_setting('lk.dml_bad') = '',
 'every personal_* application role was denied valid INSERT/UPDATE/DELETE on beta.occurrence with SQLSTATE 42501 specifically; not denied (SQLSTATE shown):' ||
 CASE WHEN current_setting('lk.dml_bad') = '' THEN ' none' ELSE current_setting('lk.dml_bad') END);

-- LK-DML-03: the two runtime roles were among the probed roles (so the loop was not silently narrowed).
SELECT pg_temp.lk_label('LK-DML-03',
 (SELECT count(*) FROM pg_roles WHERE rolname IN ('personal_gateway', 'personal_worker') AND NOT rolsuper) = 2,
 'personal_gateway and personal_worker exist and are non-superusers, hence were probed');

-- LK-DML-04: the session is back to its original role after the probes.
SELECT pg_temp.lk_label('LK-DML-04', current_user = session_user, 'RESET ROLE restored current_user');
ROLLBACK;
