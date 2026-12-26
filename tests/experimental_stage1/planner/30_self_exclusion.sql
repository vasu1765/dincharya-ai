-- EXPERIMENTAL / NOT EXECUTED. Civil modification (replace) with precise self-exclusion.
-- The real authoritative calls are used for the lifecycle: beta.review_change, beta.apply_change, beta.decide
-- (the same sequence beta.ui_decide runs at 0012:269-270). Only the enumerator/materializer are experimental.

-- S08 replace a daily schedule by a daily schedule at the same time (every candidate collides with the source).
DO $scn$
DECLARE tom date:=t_planner.ist_today()+1; t beta.proposal; p2 beta.proposal; plan_pre jsonb; plan_post jsonb;
        dg_pre text; dg_post text; t_digest_pre text; hwm bigint;
BEGIN BEGIN
 PERFORM t_planner.seed();
 t:=t_planner.new_prop('daily',tom,time '08:00',ARRAY[30],NULL);
 PERFORM t_planner.chk('S08-setup-source-schedule-active-via-real-decide',t_planner.activate(t.id)='active');
 PERFORM t_planner.chk('S08-setup-source-has-400-occurrences',t_planner.occ_count(t.id)=400);
 p2:=t_planner.new_prop('daily',tom,time '08:00',ARRAY[15,5],NULL);
 PERFORM t_planner.chk('S08a-without-self-exclusion-every-candidate-collides',
   (SELECT count(*)=400 AND bool_and(e.conflict_kind='start') FROM beta.civil_enumerate(p2) e));
 PERFORM t_planner.chk('S08b-self-exclusion-clears-all-and-names-the-source-occurrence',
   (SELECT count(*)=400 AND bool_and(e.conflict_kind IS NULL AND cardinality(e.cand_self_excluded)=1
                                    AND e.conflict_with='{}'::bigint[])
    FROM beta.civil_enumerate(p2,t.id) e));
 PERFORM t_planner.chk('S08b-self-excluded-ids-are-the-source-rules-own-occurrences',
   NOT EXISTS(SELECT 1 FROM beta.civil_enumerate(p2,t.id) e, unnest(e.cand_self_excluded) AS x(id)
              WHERE NOT EXISTS(SELECT 1 FROM beta.occurrence o WHERE o.id=x.id AND o.rule=t.id AND o.enabled)));
 plan_pre:=t_planner.plan_json(p2.id,t.id);
 dg_pre:=beta.civil_plan_digest(p2,t.id);
 -- Guard: the materializer refuses to honour the claim while the source is still enabled, and writes nothing.
 PERFORM t_planner.chk_sqlstate('S08c-materializer-refuses-undisabled-self-exclusion-55000',
   t_planner.mat_sql(p2.id,false,t.id),'55000');
 PERFORM t_planner.chk('S08c-refusal-wrote-nothing',t_planner.occ_count(p2.id)=0 AND t_planner.slot_count(p2.id)=0);
 PERFORM t_planner.chk_sqlstate('S08c-strict-without-claim-rejects-start-collision-23505',
   t_planner.mat_sql(p2.id,false,NULL),'23505');
 -- The authoritative disable, then compare.
 PERFORM t_planner.chk('S08d-real-apply-change-cancels-source',t_planner.cancel_flow(t.id)='cancelled');
 PERFORM t_planner.chk('S08d-source-future-occurrences-disabled-and-reminders-cancelled',
   NOT EXISTS(SELECT 1 FROM beta.occurrence o WHERE o.rule=t.id AND o.enabled AND o.starts>now())
   AND NOT EXISTS(SELECT 1 FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence
                  WHERE o.rule=t.id AND s.state='pending'));
 dg_post:=beta.civil_plan_digest(t_planner.cur(p2.id),t.id);
 PERFORM t_planner.chk('S08e-owner-visible-plan-identical-before-and-after-the-disable',dg_pre=dg_post);
 PERFORM t_planner.chk('S08e-plan-without-claim-after-disable-is-also-identical',
   beta.civil_plan_digest(t_planner.cur(p2.id))=dg_pre);
 plan_post:=t_planner.compare('S08f-replacement-after-disable',p2.id,false,t.id,400);
 PERFORM t_planner.chk('S08f-plan-before-disable-equals-plan-after-disable-equals-written',plan_pre=plan_post);
 PERFORM t_planner.chk('S08f-replacement-reminders-use-the-replacement-offsets-only',
   NOT EXISTS(SELECT 1 FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence
              WHERE o.rule=p2.id AND s.minutes NOT IN (15,5)));
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- S08g the whole real owner path: preview plan (with self-exclusion) versus what beta.decide writes after
-- review_change + apply_change. beta.decide reaches the shared materializer only through project_candidates.
DO $scn$
DECLARE tom date:=t_planner.ist_today()+1; t beta.proposal; p2 beta.proposal; plan_pre jsonb; t_future_count bigint;
BEGIN BEGIN
 PERFORM t_planner.seed();
 t:=t_planner.new_prop('weekly',tom,time '19:00',ARRAY[60,10],45);
 PERFORM t_planner.activate(t.id);
 p2:=t_planner.new_prop('weekly',tom,time '19:15',ARRAY[30],45);
 PERFORM t_planner.chk('S08g-ranges-collide-without-exclusion',
   (SELECT count(*)>0 AND bool_and(e.conflict_kind='duration') FROM beta.civil_enumerate(p2) e));
 plan_pre:=t_planner.plan_json(p2.id,t.id);
 PERFORM t_planner.chk('S08g-preview-plan-is-nonempty-and-collision-free',jsonb_array_length(plan_pre)>0);
 PERFORM t_planner.cancel_flow(t.id);
 PERFORM t_planner.decide_and_compare('S08g-replace',p2.id,plan_pre);
 PERFORM t_planner.chk('S08g-replacement-state-active-source-state-cancelled',
   (t_planner.cur(p2.id)).state='active' AND (t_planner.cur(t.id)).state='cancelled');
 PERFORM t_planner.chk('S08g-source-rows-kept-disabled-not-deleted',
   t_planner.occ_count(t.id)>0
   AND NOT EXISTS(SELECT 1 FROM beta.occurrence o WHERE o.rule=t.id AND o.enabled AND o.starts>now()));
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- S08h a RUNNING occurrence of the source (started before now) is not disabled by apply_change, so it must NOT
-- be self-excluded: it still collides with an overlapping replacement candidate.
DO $scn$
DECLARE t beta.proposal; p3 beta.proposal; m timestamptz:=date_trunc('minute',now()); v timestamptz; sday date; stod time;
        running bigint; future_occ bigint; plan_pre text;
BEGIN BEGIN
 PERFORM t_planner.seed();
 t:=t_planner.raw_prop('daily',t_planner.ist_today()+9,time '20:00',ARRAY[30],120,'active');
 running:=t_planner.put_occ(t.id,m-interval '30 minutes',true,ARRAY[30]);
 future_occ:=t_planner.put_occ(t.id,m+interval '2 days',true,ARRAY[30]);
 v:=m+interval '10 minutes';
 sday:=(v AT TIME ZONE 'Asia/Kolkata')::date; stod:=(v AT TIME ZONE 'Asia/Kolkata')::time;
 p3:=t_planner.new_prop('once',sday,stod,ARRAY[5],30);
 PERFORM t_planner.chk('S08h-planner-keeps-running-occurrence-as-conflict-under-self-exclusion',
   (SELECT e.conflict_kind='duration' AND e.conflict_with=ARRAY[running] AND e.cand_self_excluded='{}'::bigint[]
    FROM beta.civil_enumerate(p3,t.id) e));
 PERFORM t_planner.cancel_flow(t.id);
 PERFORM t_planner.chk('S08h-apply-change-disabled-only-the-future-occurrence',
   (SELECT NOT o.enabled FROM beta.occurrence o WHERE o.id=future_occ)
   AND (SELECT o.enabled FROM beta.occurrence o WHERE o.id=running));
 PERFORM t_planner.chk_sqlstate('S08h-materializer-agrees-with-planner-23P01',
   t_planner.mat_sql(p3.id,false,t.id),'23P01');
 PERFORM t_planner.chk('S08h-rejection-wrote-nothing',t_planner.occ_count(p3.id)=0 AND t_planner.slot_count(p3.id)=0);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- S08i third-party collision survives self-exclusion; strict fails, rolling records exactly it.
DO $scn$
DECLARE tom date:=t_planner.ist_today()+1; t beta.proposal; p2 beta.proposal; u beta.proposal; s5 timestamptz;
        uocc bigint; tocc5 bigint; plan_pre jsonb; ud text;
BEGIN BEGIN
 PERFORM t_planner.seed();
 t:=t_planner.new_prop('daily',tom,time '08:00',ARRAY[30],NULL);
 PERFORM t_planner.activate(t.id);
 p2:=t_planner.new_prop('daily',tom,time '08:00',ARRAY[15],60);
 u:=t_planner.new_prop('once',tom+8,time '08:30',ARRAY[5],60);
 s5:=t_planner.nth_start(p2.id,t.id,5);
 uocc:=t_planner.put_occ(u.id,s5+interval '30 minutes',true,ARRAY[5]);
 ud:=t_planner.rule_digest(u.id);
 SELECT o.id INTO STRICT tocc5 FROM beta.occurrence o WHERE o.rule=t.id AND o.starts=s5;
 PERFORM t_planner.chk('S08i-only-the-third-party-collision-remains-under-self-exclusion',
   (SELECT count(*) FROM beta.civil_enumerate(p2,t.id) e WHERE e.conflict_kind IS NOT NULL)=1
   AND (SELECT e.conflict_kind='duration' AND e.conflict_with=ARRAY[uocc] AND e.cand_self_excluded=ARRAY[tocc5]
        FROM beta.civil_enumerate(p2,t.id) e WHERE e.cand_ord=5));
 PERFORM t_planner.cancel_flow(t.id);
 PERFORM t_planner.chk_sqlstate('S08i-strict-rejects-the-third-party-collision-23P01',
   t_planner.mat_sql(p2.id,false,t.id),'23P01');
 PERFORM t_planner.compare('S08i-rolling-with-self-exclusion',p2.id,true,t.id,399);
 PERFORM t_planner.chk('S08i-rolling-recorded-only-candidate-5',
   (SELECT array_agg(c.starts) FROM beta.projection_conflict c WHERE c.rule=p2.id)=ARRAY[s5]);
 PERFORM t_planner.chk('S08i-third-party-schedule-unchanged',t_planner.rule_digest(u.id)=ud);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;
