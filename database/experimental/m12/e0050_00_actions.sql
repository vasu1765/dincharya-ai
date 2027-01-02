-- M12 over Milestone 11: changes from the app on the phone, and one date put back. Contract: docs/engineering/m12/WRITES.md.
-- The service hands in a request and reads its result. Only the bot, with its lock and its journal, carries it out.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR to_regprocedure('beta.reader_scope()') IS NULL
 THEN RAISE EXCEPTION 'e0049 PG17 candidate required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

-- Requests and messages need a number. Telegram's have at most 52 bits; the app's begin at 2^62 and never leave the laptop.
-- The clock is part of them, so a database restored from a backup does not give one out again.
CREATE TABLE beta.app_number (singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton), last bigint NOT NULL);
CREATE FUNCTION beta.of_app(number bigint) RETURNS boolean LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT coalesce(number>=4611686018427387904,false)
$$;
CREATE FUNCTION beta.origin_of(number bigint) RETURNS text LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT CASE WHEN number>=4611686018427387904 THEN 'android' ELSE 'telegram' END
$$;
-- A reply, preview or edit that went to the app and not to Telegram.
CREATE FUNCTION beta.app_call(c beta.ui_call) RETURNS boolean LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT beta.of_app(coalesce(c.reply_update,(SELECT p.request_id FROM beta.proposal p WHERE p.id=c.proposal)))
$$;
CREATE FUNCTION beta.app_number(actor bigint,bot_id bigint) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE n bigint;
BEGIN
 PERFORM beta.ui_owner(actor,bot_id);
 INSERT INTO beta.app_number AS x(last) VALUES(4611686018427387904+(extract(epoch FROM clock_timestamp())*1000000)::bigint)
 ON CONFLICT(singleton) DO UPDATE SET last=greatest(x.last+1,excluded.last) RETURNING last INTO n;
 RETURN n;
END $$;

-- One row for each tap on the phone.
CREATE TABLE beta.app_action (
 id uuid PRIMARY KEY,
 epoch uuid NOT NULL,
 kind text NOT NULL CHECK(kind ~ '^[a-z]+(\.[a-z]+)?$' AND length(kind)<=40),
 body jsonb NOT NULL CHECK(jsonb_typeof(body)='object' AND octet_length(body::text)<=32768),
 submitted timestamptz NOT NULL DEFAULT clock_timestamp(),
 expires timestamptz NOT NULL,
 state text NOT NULL DEFAULT 'queued' CHECK(state IN ('queued','running','done','refused')),
 attempts integer NOT NULL DEFAULT 0,
 again timestamptz,
 number bigint UNIQUE CHECK(number IS NULL OR beta.of_app(number)),
 finished timestamptz,
 result jsonb,
 refusal jsonb,
 CHECK((state='done')=(result IS NOT NULL)), CHECK((state='refused')=(refusal IS NOT NULL)),
 CHECK((state IN ('done','refused'))=(finished IS NOT NULL))
);
CREATE INDEX app_action_open ON beta.app_action(submitted) WHERE state IN ('queued','running');

-- What the owner saw: the exact text that was sent, its digest, and the number under which the existing functions know it.
CREATE TABLE beta.app_card (
 id uuid PRIMARY KEY,
 epoch uuid NOT NULL,
 action uuid NOT NULL,
 revision integer NOT NULL CHECK(revision>=0),
 shown text NOT NULL,
 digest text NOT NULL CHECK(digest=encode(sha256(convert_to(shown,'UTF8')),'hex')),
 number bigint NOT NULL CHECK(beta.of_app(number)),
 button jsonb NOT NULL,
 proposal uuid,
 target uuid,
 settings_revision bigint,
 expires timestamptz NOT NULL,
 closed text CHECK(closed IN ('saved','declined','expired','changed','superseded')),
 result jsonb
);
CREATE INDEX app_card_action ON beta.app_card(action);

CREATE TABLE beta.telegram_state (singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
 state text NOT NULL CHECK(state IN ('ok','away','refused')), code integer, since timestamptz NOT NULL DEFAULT clock_timestamp());
CREATE TRIGGER journal_sync BEFORE INSERT OR UPDATE OR DELETE ON beta.telegram_state FOR EACH STATEMENT EXECUTE FUNCTION beta.journal_force_sync();
REVOKE ALL ON beta.telegram_state FROM PUBLIC;
GRANT SELECT ON beta.telegram_state TO personal_backup;
CREATE TRIGGER journal_sync BEFORE INSERT OR UPDATE OR DELETE ON beta.app_number FOR EACH STATEMENT EXECUTE FUNCTION beta.journal_force_sync();
CREATE TRIGGER journal_sync BEFORE INSERT OR UPDATE OR DELETE ON beta.app_action FOR EACH STATEMENT EXECUTE FUNCTION beta.journal_force_sync();
CREATE TRIGGER journal_sync BEFORE INSERT OR UPDATE OR DELETE ON beta.app_card FOR EACH STATEMENT EXECUTE FUNCTION beta.journal_force_sync();
REVOKE ALL ON beta.app_number,beta.app_action,beta.app_card FROM PUBLIC;
GRANT SELECT ON beta.app_number,beta.app_action,beta.app_card TO personal_backup;

-- The one write of the service. `off`: the bot does not run, so nothing is stored; a parked database stays as it is.
CREATE FUNCTION beta.app_submit(actor bigint,bot_id bigint,action_arg uuid,kind_arg text,body_arg jsonb,seconds integer) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid:=beta.ui_owner(actor,bot_id); old beta.app_action;
BEGIN
 IF NOT beta.reading() THEN RAISE EXCEPTION 'the service hands in' USING ERRCODE='42501'; END IF;
 IF action_arg IS NULL OR seconds IS NULL OR seconds NOT BETWEEN 1 AND 2592000 THEN RAISE EXCEPTION 'invalid action' USING ERRCODE='22023'; END IF;
 SELECT * INTO old FROM beta.app_action x WHERE x.id=action_arg;
 IF NOT FOUND THEN
   IF NOT EXISTS(SELECT FROM pg_locks WHERE locktype='advisory' AND database=(SELECT oid FROM pg_database WHERE datname=current_database())
                 AND granted AND classid=943821 AND objsubid=2 AND objid=1) THEN RETURN 'off'; END IF;
   INSERT INTO beta.app_action(id,epoch,kind,body,expires) VALUES(action_arg,ep,kind_arg,body_arg,clock_timestamp()+seconds*interval '1 second')
   ON CONFLICT DO NOTHING;
   IF FOUND THEN RETURN 'new'; END IF;
   SELECT * INTO STRICT old FROM beta.app_action x WHERE x.id=action_arg;
 END IF;
 RETURN CASE WHEN (old.kind,old.body) IS NOT DISTINCT FROM (kind_arg,body_arg) THEN 'same' ELSE 'mismatch' END;
END $$;

-- Why a preview can no longer be confirmed, or NULL.
CREATE FUNCTION beta.app_card_closed(c beta.app_card) RETURNS text LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT CASE WHEN c.closed IS NOT NULL THEN c.closed
  WHEN c.epoch IS DISTINCT FROM (SELECT a.epoch FROM beta.authority a WHERE a.enabled) THEN 'expired'
  WHEN c.expires<=clock_timestamp() THEN 'expired'
  WHEN c.target IS NOT NULL AND NOT EXISTS(SELECT FROM beta.proposal p WHERE p.id=c.target AND p.revision=c.revision AND p.state IN ('active','paused')) THEN 'changed'
  WHEN c.settings_revision IS NOT NULL AND c.settings_revision<>coalesce((SELECT h.revision FROM beta.preference_head h WHERE h.epoch=c.epoch),0) THEN 'changed'
  WHEN c.proposal IS NOT NULL AND NOT EXISTS(SELECT FROM beta.proposal p WHERE p.id=c.proposal AND p.state='pending') THEN 'superseded' END
$$;

CREATE FUNCTION beta.app_result(actor bigint,bot_id bigint,action_arg uuid)
RETURNS TABLE(kind text,state text,result jsonb,refusal jsonb,closed text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid:=beta.ui_owner(actor,bot_id);
BEGIN
 RETURN QUERY SELECT x.kind,
   CASE WHEN x.state='queued' AND (x.expires<=clock_timestamp() OR x.epoch<>ep) THEN 'refused' WHEN x.state IN ('queued','running') THEN 'waiting' ELSE x.state END,
   x.result,CASE WHEN x.state='queued' AND (x.expires<=clock_timestamp() OR x.epoch<>ep) THEN jsonb_build_object('code','not_executed') ELSE x.refusal END,
   (SELECT beta.app_card_closed(c) FROM beta.app_card c
     WHERE c.id::text=coalesce(x.result->>'preview_id',x.refusal->'preview'->>'preview_id'))
  FROM beta.app_action x WHERE x.id=action_arg;
END $$;

-- The next request for the bot, oldest first. One that is `running` here was left open when the bot ended. `late`: its time is over,
-- so it may only be looked up. Each attempt at a preview needs a fresh number; the first one stays the number of the action.
CREATE FUNCTION beta.app_take(actor bigint,bot_id bigint)
RETURNS TABLE(id uuid,kind text,body jsonb,number bigint,attempts integer,late boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid:=beta.ui_owner(actor,bot_id); x beta.app_action;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 IF NOT EXISTS(SELECT FROM beta.app_action a WHERE a.state IN ('queued','running')) THEN RETURN; END IF;
 UPDATE beta.app_action a SET state='refused',finished=clock_timestamp(),refusal=jsonb_build_object('code',CASE WHEN a.state='running' THEN 'internal' ELSE 'not_executed' END)
  WHERE a.state='queued' AND a.expires<=clock_timestamp() OR a.state IN ('queued','running') AND (a.epoch<>ep OR a.attempts>=3);
 SELECT * INTO x FROM beta.app_action a WHERE a.state IN ('queued','running') AND (a.again IS NULL OR a.again<=clock_timestamp()) ORDER BY a.submitted,a.id LIMIT 1 FOR UPDATE;
 IF NOT FOUND THEN RETURN; END IF;
 UPDATE beta.app_action a SET state='running',again=NULL,attempts=a.attempts+1,number=coalesce(a.number,beta.app_number(actor,bot_id)) WHERE a.id=x.id RETURNING * INTO x;
 RETURN QUERY SELECT x.id,x.kind,x.body,x.number,x.attempts,x.expires<=clock_timestamp();
END $$;

-- An error that may pass: the action stays open and comes again after a pause. The others go on.
CREATE FUNCTION beta.app_later(actor bigint,bot_id bigint,action_arg uuid,seconds integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid:=beta.ui_owner(actor,bot_id);
BEGIN
 UPDATE beta.app_action a SET again=clock_timestamp()+seconds*interval '1 second' WHERE a.id=action_arg AND a.epoch=ep AND a.state='running';
END $$;

-- Whether the bot reaches Telegram, for the app. `code`: what Telegram answered when it refused.
CREATE FUNCTION beta.app_telegram(actor bigint,bot_id bigint,state_arg text,code_arg integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM beta.ui_owner(actor,bot_id);
 INSERT INTO beta.telegram_state AS x(state,code) VALUES(state_arg,code_arg)
 ON CONFLICT (singleton) DO UPDATE SET state=excluded.state,code=excluded.code,since=clock_timestamp() WHERE (x.state,x.code) IS DISTINCT FROM (excluded.state,excluded.code);
END $$;
CREATE FUNCTION beta.app_telegram_state(actor bigint,bot_id bigint) RETURNS TABLE(state text,code integer,since timestamptz)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM beta.ui_owner(actor,bot_id);
 RETURN QUERY SELECT x.state,x.code,x.since FROM beta.telegram_state x;
END $$;

CREATE FUNCTION beta.app_done(actor bigint,bot_id bigint,action_arg uuid,result_arg jsonb,refusal_arg jsonb) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid:=beta.ui_owner(actor,bot_id);
BEGIN
 UPDATE beta.app_action a SET state=CASE WHEN refusal_arg IS NULL THEN 'done' ELSE 'refused' END,finished=clock_timestamp(),
  result=result_arg,refusal=refusal_arg WHERE a.id=action_arg AND a.epoch=ep AND a.state='running';
 RETURN FOUND;
END $$;

CREATE FUNCTION beta.app_show(actor bigint,bot_id bigint,card_arg uuid,action_arg uuid,revision_arg integer,shown_arg text,number_arg bigint,
 button_arg jsonb,proposal_arg uuid,target_arg uuid,settings_arg bigint,expires_arg timestamptz) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid:=beta.ui_owner(actor,bot_id); made text;
BEGIN
 INSERT INTO beta.app_card(id,epoch,action,revision,shown,digest,number,button,proposal,target,settings_revision,expires)
 VALUES(card_arg,ep,action_arg,revision_arg,shown_arg,encode(sha256(convert_to(shown_arg,'UTF8')),'hex'),number_arg,button_arg,proposal_arg,target_arg,
        settings_arg,least(expires_arg,clock_timestamp()+interval '15 minutes')) RETURNING digest INTO made;
 RETURN made;
END $$;

-- The second proof. Without the right id, revision and digest there is no number, and without the number no decision is possible.
CREATE FUNCTION beta.app_card_open(actor bigint,bot_id bigint,card_arg uuid,revision_arg integer,digest_arg text)
RETURNS TABLE(why text,number bigint,button jsonb,proposal uuid,kind text,body jsonb,result jsonb,shown text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid:=beta.ui_owner(actor,bot_id); c beta.app_card;
BEGIN
 SELECT * INTO c FROM beta.app_card x WHERE x.id=card_arg AND x.epoch=ep;
 IF NOT FOUND THEN why:='not_found'; RETURN NEXT; RETURN; END IF;
 IF (c.revision,c.digest) IS DISTINCT FROM (revision_arg,digest_arg) THEN why:='mismatch'; RETURN NEXT; RETURN; END IF;
 SELECT a.kind,a.body INTO kind,body FROM beta.app_action a WHERE a.id=c.action;
 why:=beta.app_card_closed(c); proposal:=c.proposal; result:=c.result; shown:=c.shown; number:=c.number; button:=c.button;
 RETURN NEXT;
END $$;

CREATE FUNCTION beta.app_card_close(actor bigint,bot_id bigint,card_arg uuid,reason text,result_arg jsonb) RETURNS TABLE(number bigint,button jsonb,was text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid:=beta.ui_owner(actor,bot_id); c beta.app_card;
BEGIN
 SELECT * INTO c FROM beta.app_card x WHERE x.id=card_arg AND x.epoch=ep FOR UPDATE;
 IF NOT FOUND THEN RETURN; END IF;
 UPDATE beta.app_card x SET closed=reason,result=coalesce(result_arg,x.result) WHERE x.id=c.id AND x.closed IS NULL;
 RETURN QUERY SELECT c.number,c.button,c.closed;
END $$;

-- Kept for 60 days. An open request and its preview are never removed.
CREATE FUNCTION beta.app_clean(actor bigint,bot_id bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM beta.ui_owner(actor,bot_id);
 DELETE FROM beta.app_card WHERE expires<now()-interval '60 days';
 DELETE FROM beta.app_action WHERE state IN ('done','refused') AND expires<now()-interval '60 days';
END $$;

-- Everything about one schedule in fields, for the forms of the app and the two sides of a preview.
CREATE FUNCTION beta.rule_facts(p beta.proposal) RETURNS jsonb LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT jsonb_build_object('id',p.id,'revision',p.revision,'state',p.state,'title',p.title,'frequency',p.frequency,'starts',p.starts,
  'time',to_char(p.at_time,'HH24:MI'),'offsets',(SELECT coalesce(jsonb_agg(m ORDER BY m),'[]') FROM unnest(p.offsets) m),'duration',p.duration_minutes,'gregorian',p.gregorian,
  'is_lunar',beta.rule_is_lunar(p.id),
  'lunar',(SELECT jsonb_build_object('frequency',f.frequency,'month',f.month,'convention',f.convention,'intercalation',f.intercalation,'repeated',f.repeated,
     'ordinals',(SELECT jsonb_agg(l.ordinal ORDER BY m.position) FROM beta.lunar_rule_member m JOIN beta.lunar_profile l ON l.digest=m.profile WHERE m.rule=p.id))
    FROM beta.lunar_generic_rule g JOIN beta.lunar_profile f ON f.digest=g.profile WHERE g.rule=p.id))
$$;
-- Single dates whose last change can still be taken back: `starts` is what the restore takes, `back_to` where it puts the date.
CREATE FUNCTION beta.changed_dates(p beta.proposal) RETURNS jsonb LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT coalesce(jsonb_agg(jsonb_build_object('kind',c.kind,'starts',c.starts,'back_to',c.back_to) ORDER BY c.starts),'[]') FROM (
  SELECT CASE WHEN e.replacement IS NULL THEN 'skipped' ELSE 'moved' END AS kind,shown.starts,back.starts AS back_to FROM beta.gregorian_occurrence_edit e
   JOIN beta.occurrence back ON back.id=e.source JOIN beta.occurrence shown ON shown.id=coalesce(e.replacement,e.source)
  WHERE p.state='active' AND back.rule=p.id AND e.operation IS NOT NULL AND (e.replacement IS NULL OR NOT beta.gregorian_exception_source(e.replacement))
   AND shown.starts>clock_timestamp() AND back.starts>clock_timestamp() ORDER BY shown.starts LIMIT 50) c
$$;
CREATE FUNCTION beta.app_rules(actor bigint,bot_id bigint,rule_arg uuid) RETURNS SETOF jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid:=beta.ui_owner(actor,bot_id);
BEGIN
 RETURN QUERY SELECT beta.rule_facts(p)||jsonb_build_object('changed',beta.changed_dates(p)) FROM beta.proposal p
  WHERE p.epoch=ep AND CASE WHEN rule_arg IS NULL THEN p.state IN ('active','paused') ELSE p.id=rule_arg END ORDER BY p.starts,p.at_time,p.id LIMIT 300;
END $$;

-- A preview in fields: the draft, what it changes, and for a single date both instants.
CREATE FUNCTION beta.app_draft(actor bigint,bot_id bigint,proposal_arg uuid) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid:=beta.ui_owner(actor,bot_id); p beta.proposal; ch beta.ui_change;
BEGIN
 SELECT * INTO p FROM beta.proposal x WHERE x.id=proposal_arg AND x.epoch=ep;
 IF NOT FOUND THEN RETURN NULL; END IF;
 SELECT * INTO ch FROM beta.ui_change x WHERE x.proposal=p.id;
 RETURN beta.rule_facts(p)||jsonb_build_object('expires',p.expires,'action',ch.action,'outcome',ch.outcome,'target',ch.target,'target_revision',ch.revision,
  'before',(SELECT beta.rule_facts(q) FROM beta.proposal q WHERE q.id=ch.target),
  'from',coalesce((SELECT o.starts FROM beta.gregorian_occurrence_edit e JOIN beta.occurrence o ON o.id=e.source WHERE e.proposal=p.id),
                  (SELECT coalesce(n.starts,o.starts) FROM beta.date_restore r JOIN beta.gregorian_occurrence_edit e ON e.proposal=r.edit
                    JOIN beta.occurrence o ON o.id=e.source LEFT JOIN beta.occurrence n ON n.id=e.replacement WHERE r.proposal=p.id)),
  'to',(SELECT e.destination FROM beta.gregorian_occurrence_edit e WHERE e.proposal=p.id),
  'dates',CASE WHEN ch.proposal IS NULL AND beta.rule_is_lunar(p.id) THEN
    (SELECT to_jsonb(ARRAY(SELECT c.starts FROM unnest(l.candidates) c ORDER BY c.starts LIMIT 3)) FROM beta.initial_lunar_plan(p) l) END);
END $$;

CREATE FUNCTION beta.app_settings_draft(actor bigint,bot_id bigint,change_arg uuid) RETURNS TABLE(desired jsonb,expires timestamptz)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid:=beta.ui_owner(actor,bot_id);
BEGIN
 RETURN QUERY SELECT c.desired,c.expires FROM beta.preference_change c WHERE c.id=change_arg AND c.epoch=ep;
END $$;

-- The exact span, however many appointments the day has. Half-open, as the constraint of the database: touching ends do not overlap.
CREATE FUNCTION beta.ui_overlapping(actor bigint,bot_id bigint,first_at timestamptz,last_at timestamptz)
RETURNS TABLE(title text,starts timestamptz,ends timestamptz,duration_minutes integer)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 SELECT a.epoch INTO STRICT ep FROM beta.authority a WHERE a.recipient=actor AND a.bot=bot_id AND a.enabled AND beta.owned('personal_gateway');
 IF NOT isfinite(first_at) OR NOT isfinite(last_at) OR last_at<first_at OR last_at-first_at>interval '2 days' THEN RAISE EXCEPTION 'invalid span' USING ERRCODE='22023'; END IF;
 RETURN QUERY SELECT CASE WHEN q.digest IS NULL THEN p.title ELSE p.title||' · lunar '||q.frequency END,o.starts,o.ends,o.duration_minutes
  FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule LEFT JOIN beta.lunar_generic_rule g ON g.rule=p.id LEFT JOIN beta.lunar_profile q ON q.digest=g.profile
  WHERE p.epoch=ep AND p.state='active' AND o.enabled
   AND (o.starts=first_at OR o.starts<last_at AND coalesce(o.ends,o.starts)>first_at) ORDER BY o.starts,o.id LIMIT 60;
END $$;

-- -- One date put back -------------------------------------------------------------------------------------------------------
-- A skipped date returns; a moved one returns to where it was before the last move. The edit counts as never made, and the place it
-- had moved to is retired: pausing and resuming must not bring it back.
ALTER TABLE beta.ui_change DROP CONSTRAINT ui_change_action_check;
ALTER TABLE beta.ui_change ADD CONSTRAINT ui_change_action_check CHECK (action IN ('cancel','replace','skip_occurrence','move_occurrence','restore_occurrence'));
ALTER TABLE beta.ui_change DROP CONSTRAINT ui_change_outcome_check;
ALTER TABLE beta.ui_change ADD CONSTRAINT ui_change_outcome_check CHECK (outcome IN
 ('cancelled','active','expired','conflict','kept','removed','replaced','occurrence_skipped','occurrence_moved','occurrence_restored'));
CREATE TABLE beta.date_restore (
 proposal uuid PRIMARY KEY REFERENCES beta.ui_change(proposal),
 edit uuid NOT NULL REFERENCES beta.gregorian_occurrence_edit(proposal),
 operation uuid UNIQUE REFERENCES beta.journal_operation(operation) DEFERRABLE INITIALLY DEFERRED
);
CREATE TABLE beta.retired_date (occurrence bigint PRIMARY KEY REFERENCES beta.occurrence(id));
CREATE TRIGGER journal_sync BEFORE INSERT OR UPDATE OR DELETE ON beta.date_restore FOR EACH STATEMENT EXECUTE FUNCTION beta.journal_force_sync();
CREATE TRIGGER journal_sync BEFORE INSERT OR UPDATE OR DELETE ON beta.retired_date FOR EACH STATEMENT EXECUTE FUNCTION beta.journal_force_sync();
REVOKE ALL ON beta.date_restore,beta.retired_date FROM PUBLIC;
GRANT SELECT ON beta.date_restore,beta.retired_date TO personal_backup;

CREATE OR REPLACE FUNCTION beta.gregorian_exception_source(occurrence_arg bigint) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT EXISTS(SELECT FROM beta.gregorian_occurrence_edit x WHERE x.source=occurrence_arg AND x.operation IS NOT NULL)
     OR EXISTS(SELECT FROM beta.retired_date r WHERE r.occurrence=occurrence_arg)
$$;

CREATE FUNCTION beta.reopen_date(occurrence_arg bigint) RETURNS void LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 DELETE FROM beta.retired_date WHERE occurrence=occurrence_arg;
 UPDATE beta.occurrence SET enabled=true WHERE id=occurrence_arg AND NOT enabled;
 UPDATE beta.slot SET state='pending' WHERE occurrence=occurrence_arg AND state='cancelled' AND attempts=0 AND due>clock_timestamp();
END $$;

-- The same date can be moved to the same place again after it was put back.
DO $$
DECLARE body text; old text;
BEGIN
 body:=pg_get_functiondef('beta.gregorian_move_status(beta.proposal,bigint,timestamptz,timestamptz)'::regprocedure);
 old:='o.rule=p.id AND o.starts=destination)';
 IF length(body)-length(replace(body,old,''))<>length(old) THEN RAISE EXCEPTION 'unexpected gregorian_move_status'; END IF;
 EXECUTE replace(body,old,'o.rule=p.id AND o.starts=destination AND NOT EXISTS(SELECT FROM beta.retired_date r WHERE r.occurrence=o.id))');
 body:=pg_get_functiondef('beta.decide_gregorian_occurrence(uuid,bigint,bigint,uuid,beta.proposal,boolean)'::regprocedure);
 old:='PERFORM beta.materialize_candidate(p,ed.destination,false);';
 IF length(body)-length(replace(body,old,''))<>length(old) THEN RAISE EXCEPTION 'unexpected decide_gregorian_occurrence'; END IF;
 EXECUTE replace(body,old,old||' PERFORM beta.reopen_date(o.id) FROM beta.occurrence o JOIN beta.retired_date r ON r.occurrence=o.id WHERE o.rule=p.id AND o.starts=ed.destination;');
 body:=pg_get_functiondef('beta.journal_decide(uuid,bigint,bigint,uuid,bigint,boolean)'::regprocedure);
 old:='IF EXISTS(SELECT FROM beta.gregorian_occurrence_edit e WHERE e.proposal=p) THEN';
 IF length(body)-length(replace(body,old,''))<>length(old) THEN RAISE EXCEPTION 'unexpected journal_decide'; END IF;
 EXECUTE replace(body,old,'IF EXISTS(SELECT FROM beta.date_restore x WHERE x.proposal=p) THEN
   SELECT * INTO STRICT response FROM beta.decide_date_restore(op,actor,origin,ep,r,accept);
 ELS'||old);
END $$;

-- NULL: the last change of this date can be taken back now.
CREATE FUNCTION beta.date_restore_status(p beta.proposal,source_id bigint,current_id bigint,as_of timestamptz) RETURNS text
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE back timestamptz;
BEGIN
 SELECT starts INTO STRICT back FROM beta.occurrence WHERE id=source_id;
 IF back<=as_of THEN RETURN 'past'; END IF;
 IF current_id IS NOT NULL AND EXISTS(SELECT FROM beta.slot s WHERE s.occurrence=current_id AND (s.attempts<>0 OR s.state NOT IN ('pending','cancelled')))
 THEN RETURN 'delivery_started'; END IF;
 IF EXISTS(SELECT FROM beta.plan_occurrence_starts_by_id(p,ARRAY[back],array_remove(ARRAY[current_id],NULL),as_of) c WHERE cardinality(c.conflict_with)>0)
 THEN RETURN 'conflict'; END IF;
 RETURN NULL;
END $$;

CREATE FUNCTION beta.ui_date_restore_draft(actor bigint,bot_id bigint,req bigint,rule_arg uuid,selected timestamptz)
RETURNS TABLE(proposal uuid,ticket uuid,title text,revision integer,back timestamptz,reason text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; p beta.proposal; e beta.gregorian_occurrence_edit; draft record; place timestamp;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT * INTO p FROM beta.proposal q WHERE q.id=rule_arg AND q.epoch=ep AND q.state='active' FOR UPDATE;
 IF NOT FOUND THEN RETURN; END IF;
 SELECT x.* INTO e FROM beta.gregorian_occurrence_edit x JOIN beta.occurrence o ON o.id=coalesce(x.replacement,x.source)
  WHERE o.rule=p.id AND o.starts=selected AND x.operation IS NOT NULL
   AND (x.replacement IS NULL OR NOT beta.gregorian_exception_source(x.replacement));
 IF NOT FOUND THEN RETURN; END IF;
 reason:=beta.date_restore_status(p,e.source,e.replacement,clock_timestamp());
 IF reason IS NOT NULL THEN RETURN NEXT; RETURN; END IF;
 SELECT o.starts INTO STRICT back FROM beta.occurrence o WHERE o.id=e.source;
 place:=back AT TIME ZONE 'Asia/Kolkata';
 SELECT * INTO STRICT draft FROM beta.reserve_duration_draft(actor,bot_id,req,p.title,'once',place::date,place::time,p.offsets,p.duration_minutes,true);
 IF draft.ticket IS NULL THEN RAISE EXCEPTION 'request action mismatch'; END IF;
 INSERT INTO beta.ui_change VALUES(draft.proposal,p.id,p.revision,'restore_occurrence',NULL);
 INSERT INTO beta.date_restore(proposal,edit) VALUES(draft.proposal,e.proposal);
 RETURN QUERY SELECT draft.proposal,draft.ticket,p.title,p.revision,back,NULL::text;
END $$;

CREATE FUNCTION beta.decide_date_restore(op uuid,actor bigint,origin bigint,ep uuid,draft beta.proposal,accept boolean)
RETURNS TABLE(status text,method text,ticket uuid,title text,day date,tod time,duration_minutes integer)
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE ch beta.ui_change; r beta.date_restore; e beta.gregorian_occurrence_edit; p beta.proposal; why text; edit_ticket uuid;
BEGIN
 SELECT * INTO STRICT ch FROM beta.ui_change x WHERE x.proposal=draft.id FOR UPDATE;
 SELECT * INTO STRICT r FROM beta.date_restore x WHERE x.proposal=draft.id FOR UPDATE;
 IF NOT EXISTS(SELECT FROM beta.ui_call c WHERE c.proposal=draft.id AND c.epoch=ep AND c.method='sendMessage' AND c.state='received' AND c.chat=actor AND c.message=origin)
 THEN RAISE EXCEPTION 'approval origin is not the received preview' USING ERRCODE='42501'; END IF;
 IF ch.outcome IS NOT NULL OR r.operation IS NOT NULL OR draft.state<>'pending' THEN RAISE EXCEPTION 'date decision already terminal' USING ERRCODE='P0002'; END IF;
 SELECT * INTO STRICT p FROM beta.proposal x WHERE x.id=ch.target FOR UPDATE;
 SELECT * INTO STRICT e FROM beta.gregorian_occurrence_edit x WHERE x.proposal=r.edit FOR UPDATE;
 PERFORM FROM beta.occurrence o WHERE o.id IN (e.source,e.replacement) ORDER BY o.id FOR UPDATE OF o;
 status:='expired';
 IF draft.expires>clock_timestamp() AND p.epoch=ep AND p.revision=ch.revision AND p.state='active' AND e.operation IS NOT NULL THEN
   IF NOT accept THEN status:='kept';
   ELSE
     why:=beta.date_restore_status(p,e.source,e.replacement,clock_timestamp());
     IF why='conflict' THEN status:='conflict';
     ELSIF why IS NULL THEN
       IF e.replacement IS NOT NULL THEN
         UPDATE beta.occurrence SET enabled=false WHERE id=e.replacement;
         UPDATE beta.slot SET state='cancelled' WHERE occurrence=e.replacement AND state='pending';
         INSERT INTO beta.retired_date VALUES(e.replacement) ON CONFLICT DO NOTHING;
       END IF;
       UPDATE beta.gregorian_occurrence_edit SET operation=NULL,replacement=NULL WHERE proposal=e.proposal;
       PERFORM beta.reopen_date(e.source);
       UPDATE beta.date_restore SET operation=op WHERE proposal=draft.id;
       UPDATE beta.proposal SET revision=revision+1 WHERE id=p.id;
       status:='occurrence_restored';
     END IF;
   END IF;
 END IF;
 UPDATE beta.proposal SET state=CASE WHEN status='occurrence_restored' THEN 'cancelled' ELSE 'expired' END WHERE id=draft.id;
 UPDATE beta.ui_change SET outcome=status WHERE proposal=draft.id;
 INSERT INTO beta.ui_call(epoch,proposal,method) VALUES(ep,draft.id,'editMessageText') ON CONFLICT DO NOTHING RETURNING id INTO edit_ticket;
 RETURN QUERY SELECT status,CASE WHEN edit_ticket IS NULL THEN 'answerCallbackQuery' ELSE 'editMessageText' END,
   edit_ticket,draft.title,draft.starts,draft.at_time,draft.duration_minutes;
END $$;

-- The restore check: a change that was taken back has its decision, and no effect any more.
DO $$
DECLARE body text:=pg_get_functiondef('e0035_restore.gregorian_exception_violations(name)'::regprocedure); old text; new text;
BEGIN
 FOREACH old IN ARRAY ARRAY['OR e.original IS DISTINCT FROM coalesce(parent.original,source.id)','OR (e.operation IS NOT NULL)<>coalesce(',
   'RETURN QUERY EXECUTE replace(statement,''@S@'',quote_ident(arch));'] LOOP
   IF length(body)-length(replace(body,old,''))<>length(old) THEN RAISE EXCEPTION 'unexpected gregorian_exception_violations'; END IF;
   new:=CASE left(old,6) WHEN 'OR e.o' THEN 'OR NOT @UNDONE@ AND e.original IS DISTINCT FROM coalesce(parent.original,source.id)'
                         WHEN 'OR (e.' THEN 'OR @UNDONE@ AND e.operation IS NOT NULL OR (e.operation IS NOT NULL OR @UNDONE@)<>coalesce('
                         ELSE 'statement:=replace(statement,''@UNDONE@'',CASE WHEN e0034_restore.has_rel(arch,''date_restore'')
   THEN ''EXISTS(SELECT FROM @S@.date_restore r WHERE r.edit=e.proposal AND r.operation IS NOT NULL)'' ELSE ''false'' END);
 '||old END;
   body:=replace(body,old,new);
 END LOOP;
 EXECUTE body;
END $$;

-- What went to the app says nothing about Telegram. beta.take_trouble follows in e0051.
DO $$
DECLARE target text; old text; body text;
BEGIN
 FOREACH target IN ARRAY ARRAY['beta.lost_in_a_row(bigint,bigint)','beta.recent_trouble(bigint,bigint)','beta.health()'] LOOP
   body:=pg_get_functiondef(target::regprocedure);
   old:=CASE target WHEN 'beta.lost_in_a_row(bigint,bigint)' THEN 'WHERE c.state<>''reserved'' AND'
                    WHEN 'beta.recent_trouble(bigint,bigint)' THEN 'WHERE c.epoch=ep AND c.state=''uncertain'' AND'
                    ELSE 'FROM beta.ui_call WHERE (state=''uncertain''' END;
   IF target='beta.health()' THEN body:=replace(body,'FROM beta.ui_call WHERE state=''uncertain'' OR (state=''reserved'' AND reserved_at<now()-interval ''2 minutes'')',
     'FROM beta.ui_call c WHERE NOT beta.app_call(c) AND (state=''uncertain'' OR (state=''reserved'' AND reserved_at<now()-interval ''2 minutes''))');
     IF body NOT LIKE '%beta.app_call(c)%' THEN RAISE EXCEPTION 'unexpected %',target; END IF;
     EXECUTE body;
   ELSE
     IF length(body)-length(replace(body,old,''))<>length(old) THEN RAISE EXCEPTION 'unexpected %',target; END IF;
     EXECUTE replace(body,old,old||' NOT beta.app_call(c) AND');
   END IF;
 END LOOP;
END $$;

REVOKE ALL ON FUNCTION beta.of_app(bigint),beta.origin_of(bigint),beta.app_call(beta.ui_call),beta.app_number(bigint,bigint),
 beta.app_submit(bigint,bigint,uuid,text,jsonb,integer),beta.app_card_closed(beta.app_card),beta.app_result(bigint,bigint,uuid),beta.app_take(bigint,bigint),beta.app_later(bigint,bigint,uuid,integer),beta.app_telegram(bigint,bigint,text,integer),beta.app_telegram_state(bigint,bigint),
 beta.app_done(bigint,bigint,uuid,jsonb,jsonb),beta.app_show(bigint,bigint,uuid,uuid,integer,text,bigint,jsonb,uuid,uuid,bigint,timestamptz),
 beta.app_card_open(bigint,bigint,uuid,integer,text),beta.app_card_close(bigint,bigint,uuid,text,jsonb),beta.app_clean(bigint,bigint),beta.rule_facts(beta.proposal),beta.changed_dates(beta.proposal),
 beta.app_rules(bigint,bigint,uuid),beta.app_draft(bigint,bigint,uuid),beta.app_settings_draft(bigint,bigint,uuid),beta.ui_overlapping(bigint,bigint,timestamptz,timestamptz),beta.reopen_date(bigint),
 beta.date_restore_status(beta.proposal,bigint,bigint,timestamptz),beta.ui_date_restore_draft(bigint,bigint,bigint,uuid,timestamptz),
 beta.decide_date_restore(uuid,bigint,bigint,uuid,beta.proposal,boolean) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.app_number(bigint,bigint),beta.app_take(bigint,bigint),beta.app_later(bigint,bigint,uuid,integer),beta.app_telegram(bigint,bigint,text,integer),beta.app_done(bigint,bigint,uuid,jsonb,jsonb),
 beta.app_show(bigint,bigint,uuid,uuid,integer,text,bigint,jsonb,uuid,uuid,bigint,timestamptz),beta.app_card_open(bigint,bigint,uuid,integer,text),
 beta.app_card_close(bigint,bigint,uuid,text,jsonb),beta.app_clean(bigint,bigint),beta.app_rules(bigint,bigint,uuid),beta.app_draft(bigint,bigint,uuid),beta.app_settings_draft(bigint,bigint,uuid),
 beta.ui_overlapping(bigint,bigint,timestamptz,timestamptz),beta.ui_date_restore_draft(bigint,bigint,bigint,uuid,timestamptz) TO personal_gateway;
-- The service: one write, which only hands in, and its reads.
GRANT EXECUTE ON FUNCTION beta.app_submit(bigint,bigint,uuid,text,jsonb,integer),beta.app_result(bigint,bigint,uuid),beta.app_rules(bigint,bigint,uuid),beta.app_telegram_state(bigint,bigint) TO personal_observer;
COMMIT;
