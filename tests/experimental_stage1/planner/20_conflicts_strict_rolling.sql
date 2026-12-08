-- EXPERIMENTAL / NOT EXECUTED. Predicted conflicts versus the real constraints, strict and rolling modes.
-- Strict = rolling=false (owner approval, raises). Rolling = rolling=true (roll_forward, records projection_conflict).

-- S07a exact-start conflict at candidate 3 (point versus point).
DO $scn$
DECLARE tom date:=t_planner.ist_today()+1; p beta.proposal; q beta.proposal; s3 timestamptz; partner bigint;
        pd text; rev integer;
BEGIN BEGIN
 PERFORM t_planner.seed();
 p:=t_planner.new_prop('daily',tom,time '05:00',ARRAY[30],NULL);
 q:=t_planner.new_prop('once',tom+5,time '23:00',ARRAY[5],NULL);
 s3:=t_planner.nth_start(p.id,NULL,3);
 partner:=t_planner.put_occ(q.id,s3,true,ARRAY[5]);
 pd:=t_planner.rule_digest(q.id);
 rev:=p.revision;
 PERFORM t_planner.chk('S07a-planner-flags-exactly-candidate-3-as-start-conflict',
   (SELECT count(*) FROM beta.civil_enumerate(p) e WHERE e.conflict_kind IS NOT NULL)=1
   AND (SELECT e.conflict_kind='start' AND e.conflict_with=ARRAY[partner] FROM beta.civil_enumerate(p) e WHERE e.cand_ord=3));
 PERFORM t_planner.chk_sqlstate('S07a-strict-rejects-start-conflict-23505',t_planner.mat_sql(p.id,false,NULL),'23505');
 PERFORM t_planner.chk('S07a-strict-failure-left-no-occurrence-and-no-slot',
   t_planner.occ_count(p.id)=0 AND t_planner.slot_count(p.id)=0);
 PERFORM t_planner.compare('S07a-rolling',p.id,true,NULL,399);
 PERFORM t_planner.chk('S07a-rolling-records-exactly-the-predicted-conflict',
   (SELECT array_agg(c.starts) FROM beta.projection_conflict c WHERE c.rule=p.id)=ARRAY[s3]
   AND (SELECT c.revision FROM beta.projection_conflict c WHERE c.rule=p.id)=rev);
 PERFORM t_planner.chk('S07a-rolling-conflicted-candidate-has-no-occurrence-or-slot',
   NOT EXISTS(SELECT 1 FROM beta.occurrence o WHERE o.rule=p.id AND o.starts=s3));
 PERFORM t_planner.chk('S07a-partner-occurrence-and-slots-unchanged',t_planner.rule_digest(q.id)=pd);
 -- Rerun is idempotent: the conflict is still there, still one marker, nothing new written.
 PERFORM beta.civil_materialize(t_planner.cur(p.id),true,NULL);
 PERFORM t_planner.chk('S07a-rolling-rerun-idempotent',
   (SELECT count(*) FROM beta.projection_conflict c WHERE c.rule=p.id)=1 AND t_planner.occ_count(p.id)=399);
 -- Disabling the partner lets the next rolling run materialize it and clear the marker (0011:141 DELETE).
 UPDATE beta.occurrence SET enabled=false WHERE id=partner;
 PERFORM t_planner.chk('S07a-planner-reports-candidate-free-after-partner-disabled',
   (SELECT e.conflict_kind IS NULL FROM beta.civil_enumerate(t_planner.cur(p.id)) e WHERE e.cand_starts=s3));
 PERFORM beta.civil_materialize(t_planner.cur(p.id),true,NULL);
 PERFORM t_planner.chk('S07a-rolling-conflict-clears-and-occurrence-appears',
   t_planner.occ_count(p.id)=400 AND NOT EXISTS(SELECT 1 FROM beta.projection_conflict c WHERE c.rule=p.id));
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- S07b duration overlap at a different start (range versus range) at candidate 2.
DO $scn$
DECLARE tom date:=t_planner.ist_today()+1; p beta.proposal; q beta.proposal; s2 timestamptz; partner bigint; pd text;
BEGIN BEGIN
 PERFORM t_planner.seed();
 p:=t_planner.new_prop('daily',tom,time '04:00',ARRAY[10],60);
 q:=t_planner.new_prop('once',tom+3,time '10:00',ARRAY[5],60);
 s2:=t_planner.nth_start(p.id,NULL,2);
 partner:=t_planner.put_occ(q.id,s2+interval '30 minutes',true,ARRAY[5]);
 pd:=t_planner.rule_digest(q.id);
 PERFORM t_planner.chk('S07b-planner-flags-candidate-2-as-duration-conflict',
   (SELECT count(*) FROM beta.civil_enumerate(p) e WHERE e.conflict_kind IS NOT NULL)=1
   AND (SELECT e.conflict_kind='duration' AND e.conflict_with=ARRAY[partner] FROM beta.civil_enumerate(p) e WHERE e.cand_ord=2));
 PERFORM t_planner.chk_sqlstate('S07b-strict-rejects-duration-overlap-23P01',t_planner.mat_sql(p.id,false,NULL),'23P01');
 PERFORM t_planner.chk('S07b-strict-failure-left-no-occurrence-and-no-slot',
   t_planner.occ_count(p.id)=0 AND t_planner.slot_count(p.id)=0);
 PERFORM t_planner.compare('S07b-rolling',p.id,true,NULL,399);
 PERFORM t_planner.chk('S07b-rolling-records-exactly-the-predicted-conflict',
   (SELECT array_agg(c.starts) FROM beta.projection_conflict c WHERE c.rule=p.id)=ARRAY[s2]);
 PERFORM t_planner.chk('S07b-partner-occurrence-and-slots-unchanged',t_planner.rule_digest(q.id)=pd);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- S07c / S07d interior points are not conflicts in either direction (policy D3: a point has no end, so it is
-- outside the exclusion constraint; only an identical start is a conflict).
DO $scn$
DECLARE tom date:=t_planner.ist_today()+1; p beta.proposal; q beta.proposal; w beta.proposal; s1 timestamptz;
BEGIN BEGIN
 PERFORM t_planner.seed();
 q:=t_planner.new_prop('once',tom+4,time '10:00',ARRAY[5],60);
 p:=t_planner.new_prop('daily',tom,time '02:00',ARRAY[10],NULL);
 s1:=t_planner.nth_start(p.id,NULL,1);
 PERFORM t_planner.put_occ(q.id,s1-interval '20 minutes',true,ARRAY[5]);
 PERFORM t_planner.chk('S07c-point-inside-existing-range-is-not-a-conflict',
   NOT EXISTS(SELECT 1 FROM beta.civil_enumerate(p) e WHERE e.conflict_kind IS NOT NULL));
 PERFORM t_planner.compare('S07c-point-inside-range-strict',p.id,false,NULL,400);
 w:=t_planner.new_prop('daily',tom,time '03:00',ARRAY[10],120);
 PERFORM t_planner.put_occ((t_planner.new_prop('once',tom+6,time '09:00',ARRAY[5],NULL)).id,
                           t_planner.nth_start(w.id,NULL,2)+interval '15 minutes',true,ARRAY[5]);
 PERFORM t_planner.chk('S07d-existing-point-inside-new-range-is-not-a-conflict',
   NOT EXISTS(SELECT 1 FROM beta.civil_enumerate(w) e WHERE e.conflict_kind IS NOT NULL));
 PERFORM t_planner.compare('S07d-existing-point-inside-new-range-strict',w.id,false,NULL,400);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- S07e identical start and overlapping range at once: both constraints can fire. Which of the two is raised
-- first depends on constraint check order; the planner only predicts "a conflict", reporting 'start' as kind.
-- Rolling mode is immune (both names are handled the same, 0011:144).
DO $scn$
DECLARE tom date:=t_planner.ist_today()+1; p beta.proposal; q beta.proposal; s2 timestamptz; partner bigint;
BEGIN BEGIN
 PERFORM t_planner.seed();
 p:=t_planner.new_prop('daily',tom,time '14:00',ARRAY[10],60);
 q:=t_planner.new_prop('once',tom+3,time '10:00',ARRAY[5],60);
 s2:=t_planner.nth_start(p.id,NULL,2);
 partner:=t_planner.put_occ(q.id,s2,true,ARRAY[5]);
 PERFORM t_planner.chk('S07e-planner-flags-the-double-conflict',
   (SELECT e.conflict_kind IS NOT NULL AND e.conflict_with=ARRAY[partner] FROM beta.civil_enumerate(p) e WHERE e.cand_ord=2));
 PERFORM t_planner.chk_sqlstate_in('S07e-strict-rejects-double-conflict-23505-or-23P01',
   t_planner.mat_sql(p.id,false,NULL),ARRAY['23505','23P01']);
 PERFORM t_planner.compare('S07e-rolling',p.id,true,NULL,399);
 PERFORM t_planner.chk('S07e-rolling-records-the-conflict',
   (SELECT array_agg(c.starts) FROM beta.projection_conflict c WHERE c.rule=p.id)=ARRAY[s2]);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- S07f self-exclusion hides only the named replaced rule's FUTURE occurrences: an unrelated running occurrence
-- that overlaps the same candidate stays a conflict, and the replaced rule's own future occurrence is listed as excluded.
DO $scn$
DECLARE p beta.proposal; t beta.proposal; u beta.proposal; t_future bigint; u_running bigint;
        m timestamptz:=date_trunc('minute',now()); v timestamptz; sday date; stod time;
BEGIN BEGIN
 PERFORM t_planner.seed();
 t:=t_planner.raw_prop('daily',t_planner.ist_today()+9,time '20:00',ARRAY[5],120,'active');
 u:=t_planner.raw_prop('daily',t_planner.ist_today()+9,time '20:30',ARRAY[5],120,'pending');
 t_future:=t_planner.put_occ(t.id,m+interval '100 minutes',true);
 u_running:=t_planner.put_occ(u.id,m-interval '30 minutes',true);
 v:=m+interval '10 minutes';
 sday:=(v AT TIME ZONE 'Asia/Kolkata')::date; stod:=(v AT TIME ZONE 'Asia/Kolkata')::time;
 p:=t_planner.new_prop('once',sday,stod,ARRAY[5],120);
 PERFORM t_planner.chk('S07f-without-exclusion-both-partners-conflict',
   (SELECT e.conflict_kind='duration' AND e.conflict_with=ARRAY[t_future,u_running] FROM beta.civil_enumerate(p) e)
   OR (SELECT e.conflict_kind='duration' AND e.conflict_with=ARRAY[u_running,t_future] FROM beta.civil_enumerate(p) e));
 PERFORM t_planner.chk('S07f-excluding-t-hides-only-t-future-occurrence',
   (SELECT e.conflict_kind='duration' AND e.conflict_with=ARRAY[u_running]
           AND e.cand_self_excluded=ARRAY[t_future] FROM beta.civil_enumerate(p,t.id) e));
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;
