-- EXPERIMENTAL STAGE 1 CONTRACT -- NOT EXECUTED. Fixture schema t_c for every contract test.
-- Target: disposable PG17 dincharya_personal_candidate, migrations 0001..0033 and e0034_00..09 applied, superuser session.
--   psql -X -v ON_ERROR_STOP=1 -d dincharya_personal_candidate -f 01_setup.sql   (then the numbered files; 99_teardown.sql last)
-- Labels print "PASS <label>"; a failing label RAISEs "FAIL <label>" (P9999). Labels are unique (t_c.labels has a primary key).
\ir _prelude.sql
CREATE SCHEMA t_c;
CREATE TABLE t_c.labels(lbl text PRIMARY KEY);
CREATE TABLE t_c.fx(k text PRIMARY KEY,v text NOT NULL);   -- fixture hand-over between psql sessions
CREATE FUNCTION t_c.ok(lbl text,cond boolean) RETURNS text LANGUAGE plpgsql AS $$
BEGIN
 IF cond IS TRUE THEN INSERT INTO t_c.labels VALUES(lbl); RETURN 'PASS '||lbl; END IF;
 RAISE EXCEPTION 'FAIL %',lbl USING ERRCODE='P9999';
END $$;
CREATE FUNCTION t_c.eq(lbl text,got text,expected text) RETURNS text LANGUAGE plpgsql AS $$
BEGIN
 IF got IS NOT DISTINCT FROM expected THEN INSERT INTO t_c.labels VALUES(lbl); RETURN 'PASS '||lbl; END IF;
 RAISE EXCEPTION 'FAIL % (got %, expected %)',lbl,coalesce(got,'<null>'),coalesce(expected,'<null>') USING ERRCODE='P9999';
END $$;
CREATE FUNCTION t_c.must(cond boolean,what text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN IF cond IS NOT TRUE THEN RAISE EXCEPTION 'FIXTURE % failed',what USING ERRCODE='P9999'; END IF; END $$;
-- Statement in a subtransaction: 'ok' or its SQLSTATE; tryc appends ':'||CONSTRAINT_NAME.
CREATE FUNCTION t_c.try(stmt text) RETURNS text LANGUAGE plpgsql AS $$
BEGIN EXECUTE stmt; RETURN 'ok'; EXCEPTION WHEN OTHERS THEN RETURN SQLSTATE; END $$;
CREATE FUNCTION t_c.tryc(stmt text) RETURNS text LANGUAGE plpgsql AS $$
DECLARE c text;
BEGIN EXECUTE stmt; RETURN 'ok';
EXCEPTION WHEN OTHERS THEN GET STACKED DIAGNOSTICS c=CONSTRAINT_NAME; RETURN SQLSTATE||':'||coalesce(c,''); END $$;
CREATE FUNCTION t_c.day(n integer) RETURNS date LANGUAGE sql STABLE AS $$ SELECT (now() AT TIME ZONE 'Asia/Kolkata')::date+n $$;
-- Schedule-only fingerprint: occurrence, enabled, stamped, slot, pending-slot counts.
CREATE FUNCTION t_c.sched() RETURNS text LANGUAGE sql AS $$
 SELECT concat_ws(':',(SELECT count(*) FROM beta.occurrence),(SELECT count(*) FROM beta.occurrence WHERE enabled),
  (SELECT count(*) FROM beta.occurrence WHERE override_offer IS NOT NULL),(SELECT count(*) FROM beta.slot),
  (SELECT count(*) FROM beta.slot WHERE state='pending')) $$;
-- Whole-contract write fingerprint (replay and recovery must not change it except where a test says so).
CREATE FUNCTION t_c.counts() RETURNS text LANGUAGE sql AS $$
 SELECT concat_ws(':',t_c.sched(),(SELECT count(*) FROM beta.override_offer),(SELECT count(*) FROM beta.override_pair),
  (SELECT count(*) FROM beta.journal_operation),(SELECT count(*) FROM beta.ui_call),(SELECT count(*) FROM beta.proposal),
  (SELECT count(*) FROM beta.override_offer WHERE state='offered'),(SELECT count(*) FROM beta.override_retry),
  (SELECT count(*) FROM beta.override_inspection)) $$;
-- ACTIVE civil rule, optionally with one enabled unstamped occurrence (the partner fixture).
CREATE FUNCTION t_c.rule(req bigint,day_off integer,tod time,dur integer) RETURNS uuid LANGUAGE plpgsql AS $$
DECLARE pid uuid; ep uuid;
BEGIN
 SELECT a.epoch INTO STRICT ep FROM beta.authority a;
 INSERT INTO beta.proposal(request_id,epoch,expires,title,frequency,starts,at_time,offsets,state,duration_minutes)
 VALUES(req,ep,now()+interval '1 day','Fixture '||req,'once',t_c.day(day_off),tod,ARRAY[0],'active',dur) RETURNING id INTO pid;
 RETURN pid;
END $$;
CREATE FUNCTION t_c.partner(req bigint,day_off integer,tod time,dur integer) RETURNS uuid LANGUAGE plpgsql AS $$
DECLARE pid uuid;
BEGIN
 pid:=t_c.rule(req,day_off,tod,dur);
 INSERT INTO beta.occurrence(rule,starts) VALUES(pid,(t_c.day(day_off)+tod) AT TIME ZONE 'Asia/Kolkata');
 RETURN pid;
END $$;
GRANT USAGE ON SCHEMA t_c TO PUBLIC;
GRANT SELECT,INSERT,UPDATE ON t_c.fx TO PUBLIC;
GRANT EXECUTE ON FUNCTION t_c.try(text),t_c.tryc(text),t_c.day(integer) TO PUBLIC;
INSERT INTO beta.authority(singleton,recipient,bot,enabled,lookback) VALUES(true,101,102,true,interval '5 minutes')
 ON CONFLICT DO NOTHING;
SELECT t_c.ok('C0-01 authority fixture recipient 101 bot 102 enabled',
 EXISTS(SELECT FROM beta.authority WHERE recipient=101 AND bot=102 AND enabled));
