-- EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE. Stage 1 restore rehearsal, helpers. Synthetic data only.
-- Variables supplied by run_rehearsal.sh: mig0032_sha mig0033_sha pin0032 pin0033 (an undefined variable is a syntax error here).
\set ON_ERROR_STOP on
\set QUIET on
\o /dev/null
-- Second line of defence behind the driver: the target must be a disposable, personal-free PG17 cluster.
DO $$ BEGIN
 IF current_database() !~ '^rh_disposable_[a-z0-9_]+$' OR current_database() ~* '(personal|dincharya)'
  OR EXISTS(SELECT FROM pg_database WHERE datname ~* '(personal|dincharya)')
  OR EXISTS(SELECT FROM pg_roles WHERE rolname ~ '^personal_')
  OR current_setting('server_version_num')::int/10000 < 17
 THEN RAISE EXCEPTION 'disposable PG17 rehearsal target required' USING ERRCODE='42501'; END IF;
END $$;

CREATE ROLE rh_backup NOLOGIN;      -- stand-in for personal_backup (roles are cluster-wide; personal_* names are never used)
CREATE SCHEMA rh_t;
CREATE TABLE rh_t.pins(name text PRIMARY KEY, value text NOT NULL CHECK(value ~ '^[0-9a-f]{64}$'));
INSERT INTO rh_t.pins VALUES('mig0032_file',:'mig0032_sha'),('mig0033_file',:'mig0033_sha'),('mig0032_pin',:'pin0032'),('mig0033_pin',:'pin0033');
CREATE TABLE rh_t.result(label text PRIMARY KEY, status text NOT NULL CHECK(status='PASS'), at timestamptz NOT NULL DEFAULT clock_timestamp());
CREATE TABLE rh_t.sqlstate_check(label text PRIMARY KEY, want text NOT NULL, got text NOT NULL, msg text NOT NULL);

CREATE FUNCTION rh_t.t_assert(lbl text, ok boolean) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
 IF ok IS TRUE THEN
  INSERT INTO rh_t.result(label,status) VALUES(lbl,'PASS'); RAISE NOTICE 'PASS %',lbl;
 ELSE RAISE NOTICE 'FAIL %',lbl; RAISE EXCEPTION 'FAIL %',lbl USING ERRCODE='P0001'; END IF;
END $$;

-- Expect a statement to fail with an exact SQLSTATE and a message matching LIKE. Optionally under SET LOCAL ROLE.
CREATE FUNCTION rh_t.t_expect(lbl text, stmt text, want text, msg_like text DEFAULT '%', as_role name DEFAULT NULL)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE got text:='none'; msg text:='';
BEGIN
 BEGIN
  IF as_role IS NOT NULL THEN EXECUTE format('SET LOCAL ROLE %I',as_role); END IF;
  EXECUTE stmt;
  IF as_role IS NOT NULL THEN RESET ROLE; END IF;
 EXCEPTION WHEN OTHERS THEN GET STACKED DIAGNOSTICS got=RETURNED_SQLSTATE, msg=MESSAGE_TEXT;
 END;
 INSERT INTO rh_t.sqlstate_check VALUES(lbl,want,got,msg);
 IF got=want AND msg LIKE msg_like THEN
  INSERT INTO rh_t.result(label,status) VALUES(lbl,'PASS'); RAISE NOTICE 'PASS % (SQLSTATE %)',lbl,got;
 ELSE RAISE NOTICE 'FAIL %',lbl;
  RAISE EXCEPTION 'FAIL % want % got % message [%]',lbl,want,got,msg USING ERRCODE='P0001'; END IF;
END $$;

-- Expect a statement to succeed (optionally under a role).
CREATE FUNCTION rh_t.t_ok(lbl text, stmt text, as_role name DEFAULT NULL) RETURNS void LANGUAGE plpgsql AS $$
DECLARE got text:='none'; msg text:='';
BEGIN
 BEGIN
  IF as_role IS NOT NULL THEN EXECUTE format('SET LOCAL ROLE %I',as_role); END IF;
  EXECUTE stmt;
  IF as_role IS NOT NULL THEN RESET ROLE; END IF;
 EXCEPTION WHEN OTHERS THEN GET STACKED DIAGNOSTICS got=RETURNED_SQLSTATE, msg=MESSAGE_TEXT;
 END;
 IF got='none' THEN
  INSERT INTO rh_t.result(label,status) VALUES(lbl,'PASS'); RAISE NOTICE 'PASS %',lbl;
 ELSE RAISE NOTICE 'FAIL %',lbl; RAISE EXCEPTION 'FAIL % unexpected SQLSTATE % [%]',lbl,got,msg USING ERRCODE='P0001'; END IF;
END $$;

-- Final comparison of the PASS set with EXPECTED_LABELS.txt.
CREATE FUNCTION rh_t.t_summary(expected text) RETURNS void LANGUAGE plpgsql AS $$
DECLARE expected_list text[]:=array_remove(string_to_array(expected,E'\n'),''); lacking text[]; extra text[];
BEGIN
 SELECT coalesce(array_agg(e ORDER BY e),'{}') INTO lacking FROM unnest(expected_list) e WHERE e NOT IN (SELECT label FROM rh_t.result);
 SELECT coalesce(array_agg(label ORDER BY label),'{}') INTO extra FROM rh_t.result WHERE label<>ALL(expected_list);
 IF cardinality(lacking)>0 OR cardinality(extra)>0 OR cardinality(expected_list)<>(SELECT count(*) FROM rh_t.result) THEN
  RAISE EXCEPTION 'label set differs: missing % unexpected %',lacking,extra USING ERRCODE='P0001'; END IF;
 RAISE NOTICE 'SUMMARY % labels PASS, 0 FAIL, % SQLSTATE assertions',cardinality(expected_list),(SELECT count(*) FROM rh_t.sqlstate_check);
END $$;
