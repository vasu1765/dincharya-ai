-- EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE. Archive lifecycle harness: session-local assertion helpers.
-- Included with \ir by every check file. Everything is created in pg_temp, so nothing persists in any database, nothing can
-- enter a dump, and nothing is added to a restore target. Synthetic data only; no personal object is named.
--   pg_temp.lc_ok(label, cond)                      NOTICE 'PASS <label>' when cond is true, otherwise FAIL and an exception
--   pg_temp.lc_require(cond, what)                  precondition without a label (raises 22023)
--   pg_temp.lc_eq(label, got, want)                 same, comparing two text values (NULL-safe)
--   pg_temp.lc_expect(label, stmt, sqlstate, like, role)
--       runs stmt in a subtransaction (optionally SET LOCAL ROLE role) and requires exactly that SQLSTATE and a message LIKE pattern
-- A failed label raises SQLSTATE P9999, which stops psql (ON_ERROR_STOP) and fails the driver; the driver never reads a FAIL line as success.
\set ON_ERROR_STOP on
\set QUIET on
\o /dev/null
DO $guard$ BEGIN
 IF current_database() !~ '^rh_disposable_[a-z0-9_]+$' OR current_database() ~* '(personal|dincharya|candidate)'
    OR current_setting('server_version_num')::int/10000 <> 17
 THEN RAISE EXCEPTION 'disposable PG17 database required' USING ERRCODE='42501'; END IF;
END $guard$;

CREATE FUNCTION pg_temp.lc_ok(lbl text, cond boolean) RETURNS void LANGUAGE plpgsql AS $f$
BEGIN
 IF cond IS TRUE THEN RAISE NOTICE 'PASS %',lbl;
 ELSE RAISE NOTICE 'FAIL %',lbl; RAISE EXCEPTION 'FAIL %',lbl USING ERRCODE='P9999'; END IF;
END $f$;

-- Precondition (no label): raises 22023 when cond is not true. Used for fixture-shape assumptions, never as evidence.
CREATE FUNCTION pg_temp.lc_require(cond boolean, what text) RETURNS void LANGUAGE plpgsql AS $f$
BEGIN
 IF cond IS NOT TRUE THEN RAISE EXCEPTION 'precondition failed: %',what USING ERRCODE='22023'; END IF;
END $f$;

CREATE FUNCTION pg_temp.lc_eq(lbl text, got text, want text) RETURNS void LANGUAGE plpgsql AS $f$
BEGIN
 IF got IS NOT DISTINCT FROM want THEN RAISE NOTICE 'PASS %',lbl;
 ELSE RAISE NOTICE 'FAIL % got [%] want [%]',lbl,coalesce(got,'<null>'),coalesce(want,'<null>');
  RAISE EXCEPTION 'FAIL %',lbl USING ERRCODE='P9999'; END IF;
END $f$;

CREATE FUNCTION pg_temp.lc_expect(lbl text, stmt text, want text, msg_like text DEFAULT '%', as_role name DEFAULT NULL)
RETURNS void LANGUAGE plpgsql AS $f$
DECLARE got text:='none'; msg text:='';
BEGIN
 BEGIN
  IF as_role IS NOT NULL THEN EXECUTE format('SET LOCAL ROLE %I',as_role); END IF;
  EXECUTE stmt;
  IF as_role IS NOT NULL THEN RESET ROLE; END IF;
 EXCEPTION WHEN OTHERS THEN GET STACKED DIAGNOSTICS got=RETURNED_SQLSTATE, msg=MESSAGE_TEXT;
 END;
 IF got=want AND msg LIKE msg_like THEN RAISE NOTICE 'PASS % (SQLSTATE %)',lbl,got;
 ELSE RAISE NOTICE 'FAIL % want % got % message [%]',lbl,want,got,msg;
  RAISE EXCEPTION 'FAIL %',lbl USING ERRCODE='P9999'; END IF;
END $f$;
\o
