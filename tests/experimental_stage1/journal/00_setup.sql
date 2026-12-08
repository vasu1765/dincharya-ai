-- NOT EXECUTED. Non-authoritative experimental test for e0034_journal_override_{objects,replay}.sql.
-- Run order (disposable PG17 database dincharya_personal_candidate, migrations 0001..0033 + both e0034 files applied):
--   psql -X -v ON_ERROR_STOP=1 -f 00_setup.sql, then 10_, 20_, 30_, finally 99_teardown.sql. Files starting with _ are includes.
-- Each label prints "PASS <label>" on stdout; a failing label RAISEs "FAIL <label>" (SQLSTATE P9999) and psql exits non-zero.
-- Labels are unique across all files: t_e0034.labels has a primary key, so a repeated label also fails.
\ir _prelude.sql
CREATE SCHEMA t_e0034;
CREATE TABLE t_e0034.labels(lbl text PRIMARY KEY);
CREATE FUNCTION t_e0034.ok(lbl text,cond boolean) RETURNS text LANGUAGE plpgsql AS $$
BEGIN
 IF cond IS TRUE THEN INSERT INTO t_e0034.labels VALUES(lbl); RETURN 'PASS '||lbl; END IF;
 RAISE EXCEPTION 'FAIL %',lbl USING ERRCODE='P9999';
END $$;
CREATE FUNCTION t_e0034.eq(lbl text,got text,expected text) RETURNS text LANGUAGE plpgsql AS $$
BEGIN
 IF got IS NOT DISTINCT FROM expected THEN INSERT INTO t_e0034.labels VALUES(lbl); RETURN 'PASS '||lbl; END IF;
 RAISE EXCEPTION 'FAIL % (got %, expected %)',lbl,coalesce(got,'<null>'),coalesce(expected,'<null>') USING ERRCODE='P9999';
END $$;
CREATE FUNCTION t_e0034.must(cond boolean,what text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
 IF cond IS NOT TRUE THEN RAISE EXCEPTION 'FIXTURE % failed',what USING ERRCODE='P9999'; END IF;
END $$;
-- Run a statement in a subtransaction; return 'ok' or its SQLSTATE (tryc: SQLSTATE:CONSTRAINT_NAME).
CREATE FUNCTION t_e0034.try(stmt text) RETURNS text LANGUAGE plpgsql AS $$
BEGIN EXECUTE stmt; RETURN 'ok'; EXCEPTION WHEN OTHERS THEN RETURN SQLSTATE; END $$;
CREATE FUNCTION t_e0034.tryc(stmt text) RETURNS text LANGUAGE plpgsql AS $$
DECLARE c text;
BEGIN EXECUTE stmt; RETURN 'ok';
EXCEPTION WHEN OTHERS THEN GET STACKED DIAGNOSTICS c=CONSTRAINT_NAME; RETURN SQLSTATE||':'||coalesce(c,''); END $$;
CREATE FUNCTION t_e0034.day(n integer) RETURNS date LANGUAGE sql STABLE AS $$
 SELECT (now() AT TIME ZONE 'Asia/Kolkata')::date+n $$;
-- Schedule-only fingerprint: occurrence, enabled, stamped, slot, pending-slot counts.
CREATE FUNCTION t_e0034.sched() RETURNS text LANGUAGE sql AS $$
 SELECT concat_ws(':',(SELECT count(*) FROM beta.occurrence),(SELECT count(*) FROM beta.occurrence WHERE enabled),
  (SELECT count(*) FROM beta.occurrence WHERE override_offer IS NOT NULL),(SELECT count(*) FROM beta.slot),
  (SELECT count(*) FROM beta.slot WHERE state='pending')) $$;
-- Whole-database write fingerprint used to prove that a replay writes nothing.
CREATE FUNCTION t_e0034.counts() RETURNS text LANGUAGE sql AS $$
 SELECT concat_ws(':',t_e0034.sched(),(SELECT count(*) FROM beta.override_offer),(SELECT count(*) FROM beta.override_pair),
  (SELECT count(*) FROM beta.journal_operation),(SELECT count(*) FROM beta.ui_call),(SELECT count(*) FROM beta.proposal),
  (SELECT count(*) FROM beta.override_offer WHERE state='offered'),(SELECT count(*) FROM beta.override_retry)) $$;
CREATE FUNCTION t_e0034.shape(b jsonb) RETURNS text LANGUAGE sql AS $$
 SELECT (SELECT string_agg(k,',' ORDER BY k) FROM jsonb_object_keys(b) k)||'/'
  ||(SELECT string_agg(k,',' ORDER BY k) FROM jsonb_object_keys(b->'object') k)||'/'
  ||(SELECT string_agg(k,',' ORDER BY k) FROM jsonb_object_keys(b->'evidence') k) $$;
-- Fixture: an ACTIVE civil rule, with or without one enabled occurrence (unstamped, no reminder slot).
CREATE FUNCTION t_e0034.rule(req bigint,day_off integer,tod time,dur integer) RETURNS uuid LANGUAGE plpgsql AS $$
DECLARE pid uuid; ep uuid;
BEGIN
 SELECT a.epoch INTO STRICT ep FROM beta.authority a;
 INSERT INTO beta.proposal(request_id,epoch,expires,title,frequency,starts,at_time,offsets,state,duration_minutes)
 VALUES(req,ep,now()+interval '1 day','Fixture '||req,'once',t_e0034.day(day_off),tod,ARRAY[0],'active',dur)
 RETURNING id INTO pid;
 RETURN pid;
END $$;
CREATE FUNCTION t_e0034.partner(req bigint,day_off integer,tod time,dur integer) RETURNS uuid LANGUAGE plpgsql AS $$
DECLARE pid uuid;
BEGIN
 pid:=t_e0034.rule(req,day_off,tod,dur);
 INSERT INTO beta.occurrence(rule,starts) VALUES(pid,(t_e0034.day(day_off)+tod) AT TIME ZONE 'Asia/Kolkata');
 RETURN pid;
END $$;
GRANT USAGE ON SCHEMA t_e0034 TO PUBLIC;
GRANT EXECUTE ON FUNCTION t_e0034.try(text),t_e0034.tryc(text),t_e0034.day(integer) TO PUBLIC;

INSERT INTO beta.authority(singleton,recipient,bot,enabled,lookback) VALUES(true,101,102,true,interval '5 minutes')
 ON CONFLICT DO NOTHING;
SELECT t_e0034.ok('S0-01 authority fixture recipient 101 bot 102 enabled',
 EXISTS(SELECT FROM beta.authority WHERE recipient=101 AND bot=102 AND enabled));
SELECT t_e0034.ok('S0-02 gateway can execute the five override entry points',
 has_function_privilege('personal_gateway','beta.offer_override(bigint,bigint,uuid)','EXECUTE')
 AND has_function_privilege('personal_gateway','beta.reoffer_override(bigint,bigint,uuid,bigint)','EXECUTE')
 AND has_function_privilege('personal_gateway','beta.journal_override_binding(bigint,bigint,uuid,bigint)','EXECUTE')
 AND has_function_privilege('personal_gateway','beta.journal_decide_override(uuid,bigint,bigint,uuid,bigint)','EXECUTE')
 AND has_function_privilege('personal_gateway','beta.journal_replay_override(bigint,bigint,uuid,bigint,boolean)','EXECUTE'));
SELECT t_e0034.ok('S0-03 gateway cannot execute the internal planner, digest or binding helpers',
 NOT has_function_privilege('personal_gateway','beta.override_plan(beta.proposal)','EXECUTE')
 AND NOT has_function_privilege('personal_gateway','beta.override_digest(beta.proposal)','EXECUTE')
 AND NOT has_function_privilege('personal_gateway','beta.override_binding_for(beta.override_offer,beta.proposal,beta.ui_call)','EXECUTE'));
SELECT t_e0034.ok('S0-04 historical revoke of ui_decide and ui_decide_v2 from the gateway is intact',
 NOT has_function_privilege('personal_gateway','beta.ui_decide(bigint,bigint,uuid,bigint,boolean)','EXECUTE')
 AND NOT has_function_privilege('personal_gateway','beta.ui_decide_v2(bigint,bigint,uuid,bigint,boolean)','EXECUTE'));
SELECT t_e0034.ok('S0-05 worker role cannot execute any override entry point',
 NOT has_function_privilege('personal_worker','beta.journal_decide_override(uuid,bigint,bigint,uuid,bigint)','EXECUTE')
 AND NOT has_function_privilege('personal_worker','beta.journal_replay_override(bigint,bigint,uuid,bigint,boolean)','EXECUTE'));
SELECT t_e0034.ok('S0-06 backup role reads the three new tables',
 has_table_privilege('personal_backup','beta.override_offer','SELECT')
 AND has_table_privilege('personal_backup','beta.override_pair','SELECT')
 AND has_table_privilege('personal_backup','beta.override_retry','SELECT'));
SELECT t_e0034.ok('S0-07 native constraints are narrowed under their historical names',
 (SELECT pg_get_indexdef('beta.beta_active_start'::regclass) LIKE '%override_offer IS NULL%')
 AND (SELECT pg_get_constraintdef(oid) LIKE '%override_offer IS NULL%' FROM pg_constraint
      WHERE conname='beta_active_duration' AND conrelid='beta.occurrence'::regclass));
SELECT t_e0034.ok('S0-08 guard trigger sorts after snapshot_duration so ends is filled first',
 (SELECT count(*) FROM pg_trigger WHERE tgrelid='beta.occurrence'::regclass AND tgname IN('snapshot_duration','zz_override_guard'))=2
 AND 'snapshot_duration'<'zz_override_guard');
SELECT t_e0034.ok('S0-09 every new security-definer function pins its search_path',
 (SELECT count(*) FROM pg_proc p WHERE p.pronamespace='beta'::regnamespace AND p.prosecdef
   AND p.proname IN('offer_override','reoffer_override','journal_override_binding','journal_decide_override',
                    'journal_replay_override','override_guard','journal_replay_decision')
   AND EXISTS(SELECT FROM unnest(p.proconfig) c WHERE c LIKE 'search_path=%'))=7);
