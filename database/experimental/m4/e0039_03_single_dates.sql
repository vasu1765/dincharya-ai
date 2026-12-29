-- One date at a time. (1) A "both Pakshas" rule holds only the overlapping date, as a single-Paksha rule does. (2) A schedule with
-- a skipped or moved date can be replaced; the preview names what is not kept. No table and no stored row changes.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR to_regclass('beta.lunar_continuation') IS NULL
    OR to_regprocedure('beta.has_single_dates(beta.proposal)') IS NULL
 THEN RAISE EXCEPTION 'e0039_02 candidate required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

-- LUNAR. New reviews of a "both Pakshas" rule have the path 'generic' and one date. A 'paired' review was made before this file:
-- it still covers its whole batch, as its message said, and holds the rule until it is answered or closed.
CREATE OR REPLACE FUNCTION beta.lunar_conflict_unresolved(rule_arg uuid) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT EXISTS(SELECT 1 FROM beta.occurrence_review r JOIN beta.lunar_generic_occurrence m ON m.rule=r.rule
   WHERE r.rule=rule_arg AND r.path='paired' AND m.disposition='conflict'
     AND r.candidates @> jsonb_build_array(jsonb_build_object('identity',m.identity))
     AND NOT EXISTS(SELECT 1 FROM beta.occurrence_decision d WHERE d.review=r.id)
     AND NOT EXISTS(SELECT 1 FROM beta.occurrence_dismissal x WHERE x.review=r.id))
$$;

-- The immutable marker of a held date does not exclude it while the latest review that names it is an unanswered single-date
-- question, or a closed one. So the hourly projection adds the date by itself when the overlap is gone, as for civil dates.
CREATE OR REPLACE FUNCTION beta.lunar_marker_released(rule_arg uuid,identity_arg jsonb) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT coalesce((SELECT EXISTS(SELECT 1 FROM beta.occurrence_dismissal x WHERE x.review=r.id)
     OR (r.path='generic' AND NOT EXISTS(SELECT 1 FROM beta.occurrence_decision d WHERE d.review=r.id))
   FROM beta.occurrence_review r
   WHERE r.rule=rule_arg AND r.candidates @> jsonb_build_array(jsonb_build_object('identity',identity_arg))
   ORDER BY r.created_at DESC,r.round DESC,r.id DESC LIMIT 1),false)
$$;

CREATE OR REPLACE FUNCTION beta.single_lunar_candidates(p beta.proposal,bound beta.lunar_generic_rule,
 cutoff timestamptz DEFAULT clock_timestamp())
RETURNS SETOF beta.lunar_forecast
LANGUAGE sql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
 SELECT forecast.* FROM beta.lunar_rule_member r JOIN beta.lunar_forecast forecast ON forecast.profile=r.profile
   WHERE r.rule=bound.rule AND forecast.selected_day>=p.starts
   AND forecast.selected_day<=(now() AT TIME ZONE 'Asia/Kolkata')::date+400
   AND (bound.automatic OR forecast.identity=bound.first_identity)
   AND (forecast.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata'>cutoff
   AND NOT EXISTS(SELECT FROM beta.lunar_generic_occurrence m WHERE m.rule=p.id AND m.identity=forecast.identity
                  AND NOT (m.disposition='conflict' AND beta.lunar_marker_released(p.id,m.identity)))
   AND NOT EXISTS(SELECT FROM beta.occurrence o WHERE o.rule=p.id
                  AND o.starts=(forecast.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata')
   ORDER BY forecast.selected_day
$$;

-- Add one date, or hold it with its question. A date keeps the one marker it got first.
CREATE FUNCTION beta.project_lunar_date(p beta.proposal,f beta.lunar_forecast,rolling boolean) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE candidate timestamptz:=(f.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata'; occurrence_id bigint;
BEGIN
 PERFORM beta.materialize_candidate(p,candidate,rolling);
 SELECT o.id INTO occurrence_id FROM beta.occurrence o WHERE o.rule=p.id AND o.starts=candidate;
 IF NOT EXISTS(SELECT FROM beta.lunar_generic_occurrence m WHERE m.rule=p.id AND m.identity=f.identity) THEN
   INSERT INTO beta.lunar_generic_occurrence VALUES(p.id,f.profile,f.identity,occurrence_id,
     CASE WHEN occurrence_id IS NULL THEN 'conflict' ELSE 'materialized' END);
 END IF;
END $$;

-- The two projections as before, except that each date now stands for itself, also when only one Paksha has dates ahead. The first
-- approval (not rolling) is still all or nothing.
CREATE OR REPLACE FUNCTION beta.project_generic_lunar_scope_base(p beta.proposal, rolling boolean) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE bound beta.lunar_generic_rule; f beta.lunar_forecast;
BEGIN
 IF EXISTS(SELECT FROM beta.lunar_rule_member WHERE rule=p.id AND position>1) THEN
   PERFORM beta.project_lunar_members(p,rolling);
   RETURN;
 END IF;
 SELECT * INTO STRICT bound FROM beta.lunar_generic_rule WHERE rule=p.id;
 IF EXISTS(SELECT FROM beta.lunar_rule_member m JOIN beta.lunar_profile_withdrawal w USING(profile) WHERE m.rule=p.id) THEN
   IF NOT rolling THEN RAISE EXCEPTION 'lunar profile withdrawn' USING ERRCODE='P2001'; END IF;
   RETURN;
 END IF;
 IF rolling AND NOT bound.automatic THEN RETURN; END IF;
 FOR f IN SELECT * FROM beta.single_lunar_candidates(p,bound) ORDER BY selected_day LOOP
   PERFORM beta.project_lunar_date(p,f,rolling);
 END LOOP;
 IF NOT rolling AND NOT EXISTS(SELECT FROM beta.lunar_generic_occurrence
    WHERE rule=p.id AND identity=bound.first_identity AND occurrence IS NOT NULL)
 THEN RAISE EXCEPTION 'lunar preview expired' USING ERRCODE='P2001'; END IF;
END $$;

CREATE OR REPLACE FUNCTION beta.project_lunar_members(p beta.proposal, rolling boolean) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE common_start date; common_end date; horizon date; ready boolean;
 automatic boolean; f beta.lunar_forecast; cutoff timestamptz:=clock_timestamp();
BEGIN
 SELECT g.automatic INTO STRICT automatic FROM beta.lunar_generic_rule g WHERE g.rule=p.id;
 IF rolling AND NOT automatic THEN RETURN; END IF;
 IF EXISTS(SELECT FROM beta.lunar_rule_member m JOIN beta.lunar_profile_withdrawal w USING(profile) WHERE m.rule=p.id) THEN
   IF NOT rolling THEN RAISE EXCEPTION 'lunar member withdrawn' USING ERRCODE='P2001'; END IF;
   RETURN;
 END IF;
 IF beta.lunar_conflict_unresolved(p.id) THEN
   IF NOT rolling THEN RAISE EXCEPTION 'lunar recurrence needs review' USING ERRCODE='P2001'; END IF;
   RETURN;
 END IF;
 SELECT w.common_start,w.common_end,w.horizon,w.ready INTO common_start,common_end,horizon,ready
 FROM beta.paired_lunar_window(p,rolling,cutoff) w;
 IF NOT ready AND NOT rolling THEN RAISE EXCEPTION 'lunar member preview expired' USING ERRCODE='P2001'; END IF;
 FOR f IN SELECT * FROM beta.paired_lunar_candidates(p,automatic,common_start,common_end,horizon,cutoff)
    ORDER BY selected_day,profile LOOP
   PERFORM beta.project_lunar_date(p,f,rolling);
 END LOOP;
 IF NOT rolling AND EXISTS(SELECT FROM beta.lunar_rule_member m WHERE m.rule=p.id
     AND NOT EXISTS(SELECT FROM beta.lunar_generic_occurrence o WHERE o.rule=p.id
       AND (o.profile,o.identity)=(m.profile,m.first_identity) AND o.occurrence IS NOT NULL)) THEN
   RAISE EXCEPTION 'lunar member preview expired' USING ERRCODE='P2001';
 END IF;
END $$;

-- /held. The question that has waited longest among those that can be answered now, and how many more there are. Its new message is
-- a dismissal prompt row, so finish_occurrence_dismissal_prompt and occurrence_dismissal_origins serve it. An answer page that is
-- still open keeps working until the new message is known to have arrived.
CREATE FUNCTION beta.reserve_held_question(actor bigint,bot_id bigint)
RETURNS TABLE(review_id uuid,prompt_ticket uuid,title text,conflict_start timestamptz,candidate_count integer,more integer)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; rv beta.occurrence_review; snap record;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 FOR rv IN SELECT r.* FROM beta.occurrence_review r
   JOIN beta.projection_conflict c ON (c.rule,c.starts,c.revision)=(r.rule,r.conflict_start,r.rule_revision)
   WHERE r.epoch=ep ORDER BY r.created_at,r.conflict_start,r.id LOOP
   SELECT * INTO snap FROM beta.occurrence_review_snapshot(rv);      -- also refuses answered, closed and passed ones
   CONTINUE WHEN NOT snap.qualified;
   IF review_id IS NULL THEN
     review_id:=rv.id; conflict_start:=rv.conflict_start; candidate_count:=jsonb_array_length(rv.candidates); more:=0;
   ELSE more:=more+1; END IF;
 END LOOP;
 IF review_id IS NULL THEN RETURN; END IF;
 SELECT p.title INTO title FROM beta.occurrence_review r JOIN beta.proposal p ON p.id=r.rule WHERE r.id=review_id;
 INSERT INTO beta.occurrence_dismissal_prompt(review,chat) VALUES(review_id,actor) RETURNING ticket INTO prompt_ticket;
 RETURN NEXT;
END $$;

-- As in e0035_09. Also close the answer page that was open when this message was reserved, so that Review sends a fresh one.
CREATE OR REPLACE FUNCTION beta.finish_occurrence_dismissal_prompt(actor bigint,bot_id bigint,ticket_arg uuid,message_arg bigint)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; prompt beta.occurrence_dismissal_prompt;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 IF message_arg IS NULL OR message_arg<=0 THEN RETURN false; END IF;
 UPDATE beta.occurrence_dismissal_prompt q SET message=message_arg FROM beta.occurrence_review r
 WHERE q.ticket=ticket_arg AND q.review=r.id AND q.chat=actor AND r.epoch=ep AND q.message IS NULL RETURNING q.* INTO prompt;
 IF NOT FOUND THEN RETURN false; END IF;
 UPDATE beta.occurrence_offer o SET state='stale'
 WHERE o.review=prompt.review AND o.state='offered' AND o.created<=prompt.reserved_at;
 RETURN true;
END $$;

-- REPLACEMENT. Skipped and moved dates no longer block it.
CREATE OR REPLACE FUNCTION beta.modification_unsupported(source_rule uuid,new_rule uuid,new_epoch uuid) RETURNS text
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT CASE WHEN s.id IS NULL THEN 'unknown_source' WHEN s.id=new_rule THEN 'self_reference'
   WHEN s.epoch IS DISTINCT FROM new_epoch THEN 'epoch'
   WHEN beta.rule_is_lunar(s.id) THEN 'lunar_unsupported' END
 FROM (SELECT 1) one LEFT JOIN beta.proposal s ON s.id=source_rule
$$;

-- For the preview: the single-date changes still ahead that a replacement of this rule would not keep, each with its original date
-- and where that date is now (NULL when skipped).
CREATE FUNCTION beta.ui_single_date_changes(actor bigint,bot_id bigint,rule_arg uuid)
RETURNS TABLE(original_start timestamptz,moved_to timestamptz)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 ep:=beta.ui_owner(actor,bot_id);
 RETURN QUERY SELECT o.starts,n.starts
 FROM beta.gregorian_occurrence_edit e JOIN beta.ui_change c USING(proposal) JOIN beta.proposal p ON p.id=c.target
 JOIN beta.occurrence o ON o.id=e.original LEFT JOIN beta.occurrence n ON n.id=e.replacement
 WHERE c.target=rule_arg AND p.epoch=ep AND e.operation IS NOT NULL
   AND (e.replacement IS NULL OR NOT beta.gregorian_exception_source(e.replacement))   -- only the last change of a date
   AND greatest(o.starts,n.starts)>clock_timestamp()
 ORDER BY 1;
END $$;

DO $$
DECLARE edit record; body text;
BEGIN
 FOR edit IN SELECT * FROM (VALUES
   ('beta.recurring_occurrence_plan(uuid,timestamptz)','CASE WHEN is_paired THEN ''paired'' ELSE ''generic'' END','''generic''::text'),
   -- A date is asked about by itself, also when the other Paksha has no date ahead.
   ('beta.recurring_occurrence_plan(uuid,timestamptz)','IF NOT ready THEN RETURN; END IF;',''),
   ('beta.occurrence_review_candidates(beta.occurrence_review,beta.proposal,timestamptz)',
    '(rv.path=''paired'')<>EXISTS(','rv.path=''paired'' AND NOT EXISTS('),
   ('beta.ui_change_draft_v2(bigint,bigint,bigint,uuid,text,text,text,date,time,integer[],integer,integer)',
    'beta.gregorian_has_exceptions(target.id) OR',''),
   ('beta.ui_gregorian_replace(bigint,bigint,bigint,uuid,integer,text,date,time,integer[],integer,jsonb)',
    ' OR beta.gregorian_has_exceptions(target_arg)',''),
   -- "Skip yoga on Friday" while Friday is on hold: say so.
   ('beta.ui_gregorian_occurrence_draft(bigint,bigint,bigint,uuid,date,time,date,time)',
    'o.starts=selected AND o.enabled AND o.starts>as_of FOR UPDATE;
 IF NOT FOUND THEN RETURN; END IF;',
    'o.starts=selected AND o.enabled AND o.starts>as_of FOR UPDATE;
 IF NOT FOUND THEN
   IF selected>as_of AND EXISTS(SELECT FROM beta.projection_conflict h WHERE h.rule=p.id AND h.starts=selected)
   THEN reason:=''on_hold''; RETURN NEXT; END IF;
   RETURN;
 END IF;'),
   -- A skipped or moved date gives the rule a new revision, which ends the buttons of an open question. Ask it again.
   ('beta.reserve_occurrence_review_notice(bigint,bigint)','(old.rule,old.conflict_start)=(r.rule,r.conflict_start)',
    '(old.rule,old.conflict_start)=(r.rule,r.conflict_start)
                    AND EXISTS(SELECT FROM beta.occurrence_review v WHERE v.id=old.review AND v.rule_revision=r.rule_revision)')
 ) x(name,old,new) LOOP
   body:=pg_get_functiondef(edit.name::regprocedure);
   IF length(body)-length(replace(body,edit.old,''))<>length(edit.old) THEN RAISE EXCEPTION 'unexpected %',edit.name; END IF;
   EXECUTE replace(body,edit.old,edit.new);
 END LOOP;
END $$;

-- "When is the next Ekadashi?" Read-only: every published date of these Tithis, with the covered days (end_day is not covered).
-- A withheld date has no selected_day; its disposition says why. A published period without any date still has one row.
CREATE FUNCTION beta.ui_lunar_dates(actor bigint,bot_id bigint,ordinals integer[])
RETURNS TABLE(ordinal integer,first_day date,end_day date,anchor date,selected_day date,disposition text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced' USING ERRCODE='42501'; END IF;
 PERFORM beta.ui_owner(actor,bot_id);
 RETURN QUERY SELECT DISTINCT p.ordinal,p.first_day,p.end_day,f.anchor,f.selected_day,f.disposition
 FROM beta.lunar_profile p LEFT JOIN beta.lunar_forecast f ON f.profile=p.digest
 WHERE p.frequency='monthly' AND p.ordinal=ANY(ordinals) AND p.repeated='review' AND p.birth_basis='explicit_rule'
   AND beta.lunar_profile_allowed(p.digest)
   AND NOT EXISTS(SELECT FROM beta.lunar_profile_withdrawal w WHERE w.profile=p.digest)
 ORDER BY 1,2,4;
END $$;

REVOKE ALL ON FUNCTION beta.project_lunar_date(beta.proposal,beta.lunar_forecast,boolean),
 beta.ui_single_date_changes(bigint,bigint,uuid), beta.reserve_held_question(bigint,bigint),
 beta.ui_lunar_dates(bigint,bigint,integer[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.ui_single_date_changes(bigint,bigint,uuid), beta.reserve_held_question(bigint,bigint),
 beta.ui_lunar_dates(bigint,bigint,integer[]) TO personal_gateway;
COMMIT;
