-- All identities and histories below are confined to the disposable fixture.
DO $$ BEGIN
 IF (SELECT count(*) FROM beta.occurrence o JOIN beta.slot s ON s.occurrence=o.id
     WHERE o.duration_minutes IS NULL AND o.ends IS NULL AND s.minutes=0 AND s.due=o.starts)<>1
 THEN RAISE EXCEPTION 'legacy occurrence or slot changed'; END IF;
 IF has_function_privilege('personal_worker','beta.ui_draft_v2(bigint,bigint,bigint,text,text,date,time,integer[],integer)','EXECUTE')
 OR has_table_privilege('personal_gateway','beta.projection_conflict','INSERT')
 OR NOT has_table_privilege('personal_backup','beta.projection_conflict','SELECT')
 THEN RAISE EXCEPTION 'duration role boundary'; END IF;
END $$;

SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.acquire();
DO $$
DECLARE day date:=(now() AT TIME ZONE 'Asia/Kolkata')::date+2;
 first record; second record; status text; replay record;
BEGIN
 SELECT * INTO first FROM beta.ui_draft_v2(101,102,201,'Overnight','once',day,'23:30',ARRAY[0,30],90);
 PERFORM beta.ui_finish(101,102,first.ticket,true,201);
 SELECT * INTO replay FROM beta.ui_draft_v2(101,102,201,'Overnight','once',day,'23:30',ARRAY[0,30],90);
 IF replay.proposal<>first.proposal OR replay.ticket IS NOT NULL THEN RAISE EXCEPTION 'draft replay'; END IF;
 BEGIN
   PERFORM beta.ui_draft_v2(101,102,201,'Overnight','once',day,'23:30',ARRAY[0,30],89);
   RAISE EXCEPTION 'expected replay mismatch' USING ERRCODE='P9999';
 EXCEPTION WHEN raise_exception THEN NULL;
 END;
 IF EXISTS(SELECT FROM beta.ui_decide(101,102,first.proposal,999,true)) THEN RAISE EXCEPTION 'foreign origin'; END IF;
 SELECT d.status INTO status FROM beta.ui_decide_v2(101,102,first.proposal,201,true) d
 WHERE d.duration_minutes=90;
 IF status IS DISTINCT FROM 'active' THEN RAISE EXCEPTION 'initial confirmation'; END IF;

 SELECT * INTO second FROM beta.ui_draft_v2(101,102,202,'Overlap','once',day+1,'00:59',ARRAY[0],1);
 PERFORM beta.ui_finish(101,102,second.ticket,true,202);
 SELECT d.status INTO status FROM beta.ui_decide(101,102,second.proposal,202,true) d;
 IF status IS DISTINCT FROM 'conflict' THEN RAISE EXCEPTION 'overlap allowed'; END IF;

 SELECT * INTO second FROM beta.ui_draft_v2(101,102,203,'Adjacent','once',day+1,'01:00',ARRAY[0],60);
 PERFORM beta.ui_finish(101,102,second.ticket,true,203);
 SELECT d.status INTO status FROM beta.ui_decide(101,102,second.proposal,203,true) d;
 IF status IS DISTINCT FROM 'active' THEN RAISE EXCEPTION 'adjacency rejected'; END IF;
 IF NOT EXISTS(SELECT FROM beta.ui_agenda_v2(101,102,day+1,day+1,false) r
    WHERE r.title='Overnight' AND r.duration_minutes=90 AND r.ends-r.starts=interval '90 minutes')
 THEN RAISE EXCEPTION 'overnight agenda missing'; END IF;

 SELECT * INTO second FROM beta.ui_change_revision_v2(101,102,204,first.proposal,1,'replace',
    'Conflict replacement','once',day+1,'01:30',ARRAY[0],15);
 PERFORM beta.ui_finish(101,102,second.ticket,true,204);
 SELECT d.status INTO status FROM beta.ui_decide(101,102,second.proposal,204,true) d;
 IF status IS DISTINCT FROM 'conflict' OR NOT EXISTS(
     SELECT FROM beta.ui_agenda_v2(101,102,day,day+1,false) r WHERE r.title='Overnight')
 THEN RAISE EXCEPTION 'replacement failed to roll back'; END IF;

 IF EXISTS(SELECT FROM beta.ui_change_revision(101,102,205,first.proposal,1,'replace',
    'Dropped duration','once',day,'22:00',ARRAY[0])) THEN RAISE EXCEPTION 'legacy replacement erased duration'; END IF;
END $$;
SELECT pg_advisory_unlock(943821,1);
RESET SESSION AUTHORIZATION;

DO $$ BEGIN
 IF (SELECT count(*) FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence
     JOIN beta.proposal p ON p.id=o.rule WHERE p.request_id=201 AND s.due=o.starts-s.minutes*interval '1 minute')<>2
 THEN RAISE EXCEPTION 'reminder offsets changed'; END IF;
 IF EXISTS(SELECT FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule WHERE p.request_id IN (202,204))
 THEN RAISE EXCEPTION 'conflicted projections must be atomic'; END IF;
END $$;

-- Seed an active schedule without materializing its future horizon. The
-- worker must withhold the first overlapping date and continue the series.
DO $$
DECLARE day date:=(now() AT TIME ZONE 'Asia/Kolkata')::date+3;
 token uuid;
BEGIN
 token:=beta.draft_v2(101,206,'Rolling','daily',day,'00:30',ARRAY[15],45);
 UPDATE beta.proposal SET state='active' WHERE id=token;
END $$;
SET SESSION AUTHORIZATION personal_worker;
SELECT beta.acquire();
SELECT beta.roll_forward();
SELECT beta.roll_forward();
RESET SESSION AUTHORIZATION;

DO $$ BEGIN
 IF (SELECT count(*) FROM beta.projection_conflict c JOIN beta.proposal p ON p.id=c.rule
     WHERE p.request_id=206)<>1
 OR NOT EXISTS(SELECT FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence
     JOIN beta.proposal p ON p.id=o.rule WHERE p.request_id=206 AND s.due=o.starts-interval '15 minutes')
 OR EXISTS(SELECT FROM beta.projection_conflict c JOIN beta.occurrence o
           ON (o.rule,o.starts)=(c.rule,c.starts))
 THEN RAISE EXCEPTION 'rolling conflict, replay or reminder regression'; END IF;
END $$;

SELECT beta.draft_v2(101,207,'Concurrent A','once',(now() AT TIME ZONE 'Asia/Kolkata')::date+4,
                     '12:00',ARRAY[0],60);
SELECT beta.draft_v2(101,208,'Concurrent B','once',(now() AT TIME ZONE 'Asia/Kolkata')::date+4,
                     '12:30',ARRAY[0],60);
