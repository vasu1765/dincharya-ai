-- Include: recording wrappers for the held-batch dismissal (e0035_09). Included after the prelude in every scenario of
-- run_remediation.sql. Each wrapper calls ONE real entry point and records (probe, sqlstate|none, message, value) in t_lr.obs.

-- Journal intent for a dismissal attested through the real attestor entry point (session_user personal_journal_attestor).
-- SECURITY DEFINER only to read the review and build the exact binding the gateway would attest.
CREATE FUNCTION t_u.attest_dismissal(p_op uuid, p_review uuid, p_origin bigint, p_req bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER AS $$
DECLARE rv beta.occurrence_review; txt text;
BEGIN
 SELECT * INTO STRICT rv FROM beta.occurrence_review x WHERE x.id=p_review;
 txt:=beta.occurrence_dismissal_binding_for(rv,9001,9002,p_origin,p_req)::text;
 PERFORM beta.attest_journal_intent(p_op,'occurrence_dismissal',rv.epoch,encode(sha256(convert_to(p_op::text,'UTF8')),'hex'),
   txt,encode(sha256(convert_to(txt,'UTF8')),'hex'));
END $$;

-- value: out_status|out_reason
CREATE FUNCTION t_u.dismiss(p_probe text, p_op uuid, p_actor bigint, p_bot bigint, p_review uuid, p_origin bigint,
 p_req bigint) RETURNS void LANGUAGE plpgsql AS $$
DECLARE got text:='none'; msg text:=''; v text;
BEGIN
 BEGIN
  SELECT concat_ws('|',d.out_status,d.out_reason) INTO v
  FROM beta.journal_dismiss_occurrence(p_op,p_actor,p_bot,p_review,p_origin,p_req) d;
 EXCEPTION WHEN OTHERS THEN got:=SQLSTATE; msg:=SQLERRM; v:=NULL; END;
 INSERT INTO t_lr.obs(lbl,got,msg,val) VALUES(p_probe,got,msg,v);
END $$;

-- value: review id of the reserved notice, or norow. Delivers it as message p_message (gateway session required).
CREATE FUNCTION t_u.notice(p_probe text, p_actor bigint, p_bot bigint, p_message bigint) RETURNS void LANGUAGE plpgsql AS $$
DECLARE got text:='none'; msg text:=''; v text; t uuid;
BEGIN
 BEGIN
  SELECT n.review_id::text,n.notice_ticket INTO v,t FROM beta.reserve_occurrence_review_notice(p_actor,p_bot) n;
  IF t IS NOT NULL AND NOT beta.finish_occurrence_review_notice(p_actor,p_bot,t,p_message) THEN v:='unfinished'; END IF;
  v:=coalesce(v,'norow');
 EXCEPTION WHEN OTHERS THEN got:=SQLSTATE; msg:=SQLERRM; v:=NULL; END;
 INSERT INTO t_lr.obs(lbl,got,msg,val) VALUES(p_probe,got,msg,v);
END $$;

-- value: review id|reason of the reserved dismissal prompt, or norow. Delivers it as message p_message (gateway session).
CREATE FUNCTION t_u.prompt(p_probe text, p_actor bigint, p_bot bigint, p_message bigint) RETURNS void LANGUAGE plpgsql AS $$
DECLARE got text:='none'; msg text:=''; v text; t uuid;
BEGIN
 BEGIN
  SELECT q.review_id::text||'|'||q.reason,q.prompt_ticket INTO v,t FROM beta.reserve_occurrence_dismissal_prompt(p_actor,p_bot) q;
  IF t IS NOT NULL AND NOT beta.finish_occurrence_dismissal_prompt(p_actor,p_bot,t,p_message) THEN v:='unfinished'; END IF;
  v:=coalesce(v,'norow');
 EXCEPTION WHEN OTHERS THEN got:=SQLSTATE; msg:=SQLERRM; v:=NULL; END;
 INSERT INTO t_lr.obs(lbl,got,msg,val) VALUES(p_probe,got,msg,v);
END $$;
