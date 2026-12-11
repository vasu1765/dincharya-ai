-- SCH-08: availability reads distinguish point events from blocking duration events, under the existing overlap
-- semantics of beta.ui_availability_v2 (0011): a block is returned while it overlaps the half-open window, including
-- one that started before it; a point event (ends NULL, unknown_duration) is returned only when it starts inside it.
-- Disposable fixture only. Runs after tests/duration_acceptance.sql on today+1, which that fixture and the seed leave
-- empty (their rows start on today+2 or later).
SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.acquire();
DO $$
DECLARE day date:=(now() AT TIME ZONE 'Asia/Kolkata')::date+1;
 d record; status text; rows_seen integer;
 at_ist CONSTANT text:='Asia/Kolkata';
 block_start timestamptz; block_end timestamptz; point_at timestamptz;
BEGIN
 block_start:=(day+time '10:00') AT TIME ZONE at_ist; block_end:=(day+time '11:30') AT TIME ZONE at_ist;
 point_at:=(day+time '13:00') AT TIME ZONE at_ist;

 SELECT * INTO d FROM beta.ui_draft_v2(101,102,301,'Availability block','once',day,'10:00',ARRAY[0],90);
 PERFORM beta.ui_finish(101,102,d.ticket,true,301);
 SELECT x.status INTO status FROM beta.ui_decide_v2(101,102,d.proposal,301,true) x;
 IF status IS DISTINCT FROM 'active' THEN RAISE EXCEPTION 'SCH-08 block not confirmed: %',status; END IF;
 SELECT * INTO d FROM beta.ui_draft_v2(101,102,302,'Availability point','once',day,'13:00',ARRAY[0],NULL);
 PERFORM beta.ui_finish(101,102,d.ticket,true,302);
 SELECT x.status INTO status FROM beta.ui_decide_v2(101,102,d.proposal,302,true) x;
 IF status IS DISTINCT FROM 'active' THEN RAISE EXCEPTION 'SCH-08 point not confirmed: %',status; END IF;

 -- Whole day: exactly the block (with its end, known duration) and the point (no end, unknown duration).
 IF (SELECT array_agg(ROW(a.starts,a.ends,a.unknown_duration)::text ORDER BY a.starts)
     FROM beta.ui_availability_v2(101,102,(day+time '00:00') AT TIME ZONE at_ist,(day+1+time '00:00') AT TIME ZONE at_ist) a)
    IS DISTINCT FROM ARRAY[ROW(block_start,block_end,false)::text, ROW(point_at,NULL::timestamptz,true)::text]
 THEN RAISE EXCEPTION 'SCH-08 points and blocks are not reported separately'; END IF;

 -- A block that started before the window still blocks it; a point before the window does not appear.
 SELECT count(*) INTO rows_seen FROM beta.ui_availability_v2(101,102,(day+time '11:00') AT TIME ZONE at_ist,
     (day+time '12:00') AT TIME ZONE at_ist) a WHERE a.starts=block_start AND a.ends=block_end AND NOT a.unknown_duration;
 IF rows_seen<>1 OR EXISTS(SELECT FROM beta.ui_availability_v2(101,102,(day+time '11:00') AT TIME ZONE at_ist,
     (day+time '12:00') AT TIME ZONE at_ist) a WHERE a.unknown_duration)
 THEN RAISE EXCEPTION 'SCH-08 carried-in block or stray point'; END IF;
 IF EXISTS(SELECT FROM beta.ui_availability_v2(101,102,(day+time '13:00:01') AT TIME ZONE at_ist,
     (day+time '14:00') AT TIME ZONE at_ist))
 THEN RAISE EXCEPTION 'SCH-08 point treated as a block'; END IF;

 -- Half-open edges: a block ending at the window start is free time; a point at the window start is reported.
 IF EXISTS(SELECT FROM beta.ui_availability_v2(101,102,block_end,point_at) a WHERE a.starts=block_start)
 OR NOT EXISTS(SELECT FROM beta.ui_availability_v2(101,102,point_at,point_at+interval '1 minute') a
               WHERE a.starts=point_at AND a.ends IS NULL AND a.unknown_duration)
 THEN RAISE EXCEPTION 'SCH-08 half-open window edges'; END IF;
END $$;
SELECT pg_advisory_unlock(943821,1);
RESET SESSION AUTHORIZATION;
