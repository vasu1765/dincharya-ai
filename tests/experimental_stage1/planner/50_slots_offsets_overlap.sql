-- EXPERIMENTAL / NOT EXECUTED. Future-only reminders, bound offsets, and the authorized-overlap SIMULATION.

-- S15 future-only due times with deterministic boundaries.
DO $scn$
DECLARE tom date:=t_planner.ist_today()+1; m timestamptz:=date_trunc('minute',now()); v timestamptz; p beta.proposal;
        sday date; stod time; x timestamptz; q beta.proposal;
BEGIN BEGIN
 PERFORM t_planner.seed();
 v:=m+interval '30 minutes';
 sday:=(v AT TIME ZONE 'Asia/Kolkata')::date; stod:=(v AT TIME ZONE 'Asia/Kolkata')::time;
 p:=t_planner.new_prop('once',sday,stod,ARRAY[60,45,10,0],NULL);
 PERFORM t_planner.chk('S15a-only-offsets-whose-due-is-still-in-the-future-are-planned',
   (SELECT e.slot_minutes=ARRAY[0,10] FROM beta.civil_enumerate(p) e));
 PERFORM t_planner.compare('S15a-near-term-once',p.id,false,NULL,1);
 PERFORM t_planner.chk('S15a-written-slots-are-exactly-the-future-ones',
   (SELECT array_agg(s.minutes ORDER BY s.minutes) FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=p.id)=ARRAY[0,10]);
 -- Planner-only boundary: a due time exactly equal to the instant is not future (strict >, 0011:139).
 x:=(tom+time '12:00') AT TIME ZONE 'Asia/Kolkata';
 q:=t_planner.new_prop('once',tom,time '12:00',ARRAY[45,10,0],NULL);
 PERFORM t_planner.chk('S15b-due-equal-to-instant-is-excluded-planner-only',
   (SELECT e.slot_minutes=ARRAY[0] FROM beta.civil_enumerate(q,NULL,x-interval '10 minutes') e));
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- S11 bound offsets (0013): the proposal carries the offsets it was drafted with; a later preference revision
-- must not change what is planned or written. The enumerator reads p.offsets only.
DO $scn$
DECLARE tom date:=t_planner.ist_today()+1; p beta.proposal;
BEGIN BEGIN
 PERFORM t_planner.seed();
 p:=t_planner.new_prop('daily',tom,time '06:30',ARRAY[120,15],NULL);
 INSERT INTO beta.proposal_preference(proposal,epoch,revision) VALUES(p.id,p.epoch,0);
 INSERT INTO beta.preference_revision(epoch,revision,settings) VALUES(p.epoch,1,'{"reminder_offsets":[5]}'::jsonb);
 INSERT INTO beta.preference_head(epoch,revision) VALUES(p.epoch,1);
 PERFORM t_planner.chk('S11a-planner-uses-bound-offsets-not-the-newer-preference',
   (SELECT e.slot_minutes=ARRAY[15,120] FROM beta.civil_enumerate(p) e WHERE e.cand_ord=2));
 PERFORM t_planner.compare('S11b-bound-offsets',p.id,false,NULL,400);
 PERFORM t_planner.chk('S11c-no-slot-carries-the-newer-preference-offset',
   NOT EXISTS(SELECT 1 FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=p.id AND s.minutes=5));
 PERFORM t_planner.chk('S11d-every-slot-carries-a-bound-offset',
   NOT EXISTS(SELECT 1 FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence
              WHERE o.rule=p.id AND s.minutes NOT IN (120,15)));
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- S10 tests the materializer with 400 overlaps, above the real offer's 50-pair limit.
-- First require the installed guard to reject the unapproved plan. Then simulate an
-- authorization only within this rolled-back subtransaction. The contract suite
-- separately exercises the real pair-exact journal authorization path.
DO $scn$
DECLARE tom date:=t_planner.ist_today()+1; t beta.proposal; p beta.proposal; pd text; hwm bigint; shwm bigint; plan_all jsonb;
BEGIN BEGIN
 PERFORM t_planner.seed();
 t:=t_planner.new_prop('daily',tom,time '08:00',ARRAY[30,5],45);
 PERFORM t_planner.activate(t.id);
 p:=t_planner.new_prop('daily',tom,time '08:00',ARRAY[60,10,2],45);
 pd:=t_planner.rule_digest(t.id);
 PERFORM t_planner.chk('S10a-planner-flags-every-candidate-as-an-overlap',
   (SELECT count(*)=400 AND bool_and(e.conflict_kind IS NOT NULL) FROM beta.civil_enumerate(p) e));
 PERFORM t_planner.chk_sqlstate_in('S10b-without-authorization-materializer-rejects-23505-or-23P01',
   t_planner.mat_sql(p.id,false,NULL),ARRAY['23505','23P01']);
 plan_all:=t_planner.plan_json(p.id,NULL,true);
 DROP INDEX beta.beta_active_start;
 ALTER TABLE beta.occurrence DROP CONSTRAINT beta_active_duration;
 ALTER TABLE beta.occurrence DISABLE TRIGGER zz_override_guard;
 hwm:=t_planner.max_occ(); SELECT coalesce(max(s.id),0) INTO shwm FROM beta.slot s;
 PERFORM beta.civil_materialize(t_planner.cur(p.id),false,NULL);
 PERFORM t_planner.chk('S10c-SIM-every-planned-candidate-written-with-planned-slots',
   jsonb_array_length(plan_all)=400 AND t_planner.written_json(p.id,hwm)=plan_all);
 PERFORM t_planner.chk('S10d-SIM-existing-schedule-occurrences-and-reminders-byte-identical',t_planner.rule_digest(t.id)=pd);
 PERFORM t_planner.chk('S10e-SIM-no-new-slot-is-attached-to-the-existing-schedule',
   NOT EXISTS(SELECT 1 FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE s.id>shwm AND o.rule<>p.id));
 PERFORM t_planner.chk('S10f-SIM-new-slots-carry-only-the-new-rules-bound-offsets',
   EXISTS(SELECT 1 FROM beta.slot s WHERE s.id>shwm)
   AND NOT EXISTS(SELECT 1 FROM beta.slot s WHERE s.id>shwm AND s.minutes NOT IN (60,10,2)));
 PERFORM t_planner.chk('S10g-SIM-existing-schedule-keeps-its-own-offsets',
   NOT EXISTS(SELECT 1 FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence
              WHERE o.rule=t.id AND s.minutes NOT IN (30,5)));
 PERFORM t_planner.chk('S10h-SIM-the-overlap-is-real-both-schedules-enabled-at-the-same-starts',
   (SELECT count(*) FROM (SELECT o.starts FROM beta.occurrence o WHERE o.enabled GROUP BY o.starts HAVING count(*)=2) x)=400);
 PERFORM t_planner.chk('S10i-SIM-all-new-slot-due-times-are-future',
   NOT EXISTS(SELECT 1 FROM beta.slot s WHERE s.id>shwm AND s.due<=now()));
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

DO $guard$
BEGIN
 IF NOT EXISTS (
   SELECT FROM pg_trigger
   WHERE tgrelid='beta.occurrence'::regclass AND tgname='zz_override_guard'
     AND tgenabled='O' AND tgfoid='beta.override_guard()'::regprocedure
 ) THEN
   RAISE EXCEPTION 'planner simulation failed to restore the installed occurrence guard';
 END IF;
END $guard$;
