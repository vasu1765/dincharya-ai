DO $$
BEGIN
 IF NOT has_function_privilege('personal_gateway',
      'beta.ui_matching_lunar_profiles(bigint,bigint,text,integer,text,text,text,text,text,time)','EXECUTE')
 OR has_function_privilege('personal_worker',
      'beta.ui_matching_lunar_profiles(bigint,bigint,text,integer,text,text,text,text,text,time)','EXECUTE')
 OR has_function_privilege('personal_gateway',
      'beta.project_lunar_members(beta.proposal,boolean)','EXECUTE')
 OR has_table_privilege('personal_gateway','beta.lunar_rule_member','INSERT')
 OR NOT has_table_privilege('personal_backup','beta.lunar_rule_member','SELECT')
 OR (SELECT count(*) FROM beta.lunar_rule_member m
       JOIN beta.lunar_generic_occurrence g USING(rule,profile)
       JOIN beta.proposal p ON p.id=m.rule WHERE p.request_id=1401)<>1
 THEN RAISE EXCEPTION 'lookup privilege or legacy upgrade failure'; END IF;
END $$;

DO $$
DECLARE target_rule uuid; blocked boolean;
BEGIN
 SELECT m.rule INTO STRICT target_rule FROM beta.lunar_rule_member m
 JOIN beta.proposal p ON p.id=m.rule WHERE p.request_id=1401;
 blocked:=false;
 BEGIN
   UPDATE beta.lunar_rule_member SET position=2 WHERE rule=target_rule;
 EXCEPTION WHEN raise_exception THEN blocked:=true;
 END;
 IF NOT blocked THEN RAISE EXCEPTION 'member update was not rejected'; END IF;
 blocked:=false;
 BEGIN
   DELETE FROM beta.lunar_rule_member WHERE rule=target_rule;
 EXCEPTION WHEN raise_exception THEN blocked:=true;
 END;
 IF NOT blocked THEN RAISE EXCEPTION 'member deletion was not rejected'; END IF;
END $$;

SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.acquire();
DO $$
DECLARE rec record; replay record; outcome text; ordinal integer;
 d date:=(now() AT TIME ZONE 'Asia/Kolkata')::date;
BEGIN
 IF (SELECT count(*) FROM beta.ui_matching_lunar_profiles(101,102,'monthly',13,
        NULL,'purnimanta','ordinary','review','explicit_rule','06:00'))<>2
 THEN RAISE EXCEPTION 'ambiguous lookup not reported'; END IF;
 BEGIN
   PERFORM beta.ui_matching_lunar_profiles(103,102,'monthly',11,
        NULL,'purnimanta','ordinary','review','explicit_rule','06:00');
   RAISE EXCEPTION 'foreign lookup accepted' USING ERRCODE='P9999';
 EXCEPTION WHEN no_data_found THEN NULL;
 END;
 FOREACH ordinal IN ARRAY ARRAY[8,9,10,12,13] LOOP
   IF EXISTS(SELECT FROM beta.ui_draft_lunar_pair(101,102,1402,'Ineligible pair',
      'monthly',ordinal,NULL,'purnimanta','ordinary','review','explicit_rule',true,'06:00',ARRAY[]::integer[],60))
   THEN RAISE EXCEPTION 'ineligible pair admitted'; END IF;
 END LOOP;

 SELECT * INTO STRICT rec FROM beta.ui_draft_v2(101,102,1403,'Civil overlap','once',d+24,
      '06:30',ARRAY[]::integer[],60);
 PERFORM beta.ui_finish(101,102,rec.ticket,true,1403);
 SELECT status INTO STRICT outcome FROM beta.ui_decide(101,102,rec.proposal,1403,true);
 IF outcome<>'active' THEN RAISE EXCEPTION 'civil fixture failed'; END IF;

 SELECT * INTO STRICT rec FROM beta.ui_draft_lunar_pair(101,102,1404,'Pair conflict',
      'monthly',11,NULL,'purnimanta','ordinary','review','explicit_rule',true,'06:00',ARRAY[0],60);
 IF (rec.shukla_day,rec.krishna_day,rec.coverage_start,rec.coverage_end) IS DISTINCT FROM (d+10,d+24,d+5,d+450)
 THEN RAISE EXCEPTION 'incorrect common coverage'; END IF;
 PERFORM beta.ui_finish(101,102,rec.ticket,true,1404);
 SELECT status INTO STRICT outcome FROM beta.ui_decide(101,102,rec.proposal,1404,true);
 IF outcome<>'conflict' THEN RAISE EXCEPTION 'initial overlap accepted'; END IF;

 -- Keep the success case clear of the intentional 06:30–07:30 civil conflict.
 SELECT * INTO STRICT rec FROM beta.ui_draft_lunar_pair(101,102,1405,'Automatic pair',
      'monthly',11,NULL,'purnimanta','ordinary','review','explicit_rule',true,'10:00',ARRAY[0,15],60);
 IF EXISTS(SELECT FROM beta.ui_decide(101,102,rec.proposal,1405,true))
 THEN RAISE EXCEPTION 'approval without preview receipt'; END IF;
 PERFORM beta.ui_finish(101,102,rec.ticket,true,1405);
 BEGIN
   PERFORM beta.ui_draft_v2(101,102,1405,'Automatic pair','once',rec.shukla_day,'10:00',ARRAY[0,15],60);
   RAISE EXCEPTION 'civil replay accepted' USING ERRCODE='P9999';
 EXCEPTION WHEN raise_exception THEN NULL;
 END;
 BEGIN
   PERFORM beta.ui_draft_generic_lunar(101,102,1405,'Automatic pair',
     (SELECT profile_digest FROM beta.ui_matching_lunar_profiles(101,102,'monthly',11,
       NULL,'purnimanta','ordinary','review','explicit_rule','10:00')),true,'10:00',ARRAY[0,15],60);
   RAISE EXCEPTION 'single-member replay accepted' USING ERRCODE='P9999';
 EXCEPTION WHEN raise_exception THEN NULL;
 END;
 SELECT * INTO STRICT replay FROM beta.ui_draft_lunar_pair(101,102,1405,'Automatic pair',
      'monthly',11,NULL,'purnimanta','ordinary','review','explicit_rule',true,'10:00',ARRAY[0,15],60);
 IF (replay.proposal,replay.ticket) IS DISTINCT FROM (rec.proposal,NULL::uuid)
 THEN RAISE EXCEPTION 'pair replay changed review'; END IF;
 BEGIN
   PERFORM beta.ui_draft_lunar_pair(101,102,1405,'Automatic pair',
       'monthly',11,NULL,'purnimanta','ordinary','review','explicit_rule',false,'10:00',ARRAY[0,15],60);
   RAISE EXCEPTION 'altered replay accepted' USING ERRCODE='P9999';
 EXCEPTION WHEN raise_exception THEN NULL;
 END;

 SELECT * INTO STRICT rec FROM beta.ui_draft_lunar_pair(101,102,1406,'Manual pair',
      'monthly',11,NULL,'purnimanta','ordinary','review','explicit_rule',false,'08:00',ARRAY[0,15],60);
 PERFORM beta.ui_finish(101,102,rec.ticket,true,1406);
 SELECT status INTO STRICT outcome FROM beta.ui_decide(101,102,rec.proposal,1406,true);
 IF outcome<>'active' THEN RAISE EXCEPTION 'manual pair did not activate'; END IF;
 SELECT * INTO STRICT rec FROM beta.ui_draft_lunar_pair(101,102,1407,'Pending withdrawal',
      'monthly',11,NULL,'purnimanta','ordinary','review','explicit_rule',true,'09:00',ARRAY[0],60);
 PERFORM beta.ui_finish(101,102,rec.ticket,true,1407);
 PERFORM beta.ui_draft_lunar_pair(101,102,1408,'Rolling conflict',
      'monthly',11,NULL,'purnimanta','ordinary','review','explicit_rule',true,'06:00',ARRAY[0],60);
END $$;
SELECT pg_advisory_unlock(943821,1);
RESET SESSION AUTHORIZATION;

DO $$ BEGIN
 IF EXISTS(SELECT FROM beta.proposal WHERE request_id=1402)
 OR EXISTS(SELECT FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule
           WHERE p.request_id IN (1404,1405,1407))
 OR (SELECT count(*) FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule WHERE p.request_id=1406)<>2
 THEN RAISE EXCEPTION 'partial, unapproved or incorrect first-only projection'; END IF;
END $$;

-- Fixture-only state seeding to exercise a conflict reached by the rolling worker.
UPDATE beta.proposal SET state='active' WHERE request_id=1408;

-- Fixture-only approved rule whose Shukla member already ran out of dates.
SELECT beta.draft_v2(101,1412,'Exhausted pair','once',
     (now() AT TIME ZONE 'Asia/Kolkata')::date-1,'09:45',ARRAY[0],60) AS exhausted \gset
INSERT INTO beta.lunar_generic_rule
 SELECT :'exhausted',f.profile,f.identity,true FROM beta.lunar_forecast f
 JOIN beta.lunar_profile p ON p.digest=f.profile WHERE p.ordinal=8;
INSERT INTO beta.lunar_rule_member
 SELECT :'exhausted',2,f.profile,f.identity FROM beta.lunar_forecast f
 JOIN beta.lunar_profile p ON p.digest=f.profile WHERE p.ordinal=23;
UPDATE beta.proposal SET state='active' WHERE request_id=1412;
