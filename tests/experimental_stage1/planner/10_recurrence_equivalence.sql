-- EXPERIMENTAL / NOT EXECUTED. Planner versus materializer, one scenario per civil recurrence kind.
-- Every scenario is a DO block whose inner block ends in a deliberate T9999 so its writes are rolled back.
-- A failed check raises T0001 (not caught) and stops the run.

-- S01 one-off, written through the real beta.decide path.
DO $scn$
DECLARE tom date:=t_planner.ist_today()+1;
BEGIN BEGIN
 PERFORM t_planner.seed();
 PERFORM t_planner.check_recurrence('S01-once-decide','once',tom,time '09:30',ARRAY[60,10],NULL,true,false);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- S01b one-off in the past yields nothing from either side; one-off through civil_materialize strict.
DO $scn$
DECLARE today date:=t_planner.ist_today();
BEGIN BEGIN
 PERFORM t_planner.seed();
 PERFORM t_planner.check_recurrence('S01b-once-past','once',today-3,time '09:30',ARRAY[15],NULL,false,false);
 PERFORM t_planner.check_recurrence('S01c-once-materialize-strict','once',today+2,time '11:12',ARRAY[0,5],45,false,false);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- S02 daily, written through beta.decide, with a duration and three reminder offsets.
DO $scn$
DECLARE tom date:=t_planner.ist_today()+1; today date:=t_planner.ist_today(); rid uuid; ref_slots bigint; ids bigint;
BEGIN BEGIN
 PERFORM t_planner.seed();
 PERFORM t_planner.check_recurrence('S02-daily-decide','daily',tom,time '07:05',ARRAY[1440,60,10],30,true,false);
 SELECT o.rule INTO STRICT rid FROM beta.occurrence o ORDER BY o.id LIMIT 1;
 PERFORM t_planner.chk('S02-daily-horizon-first-day-is-start-day',
   (SELECT min((o.starts AT TIME ZONE 'Asia/Kolkata')::date) FROM beta.occurrence o WHERE o.rule=rid)=tom);
 PERFORM t_planner.chk('S02-daily-horizon-last-day-is-today-plus-400',
   (SELECT max((o.starts AT TIME ZONE 'Asia/Kolkata')::date) FROM beta.occurrence o WHERE o.rule=rid)=today+400);
 PERFORM t_planner.chk('S02-daily-400-occurrences',t_planner.occ_count(rid)=400);
 -- Independent count of future-only reminders: day grid x offsets with due strictly after now().
 SELECT count(*) INTO ref_slots FROM generate_series(1,400) AS g(n) CROSS JOIN unnest(ARRAY[1440,60,10]) AS u(m)
  WHERE ((today+g.n+time '07:05') AT TIME ZONE 'Asia/Kolkata')-u.m*interval '1 minute'>now();
 PERFORM t_planner.chk('S02-daily-future-only-slot-count-matches-reference',t_planner.slot_count(rid)=ref_slots);
 SELECT count(DISTINCT s.id) INTO ids FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=rid;
 PERFORM t_planner.chk('S02-daily-slot-ids-distinct-and-attached-to-real-occurrences',ids=ref_slots);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- S02b daily with a 1440 minute duration: ranges are [start,start+24h) and touch but never overlap.
DO $scn$
BEGIN BEGIN
 PERFORM t_planner.seed();
 PERFORM t_planner.check_recurrence('S02b-daily-1440-touching-ranges','daily',t_planner.ist_today()+1,time '03:17',
   ARRAY[30],1440,false,false);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- S02c daily that started in the past (no decide: decide refuses a stale first day) in rolling mode.
DO $scn$
BEGIN BEGIN
 PERFORM t_planner.seed();
 PERFORM t_planner.check_recurrence('S02c-daily-past-start-rolling','daily',t_planner.ist_today()-40,time '21:45',
   ARRAY[120,0],NULL,false,true);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- S03 weekly: future start through beta.decide; past start through civil_materialize (both modes).
DO $scn$
DECLARE today date:=t_planner.ist_today();
BEGIN BEGIN
 PERFORM t_planner.seed();
 PERFORM t_planner.check_recurrence('S03-weekly-decide','weekly',today+1,time '18:45',ARRAY[30],NULL,true,false);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;
DO $scn$
DECLARE today date:=t_planner.ist_today();
BEGIN BEGIN
 PERFORM t_planner.seed();
 PERFORM t_planner.check_recurrence('S03b-weekly-past-start-strict','weekly',today-10,time '18:46',ARRAY[30,5],20,false,false);
 PERFORM t_planner.check_recurrence('S03c-weekly-past-start-rolling','weekly',today-11,time '18:47',ARRAY[45],NULL,false,true);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- S04 yearly: start tomorrow through beta.decide; a start three years back whose month and day fall inside the horizon.
DO $scn$
DECLARE today date:=t_planner.ist_today();
BEGIN BEGIN
 PERFORM t_planner.seed();
 PERFORM t_planner.check_recurrence('S04-yearly-decide','yearly',today+1,time '08:20',ARRAY[1440,60],NULL,true,false);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;
DO $scn$
DECLARE today date:=t_planner.ist_today();
BEGIN BEGIN
 PERFORM t_planner.seed();
 PERFORM t_planner.check_recurrence('S04b-yearly-past-anniversary-strict','yearly',
   ((today+30)-interval '3 years')::date,time '08:21',ARRAY[60],NULL,false,false);
 PERFORM t_planner.check_recurrence('S04c-yearly-two-anniversaries-in-horizon-rolling','yearly',
   ((today+31)-interval '5 years')::date,time '08:22',ARRAY[10],15,false,true);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- S05 February 29. Real-clock part: the independent reference (month=2 and day=29) decides what exists in the
-- current horizon, which is empty on most dates; a leap anniversary must never fall back to Feb 28 or Mar 1.
DO $scn$
DECLARE p beta.proposal; days date[];
BEGIN BEGIN
 PERFORM t_planner.seed();
 PERFORM t_planner.check_recurrence('S05-feb29-real-clock','yearly',date '2024-02-29',time '08:00',ARRAY[60],NULL,false,false);
 p:=t_planner.new_prop('yearly',date '2024-02-29',time '08:30',ARRAY[60],NULL);
 PERFORM t_planner.chk('S05-feb29-no-fallback-to-feb28-or-mar01',
   NOT EXISTS(SELECT 1 FROM unnest(t_planner.planner_days(p.id)) d WHERE to_char(d,'MM-DD')<>'02-29'));
 -- Planner-only (as_of moves the horizon; the materializer deliberately has no as_of): the horizon reaches
 -- 2028-02-29 from 2027-12-01, so exactly that one day is enumerated.
 PERFORM t_planner.chk('S05b-feb29-leap-day-enumerated-once-planner-only',
   t_planner.planner_days(p.id,NULL,timestamptz '2027-12-01 00:00+05:30')=ARRAY[date '2028-02-29']);
 PERFORM t_planner.chk('S05c-feb29-start-day-equal-to-anniversary-not-duplicated',
   t_planner.planner_days((t_planner.new_prop('yearly',date '2028-02-29',time '08:31',ARRAY[60],NULL)).id,NULL,
                          timestamptz '2027-12-01 00:00+05:30')=ARRAY[date '2028-02-29']);
 PERFORM t_planner.chk('S05d-feb29-non-leap-horizon-is-empty-planner-only',
   t_planner.planner_days(p.id,NULL,timestamptz '2025-01-01 00:00+05:30')='{}'::date[]);
 PERFORM t_planner.chk('S05e-feb29-next-leap-year-planner-only',
   t_planner.planner_days(p.id,NULL,timestamptz '2031-12-01 00:00+05:30')=ARRAY[date '2032-02-29']);
 PERFORM t_planner.chk('S05f-mar01-anniversary-is-not-leap-sensitive-planner-only',
   t_planner.planner_days((t_planner.new_prop('yearly',date '2023-03-01',time '08:32',ARRAY[60],NULL)).id,NULL,
                          timestamptz '2027-12-01 00:00+05:30')=ARRAY[date '2028-03-01']);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- S06 disabled duplicates.
DO $scn$
DECLARE tom date:=t_planner.ist_today()+1; p beta.proposal; v beta.proposal; r beta.proposal;
        s2 timestamptz; v_start timestamptz; d0 text; vocc bigint;
BEGIN BEGIN
 PERFORM t_planner.seed();
 -- (a) a disabled row of the SAME rule at a candidate start is neither re-created nor re-enabled.
 p:=t_planner.new_prop('daily',tom,time '06:10',ARRAY[15],NULL);
 s2:=t_planner.nth_start(p.id,NULL,2);
 PERFORM t_planner.put_occ(p.id,s2,false);
 PERFORM t_planner.compare('S06a-own-disabled-duplicate',p.id,false,NULL,399);
 PERFORM t_planner.chk('S06a-own-disabled-row-stays-disabled',
   (SELECT NOT o.enabled FROM beta.occurrence o WHERE o.rule=p.id AND o.starts=s2));
 PERFORM t_planner.chk('S06a-own-disabled-row-gets-no-slots',
   NOT EXISTS(SELECT 1 FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=p.id AND o.starts=s2));
 PERFORM t_planner.chk('S06a-400-rows-399-enabled',
   t_planner.occ_count(p.id)=400 AND (SELECT count(*) FROM beta.occurrence o WHERE o.rule=p.id AND o.enabled)=399);
 -- (b) a disabled row of ANOTHER rule at the same start is not a conflict.
 v:=t_planner.new_prop('once',tom,time '12:00',ARRAY[5],NULL);
 v_start:=(tom+time '12:00') AT TIME ZONE 'Asia/Kolkata';
 vocc:=t_planner.put_occ(v.id,v_start,false,ARRAY[5]);
 d0:=t_planner.rule_digest(v.id);
 r:=t_planner.new_prop('once',tom,time '12:00',ARRAY[20],NULL);
 PERFORM t_planner.chk('S06b-planner-sees-no-conflict-with-disabled-partner',
   (SELECT e.conflict_kind IS NULL AND e.conflict_with='{}'::bigint[] FROM beta.civil_enumerate(r) e));
 PERFORM t_planner.compare('S06b-other-rule-disabled-start',r.id,false,NULL,1);
 PERFORM t_planner.chk('S06b-disabled-partner-and-its-slots-unchanged',t_planner.rule_digest(v.id)=d0);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- S12 plan digest: stable at one instant, sensitive to time drift and to a new conflict.
DO $scn$
DECLARE tom date:=t_planner.ist_today()+1; p beta.proposal; q beta.proposal; d1 text; d2 text;
BEGIN BEGIN
 PERFORM t_planner.seed();
 p:=t_planner.new_prop('daily',tom,time '05:05',ARRAY[60,10],30);
 d1:=beta.civil_plan_digest(p);
 d2:=beta.civil_plan_digest(p);
 PERFORM t_planner.chk('S12a-digest-is-sha256-hex',d1~'^[0-9a-f]{64}$');
 PERFORM t_planner.chk('S12b-digest-stable-at-one-instant',d1=d2);
 PERFORM t_planner.chk('S12c-digest-detects-time-drift-between-preview-and-decision',
   beta.civil_plan_digest(p,NULL,now()+interval '2 days')<>d1);
 q:=t_planner.new_prop('once',tom+3,time '23:00',ARRAY[5],60);
 PERFORM t_planner.put_occ(q.id,t_planner.nth_start(p.id,NULL,2)+interval '10 minutes',true,ARRAY[5]);
 PERFORM t_planner.chk('S12d-digest-detects-a-new-conflict',beta.civil_plan_digest(p)<>d1);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- S13 input rejection with explicit SQLSTATE; S14 catalog facts about the installed objects.
DO $scn$
DECLARE p beta.proposal; own uuid; foreign_rule beta.proposal;
BEGIN BEGIN
 own:=t_planner.seed();
 p:=t_planner.new_prop('daily',t_planner.ist_today()+1,time '05:06',ARRAY[10],NULL);
 PERFORM t_planner.chk_sqlstate('S13a-null-proposal-rejected-22023',
   'SELECT count(*) FROM beta.civil_enumerate(NULL::beta.proposal)','22023');
 PERFORM t_planner.chk_sqlstate('S13b-null-instant-rejected-22023',
   format('SELECT count(*) FROM beta.civil_enumerate(t_planner.cur(%L::uuid),NULL::uuid,NULL::timestamptz)',p.id),'22023');
 PERFORM t_planner.chk_sqlstate('S13c-infinite-instant-rejected-22023',
   format('SELECT count(*) FROM beta.civil_enumerate(t_planner.cur(%L::uuid),NULL::uuid,%L::timestamptz)',p.id,'infinity'),'22023');
 PERFORM t_planner.chk_sqlstate('S13d-self-replacement-rejected-22023',
   format('SELECT count(*) FROM beta.civil_enumerate(t_planner.cur(%L::uuid),%L::uuid)',p.id,p.id),'22023');
 PERFORM t_planner.chk_sqlstate('S13e-unknown-replaced-schedule-rejected-22023',
   format('SELECT count(*) FROM beta.civil_enumerate(t_planner.cur(%L::uuid),%L::uuid)',p.id,'00000000-0000-0000-0000-00000000dead'),'22023');
 foreign_rule:=t_planner.raw_prop('once',t_planner.ist_today()+2,time '10:00',ARRAY[5],NULL,'active',gen_random_uuid());
 PERFORM t_planner.chk_sqlstate('S13f-other-epoch-replaced-schedule-rejected-22023',
   format('SELECT count(*) FROM beta.civil_enumerate(t_planner.cur(%L::uuid),%L::uuid)',p.id,foreign_rule.id),'22023');
 PERFORM t_planner.chk('S14a-enumerator-is-volatile-not-definer',
   (SELECT pr.provolatile='v' AND NOT pr.prosecdef FROM pg_proc pr WHERE pr.oid='beta.civil_enumerate(beta.proposal,uuid,timestamptz)'::regprocedure));
 PERFORM t_planner.chk('S14b-no-public-execute-on-new-functions',
   NOT has_function_privilege('public'::name,'beta.civil_enumerate(beta.proposal,uuid,timestamptz)'::regprocedure,'EXECUTE')
   AND NOT has_function_privilege('public'::name,'beta.civil_materialize(beta.proposal,boolean,uuid)'::regprocedure,'EXECUTE')
   AND NOT has_function_privilege('public'::name,'beta.civil_plan_digest(beta.proposal,uuid,timestamptz)'::regprocedure,'EXECUTE'));
 PERFORM t_planner.chk('S14c-project-candidates-delegates-to-shared-materializer',
   pg_get_functiondef('beta.project_candidates(beta.proposal,boolean)'::regprocedure) LIKE '%civil_materialize%'
   AND pg_get_functiondef('beta.project_candidates(beta.proposal,boolean)'::regprocedure) NOT LIKE '%generate_series%');
 PERFORM t_planner.chk('S14d-materializer-has-no-private-enumeration',
   pg_get_functiondef('beta.civil_materialize(beta.proposal,boolean,uuid)'::regprocedure) LIKE '%civil_enumerate%'
   AND pg_get_functiondef('beta.civil_materialize(beta.proposal,boolean,uuid)'::regprocedure) NOT LIKE '%generate_series%'
   AND pg_get_functiondef('beta.civil_materialize(beta.proposal,boolean,uuid)'::regprocedure) NOT LIKE '%as_of%');
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;
