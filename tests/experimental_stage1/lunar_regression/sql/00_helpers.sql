-- EXPERIMENTAL / NOT EXECUTED. Stage 1 lunar regression, helpers (schema t_lr). Included by ../run_lunar_regression.sql
-- inside one transaction that always ends in ROLLBACK. Synthetic data only. Emits no PASS/FAIL label of its own.
-- Requires: fresh disposable PG17 dincharya_personal_candidate, migrations 0001..0033, and
-- database/experimental/stage1/planner/e0034_shared_enumerator.sql (project_candidates delegates to the shared
-- materializer). Run as a superuser (SET SESSION AUTHORIZATION to throwaway roles is used).
--
-- @@BEGIN-GENERATED-HEADER
-- EXPECTED LABELS (0):
-- EXPECTED REJECTIONS (label -> SQLSTATE): none
-- @@END-GENERATED-HEADER

CREATE SCHEMA t_lr;
GRANT USAGE ON SCHEMA t_lr TO PUBLIC;
ALTER DEFAULT PRIVILEGES IN SCHEMA t_lr GRANT ALL ON TABLES TO PUBLIC;
CREATE SEQUENCE t_lr.req START 8100000;
CREATE TABLE t_lr.fix(nm text PRIMARY KEY, id uuid NOT NULL);                 -- named proposals
CREATE TABLE t_lr.prof(tag text PRIMARY KEY, digest text NOT NULL);           -- named lunar profiles
CREATE TABLE t_lr.obs(lbl text PRIMARY KEY, got text NOT NULL, msg text, val text);  -- probe results (role-switched sessions)
CREATE TABLE t_lr.art(tag text PRIMARY KEY, artifact text NOT NULL, digest text NOT NULL);

-- Throwaway sessions. Neither is a member of personal_lunar_test_authority unless stated. Membership of
-- personal_executor only supplies table/function privileges on beta.* (it owns them); it does not grant test authority.
CREATE ROLE t_lr_actor NOLOGIN;       -- production-like: no synthetic authority
GRANT personal_executor TO t_lr_actor;
CREATE ROLE t_lr_auth NOLOGIN;        -- disposable harness: explicit synthetic authority
GRANT personal_executor TO t_lr_auth;
GRANT personal_lunar_test_authority TO t_lr_auth;

-- PASS/FAIL label. A failed check prints FAIL then raises T0001, which stops the run (ON_ERROR_STOP).
CREATE FUNCTION t_lr.chk(lbl text, ok boolean) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
 IF ok IS TRUE THEN RAISE NOTICE 'PASS %',lbl;
 ELSE RAISE NOTICE 'FAIL %',lbl; RAISE EXCEPTION 'FAIL %',lbl USING ERRCODE='T0001'; END IF;
END $$;

-- Statement expected to fail with an exact SQLSTATE (want='none' means it must succeed). The statement runs in its own
-- sub-transaction, so a failed statement leaves nothing behind and a successful one persists. msg_like is a LIKE pattern.
CREATE FUNCTION t_lr.chk_sqlstate(lbl text, want text, stmt text, msg_like text DEFAULT '%') RETURNS void
LANGUAGE plpgsql AS $$
DECLARE got text:='none'; msg text:='';
BEGIN
 BEGIN EXECUTE stmt; EXCEPTION WHEN OTHERS THEN got:=SQLSTATE; msg:=SQLERRM; END;
 RAISE NOTICE 'SQLSTATE % got % want % message [%]',lbl,got,want,msg;
 PERFORM t_lr.chk(lbl,got=want AND msg LIKE msg_like);
END $$;

-- Role-switched sessions cannot assert inside the throwaway session, so the statement outcome is recorded and read later.
CREATE FUNCTION t_lr.probe(lbl text, stmt text) RETURNS void LANGUAGE plpgsql AS $$
DECLARE got text:='none'; msg text:='';
BEGIN
 BEGIN EXECUTE stmt; EXCEPTION WHEN OTHERS THEN got:=SQLSTATE; msg:=SQLERRM; END;
 INSERT INTO t_lr.obs(lbl,got,msg) VALUES(lbl,got,msg);
END $$;

-- expr is a scalar SQL expression; its text value is recorded.
CREATE FUNCTION t_lr.probe_val(lbl text, expr text) RETURNS void LANGUAGE plpgsql AS $$
DECLARE got text:='none'; msg text:=''; v text;
BEGIN
 BEGIN EXECUTE 'SELECT ('||expr||')::text' INTO v; EXCEPTION WHEN OTHERS THEN got:=SQLSTATE; msg:=SQLERRM; v:=NULL; END;
 INSERT INTO t_lr.obs(lbl,got,msg,val) VALUES(lbl,got,msg,v);
END $$;

-- Assert a recorded probe: outcome SQLSTATE (or 'none') and message pattern.
CREATE FUNCTION t_lr.expect(lbl text, probe_lbl text, want text, msg_like text DEFAULT '%') RETURNS void
LANGUAGE plpgsql AS $$
DECLARE o t_lr.obs;
BEGIN
 SELECT * INTO o FROM t_lr.obs WHERE obs.lbl=probe_lbl;
 IF NOT FOUND THEN RAISE EXCEPTION 'probe % was not recorded',probe_lbl USING ERRCODE='T0002'; END IF;
 RAISE NOTICE 'SQLSTATE % got % want % message [%]',lbl,o.got,want,o.msg;
 PERFORM t_lr.chk(lbl,o.got=want AND o.msg LIKE msg_like);
END $$;

-- Assert a recorded scalar probe: it succeeded and returned want_val.
CREATE FUNCTION t_lr.expect_val(lbl text, probe_lbl text, want_val text) RETURNS void LANGUAGE plpgsql AS $$
DECLARE o t_lr.obs;
BEGIN
 SELECT * INTO o FROM t_lr.obs WHERE obs.lbl=probe_lbl;
 IF NOT FOUND THEN RAISE EXCEPTION 'probe % was not recorded',probe_lbl USING ERRCODE='T0002'; END IF;
 RAISE NOTICE 'VALUE % got % (%) want %',lbl,o.val,o.got,want_val;
 PERFORM t_lr.chk(lbl,o.got='none' AND o.val IS NOT DISTINCT FROM want_val);
END $$;

CREATE FUNCTION t_lr.ist_today() RETURNS date LANGUAGE sql STABLE AS
$$ SELECT (now() AT TIME ZONE 'Asia/Kolkata')::date $$;

-- Owner authority (disabled: no gateway or worker session is involved). One row for the whole run.
CREATE FUNCTION t_lr.seed() RETURNS uuid LANGUAGE sql AS $$
 INSERT INTO beta.authority(singleton,recipient,bot,enabled,lookback)
 VALUES(true,9001,9002,false,interval '0 seconds') RETURNING epoch
$$;

CREATE FUNCTION t_lr.cur(pid uuid) RETURNS beta.proposal LANGUAGE plpgsql AS $$
DECLARE r beta.proposal;
BEGIN SELECT x.* INTO STRICT r FROM beta.proposal x WHERE x.id=pid; RETURN r; END $$;
CREATE FUNCTION t_lr.fid(nm_arg text) RETURNS uuid LANGUAGE sql AS $$ SELECT f.id FROM t_lr.fix f WHERE f.nm=nm_arg $$;
CREATE FUNCTION t_lr.prop(nm_arg text) RETURNS beta.proposal LANGUAGE sql AS $$ SELECT t_lr.cur(t_lr.fid(nm_arg)) $$;
CREATE FUNCTION t_lr.dg(tag_arg text) RETURNS text LANGUAGE sql AS $$ SELECT p.digest FROM t_lr.prof p WHERE p.tag=tag_arg $$;

-- Civil proposal through the authoritative draft path (0011 draft_v2). Registered under nm_arg.
CREATE FUNCTION t_lr.civil(nm_arg text, freq text, day_arg date, tod time, offs integer[], dur integer)
RETURNS beta.proposal LANGUAGE plpgsql AS $$
DECLARE pid uuid;
BEGIN
 pid:=beta.draft_v2(9001::bigint,nextval('t_lr.req'),'T '||nm_arg,freq,day_arg,tod,offs,dur);
 INSERT INTO t_lr.fix(nm,id) VALUES(nm_arg,pid);
 RETURN t_lr.cur(pid);
END $$;

-- Hand-placed occurrence (and optional reminder slots) for a partner schedule.
CREATE FUNCTION t_lr.put_occ(rule_id uuid, at_ts timestamptz, on_flag boolean DEFAULT true,
  slot_mins integer[] DEFAULT '{}') RETURNS bigint LANGUAGE plpgsql AS $$
DECLARE oid_new bigint;
BEGIN
 INSERT INTO beta.occurrence(rule,starts,enabled) VALUES(rule_id,at_ts,on_flag) RETURNING id INTO oid_new;
 INSERT INTO beta.slot(occurrence,minutes,due) SELECT oid_new,m,at_ts-m*interval '1 minute' FROM unnest(slot_mins) AS m;
 RETURN oid_new;
END $$;

-- Synthetic lunar profile written directly (fixture only). The published/admission paths are exercised elsewhere:
-- admission by 20_sunrise_guard.sql and the existing tests/lunar_*acceptance.sql. scope_arg is bound into
-- beta.lunar_profile_scope by the installed trigger (0017) from the artifact text. offsets are days from IST today;
-- each becomes one 'selected' forecast (margin 500 s) with a stable identity.
CREATE FUNCTION t_lr.mk_profile(tag_arg text, ordinal_arg integer, freq text, month_arg text, first_off integer,
  end_off integer, offsets integer[], scope_arg text DEFAULT 'synthetic') RETURNS text LANGUAGE plpgsql AS $$
DECLARE art text; dg text; i integer; d date; n integer:=coalesce(cardinality(offsets),0); today date:=t_lr.ist_today();
BEGIN
 art:=jsonb_build_object('version',1,'scope',scope_arg,'tag',tag_arg,'ordinal',ordinal_arg,
        'first',(today+first_off)::text,'end',(today+end_off)::text)::text;
 dg:=encode(sha256(convert_to(art,'UTF8')),'hex');
 INSERT INTO beta.lunar_profile(digest,artifact,first_day,end_day,frequency,ordinal,month,convention,intercalation,
                                repeated,birth_basis)
 VALUES(dg,art,today+first_off,today+end_off,freq,ordinal_arg,month_arg,'purnimanta','ordinary','review','explicit_rule');
 FOR i IN 1..n LOOP
   d:=today+offsets[i];
   INSERT INTO beta.lunar_forecast(profile,identity,cycle,anchor,selected_day,disposition,margin_seconds)
   VALUES(dg,jsonb_build_object('version',2,'convention','purnimanta','month','chaitra','intercalation','ordinary',
        'lunation_cycle',i,'paksha',CASE WHEN ordinal_arg<=15 THEN 'shukla' ELSE 'krishna' END,
        'tithi',(ordinal_arg-1)%15+1),i,d,d,'selected',500);
 END LOOP;
 INSERT INTO t_lr.prof(tag,digest) VALUES(tag_arg,dg);
 RETURN dg;
END $$;

-- Generic lunar rule bound to the profile's earliest forecast (fixture of ui_draft_generic_lunar / ui_draft_lunar_pair,
-- which need a gateway session). With second_tag it is the paired rule of 0015 (member 2 = that profile's earliest forecast).
CREATE FUNCTION t_lr.mk_rule(nm_arg text, tag_arg text, automatic_arg boolean, tod time, offs integer[], dur integer,
  second_tag text DEFAULT NULL) RETURNS uuid LANGUAGE plpgsql AS $$
DECLARE d1 text:=t_lr.dg(tag_arg); d2 text:=t_lr.dg(second_tag); f1 beta.lunar_forecast; f2 beta.lunar_forecast; token uuid;
BEGIN
 SELECT f.* INTO STRICT f1 FROM beta.lunar_forecast f WHERE f.profile=d1 AND f.selected_day IS NOT NULL
   ORDER BY f.selected_day LIMIT 1;
 IF second_tag IS NOT NULL THEN
   SELECT f.* INTO STRICT f2 FROM beta.lunar_forecast f WHERE f.profile=d2 AND f.selected_day IS NOT NULL
     ORDER BY f.selected_day LIMIT 1;
 END IF;
 token:=beta.draft_v2(9001::bigint,nextval('t_lr.req'),'T '||nm_arg,'once',
          least(f1.selected_day,coalesce(f2.selected_day,f1.selected_day)),tod,offs,dur);
 INSERT INTO beta.lunar_generic_rule(rule,profile,first_identity,automatic) VALUES(token,d1,f1.identity,automatic_arg);
 IF second_tag IS NOT NULL THEN
   INSERT INTO beta.lunar_rule_member(rule,position,profile,first_identity) VALUES(token,2,d2,f2.identity);
 END IF;
 INSERT INTO t_lr.fix(nm,id) VALUES(nm_arg,token);
 RETURN token;
END $$;

-- SQL text of one projector call on a registered proposal, so it can run under chk_sqlstate or in another session.
CREATE FUNCTION t_lr.proj_sql(nm_arg text, rolling boolean) RETURNS text LANGUAGE sql AS $$
 SELECT format('SELECT beta.project_generic_lunar((SELECT r FROM beta.proposal r WHERE r.id=%L::uuid),%L::boolean)',
               t_lr.fid(nm_arg),rolling)
$$;
CREATE FUNCTION t_lr.installed_sql(nm_arg text, rolling boolean) RETURNS text LANGUAGE sql AS $$
 SELECT format('SELECT beta.project_candidates((SELECT r FROM beta.proposal r WHERE r.id=%L::uuid),%L::boolean)',
               t_lr.fid(nm_arg),rolling)
$$;
CREATE FUNCTION t_lr.legacy_sql(nm_arg text, rolling boolean) RETURNS text LANGUAGE sql AS $$
 SELECT format('SELECT t_lr.legacy_project_candidates((SELECT r FROM beta.proposal r WHERE r.id=%L::uuid),%L::boolean)',
               t_lr.fid(nm_arg),rolling)
$$;

CREATE FUNCTION t_lr.occ_count(rule_id uuid) RETURNS bigint LANGUAGE sql AS
$$ SELECT count(*) FROM beta.occurrence o WHERE o.rule=rule_id $$;
CREATE FUNCTION t_lr.enabled_count(rule_id uuid) RETURNS bigint LANGUAGE sql AS
$$ SELECT count(*) FROM beta.occurrence o WHERE o.rule=rule_id AND o.enabled $$;
CREATE FUNCTION t_lr.slot_count(rule_id uuid, state_arg text DEFAULT NULL) RETURNS bigint LANGUAGE sql AS
$$ SELECT count(*) FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence
   WHERE o.rule=rule_id AND (state_arg IS NULL OR s.state=state_arg) $$;
CREATE FUNCTION t_lr.gen_count(rule_id uuid, disp text DEFAULT NULL) RETURNS bigint LANGUAGE sql AS
$$ SELECT count(*) FROM beta.lunar_generic_occurrence g WHERE g.rule=rule_id AND (disp IS NULL OR g.disposition=disp) $$;
CREATE FUNCTION t_lr.conflict_count(rule_id uuid) RETURNS bigint LANGUAGE sql AS
$$ SELECT count(*) FROM beta.projection_conflict c WHERE c.rule=rule_id $$;

-- Digest of everything one rule owns (occurrences, slots, lunar bindings, conflict markers).
CREATE FUNCTION t_lr.rule_digest(rule_id uuid) RETURNS text LANGUAGE sql AS $$
 SELECT md5(concat_ws('|',
  (SELECT coalesce(string_agg(o::text,',' ORDER BY o.id),'') FROM beta.occurrence o WHERE o.rule=rule_id),
  (SELECT coalesce(string_agg(s::text,',' ORDER BY s.id),'') FROM beta.slot s
     JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=rule_id),
  (SELECT coalesce(string_agg(g::text,',' ORDER BY g.identity::text),'') FROM beta.lunar_generic_occurrence g WHERE g.rule=rule_id),
  (SELECT coalesce(string_agg(c::text,',' ORDER BY c.starts),'') FROM beta.projection_conflict c WHERE c.rule=rule_id)))
$$;

-- Digest of every row a projector could conceivably touch. Equal before and after => nothing was written.
CREATE FUNCTION t_lr.state_digest() RETURNS text LANGUAGE sql AS $$
 SELECT md5(concat_ws('|',
  (SELECT coalesce(string_agg(o::text,',' ORDER BY o.id),'') FROM beta.occurrence o),
  (SELECT coalesce(string_agg(s::text,',' ORDER BY s.id),'') FROM beta.slot s),
  (SELECT coalesce(string_agg(c::text,',' ORDER BY c.rule,c.starts),'') FROM beta.projection_conflict c),
  (SELECT coalesce(string_agg(r::text,',' ORDER BY r.id),'') FROM beta.proposal r),
  (SELECT coalesce(string_agg(g::text,',' ORDER BY g.rule,g.identity::text),'') FROM beta.lunar_generic_occurrence g)))
$$;

-- Id-free shape of one rule's projection: start, enabled, duration, end, reminder slots, and conflict markers.
CREATE FUNCTION t_lr.shape(rule_id uuid) RETURNS jsonb LANGUAGE sql AS $$
 SELECT jsonb_build_object(
  'occurrences',(SELECT coalesce(jsonb_agg(jsonb_build_array(o.starts,o.enabled,o.duration_minutes,o.ends,
        (SELECT coalesce(jsonb_agg(jsonb_build_array(s.minutes,s.due,s.state) ORDER BY s.minutes),'[]'::jsonb)
           FROM beta.slot s WHERE s.occurrence=o.id)) ORDER BY o.starts),'[]'::jsonb)
      FROM beta.occurrence o WHERE o.rule=rule_id),
  'conflicts',(SELECT coalesce(jsonb_agg(c.starts ORDER BY c.starts),'[]'::jsonb)
      FROM beta.projection_conflict c WHERE c.rule=rule_id))
$$;

-- Independent day reference for civil rules (isodow / month+day extraction, not the (day-start)%7 or to_char of the
-- code under test). IST day grid, horizon today+400, future starts only.
CREATE FUNCTION t_lr.ref_days(freq text, sd date, tod time) RETURNS date[] LANGUAGE sql STABLE AS $$
 SELECT coalesce(array_agg(g.d ORDER BY g.d),'{}'::date[])
 FROM (SELECT t_lr.ist_today()+n AS d FROM generate_series(0,400) AS n) g
 WHERE g.d>=sd AND ((g.d+tod) AT TIME ZONE 'Asia/Kolkata')>now()
   AND CASE freq WHEN 'once' THEN g.d=sd
        WHEN 'daily' THEN true
        WHEN 'weekly' THEN extract(isodow FROM g.d)=extract(isodow FROM sd)
        WHEN 'yearly' THEN extract(month FROM g.d)=extract(month FROM sd) AND extract(day FROM g.d)=extract(day FROM sd)
        ELSE false END
$$;

CREATE FUNCTION t_lr.written_days(rule_id uuid) RETURNS date[] LANGUAGE sql AS $$
 SELECT coalesce(array_agg((o.starts AT TIME ZONE 'Asia/Kolkata')::date ORDER BY o.starts),'{}'::date[])
 FROM beta.occurrence o WHERE o.rule=rule_id AND o.enabled
$$;

-- FROZEN LEGACY ORACLES. Verbatim bodies of the pre-Stage-1 projectors, renamed only, as of commit 8e12b24:
--   database/personal/0011_duration.sql:150-166  beta.project_candidates   (superseded by e0034_shared_enumerator.sql)
--   database/personal/0011_duration.sql:241-264  beta.project_lunar         (legacy annual lunar and monthly Dashami)
-- They write through the unchanged authoritative beta.materialize_candidate (0011:130-148).
CREATE FUNCTION t_lr.legacy_project_candidates(p beta.proposal, rolling boolean) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE candidate timestamptz;
BEGIN
 FOR candidate IN
   SELECT (d::date+p.at_time) AT TIME ZONE 'Asia/Kolkata'
   FROM generate_series(greatest(p.starts,(now() AT TIME ZONE 'Asia/Kolkata')::date)::timestamp,
     ((now() AT TIME ZONE 'Asia/Kolkata')::date+400)::timestamp,interval '1 day') d
   WHERE NOT EXISTS (SELECT FROM beta.occurrence o WHERE o.rule=p.id
      AND o.starts=(d::date+p.at_time) AT TIME ZONE 'Asia/Kolkata')
     AND (d::date+p.at_time) AT TIME ZONE 'Asia/Kolkata'>now()
     AND (p.frequency='daily' OR d::date=p.starts
       OR (p.frequency='weekly' AND (d::date-p.starts)%7=0)
       OR (p.frequency='yearly' AND to_char(d,'MM-DD')=to_char(p.starts,'MM-DD')))
 LOOP
   PERFORM beta.materialize_candidate(p,candidate,rolling);
 END LOOP;
END $$;

CREATE FUNCTION t_lr.legacy_project_lunar(p beta.proposal) RETURNS void LANGUAGE plpgsql
SET search_path=pg_catalog,pg_temp AS $$
DECLARE candidate timestamptz;
BEGIN
 FOR candidate IN
 WITH days AS (
  SELECT r.day
  FROM beta.lunar_schedule l JOIN beta.lunar_reference r USING(lunar_key,month_kind)
  WHERE l.rule=p.id AND l.annual AND (r.selection='single' OR r.selection=l.repeated)
  UNION ALL
  SELECT c.day FROM beta.monthly_dashami_rule m
  JOIN beta.monthly_dashami_calendar c ON c.convention=m.convention WHERE m.rule=p.id
 ), eligible AS (
  SELECT (day+p.at_time) AT TIME ZONE 'Asia/Kolkata' AS starts FROM days
  WHERE p.state='active' AND day>p.starts
  AND day<=(now() AT TIME ZONE 'Asia/Kolkata')::date+400
 )
 SELECT DISTINCT e.starts FROM eligible e WHERE e.starts>now()
   AND NOT EXISTS(SELECT FROM beta.occurrence o WHERE o.rule=p.id AND o.starts=e.starts)
 ORDER BY e.starts
 LOOP
   PERFORM beta.materialize_candidate(p,candidate,true);
 END LOOP;
END $$;

-- One authority row for the whole run (sub-scenarios and role-switched sessions share it).
DO $$ BEGIN PERFORM t_lr.seed(); END $$;
