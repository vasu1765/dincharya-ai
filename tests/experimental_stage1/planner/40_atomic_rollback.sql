-- EXPERIMENTAL / NOT EXECUTED. Atomicity: occurrence and reminder slots are created together or not at all, and a
-- failed replacement leaves the original schedule and its reminders untouched.

-- S09a a failure while creating a reminder slot (inside materialize_candidate) rolls back the occurrence too.
-- The planner shows 400 candidates, so the failure is in slot creation, not in occurrence creation.
DO $scn$
DECLARE p beta.proposal; d0 text;
BEGIN BEGIN
 PERFORM t_planner.seed();
 p:=t_planner.raw_prop('daily',t_planner.ist_today()+1,time '09:00',ARRAY[10,10],NULL);
 PERFORM t_planner.chk('S09a-planner-shows-candidates-so-failure-is-in-slot-creation',
   (SELECT count(*) FROM beta.civil_enumerate(p) e)=400);
 d0:=t_planner.state_digest();
 PERFORM t_planner.chk_sqlstate('S09a-duplicate-offsets-strict-rejected-23505',t_planner.mat_sql(p.id,false,NULL),'23505');
 PERFORM t_planner.chk('S09a-strict-slot-failure-rolled-back-occurrence-and-slots',
   t_planner.occ_count(p.id)=0 AND t_planner.slot_count(p.id)=0);
 PERFORM t_planner.chk_sqlstate('S09a-duplicate-offsets-rolling-not-swallowed-23505',t_planner.mat_sql(p.id,true,NULL),'23505');
 PERFORM t_planner.chk('S09a-rolling-slot-failure-rolled-back-occurrence-and-slots',
   t_planner.occ_count(p.id)=0 AND t_planner.slot_count(p.id)=0
   AND NOT EXISTS(SELECT 1 FROM beta.projection_conflict c WHERE c.rule=p.id));
 PERFORM t_planner.chk('S09a-whole-schema-state-byte-identical-after-failures',t_planner.state_digest()=d0);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- S09a2 a CHECK failure on the slot (offset below zero) is not a handled projection conflict in either mode.
DO $scn$
DECLARE p beta.proposal;
BEGIN BEGIN
 PERFORM t_planner.seed();
 p:=t_planner.raw_prop('once',t_planner.ist_today()+1,time '09:05',ARRAY[-5],NULL);
 PERFORM t_planner.chk_sqlstate('S09a2-negative-offset-strict-rejected-23514',t_planner.mat_sql(p.id,false,NULL),'23514');
 PERFORM t_planner.chk_sqlstate('S09a2-negative-offset-rolling-rejected-23514',t_planner.mat_sql(p.id,true,NULL),'23514');
 PERFORM t_planner.chk('S09a2-no-occurrence-without-its-slots',t_planner.occ_count(p.id)=0 AND t_planner.slot_count(p.id)=0);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- S09b a conflict at candidate 3 rolls back candidates 1 and 2 with their slots (strict); partner untouched.
DO $scn$
DECLARE tom date:=t_planner.ist_today()+1; p beta.proposal; q beta.proposal; s3 timestamptz; pd text; d0 text;
BEGIN BEGIN
 PERFORM t_planner.seed();
 p:=t_planner.new_prop('daily',tom,time '05:30',ARRAY[30,5],NULL);
 q:=t_planner.new_prop('once',tom+5,time '23:00',ARRAY[5],NULL);
 s3:=t_planner.nth_start(p.id,NULL,3);
 PERFORM t_planner.put_occ(q.id,s3,true,ARRAY[5]);
 pd:=t_planner.rule_digest(q.id); d0:=t_planner.state_digest();
 PERFORM t_planner.chk_sqlstate('S09b-strict-rejects-at-candidate-3-23505',t_planner.mat_sql(p.id,false,NULL),'23505');
 PERFORM t_planner.chk('S09b-candidates-1-and-2-and-their-slots-rolled-back',
   t_planner.occ_count(p.id)=0 AND t_planner.slot_count(p.id)=0);
 PERFORM t_planner.chk('S09b-partner-schedule-and-reminders-unchanged',t_planner.rule_digest(q.id)=pd);
 PERFORM t_planner.chk('S09b-whole-schema-state-byte-identical',t_planner.state_digest()=d0);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- S09c a replacement that fails after the authoritative disable (cancel_flow) rolls the disable back: the original
-- schedule, its reminders, its revision and state are exactly as before. The same sequence is what beta.ui_decide runs
-- inside its own exception block (0012:262-280); here the block is explicit.
DO $scn$
DECLARE tom date:=t_planner.ist_today()+1; t beta.proposal; p2 beta.proposal; u beta.proposal; s5 timestamptz;
        got text:='none'; control boolean:=false; td text; sd text; t_rev integer;
BEGIN BEGIN
 PERFORM t_planner.seed();
 t:=t_planner.new_prop('daily',tom,time '08:00',ARRAY[30,5],NULL);
 PERFORM t_planner.activate(t.id);
 p2:=t_planner.new_prop('daily',tom,time '08:00',ARRAY[15],60);
 u:=t_planner.new_prop('once',tom+8,time '08:30',ARRAY[5],60);
 s5:=t_planner.nth_start(p2.id,t.id,5);
 PERFORM t_planner.put_occ(u.id,s5+interval '30 minutes',true,ARRAY[5]);
 t_rev:=(t_planner.cur(t.id)).revision;
 td:=t_planner.rule_digest(t.id); sd:=t_planner.state_digest();
 PERFORM t_planner.chk('S09c-planner-predicted-the-failing-candidate',
   (SELECT count(*) FROM beta.civil_enumerate(p2,t.id) e WHERE e.conflict_kind IS NOT NULL)=1);
 -- Control: the authoritative disable alone does cancel reminders (so the comparison below is not vacuous).
 BEGIN
   PERFORM t_planner.cancel_flow(t.id);
   control:=EXISTS(SELECT 1 FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence
                   WHERE o.rule=t.id AND s.state='cancelled')
            AND NOT EXISTS(SELECT 1 FROM beta.occurrence o WHERE o.rule=t.id AND o.enabled AND o.starts>now());
   RAISE EXCEPTION 'control rollback' USING ERRCODE='T9998';
 EXCEPTION WHEN SQLSTATE 'T9998' THEN NULL; END;
 PERFORM t_planner.chk('S09c-control-disable-alone-cancels-reminders-and-disables-occurrences',control);
 PERFORM t_planner.chk('S09c-control-rolled-back-cleanly',t_planner.state_digest()=sd);
 -- The real sequence: disable the source, then decide the replacement; the decision fails at candidate 5.
 BEGIN
   PERFORM t_planner.cancel_flow(t.id);
   PERFORM t_planner.activate(p2.id);
 EXCEPTION WHEN OTHERS THEN got:=SQLSTATE; END;
 PERFORM t_planner.chk('S09c-replacement-failure-sqlstate-23P01',got='23P01');
 PERFORM t_planner.chk('S09c-original-schedule-and-reminders-unchanged',t_planner.rule_digest(t.id)=td);
 PERFORM t_planner.chk('S09c-original-state-active-and-revision-unchanged',
   (t_planner.cur(t.id)).state='active' AND (t_planner.cur(t.id)).revision=t_rev);
 PERFORM t_planner.chk('S09c-replacement-still-pending-with-no-rows',
   (t_planner.cur(p2.id)).state='pending' AND t_planner.occ_count(p2.id)=0 AND t_planner.slot_count(p2.id)=0);
 PERFORM t_planner.chk('S09c-no-change-review-left-behind',NOT EXISTS(SELECT 1 FROM beta.change_review));
 PERFORM t_planner.chk('S09c-whole-schema-state-byte-identical',t_planner.state_digest()=sd);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;
