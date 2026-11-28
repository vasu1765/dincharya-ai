-- Networkless fixture with invented identities and no retained state.
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR EXISTS(SELECT FROM beta.authority)
 THEN RAISE EXCEPTION 'fresh fixture required'; END IF;
END $$;
INSERT INTO beta.authority(singleton,recipient,bot,enabled,lookback)
 VALUES(true,901,902,true,interval '5 minutes');
INSERT INTO beta.proposal(request_id,epoch,expires,title,frequency,starts,at_time,offsets,state)
 SELECT n,epoch,now()+interval '1 hour','Fixture '||n,'daily',
 (now() AT TIME ZONE 'Asia/Kolkata')::date,make_time(5,n%60,n/60),'{60,0}','active'
 FROM beta.authority CROSS JOIN generate_series(1,105) n;
INSERT INTO beta.occurrence(rule,starts)
 SELECT id,(starts+time '00:00') AT TIME ZONE 'Asia/Kolkata' FROM beta.proposal WHERE request_id=1
 UNION ALL SELECT id,((starts+1)+at_time) AT TIME ZONE 'Asia/Kolkata' FROM beta.proposal WHERE request_id=1;
CREATE TEMP TABLE fixture_rule AS SELECT id,revision FROM beta.proposal WHERE request_id=1;
GRANT SELECT ON fixture_rule TO personal_gateway;

SET SESSION AUTHORIZATION personal_gateway;
DO $$
DECLARE r record; preview record; decision record; day date:=(now() AT TIME ZONE 'Asia/Kolkata')::date;
BEGIN
 IF NOT beta.acquire() THEN RAISE EXCEPTION 'gateway ownership missing'; END IF;
 IF (SELECT count(*) FROM generate_series(1,17) p CROSS JOIN LATERAL beta.ui_rule_page(901,902,p))<>100
 THEN RAISE EXCEPTION 'rule paging limit'; END IF;
 SELECT * INTO STRICT r FROM beta.ui_rule_page(901,902,1) WHERE title='Fixture 1';
 IF r.total<>100 OR r.offsets<>ARRAY[60,0] OR r.next_start IS NULL OR r.frequency<>'daily'
 THEN RAISE EXCEPTION 'rule details missing'; END IF;
 IF (SELECT count(*) FROM beta.ui_agenda(901,902,day,day,true))<>1
    OR EXISTS(SELECT FROM beta.ui_agenda(901,902,day,day,false))
    OR (SELECT count(*) FROM beta.ui_agenda(901,902,day,day+6,false))<>1
 THEN RAISE EXCEPTION 'agenda time filters'; END IF;
 BEGIN
   PERFORM FROM beta.ui_rule_page(999,902,1);
   RAISE EXCEPTION 'foreign owner accepted';
 EXCEPTION WHEN no_data_found THEN NULL;
 END;
 IF EXISTS(SELECT FROM beta.ui_change_revision(901,902,201,r.id,r.revision+1,'cancel',NULL,NULL,NULL,NULL,NULL))
 THEN RAISE EXCEPTION 'stale revision accepted'; END IF;
 SELECT * INTO STRICT preview FROM beta.ui_change_revision(901,902,202,r.id,r.revision,'cancel',NULL,NULL,NULL,NULL,NULL);
 IF NOT beta.ui_finish(901,902,preview.ticket,true,501) THEN RAISE EXCEPTION 'missing preview receipt'; END IF;
 IF EXISTS(SELECT FROM beta.ui_decide(901,902,preview.proposal,502,true))
 THEN RAISE EXCEPTION 'forged origin accepted'; END IF;
 SELECT * INTO STRICT decision FROM beta.ui_decide(901,902,preview.proposal,501,false);
 IF decision.status<>'kept' THEN RAISE EXCEPTION 'declined change altered rule'; END IF;
 SELECT * INTO STRICT preview FROM beta.ui_change_revision(901,902,203,r.id,r.revision,'cancel',NULL,NULL,NULL,NULL,NULL);
 IF NOT beta.ui_finish(901,902,preview.ticket,true,503) THEN RAISE EXCEPTION 'missing preview receipt'; END IF;
 SELECT * INTO STRICT decision FROM beta.ui_decide(901,902,preview.proposal,503,true);
 IF decision.status<>'removed' THEN RAISE EXCEPTION 'confirmed cancellation did not apply'; END IF;
 IF EXISTS(SELECT FROM beta.ui_change_revision(901,902,204,r.id,r.revision,'cancel',NULL,NULL,NULL,NULL,NULL))
 THEN RAISE EXCEPTION 'stale cancellation binding replayed'; END IF;
 PERFORM pg_advisory_unlock(943821,1);
END $$;
RESET SESSION AUTHORIZATION;
DO $$ BEGIN
 IF has_function_privilege('personal_worker','beta.ui_rule_page(bigint,bigint,integer)','EXECUTE')
 OR has_function_privilege('personal_worker','beta.ui_change_revision(bigint,bigint,bigint,uuid,integer,text,text,text,date,time,integer[])','EXECUTE')
 OR has_table_privilege('personal_gateway','beta.proposal','UPDATE') THEN RAISE EXCEPTION 'role isolation'; END IF;
 IF EXISTS(SELECT FROM beta.slot) OR (SELECT count(*) FROM beta.occurrence)<>2
 OR (SELECT count(*) FROM beta.occurrence WHERE enabled)<>1
 THEN RAISE EXCEPTION 'agenda or cancellation rewrote historical state'; END IF;
END $$;
