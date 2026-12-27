-- A paused schedule can be cancelled without resuming it first. review_change (0001) always allowed this; the owner's
-- change path asked for an active rule. Only those checks change; every function keeps its owner and grants.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR to_regprocedure('beta.valid_learning(jsonb)') IS NULL
 THEN RAISE EXCEPTION 'e0038 candidate required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;
DO $$
DECLARE edit record; body text;
BEGIN
 FOR edit IN SELECT * FROM (VALUES
   ('beta.ui_change_draft_v2(bigint,bigint,bigint,uuid,text,text,text,date,time,integer[],integer,integer)',
    'epoch=ep AND state=''active'' FOR UPDATE','epoch=ep AND (state=''active'' OR (state=''paused'' AND op=''cancel'')) FOR UPDATE'),
   ('beta.ui_change_revision(bigint,bigint,bigint,uuid,integer,text,text,text,date,time,integer[])',
    'p.epoch=ep AND p.state=''active''','p.epoch=ep AND (p.state=''active'' OR (p.state=''paused'' AND op=''cancel''))'),
   ('beta.ui_change_revision_v2(bigint,bigint,bigint,uuid,integer,text,text,text,date,time,integer[],integer)',
    'p.epoch=ep AND p.state=''active''','p.epoch=ep AND (p.state=''active'' OR (p.state=''paused'' AND op=''cancel''))'),
   ('beta.ui_decide(bigint,bigint,uuid,bigint,boolean)',
    'target.revision=ch.revision AND target.state=''active'' THEN',
    'target.revision=ch.revision AND (target.state=''active'' OR (target.state=''paused'' AND ch.action=''cancel'')) THEN'),
   ('beta.ui_is_lunar(bigint,bigint,uuid)','p.state=''active''','p.state IN (''active'',''paused'')'),
   -- A paused lunar schedule cannot be resumed, so it was hidden here. It is listed now, to be cancelled.
   ('beta.ui_paused_conflict_rules(bigint,bigint,integer)',' AND NOT beta.rule_is_lunar(p.id)','')
 ) x(name,old,new) LOOP
   body:=pg_get_functiondef(edit.name::regprocedure);
   IF length(body)-length(replace(body,edit.old,''))<>length(edit.old) THEN RAISE EXCEPTION 'unexpected %',edit.name; END IF;
   EXECUTE replace(body,edit.old,edit.new);
 END LOOP;
END $$;
COMMIT;
