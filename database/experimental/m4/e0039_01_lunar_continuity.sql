-- Lunar continuity: a warning before the checked dates of a rule end, and continuation into the next checked period.
-- Design: docs/engineering/LUNAR-CONTINUITY.md. Two new tables, no stored row changes.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR to_regprocedure('beta.lunar_lookup_windows(text,integer,text,text,text,text,text,timestamptz)') IS NULL
    OR to_regprocedure('beta.lunar_marker_released(uuid,jsonb)') IS NULL
 THEN RAISE EXCEPTION 'e0037 PG17 candidate required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

-- Positions 1 and 2 are the approved Pakshas. Later periods use 0,-1,... for the first and 3,4,... for the second, so
-- position>1 keeps meaning "both Pakshas" everywhere. There is no fixed number of periods.
ALTER TABLE beta.lunar_rule_member DROP CONSTRAINT lunar_rule_member_position_check;

-- The preview of this rule said that it continues by itself.
CREATE TABLE beta.lunar_continuation (rule uuid PRIMARY KEY REFERENCES beta.lunar_generic_rule(rule));
-- One message per rule, kind and end of coverage, reserved before it is sent. A message whose sending began is never repeated.
CREATE TABLE beta.lunar_notice (
 rule uuid NOT NULL REFERENCES beta.lunar_generic_rule(rule),
 kind text NOT NULL CHECK(kind IN ('ending','continued')),
 end_day date NOT NULL,
 ticket uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(),
 chat bigint NOT NULL CHECK(chat>0),
 message bigint CHECK(message>0),
 reserved_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 started_at timestamptz,
 PRIMARY KEY(rule,kind,end_day)
);
REVOKE ALL ON beta.lunar_continuation,beta.lunar_notice FROM PUBLIC;
GRANT SELECT ON beta.lunar_continuation,beta.lunar_notice TO personal_backup;
CREATE TRIGGER journal_sync BEFORE INSERT OR UPDATE OR DELETE ON beta.lunar_notice
 FOR EACH STATEMENT EXECUTE FUNCTION beta.journal_force_sync();

-- The newest period of each Paksha of a rule, the first Paksha first.
CREATE FUNCTION beta.lunar_latest(rule_arg uuid) RETURNS text[]
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT array_agg(x.profile ORDER BY x.second) FROM (
   SELECT DISTINCT ON (m.position>1) m.profile,m.position>1 AS second FROM beta.lunar_rule_member m
   WHERE m.rule=rule_arg ORDER BY m.position>1,abs(m.position-1) DESC) x
$$;
CREATE FUNCTION beta.lunar_end(profiles text[]) RETURNS date
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT min(p.end_day) FROM beta.lunar_profile p WHERE p.digest=ANY(profiles)
$$;

-- The usable period that starts exactly where each one ends, for every Paksha, or NULL. Both Pakshas need the same provenance, as
-- in lunar_pair_profiles.
CREATE FUNCTION beta.lunar_next(profiles text[]) RETURNS text[]
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,pg_temp AS $$
DECLARE d text; p beta.lunar_profile; found_next text[]; result text[]:='{}'; source text; first_source text;
BEGIN
 FOREACH d IN ARRAY profiles LOOP
   SELECT * INTO STRICT p FROM beta.lunar_profile x WHERE x.digest=d;
   WITH windows AS MATERIALIZED (
     SELECT w.* FROM beta.lunar_lookup_windows(p.frequency,p.ordinal,p.month,p.convention,p.intercalation,p.repeated,
       p.birth_basis,clock_timestamp()) w WHERE w.ordinal=p.ordinal AND w.digest<>p.digest
   ) SELECT array_agg(w.digest),min(w.provenance::text) INTO found_next,source FROM windows w WHERE w.first_day=p.end_day
     AND NOT EXISTS(SELECT FROM windows o WHERE o.digest<>w.digest AND o.first_day<w.end_day AND o.end_day>w.first_day)
     -- One lunar date must not be chosen on both sides of the boundary.
     AND NOT EXISTS(SELECT FROM beta.lunar_forecast a JOIN beta.lunar_forecast b ON b.identity=a.identity
                    WHERE a.profile=p.digest AND b.profile=w.digest AND a.selected_day IS NOT NULL AND b.selected_day IS NOT NULL);
   first_source:=coalesce(first_source,source);
   IF cardinality(found_next) IS DISTINCT FROM 1 OR source<>first_source THEN RETURN NULL; END IF;
   result:=result||found_next;
 END LOOP;
 RETURN result;
END $$;

-- How far the adjacent periods after `profiles` go today, and the uncertain dates in them.
CREATE FUNCTION beta.lunar_reach(profiles text[]) RETURNS TABLE(end_day date,withheld bigint)
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,pg_temp AS $$
DECLARE following text[]:=beta.lunar_next(profiles);
BEGIN
 end_day:=beta.lunar_end(profiles); withheld:=0;
 WHILE following IS NOT NULL LOOP
   end_day:=beta.lunar_end(following);
   withheld:=withheld+(SELECT count(*) FROM beta.lunar_forecast f WHERE f.profile=ANY(following) AND f.selected_day IS NULL);
   following:=beta.lunar_next(following);
 END LOOP;
 RETURN NEXT;
END $$;

-- Rolling projection only: add the adjacent periods to a rule whose preview said that it continues.
CREATE FUNCTION beta.lunar_continue(p beta.proposal) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE following text[]; low integer; high integer;
BEGIN
 IF NOT EXISTS(SELECT FROM beta.lunar_continuation c JOIN beta.lunar_generic_rule g USING(rule) WHERE c.rule=p.id AND g.automatic)
    OR EXISTS(SELECT FROM beta.lunar_rule_member m JOIN beta.lunar_profile_withdrawal w USING(profile) WHERE m.rule=p.id)
 THEN RETURN; END IF;
 LOOP
   following:=beta.lunar_next(beta.lunar_latest(p.id));
   EXIT WHEN following IS NULL;
   SELECT min(m.position)-1,max(m.position)+1 INTO low,high FROM beta.lunar_rule_member m WHERE m.rule=p.id;
   INSERT INTO beta.lunar_rule_member(rule,position,profile,first_identity)
   SELECT p.id,CASE n WHEN 1 THEN low ELSE high END,d,(SELECT f.identity FROM beta.lunar_forecast f WHERE f.profile=d
     ORDER BY f.selected_day NULLS LAST,f.anchor LIMIT 1)
   FROM unnest(following) WITH ORDINALITY AS x(d,n);
 END LOOP;
END $$;

-- Four earlier definitions, now over all periods of the rule. For a rule with one period they do what they did.
CREATE OR REPLACE FUNCTION beta.project_generic_lunar(p beta.proposal,rolling boolean) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF NOT beta.lunar_rule_allowed(p.id) THEN
  IF NOT rolling THEN RAISE EXCEPTION 'lunar profile lacks deployment authority' USING ERRCODE='P2001'; END IF;
  UPDATE beta.slot s SET state='cancelled' FROM beta.occurrence o
   WHERE s.occurrence=o.id AND o.rule=p.id AND s.state='pending';
  UPDATE beta.occurrence o SET enabled=false WHERE o.rule=p.id AND o.enabled AND o.starts>clock_timestamp();
  RETURN;
 END IF;
 IF rolling THEN PERFORM beta.lunar_continue(p); END IF;
 PERFORM beta.project_generic_lunar_scope_base(p,rolling);
END $$;

CREATE OR REPLACE FUNCTION beta.project_generic_lunar_scope_base(p beta.proposal, rolling boolean) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE bound beta.lunar_generic_rule; f beta.lunar_forecast; candidate timestamptz; occurrence_id bigint;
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
 FOR f IN SELECT * FROM beta.single_lunar_candidates(p,bound) ORDER BY selected_day
 LOOP
   candidate:=(f.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata';
   PERFORM beta.materialize_candidate(p,candidate,rolling);
   SELECT id INTO occurrence_id FROM beta.occurrence WHERE rule=p.id AND starts=candidate;
   INSERT INTO beta.lunar_generic_occurrence VALUES(p.id,f.profile,f.identity,occurrence_id,
     CASE WHEN occurrence_id IS NULL THEN 'conflict' ELSE 'materialized' END);
 END LOOP;
 IF NOT rolling AND NOT EXISTS(SELECT FROM beta.lunar_generic_occurrence
    WHERE rule=p.id AND identity=bound.first_identity AND occurrence IS NOT NULL)
 THEN RAISE EXCEPTION 'lunar preview expired' USING ERRCODE='P2001'; END IF;
END $$;

CREATE OR REPLACE FUNCTION beta.single_lunar_candidates(p beta.proposal,bound beta.lunar_generic_rule,
 cutoff timestamptz DEFAULT clock_timestamp())
RETURNS SETOF beta.lunar_forecast
LANGUAGE sql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
 SELECT forecast.* FROM beta.lunar_rule_member r JOIN beta.lunar_forecast forecast ON forecast.profile=r.profile
   WHERE r.rule=bound.rule AND forecast.selected_day>=p.starts
   AND forecast.selected_day<=(now() AT TIME ZONE 'Asia/Kolkata')::date+400
   AND (bound.automatic OR forecast.identity=bound.first_identity)
   AND (forecast.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata'>cutoff
   AND NOT EXISTS(SELECT FROM beta.lunar_generic_occurrence m
     WHERE m.rule=p.id AND m.identity=forecast.identity)
   ORDER BY forecast.selected_day
$$;

-- The days both Pakshas cover, each over its adjacent periods. Ready while each Paksha still has a date ahead.
CREATE OR REPLACE FUNCTION beta.paired_lunar_window(p beta.proposal,rolling boolean,cutoff timestamptz)
RETURNS TABLE(common_start date,common_end date,horizon date,ready boolean)
LANGUAGE sql VOLATILE SET search_path=pg_catalog,pg_temp AS $$
 WITH chain AS (
   SELECT m.position>1 AS second,min(q.first_day) AS first_day,max(q.end_day) AS end_day
   FROM beta.lunar_rule_member m JOIN beta.lunar_profile q ON q.digest=m.profile WHERE m.rule=p.id GROUP BY 1
 ), bounds AS (
   SELECT max(c.first_day) AS first_day,min(c.end_day) AS end_day,
          (cutoff AT TIME ZONE 'Asia/Kolkata')::date+400 AS last_day FROM chain c
 )
 SELECT b.first_day,b.end_day,b.last_day,NOT EXISTS(
   SELECT FROM chain c WHERE NOT EXISTS(
     SELECT FROM beta.lunar_rule_member m JOIN beta.lunar_forecast a ON a.profile=m.profile
     WHERE m.rule=p.id AND (m.position>1)=c.second
     AND a.selected_day>=greatest(b.first_day,p.starts) AND a.selected_day<b.end_day
     AND a.selected_day<=b.last_day AND (a.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata'>cutoff
     AND (rolling OR a.identity=m.first_identity)))
 FROM bounds b
$$;

-- Another active schedule with this title and time already covers the days after `profiles`, for every Paksha: it can go on from
-- there, and no known date falls between the end and the day it begins.
CREATE FUNCTION beta.lunar_followed(p beta.proposal,profiles text[]) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 WITH later AS MATERIALIZED (
   SELECT c.rule,max(c.first_day) AS first_day,min(c.end_day) AS end_day FROM (
     SELECT m.rule,min(n.first_day) AS first_day,max(n.end_day) AS end_day
     FROM beta.lunar_rule_member m JOIN beta.lunar_profile n ON n.digest=m.profile GROUP BY m.rule,m.position>1) c GROUP BY c.rule
 )
 SELECT NOT EXISTS(SELECT FROM beta.lunar_profile q WHERE q.digest=ANY(profiles) AND NOT EXISTS(
   SELECT FROM beta.proposal r JOIN beta.lunar_generic_rule g ON g.rule=r.id JOIN beta.lunar_rule_member m ON m.rule=r.id
   JOIN beta.lunar_profile n ON n.digest=m.profile JOIN later w ON w.rule=r.id
   WHERE r.id<>p.id AND r.epoch=p.epoch AND r.state='active' AND g.automatic AND lower(r.title)=lower(p.title) AND r.at_time=p.at_time
     AND (n.frequency,n.ordinal,n.convention,n.intercalation,n.repeated,n.birth_basis)
        =(q.frequency,q.ordinal,q.convention,q.intercalation,q.repeated,q.birth_basis) AND n.month IS NOT DISTINCT FROM q.month
     AND n.first_day<=q.end_day AND n.end_day>q.end_day AND w.end_day>q.end_day AND beta.lunar_rule_allowed(r.id)
     AND NOT EXISTS(SELECT FROM beta.lunar_rule_member x JOIN beta.lunar_profile_withdrawal y USING(profile) WHERE x.rule=r.id)
     AND NOT EXISTS(SELECT FROM beta.lunar_forecast f WHERE f.profile IN (q.digest,n.digest)
                    AND f.selected_day>=beta.lunar_end(profiles) AND f.selected_day<greatest(w.first_day,r.starts))))
$$;

-- Called while a preview is written, before it is sent. Records that this preview says the rule continues by itself.
CREATE FUNCTION beta.ui_lunar_continues(actor bigint,bot_id bigint,proposal_arg uuid) RETURNS TABLE(end_day date,withheld bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 IF NOT EXISTS(SELECT FROM beta.proposal p JOIN beta.lunar_generic_rule g ON g.rule=p.id
               WHERE p.id=proposal_arg AND p.epoch=ep AND g.automatic) THEN RETURN; END IF;
 INSERT INTO beta.lunar_continuation SELECT p.id FROM beta.proposal p JOIN beta.ui_call c ON c.proposal=p.id
  WHERE p.id=proposal_arg AND p.state='pending' AND c.method='sendMessage' AND c.state='reserved' ON CONFLICT DO NOTHING;
 IF NOT EXISTS(SELECT FROM beta.lunar_continuation c WHERE c.rule=proposal_arg) THEN RETURN; END IF;
 RETURN QUERY SELECT * FROM beta.lunar_reach(beta.lunar_latest(proposal_arg));
END $$;

-- The ordinary draft of a rule for the periods after `rule_arg`, with the same choices. No row when there is nothing to continue.
CREATE FUNCTION beta.ui_draft_lunar_next(actor bigint,bot_id bigint,req bigint,rule_arg uuid)
RETURNS TABLE(proposal uuid,ticket uuid,first_days date[],coverage_start date,coverage_end date,withheld bigint,title text,
 at_time time,offsets integer[],duration integer,frequency text,ordinal integer,month text,convention text,intercalation text,repeated text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; p beta.proposal; q beta.lunar_profile; latest text[]; following text[]; d text; f beta.lunar_forecast;
 days date[]:='{}'; identities jsonb[]:='{}'; first_covered date; end_covered date; token uuid; review_ticket uuid;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 SELECT r.* INTO p FROM beta.proposal r JOIN beta.lunar_generic_rule g ON g.rule=r.id
  WHERE r.id=rule_arg AND r.epoch=ep AND r.state='active' AND g.automatic;
 IF NOT FOUND OR EXISTS(SELECT FROM beta.lunar_continuation c WHERE c.rule=p.id) THEN RETURN; END IF;
 latest:=beta.lunar_latest(p.id);
 following:=beta.lunar_next(latest);
 IF following IS NULL OR beta.lunar_followed(p,latest) THEN RETURN; END IF;
 SELECT max(x.first_day),min(x.end_day) INTO first_covered,end_covered FROM beta.lunar_profile x WHERE x.digest=ANY(following);
 FOREACH d IN ARRAY following LOOP
   SELECT a.* INTO f FROM beta.lunar_forecast a WHERE a.profile=d AND a.selected_day>=first_covered AND a.selected_day<end_covered
     AND a.selected_day<=(clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date+400
     AND (a.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata'>clock_timestamp() ORDER BY a.selected_day LIMIT 1;
   IF NOT FOUND THEN RETURN; END IF;
   days:=days||f.selected_day; identities:=identities||f.identity;
 END LOOP;
 token:=beta.draft_v2(actor,req,p.title,'once',(SELECT min(x) FROM unnest(days) x),p.at_time,p.offsets,p.duration_minutes);
 IF NOT EXISTS(SELECT FROM beta.lunar_generic_rule g WHERE g.rule=token) THEN
   INSERT INTO beta.lunar_generic_rule VALUES(token,following[1],identities[1],true);
   IF cardinality(following)=2 THEN INSERT INTO beta.lunar_rule_member VALUES(token,2,following[2],identities[2]); END IF;
 END IF;
 INSERT INTO beta.ui_call(epoch,proposal,method) VALUES(ep,token,'sendMessage') ON CONFLICT DO NOTHING RETURNING id INTO review_ticket;
 SELECT * INTO q FROM beta.lunar_profile x WHERE x.digest=following[1];
 RETURN QUERY SELECT token,review_ticket,days,first_covered,end_covered,(SELECT count(*) FROM beta.lunar_forecast a
     WHERE a.profile=ANY(following) AND a.selected_day IS NULL AND a.anchor>=first_covered AND a.anchor<end_covered),
   p.title,p.at_time,p.offsets,p.duration_minutes,q.frequency,q.ordinal,q.month,q.convention,q.intercalation,q.repeated;
END $$;

-- Reserve the one message that is due now, or return no row. `next_end` is where the next periods end, for an ending rule that
-- needs a tap. `added` and `held` count the dates ahead in the newly added periods. A reservation whose sending never began (the
-- process ended in between) is dropped here, so that message is due again.
CREATE FUNCTION beta.reserve_lunar_notice(actor bigint,bot_id bigint)
RETURNS TABLE(ticket uuid,kind text,rule uuid,title text,at_time time,frequency text,ordinal integer,month text,paired boolean,
 end_day date,next_end date,continues boolean,added bigint,held bigint,first_added date,last_added date)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; p beta.proposal; q beta.lunar_profile; latest text[]; today date; prior date;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 today:=(clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date;
 DELETE FROM beta.lunar_notice n WHERE n.started_at IS NULL AND n.message IS NULL;
 FOR p IN SELECT r.* FROM beta.proposal r JOIN beta.lunar_generic_rule g ON g.rule=r.id
   WHERE r.epoch=ep AND r.state='active' AND g.automatic AND beta.lunar_rule_allowed(r.id) ORDER BY r.request_id LOOP
   latest:=beta.lunar_latest(p.id);
   end_day:=beta.lunar_end(latest);
   CONTINUE WHEN end_day<=today OR EXISTS(SELECT FROM beta.lunar_rule_member m JOIN beta.lunar_profile_withdrawal w USING(profile)
                                          WHERE m.rule=p.id);
   SELECT max(n.end_day) INTO prior FROM beta.lunar_notice n WHERE n.rule=p.id AND n.kind='continued';
   kind:=NULL; next_end:=NULL; added:=0; held:=0; first_added:=NULL; last_added:=NULL;
   continues:=EXISTS(SELECT FROM beta.lunar_continuation c WHERE c.rule=p.id);
   IF (prior IS NULL OR prior<end_day) AND EXISTS(SELECT FROM beta.lunar_rule_member m WHERE m.rule=p.id AND m.position NOT IN (1,2)) THEN
     kind:='continued';
     SELECT count(o.id),count(*)-count(o.id),min(f.selected_day) FILTER (WHERE o.id IS NOT NULL),
            max(f.selected_day) FILTER (WHERE o.id IS NOT NULL)
     INTO added,held,first_added,last_added
     FROM beta.lunar_rule_member m JOIN beta.lunar_profile w ON w.digest=m.profile JOIN beta.lunar_forecast f ON f.profile=m.profile
     LEFT JOIN beta.occurrence o ON o.rule=p.id AND o.enabled AND o.starts=(f.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata'
     WHERE m.rule=p.id AND m.position NOT IN (1,2) AND (prior IS NULL OR w.first_day>=prior)
       AND f.selected_day<reserve_lunar_notice.end_day AND f.selected_day<=today+400
       AND (f.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata'>clock_timestamp();
   ELSIF end_day-1-today<=14
     AND NOT EXISTS(SELECT FROM beta.lunar_notice n WHERE n.rule=p.id AND n.kind='ending' AND n.end_day=reserve_lunar_notice.end_day)
     AND NOT beta.lunar_followed(p,latest) THEN
     IF beta.lunar_next(latest) IS NOT NULL THEN
       CONTINUE WHEN continues AND end_day-1-today>7;      -- the next projection continues it, unless that keeps failing
       IF NOT continues THEN SELECT r.end_day INTO next_end FROM beta.lunar_reach(latest) r; END IF;
     END IF;
     kind:='ending';
   END IF;
   CONTINUE WHEN kind IS NULL;
   INSERT INTO beta.lunar_notice(rule,kind,end_day,chat) VALUES(p.id,kind,end_day,actor) RETURNING lunar_notice.ticket INTO ticket;
   SELECT * INTO q FROM beta.lunar_profile x WHERE x.digest=latest[1];
   rule:=p.id; title:=p.title; at_time:=p.at_time; frequency:=q.frequency; ordinal:=q.ordinal; month:=q.month;
   paired:=cardinality(latest)=2;
   RETURN NEXT; RETURN;
 END LOOP;
END $$;

-- Called immediately before the message goes to Telegram.
CREATE FUNCTION beta.start_lunar_notice(actor bigint,bot_id bigint,ticket_arg uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 PERFORM beta.ui_owner(actor,bot_id);
 UPDATE beta.lunar_notice n SET started_at=clock_timestamp()
  WHERE n.ticket=ticket_arg AND n.chat=actor AND n.message IS NULL AND n.started_at IS NULL;
 RETURN FOUND;
END $$;

-- The delivered message, or NULL when Telegram certainly got nothing: then the message is due again.
CREATE FUNCTION beta.finish_lunar_notice(actor bigint,bot_id bigint,ticket_arg uuid,message_arg bigint) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 PERFORM beta.ui_owner(actor,bot_id);
 IF message_arg IS NULL THEN
   DELETE FROM beta.lunar_notice n WHERE n.ticket=ticket_arg AND n.chat=actor AND n.message IS NULL;
 ELSE
   UPDATE beta.lunar_notice n SET message=message_arg WHERE n.ticket=ticket_arg AND n.chat=actor AND n.message IS NULL;
 END IF;
 RETURN FOUND;
END $$;

-- As in 0012, but an error in one schedule leaves only that schedule as it was: the others and the due reminders go on. The worker
-- turns the warning into a log line and a line in /status.
CREATE OR REPLACE FUNCTION beta.roll_forward() RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE p beta.proposal;
BEGIN
 IF NOT beta.owned('personal_worker') THEN RAISE EXCEPTION 'worker fenced'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 IF NOT EXISTS(SELECT FROM beta.authority WHERE enabled FOR SHARE)
 THEN RAISE EXCEPTION 'worker fenced'; END IF;
 DELETE FROM beta.projection_conflict WHERE starts<=now();
 FOR p IN SELECT r.* FROM beta.proposal r JOIN beta.authority a ON a.epoch=r.epoch
          WHERE r.state='active' ORDER BY r.id FOR UPDATE OF r LOOP
   BEGIN
     IF EXISTS(SELECT FROM beta.lunar_generic_rule WHERE rule=p.id) THEN
       PERFORM beta.project_generic_lunar(p,true);
     ELSE
       PERFORM beta.project_candidates(p,true);
       PERFORM beta.project_lunar(p);
     END IF;
   EXCEPTION WHEN OTHERS THEN RAISE WARNING 'projection failed: % %',p.id,SQLSTATE;
   END;
 END LOOP;
END $$;

REVOKE ALL ON FUNCTION beta.lunar_latest(uuid),beta.lunar_end(text[]),beta.lunar_next(text[]),beta.lunar_reach(text[]),
 beta.lunar_continue(beta.proposal),beta.lunar_followed(beta.proposal,text[]),beta.ui_lunar_continues(bigint,bigint,uuid),
 beta.ui_draft_lunar_next(bigint,bigint,bigint,uuid),beta.reserve_lunar_notice(bigint,bigint),
 beta.start_lunar_notice(bigint,bigint,uuid),beta.finish_lunar_notice(bigint,bigint,uuid,bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.ui_lunar_continues(bigint,bigint,uuid),beta.ui_draft_lunar_next(bigint,bigint,bigint,uuid),
 beta.reserve_lunar_notice(bigint,bigint),beta.start_lunar_notice(bigint,bigint,uuid),
 beta.finish_lunar_notice(bigint,bigint,uuid,bigint) TO personal_gateway;
COMMIT;
