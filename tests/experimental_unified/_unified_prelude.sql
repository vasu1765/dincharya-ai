-- EXPERIMENTAL / NOT EXECUTED. Shared prelude of the unified native decision, recovery, transition and gateway groups.
-- Included with \ir at the start of EVERY scenario transaction (each scenario is BEGIN ... ROLLBACK). Emits no label.
-- Requires: fresh disposable PG17 dincharya_personal_candidate, Stage 1 and e0035_00..07 applied, a superuser session.
-- Synthetic data only. Fixtures use the same writers as run_review_inbox.sql (t_lr helpers, project_candidates,
-- project_generic_lunar). The ONLY direct fixture inserts are the rule's preview call row (beta.ui_call, the row
-- reserve_duration_draft writes) and occurrence rows for partner schedules (t_lr.put_occ). Every assertion is made through the
-- real entry point named in the migration. Gateway calls run in a gateway session (SET SESSION AUTHORIZATION personal_gateway
-- after beta.acquire()); wrappers t_u.* only call the real function and record its outcome (SQLSTATE or result) in t_lr.obs.
\set ON_ERROR_STOP on
\pset tuples_only on
\pset format unaligned
\pset footer off
DO $gate$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR NOT (SELECT rolsuper FROM pg_roles WHERE rolname=session_user)
    OR EXISTS(SELECT FROM beta.authority) OR EXISTS(SELECT FROM beta.proposal)
    OR to_regprocedure('beta.journal_decide_occurrence(uuid,bigint,bigint,uuid,bigint,text,bigint)') IS NULL
    OR to_regprocedure('beta.apply_rule_transition(bigint,bigint,uuid,text,bigint,integer,text,text)') IS NULL
    OR to_regprocedure('beta.occurrence_offer_disclosure(bigint,bigint,uuid)') IS NULL
    OR to_regprocedure('e0035_restore.occurrence_violations(name)') IS NULL
 THEN RAISE EXCEPTION 'empty disposable unified candidate required'; END IF;
END $gate$;
\ir ../experimental_stage1/lunar_regression/sql/00_helpers.sql
UPDATE beta.authority SET enabled=true;
\set gw 'SET SESSION AUTHORIZATION personal_gateway;'
\set at 'SET SESSION AUTHORIZATION personal_journal_attestor;'
\set su 'RESET SESSION AUTHORIZATION;'

CREATE SCHEMA t_u;
GRANT USAGE ON SCHEMA t_u TO PUBLIC;
ALTER DEFAULT PRIVILEGES IN SCHEMA t_u GRANT ALL ON TABLES TO PUBLIC;

-- Fixture: weekly civil rule (09:30, 30 minutes) with ONE withheld conflict at its first start (partner 09:40) and a preview call.
-- Returns the occurrence review id. Same construction as run_review_inbox.sql.
CREATE FUNCTION t_u.mk_civil_review(tag text, off integer) RETURNS uuid LANGUAGE plpgsql AS $$
DECLARE d date:=t_lr.ist_today()+off; r beta.proposal; pt beta.proposal; blocked timestamptz; rv uuid;
BEGIN
 r:=t_lr.civil(tag,'weekly',d,time '09:30',ARRAY[0],30);
 UPDATE beta.proposal SET state='active' WHERE id=r.id;
 r:=t_lr.cur(r.id);
 pt:=t_lr.civil(tag||'-partner','once',d,time '09:40',ARRAY[0],30);
 blocked:=(d+time '09:30') AT TIME ZONE 'Asia/Kolkata';
 PERFORM t_lr.put_occ(pt.id,blocked+interval '10 minutes',true,ARRAY[0]);
 INSERT INTO beta.ui_call(epoch,proposal,method) VALUES(r.epoch,r.id,'sendMessage');
 PERFORM beta.project_candidates(r,true);
 SELECT x.id INTO STRICT rv FROM beta.occurrence_review x WHERE x.rule=r.id AND x.conflict_start=blocked;
 RETURN rv;
END $$;

-- Fixture: one more partner occurrence on the rule's first day (a changed conflict set). 30 minutes at tod.
CREATE FUNCTION t_u.add_partner(tag text, nm text, tod time) RETURNS bigint LANGUAGE plpgsql AS $$
DECLARE d date; pt beta.proposal;
BEGIN
 SELECT x.starts INTO STRICT d FROM beta.proposal x WHERE x.id=t_lr.fid(tag);
 pt:=t_lr.civil(nm,'once',d,tod,ARRAY[0],30);
 RETURN t_lr.put_occ(pt.id,(d+tod) AT TIME ZONE 'Asia/Kolkata',true,ARRAY[0]);
END $$;

-- Fixture: automatic qualified paired lunar rule (members 11 and 26, 15:30) whose batch is withheld by a partner on day+181.
CREATE FUNCTION t_u.mk_paired_review(tag text) RETURNS uuid LANGUAGE plpgsql AS $$
DECLARE d date:=t_lr.ist_today(); rid uuid; pt beta.proposal; rv uuid;
BEGIN
 PERFORM t_lr.mk_profile(tag||'-a',11,'monthly',NULL,1,420,ARRAY[180,210],'qualified');
 PERFORM t_lr.mk_profile(tag||'-b',26,'monthly',NULL,1,420,ARRAY[181,211],'qualified');
 rid:=t_lr.mk_rule(tag,tag||'-a',true,time '15:30',ARRAY[10],NULL,tag||'-b');
 UPDATE beta.proposal SET state='active' WHERE id=rid;
 pt:=t_lr.civil(tag||'-partner','once',d+181,time '15:30',ARRAY[0],NULL);
 PERFORM t_lr.put_occ(pt.id,((d+181)+time '15:30') AT TIME ZONE 'Asia/Kolkata',true,ARRAY[0]);
 INSERT INTO beta.ui_call(epoch,proposal,method) SELECT x.epoch,x.id,'sendMessage' FROM beta.proposal x WHERE x.id=rid;
 PERFORM beta.project_generic_lunar(t_lr.cur(rid),true);
 SELECT x.id INTO STRICT rv FROM beta.occurrence_review x WHERE x.rule=rid;
 RETURN rv;
END $$;

-- Fixture: automatic qualified generic (single) lunar rule at 11:00 whose first start (day+40) is withheld by a partner.
CREATE FUNCTION t_u.mk_generic_review(tag text) RETURNS uuid LANGUAGE plpgsql AS $$
DECLARE d date:=t_lr.ist_today(); rid uuid; pt beta.proposal; rv uuid;
BEGIN
 PERFORM t_lr.mk_profile(tag||'-p',12,'monthly',NULL,1,420,ARRAY[40,70],'qualified');
 rid:=t_lr.mk_rule(tag,tag||'-p',true,time '11:00',ARRAY[0],NULL);
 UPDATE beta.proposal SET state='active' WHERE id=rid;
 pt:=t_lr.civil(tag||'-partner','once',d+40,time '11:00',ARRAY[0],NULL);
 PERFORM t_lr.put_occ(pt.id,((d+40)+time '11:00') AT TIME ZONE 'Asia/Kolkata',true,ARRAY[0]);
 INSERT INTO beta.ui_call(epoch,proposal,method) SELECT x.epoch,x.id,'sendMessage' FROM beta.proposal x WHERE x.id=rid;
 PERFORM beta.project_generic_lunar(t_lr.cur(rid),true);
 SELECT x.id INTO STRICT rv FROM beta.occurrence_review x WHERE x.rule=rid;
 RETURN rv;
END $$;

-- Fixture: active weekly civil rule with projected future occurrences (no conflicts), offsets {15}, 30 minutes.
CREATE FUNCTION t_u.mk_active_rule(tag text, off integer, tod time) RETURNS uuid LANGUAGE plpgsql AS $$
DECLARE r beta.proposal;
BEGIN
 r:=t_lr.civil(tag,'weekly',t_lr.ist_today()+off,tod,ARRAY[15],30);
 UPDATE beta.proposal SET state='active' WHERE id=r.id;
 PERFORM beta.project_candidates(t_lr.cur(r.id),true);
 RETURN r.id;
END $$;

-- Journal intent attested through the real attestor entry point (session_user must be personal_journal_attestor; this wrapper is
-- SECURITY DEFINER only to read the offer and build the exact binding the gateway would attest). bad_receipt corrupts the
-- receipt evidence for the receipt-mismatch scenario.
CREATE FUNCTION t_u.attest(p_op uuid, p_offer uuid, p_decision text, p_req bigint, bad_receipt boolean DEFAULT false)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE o beta.occurrence_offer; b jsonb; txt text;
BEGIN
 SELECT * INTO STRICT o FROM beta.occurrence_offer x WHERE x.id=p_offer;
 b:=beta.occurrence_binding_for(o,p_decision,p_req);
 IF bad_receipt THEN b:=jsonb_set(b,'{evidence,receipt_sha256}',to_jsonb(repeat('f',64))); END IF;
 txt:=b::text;
 PERFORM beta.attest_journal_intent(p_op,'occurrence_review',o.epoch,encode(sha256(convert_to(p_op::text,'UTF8')),'hex'),
   txt,encode(sha256(convert_to(txt,'UTF8')),'hex'));
END $$;

-- Recording wrappers. Each calls ONE real entry point, catches its SQLSTATE and stores (probe, sqlstate|none, message, value).
CREATE FUNCTION t_u.reserve(p_probe text, p_actor bigint, p_bot bigint, p_review uuid) RETURNS void LANGUAGE plpgsql AS $$
DECLARE got text:='none'; msg text:=''; v text;
BEGIN
 BEGIN
  SELECT r.out_offer::text INTO v FROM beta.reserve_occurrence_offer(p_actor,p_bot,p_review) r;
  v:=coalesce(v,'norow');
 EXCEPTION WHEN OTHERS THEN got:=SQLSTATE; msg:=SQLERRM; v:=NULL; END;
 INSERT INTO t_lr.obs(lbl,got,msg,val) VALUES(p_probe,got,msg,v);
END $$;

CREATE FUNCTION t_u.finish(p_probe text, p_actor bigint, p_bot bigint, p_offer uuid, p_origin bigint) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE got text:='none'; msg text:=''; v text;
BEGIN
 BEGIN v:=beta.finish_occurrence_offer(p_actor,p_bot,p_offer,p_origin)::text;
 EXCEPTION WHEN OTHERS THEN got:=SQLSTATE; msg:=SQLERRM; v:=NULL; END;
 INSERT INTO t_lr.obs(lbl,got,msg,val) VALUES(p_probe,got,msg,v);
END $$;

CREATE FUNCTION t_u.binding(p_probe text, p_actor bigint, p_bot bigint, p_offer uuid, p_origin bigint, p_decision text,
 p_req bigint) RETURNS void LANGUAGE plpgsql AS $$
DECLARE got text:='none'; msg text:=''; v text;
BEGIN
 BEGIN v:=beta.journal_occurrence_binding(p_actor,p_bot,p_offer,p_origin,p_decision,p_req)::text;
 EXCEPTION WHEN OTHERS THEN got:=SQLSTATE; msg:=SQLERRM; v:=NULL; END;
 INSERT INTO t_lr.obs(lbl,got,msg,val) VALUES(p_probe,got,msg,v);
END $$;

-- value: status|applied|reason ('-' when no reason)
CREATE FUNCTION t_u.decide(p_probe text, p_op uuid, p_actor bigint, p_bot bigint, p_offer uuid, p_origin bigint,
 p_decision text, p_req bigint) RETURNS void LANGUAGE plpgsql AS $$
DECLARE got text:='none'; msg text:=''; v text;
BEGIN
 BEGIN
  SELECT concat_ws('|',d.status,d.applied,coalesce(d.reason,'-')) INTO v
  FROM beta.journal_decide_occurrence(p_op,p_actor,p_bot,p_offer,p_origin,p_decision,p_req) d;
 EXCEPTION WHEN OTHERS THEN got:=SQLSTATE; msg:=SQLERRM; v:=NULL; END;
 INSERT INTO t_lr.obs(lbl,got,msg,val) VALUES(p_probe,got,msg,v);
END $$;

-- value: status|applied|reason, or norow
CREATE FUNCTION t_u.replay(p_probe text, p_actor bigint, p_bot bigint, p_offer uuid, p_origin bigint, p_decision text,
 p_req bigint) RETURNS void LANGUAGE plpgsql AS $$
DECLARE got text:='none'; msg text:=''; v text;
BEGIN
 BEGIN
  SELECT concat_ws('|',d.status,d.applied,coalesce(d.reason,'-')) INTO v
  FROM beta.journal_replay_occurrence(p_actor,p_bot,p_offer,p_origin,p_decision,p_req) d;
  v:=coalesce(v,'norow');
 EXCEPTION WHEN OTHERS THEN got:=SQLSTATE; msg:=SQLERRM; v:=NULL; END;
 INSERT INTO t_lr.obs(lbl,got,msg,val) VALUES(p_probe,got,msg,v);
END $$;

-- value: out_status, or norow
CREATE FUNCTION t_u.recover(p_probe text, p_op uuid, p_actor bigint, p_bot bigint) RETURNS void LANGUAGE plpgsql AS $$
DECLARE got text:='none'; msg text:=''; v text;
BEGIN
 BEGIN
  SELECT r.out_status INTO v FROM beta.recover_occurrence_intent(p_op,p_actor,p_bot) r;
  v:=coalesce(v,'norow');
 EXCEPTION WHEN OTHERS THEN got:=SQLSTATE; msg:=SQLERRM; v:=NULL; END;
 INSERT INTO t_lr.obs(lbl,got,msg,val) VALUES(p_probe,got,msg,v);
END $$;

CREATE FUNCTION t_u.supersede(p_probe text, p_actor bigint, p_bot bigint, p_review uuid) RETURNS void LANGUAGE plpgsql AS $$
DECLARE got text:='none'; msg text:=''; v text;
BEGIN
 BEGIN v:=beta.supersede_occurrence_skip(p_actor,p_bot,p_review)::text;
 EXCEPTION WHEN OTHERS THEN got:=SQLSTATE; msg:=SQLERRM; v:=NULL; END;
 INSERT INTO t_lr.obs(lbl,got,msg,val) VALUES(p_probe,got,msg,v);
END $$;

-- value: out_state|out_pairs, or norow
CREATE FUNCTION t_u.status(p_probe text, p_actor bigint, p_bot bigint, p_review uuid) RETURNS void LANGUAGE plpgsql AS $$
DECLARE got text:='none'; msg text:=''; v text;
BEGIN
 BEGIN
  SELECT concat_ws('|',s.out_state,s.out_pairs) INTO v FROM beta.occurrence_review_status(p_actor,p_bot,p_review) s;
  v:=coalesce(v,'norow');
 EXCEPTION WHEN OTHERS THEN got:=SQLSTATE; msg:=SQLERRM; v:=NULL; END;
 INSERT INTO t_lr.obs(lbl,got,msg,val) VALUES(p_probe,got,msg,v);
END $$;

-- value: row count|existing_id:proposed_offsets;...  (count 0 -> "0|-")
CREATE FUNCTION t_u.disclosure(p_probe text, p_actor bigint, p_bot bigint, p_offer uuid) RETURNS void LANGUAGE plpgsql AS $$
DECLARE got text:='none'; msg text:=''; v text;
BEGIN
 BEGIN
  SELECT count(*)::text||'|'||coalesce(string_agg(d.existing_id||':'||array_to_string(d.proposed_offsets,','),';'),'-') INTO v
  FROM beta.occurrence_offer_disclosure(p_actor,p_bot,p_offer) d;
 EXCEPTION WHEN OTHERS THEN got:=SQLSTATE; msg:=SQLERRM; v:=NULL; END;
 INSERT INTO t_lr.obs(lbl,got,msg,val) VALUES(p_probe,got,msg,v);
END $$;

-- value: out_status|out_reason|out_conflict_count
CREATE FUNCTION t_u.preview_tr(p_probe text, p_actor bigint, p_bot bigint, p_rule uuid, p_action text) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE got text:='none'; msg text:=''; v text;
BEGIN
 BEGIN
  SELECT concat_ws('|',s.out_status,coalesce(s.out_reason,'-'),coalesce(s.out_conflict_count,0)) INTO v
  FROM beta.preview_rule_transition(p_actor,p_bot,p_rule,p_action) s;
  v:=coalesce(v,'norow');
 EXCEPTION WHEN OTHERS THEN got:=SQLSTATE; msg:=SQLERRM; v:=NULL; END;
 INSERT INTO t_lr.obs(lbl,got,msg,val) VALUES(p_probe,got,msg,v);
END $$;

-- value: out_status|out_reason|out_state
CREATE FUNCTION t_u.apply_tr(p_probe text, p_actor bigint, p_bot bigint, p_rule uuid, p_action text, p_req bigint,
 p_rev integer, p_gen text, p_conf text) RETURNS void LANGUAGE plpgsql AS $$
DECLARE got text:='none'; msg text:=''; v text;
BEGIN
 BEGIN
  SELECT concat_ws('|',s.out_status,coalesce(s.out_reason,'-'),s.out_state) INTO v
  FROM beta.apply_rule_transition(p_actor,p_bot,p_rule,p_action,p_req,p_rev,p_gen,p_conf) s;
 EXCEPTION WHEN OTHERS THEN got:=SQLSTATE; msg:=SQLERRM; v:=NULL; END;
 INSERT INTO t_lr.obs(lbl,got,msg,val) VALUES(p_probe,got,msg,v);
END $$;

-- value: out_state, or norow
CREATE FUNCTION t_u.replay_tr(p_probe text, p_actor bigint, p_bot bigint, p_rule uuid, p_action text, p_req bigint) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE got text:='none'; msg text:=''; v text;
BEGIN
 BEGIN
  SELECT s.out_state INTO v FROM beta.rule_transition_replay(p_actor,p_bot,p_rule,p_action,p_req) s;
  v:=coalesce(v,'norow');
 EXCEPTION WHEN OTHERS THEN got:=SQLSTATE; msg:=SQLERRM; v:=NULL; END;
 INSERT INTO t_lr.obs(lbl,got,msg,val) VALUES(p_probe,got,msg,v);
END $$;
