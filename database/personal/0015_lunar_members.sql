BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
SET LOCAL ROLE personal_executor;

-- The existing rule remains the proposal anchor. Every occurrence, including
-- historical single-profile occurrences, must reference a bound member.
CREATE TABLE beta.lunar_rule_member (
 rule uuid NOT NULL REFERENCES beta.lunar_generic_rule(rule),
 position smallint NOT NULL CHECK(position BETWEEN 1 AND 4),
 profile text NOT NULL REFERENCES beta.lunar_profile,
 first_identity jsonb NOT NULL,
 PRIMARY KEY(rule,position), UNIQUE(rule,profile),
 FOREIGN KEY(profile,first_identity) REFERENCES beta.lunar_forecast(profile,identity)
);
INSERT INTO beta.lunar_rule_member(rule,position,profile,first_identity)
 SELECT rule,1,profile,first_identity FROM beta.lunar_generic_rule;
ALTER TABLE beta.lunar_generic_occurrence DROP CONSTRAINT lunar_generic_occurrence_rule_profile_fkey,
 ADD FOREIGN KEY(rule,profile) REFERENCES beta.lunar_rule_member(rule,profile);
CREATE INDEX lunar_rule_member_profile ON beta.lunar_rule_member(profile,rule);
CREATE TRIGGER lunar_member_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON beta.lunar_rule_member
 FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
CREATE FUNCTION beta.bind_primary_lunar_member() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 INSERT INTO beta.lunar_rule_member VALUES(NEW.rule,1,NEW.profile,NEW.first_identity);
 RETURN NEW;
END $$;
CREATE TRIGGER bind_primary_lunar_member AFTER INSERT ON beta.lunar_generic_rule
 FOR EACH ROW EXECUTE FUNCTION beta.bind_primary_lunar_member();
GRANT SELECT ON beta.lunar_rule_member TO personal_backup;

-- For single-profile requests, retain the old entry point and exclude replay
-- of a compound request through it. The wrapper retains its original grants.
ALTER FUNCTION beta.ui_draft_generic_lunar(bigint,bigint,bigint,text,text,boolean,time,integer[],integer)
 RENAME TO draft_single_lunar;
REVOKE EXECUTE ON FUNCTION beta.draft_single_lunar(bigint,bigint,bigint,text,text,boolean,time,integer[],integer)
 FROM personal_gateway;
CREATE FUNCTION beta.ui_draft_generic_lunar(actor bigint,bot_id bigint,req bigint,title_arg text,
 profile_arg text,automatic_arg boolean,tod time,offs integer[],duration integer)
RETURNS TABLE(proposal uuid,ticket uuid,first_day date,end_day date,description text,withheld bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 PERFORM beta.ui_owner(actor,bot_id);
 IF EXISTS(SELECT FROM beta.proposal p JOIN beta.lunar_rule_member m ON m.rule=p.id
           WHERE p.request_id=req AND m.position>1) THEN
   RAISE EXCEPTION 'compound lunar request requires its original members';
 END IF;
 RETURN QUERY SELECT * FROM beta.draft_single_lunar(actor,bot_id,req,title_arg,profile_arg,
                                                     automatic_arg,tod,offs,duration);
END $$;
GRANT EXECUTE ON FUNCTION beta.ui_draft_generic_lunar(bigint,bigint,bigint,text,text,boolean,time,integer[],integer)
 TO personal_gateway;

-- This entry point admits exactly two complementary ordinals of one Tithi.
-- Both lookups and binding share the lock with publication and withdrawal.
CREATE FUNCTION beta.ui_draft_lunar_pair(actor bigint,bot_id bigint,req bigint,title_arg text,
 freq text,tithi integer,month_arg text,convention_arg text,kind text,repeat_arg text,basis text,
 automatic_arg boolean,tod time,offs integer[],duration integer)
RETURNS TABLE(proposal uuid,ticket uuid,shukla_day date,krishna_day date,
 coverage_start date,coverage_end date,withheld bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; old beta.proposal; bound beta.lunar_generic_rule;
 profiles text[]; member_profiles text[]:=ARRAY[]::text[];
 first_days date[]:=ARRAY[]::date[];
 first_identities jsonb[]:=ARRAY[]::jsonb[];
 member_row beta.lunar_forecast; common_start date; common_end date;
 token uuid; review_ticket uuid; member_index integer; cutoff timestamptz;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 IF tithi IS NULL OR tithi NOT BETWEEN 1 AND 15 OR automatic_arg IS NULL
    OR tod IS NULL OR extract(second FROM tod)<>0 THEN
   RAISE EXCEPTION 'valid Tithi, explicit lunar approval policy and minute required';
 END IF;

 SELECT * INTO old FROM beta.proposal p WHERE p.request_id=req;
 IF FOUND THEN
   SELECT * INTO bound FROM beta.lunar_generic_rule g WHERE g.rule=old.id;
   SELECT array_agg(m.profile ORDER BY m.position) INTO member_profiles
     FROM beta.lunar_rule_member m WHERE m.rule=old.id;
   IF cardinality(member_profiles) IS DISTINCT FROM 2
      OR (old.epoch,bound.automatic) IS DISTINCT FROM (ep,automatic_arg)
      OR EXISTS(SELECT FROM unnest(member_profiles) WITH ORDINALITY AS m(digest,position)
                JOIN beta.lunar_profile p USING(digest)
                WHERE (p.ordinal,p.frequency,p.month,p.convention,p.intercalation,p.repeated,p.birth_basis)
                IS DISTINCT FROM (tithi+(m.position::integer-1)*15,freq,month_arg,convention_arg,kind,repeat_arg,basis))
   THEN RAISE EXCEPTION 'compound lunar request mismatch'; END IF;
 ELSE
   FOR member_index IN 1..2 LOOP
     SELECT array_agg(m.profile_digest) INTO profiles FROM beta.ui_matching_lunar_profiles(
       actor,bot_id,freq,tithi+(member_index-1)*15,month_arg,convention_arg,kind,repeat_arg,basis,tod) m;
     IF cardinality(profiles) IS DISTINCT FROM 1 THEN RETURN; END IF;
     member_profiles:=array_append(member_profiles,profiles[1]);
   END LOOP;

   -- Match provenance as well as the typed rule. Only the ordinal and forecast
   -- differ. Independently admitted windows are intersected below.
   IF (SELECT count(DISTINCT (p.artifact::jsonb - ARRAY['first','end','rule','forecasts']))
        FROM beta.lunar_profile p WHERE p.digest=ANY(member_profiles))<>1 THEN RETURN; END IF;
 END IF;

 SELECT max(p.first_day),min(p.end_day) INTO common_start,common_end
   FROM beta.lunar_profile p WHERE p.digest=ANY(member_profiles);
 IF old.id IS NULL THEN
   cutoff:=clock_timestamp();
   FOR member_index IN 1..2 LOOP
     SELECT f.* INTO member_row FROM beta.lunar_forecast f
      WHERE f.profile=member_profiles[member_index] AND f.selected_day>=common_start
        AND f.selected_day<common_end AND f.selected_day<=(cutoff AT TIME ZONE 'Asia/Kolkata')::date+400
        AND (f.selected_day+tod) AT TIME ZONE 'Asia/Kolkata'>cutoff
      ORDER BY f.selected_day LIMIT 1;
     IF NOT FOUND THEN RETURN; END IF;
     first_days:=array_append(first_days,member_row.selected_day);
     first_identities:=array_append(first_identities,member_row.identity);
   END LOOP;
   -- Two different identities cannot share one appointment start.
   IF EXISTS(SELECT FROM beta.lunar_forecast f WHERE f.profile=ANY(member_profiles)
       AND f.selected_day>=common_start AND f.selected_day<common_end
       AND (f.selected_day+tod) AT TIME ZONE 'Asia/Kolkata'>cutoff
       GROUP BY f.selected_day HAVING count(*)>1) THEN RETURN; END IF;
 ELSE
   FOR member_row IN SELECT f.* FROM beta.lunar_rule_member m
     JOIN beta.lunar_forecast f ON (f.profile,f.identity)=(m.profile,m.first_identity)
     WHERE m.rule=old.id ORDER BY m.position
   LOOP
     first_days:=array_append(first_days,member_row.selected_day);
     first_identities:=array_append(first_identities,member_row.identity);
   END LOOP;
 END IF;

 token:=beta.draft_v2(actor,req,title_arg,'once',
   least(first_days[1],first_days[2]),tod,offs,duration);
 IF old.id IS NULL THEN
   INSERT INTO beta.lunar_generic_rule VALUES(token,member_profiles[1],first_identities[1],automatic_arg);
   INSERT INTO beta.lunar_rule_member VALUES(token,2,member_profiles[2],first_identities[2]);
 END IF;
 INSERT INTO beta.ui_call(epoch,proposal,method) VALUES(ep,token,'sendMessage')
 ON CONFLICT DO NOTHING RETURNING id INTO review_ticket;
 RETURN QUERY SELECT token,review_ticket,first_days[1],first_days[2],
   common_start,common_end,(SELECT count(*) FROM beta.lunar_forecast f
     WHERE f.profile=ANY(member_profiles) AND f.selected_day IS NULL
       AND f.anchor>=common_start AND f.anchor<common_end);
END $$;
GRANT EXECUTE ON FUNCTION beta.ui_draft_lunar_pair(bigint,bigint,bigint,text,text,integer,text,text,text,text,text,
 boolean,time,integer[],integer) TO personal_gateway;

CREATE FUNCTION beta.project_lunar_members(p beta.proposal, rolling boolean) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE common_start date; common_end date; horizon date; ready integer;
 automatic boolean; f beta.lunar_forecast; candidate timestamptz; occurrence_id bigint;
 violated text; cutoff timestamptz:=clock_timestamp();
BEGIN
 SELECT g.automatic INTO STRICT automatic FROM beta.lunar_generic_rule g WHERE g.rule=p.id;
 IF rolling AND NOT automatic THEN RETURN; END IF;
 IF EXISTS(SELECT FROM beta.lunar_rule_member m JOIN beta.lunar_profile_withdrawal w USING(profile)
           WHERE m.rule=p.id)
 THEN
   IF NOT rolling THEN RAISE EXCEPTION 'lunar member withdrawn' USING ERRCODE='P2001'; END IF;
   RETURN;
 END IF;
 IF EXISTS(SELECT FROM beta.lunar_generic_occurrence o WHERE o.rule=p.id AND o.disposition='conflict')
 THEN
   IF NOT rolling THEN RAISE EXCEPTION 'lunar recurrence needs review' USING ERRCODE='P2001'; END IF;
   RETURN;
 END IF;

 SELECT max(q.first_day),min(q.end_day) INTO common_start,common_end
   FROM beta.lunar_rule_member m JOIN beta.lunar_profile q ON q.digest=m.profile WHERE m.rule=p.id;
 horizon:=(cutoff AT TIME ZONE 'Asia/Kolkata')::date+400;
 SELECT count(*) INTO ready FROM beta.lunar_rule_member m WHERE m.rule=p.id AND EXISTS(
   SELECT FROM beta.lunar_forecast a WHERE a.profile=m.profile
   AND a.selected_day>=greatest(common_start,p.starts) AND a.selected_day<common_end
   AND a.selected_day<=horizon AND (a.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata'>cutoff
   AND (rolling OR a.identity=m.first_identity));
 IF ready<>(SELECT count(*) FROM beta.lunar_rule_member m WHERE m.rule=p.id) THEN
   IF NOT rolling THEN RAISE EXCEPTION 'lunar member preview expired' USING ERRCODE='P2001'; END IF;
   RETURN;
 END IF;

 -- This block is a subtransaction. A rolling conflict withholds the entire
 -- new batch, keeping a sticky marker instead of retrying a subset later.
 BEGIN
   FOR f IN SELECT a.* FROM beta.lunar_rule_member m
      JOIN beta.lunar_forecast a ON a.profile=m.profile
     WHERE m.rule=p.id AND a.selected_day>=greatest(common_start,p.starts)
       AND a.selected_day<common_end AND a.selected_day<=horizon
       AND (automatic OR a.identity=m.first_identity)
       AND (a.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata'>cutoff
       AND NOT EXISTS(SELECT FROM beta.lunar_generic_occurrence o WHERE o.rule=p.id AND o.identity=a.identity)
     ORDER BY a.selected_day,a.profile
   LOOP
     candidate:=(f.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata';
     PERFORM beta.materialize_candidate(p,candidate,false);
     SELECT o.id INTO STRICT occurrence_id FROM beta.occurrence o WHERE o.rule=p.id AND o.starts=candidate;
     INSERT INTO beta.lunar_generic_occurrence VALUES(p.id,f.profile,f.identity,occurrence_id,'materialized');
   END LOOP;
 EXCEPTION WHEN unique_violation OR exclusion_violation THEN
   GET STACKED DIAGNOSTICS violated=CONSTRAINT_NAME;
   IF NOT rolling OR violated NOT IN ('beta_active_start','beta_active_duration') THEN RAISE; END IF;
   INSERT INTO beta.projection_conflict VALUES(p.id,candidate,p.revision)
     ON CONFLICT(rule,starts) DO UPDATE SET revision=excluded.revision;
   INSERT INTO beta.lunar_generic_occurrence VALUES(p.id,f.profile,f.identity,NULL,'conflict');
 END;
 IF NOT rolling AND EXISTS(SELECT FROM beta.lunar_rule_member m WHERE m.rule=p.id
     AND NOT EXISTS(SELECT FROM beta.lunar_generic_occurrence o WHERE o.rule=p.id
       AND (o.profile,o.identity)=(m.profile,m.first_identity) AND o.occurrence IS NOT NULL)) THEN
   RAISE EXCEPTION 'lunar member preview expired' USING ERRCODE='P2001';
 END IF;
END $$;

CREATE OR REPLACE FUNCTION beta.project_generic_lunar(p beta.proposal, rolling boolean) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE bound beta.lunar_generic_rule; f beta.lunar_forecast; candidate timestamptz; occurrence_id bigint;
BEGIN
 IF EXISTS(SELECT FROM beta.lunar_rule_member WHERE rule=p.id AND position>1) THEN
   PERFORM beta.project_lunar_members(p,rolling);
   RETURN;
 END IF;
 SELECT * INTO STRICT bound FROM beta.lunar_generic_rule WHERE rule=p.id;
 IF EXISTS(SELECT FROM beta.lunar_profile_withdrawal WHERE profile=bound.profile) THEN
   IF NOT rolling THEN RAISE EXCEPTION 'lunar profile withdrawn' USING ERRCODE='P2001'; END IF;
   RETURN;
 END IF;
 IF rolling AND NOT bound.automatic THEN RETURN; END IF;
 FOR f IN SELECT forecast.* FROM beta.lunar_forecast forecast
   WHERE forecast.profile=bound.profile AND forecast.selected_day>=p.starts
   AND forecast.selected_day<=(now() AT TIME ZONE 'Asia/Kolkata')::date+400
   AND (bound.automatic OR forecast.identity=bound.first_identity)
   AND (forecast.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata'>clock_timestamp()
   AND NOT EXISTS(SELECT FROM beta.lunar_generic_occurrence m
     WHERE m.rule=p.id AND m.identity=forecast.identity)
   ORDER BY forecast.selected_day
 LOOP
   candidate:=(f.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata';
   PERFORM beta.materialize_candidate(p,candidate,rolling);
   SELECT id INTO occurrence_id FROM beta.occurrence WHERE rule=p.id AND starts=candidate;
   INSERT INTO beta.lunar_generic_occurrence VALUES(p.id,bound.profile,f.identity,occurrence_id,
     CASE WHEN occurrence_id IS NULL THEN 'conflict' ELSE 'materialized' END);
 END LOOP;
 IF NOT rolling AND NOT EXISTS(SELECT FROM beta.lunar_generic_occurrence
    WHERE rule=p.id AND identity=bound.first_identity AND occurrence IS NOT NULL)
 THEN RAISE EXCEPTION 'lunar preview expired' USING ERRCODE='P2001'; END IF;
END $$;

CREATE OR REPLACE FUNCTION beta.withdraw_synthetic_lunar(profile_arg text) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF session_user<>'personal_lunar_publisher' THEN RAISE EXCEPTION 'publisher required' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 IF EXISTS(SELECT FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence
    JOIN beta.lunar_rule_member g ON g.rule=o.rule WHERE g.profile=profile_arg AND s.state='sending')
 THEN RAISE EXCEPTION 'lunar delivery in flight'; END IF;
 INSERT INTO beta.lunar_profile_withdrawal(profile) VALUES(profile_arg)
 ON CONFLICT DO NOTHING;
 IF NOT FOUND THEN RETURN false; END IF;
 UPDATE beta.slot s SET state='cancelled' FROM beta.occurrence o JOIN beta.lunar_rule_member g ON g.rule=o.rule
 WHERE s.occurrence=o.id AND g.profile=profile_arg AND s.state='pending';
 UPDATE beta.occurrence o SET enabled=false FROM beta.lunar_rule_member g
 WHERE g.rule=o.rule AND g.profile=profile_arg AND o.enabled AND o.starts>clock_timestamp();
 RETURN true;
END $$;

CREATE OR REPLACE FUNCTION beta.ui_rule_page_v2(actor bigint,bot_id bigint,page integer)
RETURNS TABLE(id uuid,revision integer,title text,frequency text,starts date,at_time time,
              offsets integer[],next_start timestamptz,duration_minutes integer,total bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid;
BEGIN
 ep:=beta.ui_owner(actor,bot_id);
 IF page IS NULL OR page NOT BETWEEN 1 AND 17 THEN RAISE EXCEPTION 'invalid rule page'; END IF;
 RETURN QUERY WITH rules AS (
   SELECT p.* FROM beta.proposal p WHERE p.epoch=ep AND p.state='active'
   AND (p.frequency<>'once' OR EXISTS(SELECT FROM beta.lunar_generic_rule g WHERE g.rule=p.id) OR EXISTS(SELECT FROM beta.lunar_schedule l WHERE l.rule=p.id AND l.annual)
        OR EXISTS(SELECT FROM beta.monthly_dashami_rule m WHERE m.rule=p.id)
        OR EXISTS(SELECT FROM beta.occurrence o WHERE o.rule=p.id AND o.enabled AND o.starts>now()))
   ORDER BY p.starts,p.at_time,p.id LIMIT 100
 ), visible AS (
   SELECT p.*,count(*) OVER () AS total FROM rules p ORDER BY p.starts,p.at_time,p.id
   OFFSET ((page-1)*6) LIMIT (CASE WHEN page=17 THEN 4 ELSE 6 END)
 )
 SELECT p.id,p.revision,p.title,CASE WHEN g.rule IS NOT NULL THEN 'lunar '||q.frequency
              ||CASE WHEN EXISTS(SELECT FROM beta.lunar_rule_member s WHERE s.rule=p.id AND s.position>1)
                       THEN ' · both Pakshas' ELSE '' END
              ||CASE WHEN EXISTS(SELECT FROM beta.lunar_rule_member s
                  JOIN beta.lunar_profile_withdrawal w USING(profile) WHERE s.rule=p.id)
                       THEN ' (withdrawn)' ELSE '' END
      WHEN m.rule IS NOT NULL THEN 'lunar monthly'
      WHEN l.annual THEN 'lunar annual' WHEN l.rule IS NOT NULL THEN 'lunar once'
      ELSE p.frequency END,p.starts,p.at_time,p.offsets,
      (SELECT min(o.starts) FROM beta.occurrence o WHERE o.rule=p.id AND o.enabled AND o.starts>now()),p.duration_minutes,p.total
 FROM visible p LEFT JOIN beta.lunar_schedule l ON l.rule=p.id
 LEFT JOIN beta.lunar_generic_rule g ON g.rule=p.id
 LEFT JOIN beta.lunar_profile q ON q.digest=g.profile
 LEFT JOIN beta.monthly_dashami_rule m ON m.rule=p.id ORDER BY p.starts,p.at_time,p.id;
END $$;

COMMIT;
