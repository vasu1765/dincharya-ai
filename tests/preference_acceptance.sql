-- Keep an exact before-image of the invented legacy schedule and its delivery.
UPDATE beta.slot SET state='sent',chat=101,message=477,attempts=1;
CREATE TABLE public.preference_fixture_history AS
 SELECT to_jsonb(p) AS proposal,to_jsonb(o) AS occurrence,to_jsonb(s) AS slot
 FROM beta.proposal p JOIN beta.occurrence o ON o.rule=p.id JOIN beta.slot s ON s.occurrence=o.id;
DO $$ BEGIN
 IF has_table_privilege('personal_gateway','beta.preference_revision','INSERT')
    OR has_function_privilege('personal_worker','beta.ui_decide_preference(bigint,bigint,uuid,bigint,boolean)','EXECUTE')
 THEN RAISE EXCEPTION 'preference role boundary'; END IF;
END $$;

SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.acquire();
DO $$
DECLARE a record; b record; replay record; meeting record;
BEGIN
 IF (SELECT preference_revision FROM beta.ui_preferences(101,102,NULL))<>0 THEN
   RAISE EXCEPTION 'empty revision missing';
 END IF;
 BEGIN
   PERFORM beta.ui_preferences(999,102,NULL);
   RAISE EXCEPTION 'foreign owner accepted' USING ERRCODE='P9999';
 EXCEPTION WHEN no_data_found THEN NULL;
 END;
 IF EXISTS(SELECT FROM beta.ui_draft_preference(101,102,800,0,'{"location":"mumbai"}')) THEN
   RAISE EXCEPTION 'unqualified location accepted';
 END IF;
 SELECT * INTO STRICT a FROM beta.ui_draft_preference(101,102,801,0,'{"default_duration":45,"reminder_offsets":[15]}');
 PERFORM beta.ui_finish(101,102,a.ticket,true,801);
 IF beta.ui_decide_preference(101,102,a.change_id,999,true) IS NOT NULL THEN
   RAISE EXCEPTION 'foreign origin accepted';
 END IF;
 IF (SELECT preference_revision FROM beta.ui_preferences(101,102,NULL))<>0
 OR beta.ui_decide_preference(101,102,a.change_id,801,true) IS DISTINCT FROM 'applied' THEN
   RAISE EXCEPTION 'preferences applied before review or review failed';
 END IF;
 SELECT * INTO STRICT replay FROM beta.ui_draft_preference(101,102,801,0,'{"default_duration":45,"reminder_offsets":[15]}');
 IF (replay.change_id,replay.ticket) IS DISTINCT FROM (a.change_id,NULL::uuid)
 OR beta.ui_decide_preference(101,102,a.change_id,801,false) IS DISTINCT FROM 'applied' THEN
   RAISE EXCEPTION 'preference replay failed';
 END IF;
 SELECT * INTO STRICT b FROM beta.ui_draft_preference(101,102,802,1,'{"language":"hi"}');
 PERFORM beta.ui_finish(101,102,b.ticket,true,802);
 IF beta.ui_decide_preference(101,102,b.change_id,802,false) IS DISTINCT FROM 'rejected' THEN
   RAISE EXCEPTION 'rejection failed';
 END IF;
 SELECT * INTO STRICT b FROM beta.ui_draft_preference(101,102,803,1,'{"language":"hi"}');
 PERFORM beta.ui_finish(101,102,b.ticket,true,803);
 SELECT * INTO STRICT meeting FROM beta.ui_draft_v2(101,102,804,'Fixture proposed','once',
     (now() AT TIME ZONE 'Asia/Kolkata')::date+5,'08:00',ARRAY[15],45);
 PERFORM beta.ui_bind_preferences(101,102,804,meeting.proposal,1);
 PERFORM beta.ui_finish(101,102,meeting.ticket,true,804);
 SELECT * INTO STRICT b FROM beta.ui_draft_preference(101,102,810,1,'{"default_duration":20}');
 PERFORM beta.ui_finish(101,102,b.ticket,true,810);
 SELECT * INTO STRICT b FROM beta.ui_draft_preference(101,102,811,1,'{"default_duration":30}');
 PERFORM beta.ui_finish(101,102,b.ticket,true,811);
END $$;
SELECT pg_advisory_unlock(943821,1);
RESET SESSION AUTHORIZATION;
UPDATE beta.preference_change SET expires=clock_timestamp()-interval '1 second' WHERE request=803;
