-- Isolated monthly-policy acceptance. All actors and appointments are invented.
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR EXISTS(SELECT FROM beta.authority)
 OR (SELECT count(*) FROM beta.monthly_dashami_calendar)<>44
 THEN RAISE EXCEPTION 'fresh monthly fixture required'; END IF;
 IF has_table_privilege('personal_gateway','beta.monthly_dashami_calendar','INSERT')
 OR has_table_privilege('personal_worker','beta.monthly_dashami_rule','UPDATE')
 OR has_function_privilege('personal_worker','beta.ui_draft_monthly_dashami(bigint,bigint,bigint,text,time,integer[],text,text)','EXECUTE')
 THEN RAISE EXCEPTION 'monthly policy role scope'; END IF;
END $$;
INSERT INTO beta.authority(singleton,recipient,bot,enabled,lookback)
 VALUES(true,901,902,true,interval '5 minutes');
SET SESSION AUTHORIZATION personal_gateway;
DO $$
DECLARE p record; replay record; decision record;
BEGIN
 IF NOT beta.acquire() THEN RAISE EXCEPTION 'gateway not fenced'; END IF;
 BEGIN
   PERFORM FROM beta.ui_draft_monthly_dashami(999,902,101,'Separate fixture','12:30','{0,60}','amanta','sunrise');
   RAISE EXCEPTION 'foreign actor accepted';
 EXCEPTION WHEN no_data_found THEN NULL;
 END;
 SELECT * INTO STRICT p FROM beta.ui_draft_monthly_dashami(901,902,102,'Monthly fixture','12:30','{0,60}','amanta','sunrise');
 SELECT * INTO STRICT replay FROM beta.ui_draft_monthly_dashami(901,902,102,'Monthly fixture','12:30','{0,60}','amanta','sunrise');
 IF p.proposal<>replay.proposal OR p.day<>replay.day OR replay.ticket IS NOT NULL
 THEN RAISE EXCEPTION 'monthly replay mismatch'; END IF;
 IF EXISTS(SELECT FROM beta.ui_agenda(901,902,p.day,p.day,false))
 THEN RAISE EXCEPTION 'occurrence before confirmation'; END IF;
 IF NOT beta.ui_finish(901,902,p.ticket,true,501) THEN RAISE EXCEPTION 'missing preview receipt'; END IF;
 IF EXISTS(SELECT FROM beta.ui_decide(901,902,p.proposal,502,true))
 THEN RAISE EXCEPTION 'forged approval origin accepted'; END IF;
 SELECT * INTO STRICT decision FROM beta.ui_decide(901,902,p.proposal,501,true);
 IF decision.status<>'active' OR NOT EXISTS(SELECT FROM beta.ui_rule_page(901,902,1) WHERE frequency='lunar monthly')
 THEN RAISE EXCEPTION 'monthly confirmation not listed'; END IF;
 PERFORM pg_advisory_unlock(943821,1);
END $$;
RESET SESSION AUTHORIZATION;

SET SESSION AUTHORIZATION personal_worker;
SELECT beta.acquire();
SELECT beta.roll_forward();
SELECT beta.roll_forward();
SELECT pg_advisory_unlock(943821,2);
RESET SESSION AUTHORIZATION;
DO $$
DECLARE p beta.proposal;
        desired integer;
BEGIN
 SELECT * INTO STRICT p FROM beta.proposal WHERE request_id=102;
 SELECT count(*) INTO desired FROM beta.monthly_dashami_calendar c
 WHERE convention='amanta' AND day>=p.starts AND day<=(now() AT TIME ZONE 'Asia/Kolkata')::date+400;
 IF desired<2 OR (SELECT count(*) FROM beta.occurrence WHERE rule=p.id)<>desired
 OR (SELECT count(*) FROM beta.slot s JOIN beta.occurrence o ON s.occurrence=o.id WHERE o.rule=p.id)<>2*desired
 OR EXISTS(SELECT FROM beta.occurrence o WHERE o.rule=p.id AND NOT EXISTS(
     SELECT FROM beta.monthly_dashami_calendar c WHERE c.convention='amanta'
     AND c.day=(o.starts AT TIME ZONE 'Asia/Kolkata')::date))
 THEN RAISE EXCEPTION 'monthly projection or slots mismatched'; END IF;
END $$;
SET SESSION AUTHORIZATION personal_gateway;
DO $$
DECLARE r record; preview record; decision record;
BEGIN
 IF NOT beta.acquire() THEN RAISE EXCEPTION 'gateway not fenced'; END IF;
 SELECT * INTO STRICT r FROM beta.ui_rule_page(901,902,1) WHERE frequency='lunar monthly';
 SELECT * INTO STRICT preview FROM beta.ui_change_revision(901,902,103,r.id,r.revision,'cancel',NULL,NULL,NULL,NULL,NULL);
 IF NOT beta.ui_finish(901,902,preview.ticket,true,503) THEN RAISE EXCEPTION 'missing cancellation preview'; END IF;
 SELECT * INTO STRICT decision FROM beta.ui_decide(901,902,preview.proposal,503,true);
 IF decision.status<>'removed' THEN RAISE EXCEPTION 'monthly cancellation failed'; END IF;
 PERFORM pg_advisory_unlock(943821,1);
END $$;
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION personal_worker;
SELECT beta.acquire();
SELECT beta.roll_forward();
SELECT pg_advisory_unlock(943821,2);
RESET SESSION AUTHORIZATION;
DO $$ BEGIN
 IF EXISTS(SELECT FROM beta.occurrence WHERE enabled)
 OR EXISTS(SELECT FROM beta.slot WHERE state<>'cancelled')
 OR NOT EXISTS(SELECT FROM beta.slot)
 THEN RAISE EXCEPTION 'cancelled monthly occurrence was lost or resurrected'; END IF;
END $$;
