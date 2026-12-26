-- Include (after _unified_prelude.sql): fixtures and recording wrappers of the modification journey (run_modification_journey.sql).
-- Emits no label. The wrappers call ONE real gateway or attestor entry point each, catch its SQLSTATE and store
-- (probe, sqlstate|none, message, value) in t_lr.obs, like the wrappers of the prelude. The gateway session owner is actor 9001, bot 9002.

-- Fixture: active civil 'once' source rule WITHOUT a duration (so the ten-argument beta.ui_change_draft can replace it), with its one
-- projected future occurrence and reminder slot (offsets {0}). Same writers as t_u.mk_active_rule.
CREATE FUNCTION t_u.mk_source(tag text, off integer, tod time) RETURNS uuid LANGUAGE plpgsql AS $$
DECLARE r beta.proposal;
BEGIN
 r:=t_lr.civil(tag,'once',t_lr.ist_today()+off,tod,ARRAY[0],NULL);
 UPDATE beta.proposal SET state='active' WHERE id=r.id;
 PERFORM beta.project_candidates(t_lr.cur(r.id),true);
 RETURN r.id;
END $$;

-- value: proposal|ticket, or norow
CREATE FUNCTION t_u.draft_change(p_probe text, p_req bigint, p_target uuid, p_op text, p_title text, p_freq text, p_day date,
 p_tod time, p_offs integer[]) RETURNS void LANGUAGE plpgsql AS $$
DECLARE got text:='none'; msg text:=''; v text;
BEGIN
 BEGIN
  SELECT d.proposal::text||'|'||coalesce(d.ticket::text,'-') INTO v
  FROM beta.ui_change_draft(9001,9002,p_req,p_target,p_op,p_title,p_freq,p_day,p_tod,p_offs) d;
  v:=coalesce(v,'norow');
 EXCEPTION WHEN OTHERS THEN got:=SQLSTATE; msg:=SQLERRM; v:=NULL; END;
 INSERT INTO t_lr.obs(lbl,got,msg,val) VALUES(p_probe,got,msg,v);
END $$;

-- The expected-revision sibling (the only one that can carry a duration or a stale expectation). value: proposal|ticket, or norow
CREATE FUNCTION t_u.draft_change_rev(p_probe text, p_req bigint, p_target uuid, p_expected integer, p_op text, p_title text,
 p_freq text, p_day date, p_tod time, p_offs integer[], p_dur integer) RETURNS void LANGUAGE plpgsql AS $$
DECLARE got text:='none'; msg text:=''; v text;
BEGIN
 BEGIN
  SELECT d.proposal::text||'|'||coalesce(d.ticket::text,'-') INTO v
  FROM beta.ui_change_revision_v2(9001,9002,p_req,p_target,p_expected,p_op,p_title,p_freq,p_day,p_tod,p_offs,p_dur) d;
  v:=coalesce(v,'norow');
 EXCEPTION WHEN OTHERS THEN got:=SQLSTATE; msg:=SQLERRM; v:=NULL; END;
 INSERT INTO t_lr.obs(lbl,got,msg,val) VALUES(p_probe,got,msg,v);
END $$;

-- Preview acknowledgement. value: true|false
CREATE FUNCTION t_u.finish_preview(p_probe text, p_ticket uuid, p_msg bigint) RETURNS void LANGUAGE plpgsql AS $$
DECLARE got text:='none'; msg text:=''; v text;
BEGIN
 BEGIN v:=beta.ui_finish(9001,9002,p_ticket,true,p_msg)::text;
 EXCEPTION WHEN OTHERS THEN got:=SQLSTATE; msg:=SQLERRM; v:=NULL; END;
 INSERT INTO t_lr.obs(lbl,got,msg,val) VALUES(p_probe,got,msg,v);
END $$;

-- Override offer for a pending replacement. value: offer|pairs, or norow (no conflict, plain confirmation applies)
CREATE FUNCTION t_u.ovr_offer(p_probe text, p_prop uuid) RETURNS void LANGUAGE plpgsql AS $$
DECLARE got text:='none'; msg text:=''; v text;
BEGIN
 BEGIN
  SELECT f.out_offer::text||'|'||f.out_pairs INTO v FROM beta.offer_override(9001,9002,p_prop) f;
  v:=coalesce(v,'norow');
 EXCEPTION WHEN OTHERS THEN got:=SQLSTATE; msg:=SQLERRM; v:=NULL; END;
 INSERT INTO t_lr.obs(lbl,got,msg,val) VALUES(p_probe,got,msg,v);
END $$;

-- The gateway decision entry point of the approval journal (routes an override intent to the override path). value: status
CREATE FUNCTION t_u.jdecide(p_probe text, p_op uuid, p_prop uuid, p_origin bigint, p_accept boolean) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE got text:='none'; msg text:=''; v text;
BEGIN
 BEGIN
  SELECT d.status INTO v FROM beta.journal_decide(p_op,9001,9002,p_prop,p_origin,p_accept) d;
  v:=coalesce(v,'norow');
 EXCEPTION WHEN OTHERS THEN got:=SQLSTATE; msg:=SQLERRM; v:=NULL; END;
 INSERT INTO t_lr.obs(lbl,got,msg,val) VALUES(p_probe,got,msg,v);
END $$;

-- Attest a binding text the gateway computed (session_user must be personal_journal_attestor). SECURITY DEFINER only to read the
-- authority epoch; the real attestor entry point does the write.
CREATE FUNCTION t_u.attest_raw(p_op uuid, p_kind text, p_binding text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER AS $$
BEGIN
 PERFORM beta.attest_journal_intent(p_op,p_kind,(SELECT a.epoch FROM beta.authority a),
   encode(sha256(convert_to(p_op::text,'UTF8')),'hex'),p_binding,encode(sha256(convert_to(p_binding,'UTF8')),'hex'));
END $$;
