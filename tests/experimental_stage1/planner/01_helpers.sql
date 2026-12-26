-- EXPERIMENTAL / NOT EXECUTED. Helpers for the planner/materializer equivalence tests.
-- Included by 00_run_all.sql inside one transaction that always ends in ROLLBACK. Synthetic data only.
-- Requires: fresh PG17 candidate, migrations 0001..0033, then database/experimental/stage1/planner/e0034_shared_enumerator.sql.
-- Run as a superuser or the database owner (the SIM scenario drops constraints; it is rolled back).

CREATE SCHEMA t_planner;
CREATE SEQUENCE t_planner.req START 7000000;

-- PASS/FAIL label. A failed check prints FAIL then raises T0001, which stops the run (ON_ERROR_STOP).
CREATE FUNCTION t_planner.chk(label text, ok boolean) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
 IF ok IS TRUE THEN RAISE NOTICE 'PASS %',label;
 ELSE RAISE NOTICE 'FAIL %',label; RAISE EXCEPTION 'FAIL %',label USING ERRCODE='T0001'; END IF;
END $$;

-- Expected rejection with an explicit SQLSTATE. The statement runs in its own sub-transaction, so its writes
-- are rolled back when it fails. Success where a rejection was expected is a FAIL.
CREATE FUNCTION t_planner.chk_sqlstate(label text, stmt text, want text) RETURNS void LANGUAGE plpgsql AS $$
DECLARE got text:='none';
BEGIN
 BEGIN EXECUTE stmt; EXCEPTION WHEN OTHERS THEN got:=SQLSTATE; END;
 RAISE NOTICE 'SQLSTATE % got % want %',label,got,want;
 PERFORM t_planner.chk(label,got=want);
END $$;

-- Same, for the one case whose attribution depends on constraint check order (both constraints fire).
CREATE FUNCTION t_planner.chk_sqlstate_in(label text, stmt text, wants text[]) RETURNS void LANGUAGE plpgsql AS $$
DECLARE got text:='none';
BEGIN
 BEGIN EXECUTE stmt; EXCEPTION WHEN OTHERS THEN got:=SQLSTATE; END;
 RAISE NOTICE 'SQLSTATE % got % want one of %',label,got,wants;
 PERFORM t_planner.chk(label,got=ANY(wants));
END $$;

CREATE FUNCTION t_planner.ist_today() RETURNS date LANGUAGE sql STABLE AS
$$ SELECT (now() AT TIME ZONE 'Asia/Kolkata')::date $$;

-- Owner authority (disabled: no gateway/worker session is involved) and its epoch.
CREATE FUNCTION t_planner.seed() RETURNS uuid LANGUAGE sql AS $$
 INSERT INTO beta.authority(singleton,recipient,bot,enabled,lookback)
 VALUES(true,9001,9002,false,interval '0 seconds') RETURNING epoch
$$;

CREATE FUNCTION t_planner.cur(pid uuid) RETURNS beta.proposal LANGUAGE plpgsql AS $$
DECLARE r beta.proposal;
BEGIN SELECT x.* INTO STRICT r FROM beta.proposal x WHERE x.id=pid; RETURN r; END $$;

-- Draft through the real authoritative draft path (0011 draft_v2): validates owner and offsets.
CREATE FUNCTION t_planner.new_prop(freq text, day_arg date, tod time, offs integer[], dur integer)
RETURNS beta.proposal LANGUAGE plpgsql AS $$
DECLARE pid uuid;
BEGIN
 pid:=beta.draft_v2(9001::bigint,nextval('t_planner.req'),'T',freq,day_arg,tod,offs,dur);
 RETURN t_planner.cur(pid);
END $$;

-- Direct fixture insert for shapes the owner path refuses (duplicate offsets, other epoch, active state).
CREATE FUNCTION t_planner.raw_prop(freq text, day_arg date, tod time, offs integer[], dur integer,
  state_arg text DEFAULT 'pending', epoch_arg uuid DEFAULT NULL) RETURNS beta.proposal LANGUAGE plpgsql AS $$
DECLARE pid uuid;
BEGIN
 INSERT INTO beta.proposal(request_id,epoch,expires,title,frequency,starts,at_time,offsets,duration_minutes,state)
 VALUES(nextval('t_planner.req'),coalesce(epoch_arg,(SELECT a.epoch FROM beta.authority a)),
        now()+interval '15 minutes','T',freq,day_arg,tod,offs,dur,state_arg) RETURNING id INTO pid;
 RETURN t_planner.cur(pid);
END $$;

-- Hand-placed occurrence (and optional reminder slots) for a partner schedule.
CREATE FUNCTION t_planner.put_occ(rule_id uuid, at_ts timestamptz, on_flag boolean DEFAULT true,
  slot_mins integer[] DEFAULT '{}') RETURNS bigint LANGUAGE plpgsql AS $$
DECLARE oid_new bigint;
BEGIN
 INSERT INTO beta.occurrence(rule,starts,enabled) VALUES(rule_id,at_ts,on_flag) RETURNING id INTO oid_new;
 INSERT INTO beta.slot(occurrence,minutes,due)
 SELECT oid_new,m,at_ts-m*interval '1 minute' FROM unnest(slot_mins) AS m;
 RETURN oid_new;
END $$;

CREATE FUNCTION t_planner.activate(pid uuid) RETURNS text LANGUAGE sql AS
$$ SELECT beta.decide(9001::bigint,pid,true) $$;

-- The two authoritative calls ui_decide makes before decide (0012:269-270): review_change then apply_change.
CREATE FUNCTION t_planner.cancel_flow(target_id uuid) RETURNS text LANGUAGE plpgsql AS $$
DECLARE token uuid;
BEGIN
 token:=beta.review_change(9001::bigint,nextval('t_planner.req'),target_id,'cancel');
 RETURN beta.apply_change(9001::bigint,token);
END $$;

-- Digest of every row the enumerator could conceivably touch. Equal before and after => read-only.
CREATE FUNCTION t_planner.state_digest() RETURNS text LANGUAGE sql AS $$
 SELECT md5(concat_ws('|',
  (SELECT coalesce(string_agg(o::text,',' ORDER BY o.id),'') FROM beta.occurrence o),
  (SELECT coalesce(string_agg(s::text,',' ORDER BY s.id),'') FROM beta.slot s),
  (SELECT coalesce(string_agg(c::text,',' ORDER BY c.rule,c.starts),'') FROM beta.projection_conflict c),
  (SELECT coalesce(string_agg(r::text,',' ORDER BY r.id),'') FROM beta.proposal r),
  (SELECT coalesce(string_agg(w::text,',' ORDER BY w.id),'') FROM beta.change_review w)))
$$;

-- Digest of one schedule's occurrences and slots (partner / original schedule unchanged checks).
CREATE FUNCTION t_planner.rule_digest(rule_id uuid) RETURNS text LANGUAGE sql AS $$
 SELECT md5(concat_ws('|',
  (SELECT coalesce(string_agg(o::text,',' ORDER BY o.id),'') FROM beta.occurrence o WHERE o.rule=rule_id),
  (SELECT coalesce(string_agg(s::text,',' ORDER BY s.id),'') FROM beta.slot s
    JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=rule_id)))
$$;

CREATE FUNCTION t_planner.occ_count(rule_id uuid) RETURNS bigint LANGUAGE sql AS
$$ SELECT count(*) FROM beta.occurrence o WHERE o.rule=rule_id $$;
CREATE FUNCTION t_planner.slot_count(rule_id uuid) RETURNS bigint LANGUAGE sql AS
$$ SELECT count(*) FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=rule_id $$;

CREATE FUNCTION t_planner.nth_start(pid uuid, replaced uuid, n integer) RETURNS timestamptz LANGUAGE sql AS
$$ SELECT e.cand_starts FROM beta.civil_enumerate(t_planner.cur(pid),replaced) e WHERE e.cand_ord=n $$;

CREATE FUNCTION t_planner.mat_sql(pid uuid, rolling boolean, replaced uuid) RETURNS text LANGUAGE sql AS $$
 SELECT format('SELECT beta.civil_materialize((SELECT r FROM beta.proposal r WHERE r.id=%L::uuid),%L::boolean,%L::uuid)',
               pid,rolling,replaced)
$$;

-- Normalized candidate tuples as the PLANNER shows them: start, end, bound minutes, future-only due times.
-- include_conflicts=false keeps only candidates the database will accept.
CREATE FUNCTION t_planner.plan_json(pid uuid, replaced uuid, include_conflicts boolean DEFAULT false)
RETURNS jsonb LANGUAGE sql AS $$
 SELECT coalesce(jsonb_agg(jsonb_build_array(e.cand_starts,e.cand_ends,to_jsonb(e.slot_minutes),to_jsonb(e.slot_due))
                           ORDER BY e.cand_ord),'[]'::jsonb)
 FROM beta.civil_enumerate(t_planner.cur(pid),replaced,now()) e
 WHERE include_conflicts OR e.conflict_kind IS NULL
$$;

-- The same tuples as the MATERIALIZER wrote them (rows created after hwm, read back from the real tables).
CREATE FUNCTION t_planner.written_json(rule_id uuid, hwm bigint) RETURNS jsonb LANGUAGE sql AS $$
 SELECT coalesce(jsonb_agg(jsonb_build_array(o.starts,o.ends,
   (SELECT coalesce(jsonb_agg(s.minutes ORDER BY s.minutes),'[]'::jsonb) FROM beta.slot s WHERE s.occurrence=o.id),
   (SELECT coalesce(jsonb_agg(s.due ORDER BY s.minutes),'[]'::jsonb) FROM beta.slot s WHERE s.occurrence=o.id))
   ORDER BY o.starts),'[]'::jsonb)
 FROM beta.occurrence o WHERE o.rule=rule_id AND o.id>hwm AND o.enabled
$$;

CREATE FUNCTION t_planner.max_occ() RETURNS bigint LANGUAGE sql AS
$$ SELECT coalesce(max(o.id),0) FROM beta.occurrence o $$;

-- Independent reference for the recurrence rules, written differently from the SQL under test
-- (isodow / month+day extraction instead of (day-start)%7 and to_char). IST day grid, horizon today+400.
CREATE FUNCTION t_planner.ref_days(freq text, sd date, tod time) RETURNS date[] LANGUAGE sql STABLE AS $$
 SELECT coalesce(array_agg(g.d ORDER BY g.d),'{}'::date[])
 FROM (SELECT t_planner.ist_today()+n AS d FROM generate_series(0,400) AS n) g
 WHERE g.d>=sd AND ((g.d+tod) AT TIME ZONE 'Asia/Kolkata')>now()
   AND CASE freq WHEN 'once' THEN g.d=sd
        WHEN 'daily' THEN true
        WHEN 'weekly' THEN extract(isodow FROM g.d)=extract(isodow FROM sd)
        WHEN 'yearly' THEN extract(month FROM g.d)=extract(month FROM sd) AND extract(day FROM g.d)=extract(day FROM sd)
        ELSE false END
$$;

CREATE FUNCTION t_planner.planner_days(pid uuid, replaced uuid DEFAULT NULL, as_of_arg timestamptz DEFAULT now())
RETURNS date[] LANGUAGE sql AS $$
 SELECT coalesce(array_agg(e.cand_day ORDER BY e.cand_ord),'{}'::date[])
 FROM beta.civil_enumerate(t_planner.cur(pid),replaced,as_of_arg) e
$$;

CREATE FUNCTION t_planner.written_days(rule_id uuid, hwm bigint) RETURNS date[] LANGUAGE sql AS $$
 SELECT coalesce(array_agg((o.starts AT TIME ZONE 'Asia/Kolkata')::date ORDER BY o.starts),'{}'::date[])
 FROM beta.occurrence o WHERE o.rule=rule_id AND o.id>hwm AND o.enabled
$$;

-- Core comparison: call the shared planner, call the shared materializer, read back what was written.
-- Emits <prefix>-enumerator-read-only, -planner-candidate-count (if expect_n), -materializer-completes,
-- -planner-equals-materializer.
CREATE FUNCTION t_planner.compare(prefix text, pid uuid, rolling boolean, replaced uuid, expect_n integer)
RETURNS jsonb LANGUAGE plpgsql AS $$
DECLARE hwm bigint; plan jsonb; written jsonb; d0 text; d1 text; got text:='none';
BEGIN
 hwm:=t_planner.max_occ();
 d0:=t_planner.state_digest();
 plan:=t_planner.plan_json(pid,replaced);
 d1:=t_planner.state_digest();
 PERFORM t_planner.chk(prefix||'-enumerator-read-only',d0=d1);
 IF expect_n IS NOT NULL THEN
   PERFORM t_planner.chk(prefix||'-planner-candidate-count',jsonb_array_length(plan)=expect_n);
 END IF;
 BEGIN
   PERFORM beta.civil_materialize(t_planner.cur(pid),rolling,replaced);
 EXCEPTION WHEN OTHERS THEN got:=SQLSTATE;
 END;
 PERFORM t_planner.chk(prefix||'-materializer-completes',got='none');
 written:=t_planner.written_json(pid,hwm);
 PERFORM t_planner.chk(prefix||'-planner-equals-materializer',plan=written);
 RETURN plan;
END $$;

-- Same, but the write goes through the REAL owner path beta.decide -> beta.project -> project_candidates.
-- pre_plan is what the planner showed BEFORE the decision.
CREATE FUNCTION t_planner.decide_and_compare(prefix text, pid uuid, pre_plan jsonb) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE hwm bigint; status text; written jsonb;
BEGIN
 hwm:=t_planner.max_occ();
 status:=beta.decide(9001::bigint,pid,true);
 PERFORM t_planner.chk(prefix||'-real-decide-path-activates',status='active');
 written:=t_planner.written_json(pid,hwm);
 PERFORM t_planner.chk(prefix||'-planner-equals-real-decide-write',pre_plan=written);
END $$;

-- One recurrence kind end to end. via_decide: write through beta.decide (needs a future first day);
-- otherwise through civil_materialize (rolling or strict).
CREATE FUNCTION t_planner.check_recurrence(prefix text, freq text, sd date, tod time, offs integer[], dur integer,
  via_decide boolean, rolling boolean) RETURNS void LANGUAGE plpgsql AS $$
DECLARE p beta.proposal; ref date[]; hwm bigint; plan jsonb; today date:=t_planner.ist_today();
BEGIN
 p:=t_planner.new_prop(freq,sd,tod,offs,dur);
 ref:=t_planner.ref_days(freq,sd,tod);
 PERFORM t_planner.chk(prefix||'-planner-days-equal-independent-reference',t_planner.planner_days(p.id)=ref);
 PERFORM t_planner.chk(prefix||'-planner-within-horizon',
   NOT EXISTS(SELECT 1 FROM unnest(t_planner.planner_days(p.id)) d WHERE d<today OR d>today+400));
 hwm:=t_planner.max_occ();
 IF via_decide THEN
   plan:=t_planner.plan_json(p.id,NULL);
   PERFORM t_planner.chk(prefix||'-planner-candidate-count',jsonb_array_length(plan)=cardinality(ref));
   PERFORM t_planner.decide_and_compare(prefix,p.id,plan);
 ELSE
   plan:=t_planner.compare(prefix,p.id,rolling,NULL,cardinality(ref));
 END IF;
 PERFORM t_planner.chk(prefix||'-written-days-equal-independent-reference',t_planner.written_days(p.id,hwm)=ref);
 PERFORM t_planner.chk(prefix||'-second-run-has-no-candidates',
   NOT EXISTS(SELECT 1 FROM beta.civil_enumerate(t_planner.cur(p.id)) e));
 PERFORM t_planner.chk(prefix||'-no-slot-due-in-the-past',
   NOT EXISTS(SELECT 1 FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence
              WHERE o.rule=p.id AND s.due<=now()));
 PERFORM t_planner.chk(prefix||'-slot-ids-real-and-bound-offsets',
   (SELECT count(*) FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=p.id)
     =(SELECT count(*) FROM beta.occurrence o CROSS JOIN LATERAL unnest(p.offsets) AS u(m)
       WHERE o.rule=p.id AND o.starts-u.m*interval '1 minute'>now())
   AND NOT EXISTS(SELECT 1 FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence
                  WHERE o.rule=p.id AND (s.minutes<>ALL(p.offsets)
                        OR s.due<>o.starts-s.minutes*interval '1 minute' OR s.state<>'pending')));
END $$;
