BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate'
 OR current_setting('server_version_num')::int/10000<>17
 OR to_regclass('beta.gregorian_occurrence_edit') IS NULL
 THEN RAISE EXCEPTION 'personal PG17 after Gregorian recurrence required'; END IF;
END $$;
SET LOCAL ROLE personal_executor;

-- Consider the complete typed rule and deployment scope before selection.
-- Keep future-relevant profiles with withheld rows in the ambiguity check.
CREATE FUNCTION beta.lunar_lookup_windows(frequency_arg text,tithi_arg integer,month_arg text,
 convention_arg text,intercalation_arg text,repeated_arg text,birth_basis_arg text,cutoff timestamptz)
RETURNS TABLE(digest text,ordinal integer,first_day date,end_day date,provenance jsonb)
LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT p.digest,p.ordinal,p.first_day,p.end_day,
        p.artifact::jsonb - ARRAY['first','end','rule','forecasts']
 FROM beta.lunar_profile p
 WHERE p.frequency=frequency_arg AND p.ordinal IN (tithi_arg,tithi_arg+15)
   AND p.month IS NOT DISTINCT FROM month_arg AND p.convention=convention_arg
   AND p.intercalation=intercalation_arg AND p.repeated=repeated_arg AND p.birth_basis=birth_basis_arg
   AND p.end_day>(cutoff AT TIME ZONE 'Asia/Kolkata')::date
   AND p.first_day<=(cutoff AT TIME ZONE 'Asia/Kolkata')::date+400
   AND beta.lunar_profile_allowed(p.digest)
   AND NOT EXISTS(SELECT FROM beta.lunar_profile_withdrawal w WHERE w.profile=p.digest)
$$;

CREATE FUNCTION beta.lunar_window_first(profile_arg text,first_arg date,end_arg date,tod time,cutoff timestamptz)
RETURNS date LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 SELECT min(f.selected_day) FROM beta.lunar_forecast f
 WHERE f.profile=profile_arg AND f.selected_day>=first_arg AND f.selected_day<end_arg
   AND f.selected_day<=(cutoff AT TIME ZONE 'Asia/Kolkata')::date+400
   AND (f.selected_day+tod) AT TIME ZONE 'Asia/Kolkata'>cutoff
$$;

CREATE OR REPLACE FUNCTION beta.ui_matching_lunar_profiles(actor bigint,bot_id bigint,frequency_arg text,ordinal_arg integer,
 month_arg text,convention_arg text,intercalation_arg text,repeated_arg text,birth_basis_arg text,tod time)
RETURNS TABLE(profile_digest text) LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE cutoff timestamptz;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 PERFORM beta.ui_owner(actor,bot_id);
 IF tod IS NULL OR frequency_arg NOT IN ('monthly','annual') OR ordinal_arg NOT BETWEEN 1 AND 30
 THEN RAISE EXCEPTION 'invalid lunar lookup'; END IF;
 cutoff:=clock_timestamp();

 -- A later disjoint window cannot make the first eligible one ambiguous.
 -- Return two digests for overlapping windows so existing callers fail closed.
 RETURN QUERY
 WITH windows AS MATERIALIZED (
   SELECT w.*,beta.lunar_window_first(w.digest,w.first_day,w.end_day,tod,cutoff) AS day
   FROM beta.lunar_lookup_windows(frequency_arg,ordinal_arg,month_arg,convention_arg,intercalation_arg,
                                  repeated_arg,birth_basis_arg,cutoff) w
   WHERE w.ordinal=ordinal_arg
 ), earliest AS (
   SELECT * FROM windows w WHERE w.day IS NOT NULL ORDER BY w.day,w.first_day,w.digest LIMIT 1
 )
 SELECT w.digest FROM earliest a CROSS JOIN windows w
 WHERE w.first_day<a.end_day AND w.end_day>a.first_day
 ORDER BY w.day NULLS LAST,w.first_day,w.digest LIMIT 2;
END $$;
REVOKE ALL ON FUNCTION beta.ui_matching_lunar_profiles(bigint,bigint,text,integer,text,text,text,text,text,time) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION beta.ui_matching_lunar_profiles(bigint,bigint,text,integer,text,text,text,text,text,time) TO personal_gateway;

-- A pair can move to a later common window when just one member remains
-- in the earlier window. Both identities must start within the same intersection.
CREATE FUNCTION beta.lunar_pair_profiles(freq text,tithi integer,month_arg text,convention_arg text,
 kind text,repeat_arg text,basis text,tod time,cutoff timestamptz)
RETURNS TABLE(shukla text,krishna text) LANGUAGE sql STABLE SET search_path=pg_catalog,pg_temp AS $$
 WITH windows AS MATERIALIZED (
   SELECT * FROM beta.lunar_lookup_windows(freq,tithi,month_arg,convention_arg,kind,repeat_arg,basis,cutoff)
 ), first_pair AS (
   SELECT s.digest AS shukla,k.digest AS krishna,s.first_day AS s_first,s.end_day AS s_end,
          k.first_day AS k_first,k.end_day AS k_end
   FROM windows s JOIN windows k ON s.ordinal=tithi AND k.ordinal=tithi+15 AND k.provenance=s.provenance
   CROSS JOIN LATERAL (SELECT greatest(s.first_day,k.first_day) AS lo,least(s.end_day,k.end_day) AS hi) common
   WHERE common.lo<common.hi
     AND beta.lunar_window_first(s.digest,common.lo,common.hi,tod,cutoff) IS NOT NULL
     AND beta.lunar_window_first(k.digest,common.lo,common.hi,tod,cutoff) IS NOT NULL
   ORDER BY common.lo,common.hi,s.digest,k.digest LIMIT 1
 )
 SELECT f.shukla,f.krishna FROM first_pair f
 WHERE NOT EXISTS (
   SELECT FROM windows w WHERE
     (w.ordinal=tithi AND w.digest<>f.shukla AND w.first_day<f.s_end AND w.end_day>f.s_first)
     OR (w.ordinal=tithi+15 AND w.digest<>f.krishna AND w.first_day<f.k_end AND w.end_day>f.k_first)
 )
$$;
REVOKE ALL ON FUNCTION beta.lunar_lookup_windows(text,integer,text,text,text,text,text,timestamptz),
 beta.lunar_window_first(text,date,date,time,timestamptz),
 beta.lunar_pair_profiles(text,integer,text,text,text,text,text,time,timestamptz) FROM PUBLIC;

-- Keep the accepted replay and insertion contract. Only new proposals resolve
-- a fresh profile pair, under the existing publication/withdrawal lock.
CREATE OR REPLACE FUNCTION beta.draft_lunar_pair_scope_base(actor bigint,bot_id bigint,req bigint,title_arg text,
 freq text,tithi integer,month_arg text,convention_arg text,kind text,repeat_arg text,basis text,
 automatic_arg boolean,tod time,offs integer[],duration integer)
RETURNS TABLE(proposal uuid,ticket uuid,shukla_day date,krishna_day date,
 coverage_start date,coverage_end date,withheld bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ep uuid; old beta.proposal; bound beta.lunar_generic_rule;
 member_profiles text[]:=ARRAY[]::text[];
 first_days date[]:=ARRAY[]::date[];
 first_identities jsonb[]:=ARRAY[]::jsonb[];
 member_row beta.lunar_forecast; common_start date; common_end date;
 token uuid; review_ticket uuid; member_index integer; cutoff timestamptz;
BEGIN
 IF NOT beta.owned('personal_gateway') THEN RAISE EXCEPTION 'gateway fenced'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 ep:=beta.ui_owner(actor,bot_id);
 IF tithi IS NULL OR tithi NOT BETWEEN 1 AND 15 OR automatic_arg IS NULL
    OR freq NOT IN ('monthly','annual')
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
   cutoff:=clock_timestamp();
   SELECT ARRAY[w.shukla,w.krishna] INTO member_profiles
   FROM beta.lunar_pair_profiles(freq,tithi,month_arg,convention_arg,kind,repeat_arg,basis,tod,cutoff) w;
   IF NOT FOUND THEN RETURN; END IF;
 END IF;

 SELECT max(p.first_day),min(p.end_day) INTO common_start,common_end
   FROM beta.lunar_profile p WHERE p.digest=ANY(member_profiles);
 IF old.id IS NULL THEN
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
REVOKE ALL ON FUNCTION beta.draft_lunar_pair_scope_base(bigint,bigint,bigint,text,text,integer,text,text,text,text,text,
 boolean,time,integer[],integer) FROM PUBLIC;
COMMIT;
