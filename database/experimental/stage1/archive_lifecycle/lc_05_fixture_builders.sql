-- EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE. Synthetic fixture builders for the archive lifecycle harness.
-- Included by lc_10_seed_base.sql and lc_11_seed_bad.sql, which DROP SCHEMA lc_fix before returning, so no fixture object can
-- enter a dump (lc_20_source_checks.sql asserts that). Superuser session on a disposable source only. Synthetic data only.
--
-- TRUSTED-ADMINISTRATOR BOUNDARY. lc_fix.mk_chain writes archive evidence directly (journal_intent, journal_operation,
-- override_offer, override_pair, stamped occurrence) as a superuser with the override guard trigger disabled. It builds the
-- SAME shapes the real functions build, with the formulas of e0034_restore (pair_canon, pair_set_digest_of, offer_digest,
-- override_receipt) and with a deliberate defect when `fault` is set. A superuser can write anything; this fixture is how the
-- harness manufactures archives that an accidental or unauthorized-role mistake could have produced. The primary valid overlap
-- of the base source is NOT built here: it goes through the real gateway entry points (lc_10_seed_base.sql).
-- request_digest and plan_digest of a built chain are synthetic constants (the validator never recomputes them; only the real
-- chain proves the DB-side enumerator formulas).
--
-- Faults (mk_chain.fault): NULL valid | unconsumed (offer never consumed, no intent, no marker) | gen (partner enabling
-- generation advanced after authorization) | marker (no journal_operation marker) | intent (journal intent receipt does not
-- equal the receipt of this offer).
\set ON_ERROR_STOP on
CREATE SCHEMA lc_fix;

CREATE FUNCTION lc_fix.ts(day_off integer, tod time) RETURNS timestamptz LANGUAGE sql STABLE AS $f$
 SELECT (((now() AT TIME ZONE 'Asia/Kolkata')::date + day_off) + tod) AT TIME ZONE 'Asia/Kolkata' $f$;

-- An ACTIVE civil 'once' proposal (a stored rule), no occurrence.
CREATE FUNCTION lc_fix.mk_rule(req bigint, day_off integer, tod time, dur integer, ttl text) RETURNS uuid
LANGUAGE plpgsql AS $f$
DECLARE pid uuid;
BEGIN
 INSERT INTO beta.proposal(request_id,epoch,expires,title,frequency,starts,at_time,offsets,state,duration_minutes)
 VALUES(req,(SELECT a.epoch FROM beta.authority a),now()+interval '1 day',ttl,'once',
        (now() AT TIME ZONE 'Asia/Kolkata')::date+day_off,tod,ARRAY[0],'active',dur) RETURNING id INTO pid;
 RETURN pid;
END $f$;

-- Rule plus ONE enabled unstamped occurrence (partner). Requires the guard to be enabled or disabled; no overlap exists.
CREATE FUNCTION lc_fix.mk_partner(req bigint, day_off integer, tod time, dur integer, ttl text) RETURNS uuid
LANGUAGE plpgsql AS $f$
DECLARE pid uuid;
BEGIN
 pid:=lc_fix.mk_rule(req,day_off,tod,dur,ttl);
 INSERT INTO beta.occurrence(rule,starts) VALUES(pid,lc_fix.ts(day_off,tod));
 RETURN pid;
END $f$;

-- One authorized (or deliberately defective) overlap: partner occurrence + new stamped occurrence + the full evidence chain.
-- Requires: beta.occurrence trigger zz_override_guard DISABLED (the caller disables and re-enables it).
-- Request ids used: req and req+1. Preview message id used: 9000000+req+1.
CREATE FUNCTION lc_fix.mk_chain(tag text, day_off integer, partner_tod time, new_tod time, dur integer, fault text, req bigint)
RETURNS void LANGUAGE plpgsql AS $f$
DECLARE ep uuid; pr uuid; nr uuid; po beta.occurrence; new_id bigint; new_gen integer; call uuid;
 f uuid:=gen_random_uuid(); op uuid:=gen_random_uuid(); tsn timestamptz:=lc_fix.ts(day_off,new_tod); tsne timestamptz;
 tsha text; canon text; psd text; rq text; pl text; dg text; rcpt text; bind jsonb; msg bigint:=9000001+req;
 consumed boolean:=fault IS DISTINCT FROM 'unconsumed';
BEGIN
 IF fault IS NOT NULL AND fault NOT IN ('unconsumed','gen','marker','intent','no_grant','stamp_mismatch','digest_mismatch') THEN
  RAISE EXCEPTION 'unknown fixture fault %',fault USING ERRCODE='22023'; END IF;
 IF EXISTS(SELECT FROM pg_trigger t WHERE t.tgrelid='beta.occurrence'::regclass AND t.tgname='zz_override_guard' AND t.tgenabled<>'D') THEN
  RAISE EXCEPTION 'mk_chain requires the override guard to be disabled by the caller' USING ERRCODE='55000'; END IF;
 SELECT a.epoch INTO STRICT ep FROM beta.authority a;
 pr:=lc_fix.mk_rule(req,day_off,partner_tod,dur,'LC partner '||tag);
 INSERT INTO beta.occurrence(rule,starts) VALUES(pr,lc_fix.ts(day_off,partner_tod)) RETURNING * INTO po;
 nr:=lc_fix.mk_rule(req+1,day_off,new_tod,dur,'LC new '||tag);
 INSERT INTO beta.ui_call(epoch,proposal,method,state,chat,message) VALUES(ep,nr,'sendMessage','received',101,msg)
  RETURNING id INTO call;
 tsne:=tsn+dur*interval '1 minute';
 tsha:=encode(sha256(convert_to('LC partner '||tag,'UTF8')),'hex');
 canon:=e0034_restore.pair_canon(1,nr,tsn,tsne,dur,ARRAY[0],po.id,po.generation,pr,1,tsha,po.starts,po.ends,dur,ARRAY[0]);
 psd:=e0034_restore.pair_set_digest_of(ARRAY[canon]);
 rq:=encode(sha256(convert_to('lc-request:'||tag,'UTF8')),'hex');
 pl:=encode(sha256(convert_to('lc-plan:'||tag,'UTF8')),'hex');
 dg:=CASE WHEN fault='digest_mismatch' THEN repeat('0',64) ELSE e0034_restore.offer_digest(rq,pl,psd) END;
 rcpt:=e0034_restore.override_receipt(call,101,msg,f,CASE WHEN fault='intent' THEN repeat('0',64) ELSE dg END);
 bind:=jsonb_build_object('object',jsonb_build_object('proposal_id',nr,'revision',1,'decision','accept'),
   'evidence',jsonb_build_object('request_id',req+1,'receipt_sha256',rcpt));
 IF consumed THEN
  INSERT INTO beta.journal_intent(operation,event,epoch,intent_sha256,binding_text,object_sha256)
  VALUES(op,'approval_consumption',ep,encode(sha256(convert_to(op::text,'UTF8')),'hex'),bind::text,
         encode(sha256(convert_to(bind::text,'UTF8')),'hex'));
 END IF;
 INSERT INTO beta.override_offer(id,epoch,proposal,proposal_revision,preview_call,request_digest,plan_digest,pair_set_digest,
   digest,pair_count,expires,state,operation,consumed_xid)
 VALUES(f,ep,nr,1,call,rq,pl,psd,dg,1,now()+interval '1 day',CASE WHEN consumed THEN 'consumed' ELSE 'offered' END,
   CASE WHEN consumed THEN op END,CASE WHEN consumed THEN pg_current_xact_id() END);
 INSERT INTO beta.occurrence(rule,starts,override_offer) VALUES(nr,tsn,CASE WHEN fault='stamp_mismatch' THEN
   (SELECT g.id FROM beta.override_offer g JOIN beta.proposal p ON p.id=g.proposal WHERE p.title='LC new bf-unconsumed')
   ELSE f END) RETURNING id,generation INTO new_id,new_gen;
 IF fault IS DISTINCT FROM 'no_grant' THEN
 INSERT INTO beta.override_pair(offer,ord,new_rule,new_starts,new_ends,new_duration_minutes,new_offsets,partner_occurrence,
   partner_generation,partner_rule,partner_revision,partner_title_sha,partner_starts,partner_ends,partner_duration_minutes,
   partner_offsets,new_occurrence,new_generation)
 VALUES(f,1,nr,tsn,tsne,dur,ARRAY[0],po.id,po.generation,pr,1,tsha,po.starts,po.ends,dur,ARRAY[0],new_id,new_gen);
 END IF;
 IF consumed AND fault IS DISTINCT FROM 'marker' THEN
  INSERT INTO beta.journal_operation(operation,outcome) VALUES(op,'active');
 END IF;
 IF fault='gen' THEN
  UPDATE beta.occurrence SET generation=generation+1 WHERE id=po.id;
 END IF;
END $f$;
