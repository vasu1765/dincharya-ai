-- Version-one Gregorian occurrence exceptions, with immutable source and replacement identities.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int / 10000<>17
    OR to_regprocedure('beta.gregorian_dates(jsonb,date,date,integer)') IS NULL
 THEN RAISE EXCEPTION 'e0036_00 PG17 candidate required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

ALTER TABLE beta.ui_change DROP CONSTRAINT ui_change_action_check;
ALTER TABLE beta.ui_change ADD CONSTRAINT ui_change_action_check CHECK (action IN ('cancel','replace','skip_occurrence','move_occurrence'));
ALTER TABLE beta.ui_change DROP CONSTRAINT ui_change_outcome_check;
ALTER TABLE beta.ui_change ADD CONSTRAINT ui_change_outcome_check CHECK (
 outcome IN ('cancelled','active','expired','conflict','kept','removed','replaced','occurrence_skipped','occurrence_moved'));

CREATE TABLE beta.gregorian_occurrence_edit (
 proposal uuid PRIMARY KEY REFERENCES beta.ui_change(proposal),
 original bigint NOT NULL REFERENCES beta.occurrence(id),
 source bigint NOT NULL REFERENCES beta.occurrence(id),
 source_generation integer NOT NULL CHECK (source_generation>0),
 destination timestamptz CHECK (isfinite(destination)),
 replacement bigint UNIQUE REFERENCES beta.occurrence(id),
 operation uuid UNIQUE REFERENCES beta.journal_operation(operation) DEFERRABLE INITIALLY DEFERRED,
 CHECK (replacement IS NULL OR (replacement<>source AND replacement<>original AND destination IS NOT NULL AND operation IS NOT NULL)),
 CHECK (operation IS NULL OR (replacement IS NULL)=(destination IS NULL))
);
CREATE UNIQUE INDEX gregorian_occurrence_edit_source ON beta.gregorian_occurrence_edit(source) WHERE operation IS NOT NULL;
CREATE TRIGGER journal_sync BEFORE INSERT OR UPDATE OR DELETE ON beta.gregorian_occurrence_edit
 FOR EACH STATEMENT EXECUTE FUNCTION beta.journal_force_sync();
GRANT SELECT ON beta.gregorian_occurrence_edit TO personal_backup;
REVOKE ALL ON beta.gregorian_occurrence_edit FROM PUBLIC;

CREATE FUNCTION beta.gregorian_exception_source(occurrence_arg bigint) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT EXISTS(SELECT FROM beta.gregorian_occurrence_edit x WHERE x.source=occurrence_arg AND x.operation IS NOT NULL)
$$;

CREATE FUNCTION beta.gregorian_has_exceptions(rule_arg uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT EXISTS(SELECT FROM beta.gregorian_occurrence_edit e JOIN beta.ui_change x USING(proposal)
               WHERE x.target=rule_arg AND e.operation IS NOT NULL)
$$;

CREATE FUNCTION beta.guard_gregorian_exception_occurrence() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF NEW.enabled AND NOT OLD.enabled AND beta.gregorian_exception_source(OLD.id)
 THEN RAISE EXCEPTION 'retired Gregorian occurrence cannot be enabled' USING ERRCODE='P2001'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER guard_gregorian_exception_occurrence BEFORE UPDATE OF enabled ON beta.occurrence
 FOR EACH ROW EXECUTE FUNCTION beta.guard_gregorian_exception_occurrence();

CREATE FUNCTION beta.guard_gregorian_exception_slot() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF NEW.state<>'cancelled' AND beta.gregorian_exception_source(NEW.occurrence)
 THEN RAISE EXCEPTION 'retired Gregorian reminder cannot be opened' USING ERRCODE='P2001'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER guard_gregorian_exception_slot BEFORE INSERT OR UPDATE OF state ON beta.slot
 FOR EACH ROW EXECUTE FUNCTION beta.guard_gregorian_exception_slot();

-- No second scheduled identity may occupy a nominal start, even if that row was not materialized.
CREATE FUNCTION beta.gregorian_move_status(p beta.proposal,source_id bigint,destination timestamptz,as_of timestamptz)
RETURNS text LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
DECLARE local_day date:=(destination AT TIME ZONE 'Asia/Kolkata')::date;
 local_today date:=(as_of AT TIME ZONE 'Asia/Kolkata')::date;
BEGIN
 IF destination IS NULL THEN RETURN NULL; END IF;
 IF NOT isfinite(destination) OR destination<=as_of OR local_day>local_today+400
 THEN RETURN 'outside_horizon'; END IF;
 IF local_day<(p.gregorian->>'anchor')::date OR local_day>(p.gregorian->>'until')::date
 THEN RETURN 'outside_limits'; END IF;
 IF EXISTS(SELECT FROM beta.occurrence o WHERE o.rule=p.id AND o.starts=destination)
 OR EXISTS(SELECT FROM beta.gregorian_dates(p.gregorian,local_day,local_day,1)
           WHERE (local_day+p.at_time) AT TIME ZONE 'Asia/Kolkata'=destination)
 THEN RETURN 'same_series'; END IF;
 IF EXISTS(SELECT FROM beta.plan_occurrence_starts_by_id(p,ARRAY[destination],ARRAY[source_id],as_of) c
           WHERE cardinality(c.conflict_with)>0)
 THEN RETURN 'conflict'; END IF;
 RETURN NULL;
END $$;

CREATE FUNCTION beta.ui_gregorian_occurrence_draft(actor bigint,bot_id bigint,req bigint,rule_arg uuid,
 source_day date,source_time time,destination_day date,destination_time time)
RETURNS TABLE(proposal uuid,ticket uuid,title text,revision integer,generation integer,reason text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; p beta.proposal; src beta.occurrence; root_id bigint; change record; prior record;
 selected timestamptz; destination timestamptz; as_of timestamptz:=clock_timestamp(); command text;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 IF source_day IS NULL OR NOT isfinite(source_day) OR source_time IS NULL OR source_time>='24:00'::time
    OR (destination_day IS NULL)<>(destination_time IS NULL)
    OR (destination_day IS NOT NULL AND (NOT isfinite(destination_day) OR destination_time>='24:00'::time))
 THEN RAISE EXCEPTION 'invalid occurrence selection' USING ERRCODE='22023'; END IF;
 selected:=(source_day+source_time) AT TIME ZONE 'Asia/Kolkata';
 destination:=(destination_day+destination_time) AT TIME ZONE 'Asia/Kolkata';
 command:=CASE WHEN destination IS NULL THEN 'skip_occurrence' ELSE 'move_occurrence' END;
 SELECT pr.id, pr.title, c.target, c.revision, c.action, e.source_generation, e.destination, o.starts INTO prior
 FROM beta.proposal pr JOIN beta.ui_change c ON c.proposal=pr.id
 JOIN beta.gregorian_occurrence_edit e USING(proposal) JOIN beta.occurrence o ON o.id=e.source
 WHERE pr.request_id=req AND pr.epoch=ep;
 IF FOUND THEN
   IF (prior.target,prior.action,prior.starts,prior.destination) IS DISTINCT FROM (rule_arg,command,selected,destination)
   THEN RAISE EXCEPTION 'request action mismatch'; END IF;
   RETURN QUERY SELECT prior.id,NULL::uuid,prior.title,prior.revision,prior.source_generation,NULL::text;
   RETURN;
 END IF;
 SELECT * INTO p FROM beta.proposal q WHERE q.id=rule_arg AND q.epoch=ep AND q.state='active' AND q.gregorian IS NOT NULL FOR UPDATE;
 IF NOT FOUND THEN RETURN; END IF;
 SELECT * INTO src FROM beta.occurrence o WHERE o.rule=p.id AND o.starts=selected AND o.enabled AND o.starts>as_of FOR UPDATE;
 IF NOT FOUND THEN RETURN; END IF;
 IF EXISTS(SELECT FROM beta.slot s WHERE s.occurrence=src.id AND
                                      (s.attempts<>0 OR s.state NOT IN ('pending','cancelled')))
 THEN RETURN QUERY SELECT NULL::uuid,NULL::uuid,NULL::text,NULL::integer,NULL::integer,'delivery_started'::text; RETURN; END IF;
 reason:=beta.gregorian_move_status(p,src.id,destination,as_of);
 IF reason IS NOT NULL THEN RETURN NEXT; RETURN; END IF;
 SELECT coalesce((SELECT x.original FROM beta.gregorian_occurrence_edit x WHERE x.replacement=src.id),src.id) INTO root_id;
 SELECT * INTO STRICT change FROM beta.reserve_duration_draft(actor,bot_id,req,p.title,'once',
    coalesce(destination_day,source_day),coalesce(destination_time,source_time),p.offsets,p.duration_minutes,true);
 IF change.ticket IS NULL THEN RAISE EXCEPTION 'request action mismatch'; END IF;
 INSERT INTO beta.ui_change VALUES(change.proposal,p.id,p.revision,command,NULL);
 INSERT INTO beta.gregorian_occurrence_edit(proposal,original,source,source_generation,destination)
 VALUES(change.proposal,root_id,src.id,src.generation,destination);
 RETURN QUERY SELECT change.proposal,change.ticket,p.title,p.revision,src.generation,NULL::text;
END $$;

-- Only beta.journal_decide calls this, after authenticating the exact received decision intent.
CREATE FUNCTION beta.decide_gregorian_occurrence(op uuid,actor bigint,origin bigint,ep uuid,draft beta.proposal,accept boolean)
RETURNS TABLE(status text,method text,ticket uuid,title text,day date,tod time,duration_minutes integer)
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE ch beta.ui_change; ed beta.gregorian_occurrence_edit; p beta.proposal; src beta.occurrence;
 as_of timestamptz:=clock_timestamp(); new_id bigint; edit_ticket uuid; move_status text;
BEGIN
 SELECT * INTO STRICT ch FROM beta.ui_change x WHERE x.proposal=draft.id FOR UPDATE;
 SELECT * INTO STRICT ed FROM beta.gregorian_occurrence_edit x WHERE x.proposal=draft.id FOR UPDATE;
 IF NOT EXISTS(SELECT FROM beta.ui_call c WHERE c.proposal=draft.id AND c.epoch=ep AND c.method='sendMessage'
    AND c.state='received' AND c.chat=actor AND c.message=origin)
 THEN RAISE EXCEPTION 'approval origin is not the received preview' USING ERRCODE='42501'; END IF;
 IF ch.outcome IS NOT NULL OR ed.operation IS NOT NULL OR draft.state<>'pending'
 THEN RAISE EXCEPTION 'occurrence decision already terminal' USING ERRCODE='P0002'; END IF;
 SELECT * INTO STRICT p FROM beta.proposal x WHERE x.id=ch.target FOR UPDATE;
 SELECT * INTO STRICT src FROM beta.occurrence x WHERE x.id=ed.source FOR UPDATE;
 PERFORM FROM beta.slot s WHERE s.occurrence=src.id ORDER BY s.id FOR UPDATE OF s;
 status:='expired';
 IF draft.state='pending' AND draft.expires>as_of AND p.epoch=ep AND p.revision=ch.revision AND p.state='active'
    AND p.gregorian IS NOT NULL AND src.enabled AND src.rule=p.id AND src.generation=ed.source_generation AND src.starts>as_of THEN
   IF NOT accept THEN status:='kept';
   ELSIF NOT EXISTS(SELECT FROM beta.slot s WHERE s.occurrence=src.id AND
                                      (s.attempts<>0 OR s.state NOT IN ('pending','cancelled'))) THEN
     move_status:=beta.gregorian_move_status(p,src.id,ed.destination,as_of);
     IF move_status IN ('same_series','conflict') THEN status:='conflict';
     ELSIF move_status IS NULL THEN
       UPDATE beta.occurrence SET enabled=false WHERE id=src.id;
       UPDATE beta.slot SET state='cancelled' WHERE occurrence=src.id AND state='pending';
       IF ed.destination IS NOT NULL THEN
         PERFORM beta.materialize_candidate(p,ed.destination,false);
         SELECT o.id INTO STRICT new_id FROM beta.occurrence o WHERE o.rule=p.id AND o.starts=ed.destination AND o.enabled;
       END IF;
       UPDATE beta.gregorian_occurrence_edit SET replacement=new_id,operation=op WHERE proposal=draft.id;
       UPDATE beta.proposal SET revision=revision+1 WHERE id=p.id;
       status:=CASE WHEN ed.destination IS NULL THEN 'occurrence_skipped' ELSE 'occurrence_moved' END;
     END IF;
   END IF;
 END IF;
 UPDATE beta.proposal SET state=CASE WHEN status IN ('occurrence_skipped','occurrence_moved') THEN 'cancelled' ELSE 'expired' END
 WHERE id=draft.id;
 UPDATE beta.ui_change SET outcome=status WHERE proposal=draft.id;
 INSERT INTO beta.ui_call(epoch,proposal,method) VALUES(ep,draft.id,'editMessageText')
 ON CONFLICT DO NOTHING RETURNING id INTO edit_ticket;
 RETURN QUERY SELECT status,CASE WHEN edit_ticket IS NULL THEN 'answerCallbackQuery' ELSE 'editMessageText' END,
   edit_ticket,draft.title,draft.starts,draft.at_time,draft.duration_minutes;
END $$;

-- Resume re-enables only surviving occurrence identities and their former pending slots.
CREATE OR REPLACE FUNCTION beta.apply_change(actor bigint, token uuid) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE a beta.authority; c beta.change_review; p beta.proposal;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 SELECT * INTO STRICT a FROM beta.authority FOR SHARE;
 SELECT * INTO STRICT c FROM beta.change_review WHERE id=token FOR UPDATE;
 IF actor IS DISTINCT FROM a.recipient OR a.epoch<>c.epoch THEN RAISE EXCEPTION 'invalid owner or epoch'; END IF;
 IF c.result IS NOT NULL THEN RETURN c.result; END IF;
 SELECT * INTO STRICT p FROM beta.proposal WHERE id=c.rule FOR UPDATE;
 IF c.revision<>p.revision OR c.expires<=clock_timestamp() THEN RAISE EXCEPTION 'stale change'; END IF;
 p.state:=CASE c.action WHEN 'pause' THEN 'paused' WHEN 'cancel' THEN 'cancelled' ELSE 'active' END;
 IF EXISTS(SELECT 1 FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence
           WHERE o.rule=p.id AND s.state='sending') THEN RAISE EXCEPTION 'delivery in progress'; END IF;
 UPDATE beta.occurrence SET enabled=(p.state='active') WHERE rule=p.id AND starts>now() AND (p.state<>'active' OR NOT beta.gregorian_exception_source(id));
 IF p.state='active' THEN
   UPDATE beta.slot s SET state='pending' FROM beta.occurrence o
    WHERE s.occurrence=o.id AND o.rule=p.id AND s.state='cancelled' AND s.due>now() AND o.enabled AND NOT beta.gregorian_exception_source(o.id);
   PERFORM beta.project(p);
 ELSE
   UPDATE beta.slot s SET state='cancelled' FROM beta.occurrence o
    WHERE s.occurrence=o.id AND o.rule=p.id AND s.state='pending';
 END IF;
 UPDATE beta.proposal SET state=p.state,revision=revision+1 WHERE id=p.id;
 UPDATE beta.change_review SET result=p.state WHERE id=c.id;
 RETURN p.state;
END $$;
CREATE OR REPLACE FUNCTION beta.rule_transition_snapshot(rule_arg uuid,action_arg text)
RETURNS TABLE(rule_revision integer,rule_state text,generation_digest text,conflict_digest text,conflict_count integer)
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
DECLARE p beta.proposal; now_ts timestamptz:=clock_timestamp(); missing_count integer:=0; missing_digest text;
BEGIN
 SELECT * INTO p FROM beta.proposal x WHERE x.id=rule_arg;
 IF NOT FOUND THEN RETURN; END IF;
 rule_revision:=p.revision; rule_state:=p.state;
 SELECT encode(sha256(convert_to(coalesce(string_agg(concat_ws('|',o.id,o.generation,o.enabled::text,
   (extract(epoch FROM o.starts)*1000000)::bigint),';' ORDER BY o.id),''),'UTF8')),'hex')
 INTO generation_digest FROM beta.occurrence o WHERE o.rule=p.id AND o.starts>now_ts;
 conflict_count:=0;
 conflict_digest:=encode(sha256(convert_to('','UTF8')),'hex');
 IF action_arg='resume' THEN
   SELECT count(*)::integer,encode(sha256(convert_to(coalesce(string_agg(concat_ws('|',x.mine,x.partner,x.partner_generation),
     ';' ORDER BY x.mine,x.partner),''),'UTF8')),'hex')
   INTO conflict_count,conflict_digest
   FROM (SELECT o.id AS mine,q.id AS partner,q.generation AS partner_generation
         FROM beta.occurrence o JOIN beta.occurrence q ON q.enabled AND q.id<>o.id AND q.rule<>o.rule
           AND (q.starts=o.starts OR (o.ends IS NOT NULL AND q.ends IS NOT NULL
                AND tstzrange(q.starts,q.ends,'[)') && tstzrange(o.starts,o.ends,'[)')))
         WHERE o.rule=p.id AND NOT o.enabled AND o.starts>now_ts AND NOT beta.gregorian_exception_source(o.id)) x;
   -- Resume also projects, in strict mode (civil_materialize), every future civil start that has no row yet, including a
   -- start withheld before the pause. Each such start that would meet an enabled occurrence is a conflict too, so the
   -- preview refuses instead of the apply raising 23505/23P01. The digest is unchanged when no such start exists.
   IF p.frequency IN ('once','daily','weekly','yearly','gregorian') AND p.starts IS NOT NULL AND p.at_time IS NOT NULL THEN
     SELECT count(*)::integer,encode(sha256(convert_to(coalesce(string_agg(concat_ws('|',
         (extract(epoch FROM y.starts)*1000000)::bigint,y.partner,y.partner_generation),';' ORDER BY y.starts,y.partner),''),
         'UTF8')),'hex')
     INTO missing_count,missing_digest
     FROM (SELECT e.cand_starts AS starts,q.id AS partner,q.generation AS partner_generation
           FROM beta.civil_enumerate(p,NULL,now_ts) e
           CROSS JOIN LATERAL unnest(e.conflict_with) AS w(partner_id)
           JOIN beta.occurrence q ON q.id=w.partner_id) y;
     IF missing_count>0 THEN
       conflict_count:=conflict_count+missing_count;
       conflict_digest:=encode(sha256(convert_to(conflict_digest||'|missing|'||missing_digest,'UTF8')),'hex');
     END IF;
   END IF;
 END IF;
 RETURN NEXT;
END $$;



-- Existing series replacement requires a fresh rule when it would discard an exception.
CREATE OR REPLACE FUNCTION beta.modification_unsupported(source_rule uuid,new_rule uuid,new_epoch uuid) RETURNS text
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT CASE WHEN s.id IS NULL THEN 'unknown_source' WHEN s.id=new_rule THEN 'self_reference'
   WHEN s.epoch IS DISTINCT FROM new_epoch THEN 'epoch'
   WHEN beta.rule_is_lunar(s.id) THEN 'lunar_unsupported'
   WHEN beta.gregorian_has_exceptions(s.id) THEN 'occurrence_exceptions' END
 FROM (SELECT 1) one LEFT JOIN beta.proposal s ON s.id=source_rule
$$;

CREATE OR REPLACE FUNCTION beta.ui_change_draft_v2(actor bigint,bot_id bigint,req bigint,target_id uuid,op text,
 title_arg text,freq text,day date,tod time,offs integer[], expected integer, duration integer) RETURNS TABLE(proposal uuid,ticket uuid,label text)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE target beta.proposal; p uuid; t uuid; ep uuid; binding beta.ui_change;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO target FROM beta.proposal WHERE id=target_id AND epoch=ep AND state='active' FOR UPDATE;
 IF NOT FOUND OR op IS NULL OR op NOT IN ('cancel','replace') THEN RETURN; END IF;
 IF target.revision IS DISTINCT FROM expected OR (op='replace' AND EXISTS(
    SELECT FROM beta.lunar_schedule WHERE rule=target_id UNION ALL
    SELECT FROM beta.monthly_dashami_rule WHERE rule=target_id)) THEN RETURN; END IF;
 IF op='replace' AND (beta.gregorian_has_exceptions(target.id) OR
    (duration IS NULL AND target.duration_minutes IS NOT NULL)) THEN RETURN; END IF;
 IF op='cancel' THEN
   duration:=CASE WHEN target.gregorian IS NULL THEN target.duration_minutes END;
   title_arg:=target.title; freq:=CASE WHEN target.gregorian IS NOT NULL THEN 'once' ELSE target.frequency END; day:=target.starts; tod:=target.at_time; offs:=target.offsets;
 END IF;
 SELECT d.proposal,d.ticket INTO STRICT p,t FROM beta.reserve_duration_draft(actor,bot_id,req,title_arg,freq,day,tod,offs,duration,true) d;
 IF t IS NOT NULL THEN
   INSERT INTO beta.ui_change VALUES(p,target.id,target.revision,op,NULL);
 ELSE
   SELECT * INTO STRICT binding FROM beta.ui_change WHERE ui_change.proposal=p AND ui_change.target=target_id AND action=op AND revision=expected;
 END IF;
 RETURN QUERY SELECT p,t,target.title;
END $$;

CREATE OR REPLACE FUNCTION beta.ui_gregorian_replace(actor bigint,bot_id bigint,req bigint,target_arg uuid,expected integer,
 title_arg text,day date,tod time,offs integer[],duration integer,spec jsonb)
RETURNS TABLE(proposal uuid,ticket uuid,label text) LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE target beta.proposal; ep uuid; draft record;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO target FROM beta.proposal x WHERE x.id=target_arg AND x.epoch=ep AND x.state='active' AND x.revision=expected FOR UPDATE;
 IF NOT FOUND OR beta.rule_is_lunar(target_arg) OR beta.gregorian_has_exceptions(target_arg) OR (duration IS NULL AND target.duration_minutes IS NOT NULL) THEN RETURN; END IF;
 SELECT * INTO STRICT draft FROM beta.reserve_gregorian(actor,bot_id,req,title_arg,day,tod,offs,duration,spec,true);
 IF draft.ticket IS NOT NULL THEN
   INSERT INTO beta.ui_change VALUES(draft.proposal,target.id,target.revision,'replace',NULL);
 ELSIF NOT EXISTS(SELECT FROM beta.ui_change c WHERE c.proposal=draft.proposal AND c.target=target.id
                      AND c.revision=expected AND c.action='replace') THEN RAISE EXCEPTION 'request action mismatch'; END IF;
 RETURN QUERY SELECT draft.proposal,draft.ticket,target.title;
END $$;


-- Preserve the journal operation and exact callback origin on occurrence decisions.
CREATE OR REPLACE FUNCTION beta.journal_decide(op uuid,actor bigint,bot_id bigint,p uuid,origin bigint,accept boolean)
RETURNS TABLE(status text,method text,ticket uuid,title text,day date,tod time,duration_minutes integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE response record; oid uuid; ep uuid; r beta.proposal; o beta.override_offer; t uuid;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 IF current_setting('transaction_isolation')<>'read committed'
 THEN RAISE EXCEPTION 'journal decision requires READ COMMITTED' USING ERRCODE='25000'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 oid:=beta.override_offer_for_intent(op);
 IF oid IS NOT NULL THEN
   IF NOT EXISTS(SELECT FROM beta.override_offer WHERE id=oid AND proposal=p)
   THEN RAISE EXCEPTION 'override proposal mismatch' USING ERRCODE='42501'; END IF;
   IF accept IS NOT TRUE THEN RAISE EXCEPTION 'override intent requires accept' USING ERRCODE='42501'; END IF;
   RETURN QUERY SELECT * FROM beta.journal_decide_override(op,actor,bot_id,oid,origin);
   RETURN;
 END IF;
 PERFORM beta.require_journal_intent(op,'approval_consumption',beta.journal_approval_binding(actor,bot_id,p,origin,accept));
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO r FROM beta.proposal x WHERE x.id=p AND x.epoch=ep FOR UPDATE;
 SELECT * INTO o FROM beta.override_offer x WHERE x.proposal=p AND x.state='offered' FOR UPDATE;
 IF FOUND AND accept IS TRUE THEN
   -- DRIFT WITHHOLD: an ordinary accept never decides a proposal that carries an open conflict disclosure. The callback origin must
   -- still be the received preview message (the check ui_decide_v2 makes on the decided path; repeated, not weakened).
   IF NOT EXISTS(SELECT FROM beta.ui_call c WHERE c.proposal=p AND c.method='sendMessage' AND c.state='received'
        AND c.chat=actor AND c.message=origin)
   THEN RAISE EXCEPTION 'approval origin is not the received preview' USING ERRCODE='42501'; END IF;
   UPDATE beta.override_offer SET state='stale' WHERE id=o.id;
   UPDATE beta.proposal SET state='expired' WHERE id=p AND state='pending';
   INSERT INTO beta.journal_operation VALUES(op,'withheld');
   INSERT INTO beta.ui_call(epoch,proposal,method) VALUES(ep,p,'editMessageText') ON CONFLICT DO NOTHING RETURNING id INTO t;
   RETURN QUERY SELECT 'expired'::text,CASE WHEN t IS NULL THEN 'answerCallbackQuery' ELSE 'editMessageText' END,
     t,r.title,r.starts,r.at_time,r.duration_minutes;
   RETURN;
 END IF;
 IF EXISTS(SELECT FROM beta.gregorian_occurrence_edit e WHERE e.proposal=p) THEN
   SELECT * INTO STRICT response FROM beta.decide_gregorian_occurrence(op,actor,origin,ep,r,accept);
 ELSE
   SELECT * INTO STRICT response FROM beta.ui_decide_v2(actor,bot_id,p,origin,accept);
 END IF;
 IF o.id IS NOT NULL THEN UPDATE beta.override_offer SET state='cancelled' WHERE id=o.id AND state='offered'; END IF;
 INSERT INTO beta.journal_operation VALUES(op,response.status);
 RETURN QUERY SELECT response.status,response.method,response.ticket,response.title,response.day,response.tod,response.duration_minutes;
END $$;

-- Reject restored success without exact source, replacement, decision and received-preview evidence.
CREATE FUNCTION e0035_restore.gregorian_exception_violations(arch name)
RETURNS TABLE(kind text,reason text,occurrence_a bigint,occurrence_b bigint,offer uuid)
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
DECLARE statement text;
BEGIN
 IF NOT e0034_restore.has_rel(arch,'gregorian_occurrence_edit') THEN
   RETURN QUERY EXECUTE format($q$SELECT 'gregorian_exception'::text,'evidence_missing'::text,NULL::bigint,NULL::bigint,
     NULL::uuid FROM %I.ui_change c WHERE c.action IN ('skip_occurrence','move_occurrence') LIMIT 1$q$,arch);
   RETURN;
 END IF;
 statement:=$q$
 SELECT 'gregorian_exception'::text,'missing_edit'::text,NULL::bigint,NULL::bigint,c.proposal
 FROM @S@.ui_change c LEFT JOIN @S@.gregorian_occurrence_edit e USING(proposal)
 WHERE c.action IN ('skip_occurrence','move_occurrence') AND e.proposal IS NULL
 UNION ALL
 SELECT 'gregorian_exception'::text,'decision_or_identity_changed'::text,e.source,e.replacement,e.proposal
 FROM @S@.gregorian_occurrence_edit e
 LEFT JOIN @S@.ui_change c USING(proposal)
 LEFT JOIN @S@.proposal p ON p.id=c.target
 LEFT JOIN @S@.proposal draft ON draft.id=e.proposal
 LEFT JOIN @S@.occurrence original ON original.id=e.original
 LEFT JOIN @S@.occurrence source ON source.id=e.source
 LEFT JOIN @S@.occurrence replacement ON replacement.id=e.replacement
 LEFT JOIN @S@.gregorian_occurrence_edit parent ON parent.replacement=e.source
 LEFT JOIN @S@.journal_intent j ON j.operation=e.operation
 LEFT JOIN @S@.journal_operation m ON m.operation=e.operation
 LEFT JOIN @S@.ui_call preview ON preview.proposal=e.proposal AND preview.method='sendMessage'
 WHERE c.proposal IS NULL OR c.action NOT IN ('skip_occurrence','move_occurrence')
   OR p.gregorian IS NULL OR original.rule IS DISTINCT FROM c.target OR source.rule IS DISTINCT FROM c.target
   OR e.original IS DISTINCT FROM coalesce(parent.original,source.id)
   OR (c.action='move_occurrence')<>(e.destination IS NOT NULL)
   OR (e.operation IS NOT NULL)<>coalesce(c.outcome IN ('occurrence_skipped','occurrence_moved'),false)
   OR (e.operation IS NOT NULL AND (
     draft.state IS DISTINCT FROM 'cancelled' OR source.enabled IS DISTINCT FROM false
     OR source.generation IS DISTINCT FROM e.source_generation
     OR c.outcome IS DISTINCT FROM CASE WHEN e.destination IS NULL THEN 'occurrence_skipped' ELSE 'occurrence_moved' END
     OR m.outcome IS DISTINCT FROM c.outcome OR j.event IS DISTINCT FROM 'approval_consumption'
     OR j.epoch IS DISTINCT FROM draft.epoch OR preview.epoch IS DISTINCT FROM draft.epoch
     OR preview.state IS DISTINCT FROM 'received'
     OR NOT coalesce(j.binding_text IS JSON OBJECT,false)
     OR (CASE WHEN j.binding_text IS JSON OBJECT THEN j.binding_text::jsonb END)->'object'
         IS DISTINCT FROM jsonb_build_object('proposal_id',draft.id,'revision',draft.revision,'decision','accept')
     OR (CASE WHEN j.binding_text IS JSON OBJECT THEN j.binding_text::jsonb END)->'evidence'
         IS DISTINCT FROM jsonb_build_object('request_id',draft.request_id,'receipt_sha256',encode(sha256(
           convert_to(concat_ws(':','preview-v1',preview.id,preview.chat,preview.message),'UTF8')),'hex'))
     OR (e.destination IS NOT NULL AND (replacement.rule IS DISTINCT FROM c.target OR replacement.starts IS DISTINCT FROM e.destination))
     OR EXISTS(SELECT FROM @S@.slot s WHERE s.occurrence=e.source AND (s.state<>'cancelled' OR s.attempts<>0))
   ))$q$;
 RETURN QUERY EXECUTE replace(statement,'@S@',quote_ident(arch));
END $$;

CREATE OR REPLACE FUNCTION e0034_restore.violations(arch name)
RETURNS TABLE(kind text,reason text,occurrence_a bigint,occurrence_b bigint,offer uuid)
LANGUAGE plpgsql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 RETURN QUERY SELECT s.kind,s.reason,s.occurrence_a,s.occurrence_b,s.offer FROM e0034_restore.violations_stage1(arch) s;
 RETURN QUERY SELECT t.kind,t.reason,t.occurrence_a,t.occurrence_b,t.offer FROM e0035_restore.occurrence_violations(arch) t;
 RETURN QUERY SELECT u.kind,u.reason,u.occurrence_a,u.occurrence_b,u.offer FROM e0035_restore.dismissal_violations(arch) u;
 RETURN QUERY SELECT g.kind,g.reason,g.occurrence_a,g.occurrence_b,g.offer FROM e0035_restore.gregorian_exception_violations(arch) g;
END $$;

REVOKE ALL ON FUNCTION e0035_restore.gregorian_exception_violations(name) FROM PUBLIC;
REVOKE ALL ON FUNCTION beta.gregorian_exception_source(bigint),beta.gregorian_has_exceptions(uuid),
 beta.guard_gregorian_exception_occurrence(),beta.guard_gregorian_exception_slot(),
 beta.gregorian_move_status(beta.proposal,bigint,timestamptz,timestamptz),
 beta.decide_gregorian_occurrence(uuid,bigint,bigint,uuid,beta.proposal,boolean),
 beta.ui_gregorian_occurrence_draft(bigint,bigint,bigint,uuid,date,time,date,time) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.ui_gregorian_occurrence_draft(bigint,bigint,bigint,uuid,date,time,date,time) TO personal_gateway;
REVOKE EXECUTE ON FUNCTION beta.ui_decide(bigint,bigint,uuid,bigint,boolean),
 beta.ui_decide_v2(bigint,bigint,uuid,bigint,boolean) FROM PUBLIC,personal_gateway;
COMMIT;
