-- EXPERIMENTAL / NOT EXECUTED. Stage 1 lunar regression: LEGACY MONTHLY AND ANNUAL RECURRENCE (native SQL).
-- LAYER: SQL. "As before" means the pre-Stage-1 projectors, frozen verbatim in 00_helpers.sql:
--   t_lr.legacy_project_candidates  = beta.project_candidates of database/personal/0011_duration.sql:150-166
--                                     (superseded by e0034_shared_enumerator.sql, which the run requires), and
--   t_lr.legacy_project_lunar       = beta.project_lunar of 0011_duration.sql:241-264 (not changed by Stage 1).
-- Each scenario runs the frozen legacy oracle on a proposal inside a probe sub-transaction that is rolled back after the
-- id-free output (start, enabled, duration, end, reminder slots, conflict markers) is captured, then runs the INSTALLED
-- projector on the same proposal and compares the two outputs, plus an independent reference computed from the calendar
-- tables (or from isodow / month-day extraction for civil rules) written differently from the code under test.
-- Scope of "monthly" and "annual":
--   * monthly = the reviewed monthly Dashami policy (beta.monthly_dashami_rule / monthly_dashami_calendar, 0009), projected
--     by beta.project_lunar. The civil frequency list has no 'monthly' (once, daily, weekly, yearly only).
--   * annual lunar = beta.lunar_schedule(annual=true) over beta.lunar_reference rows, projected by beta.project_lunar.
--     Fixture reference rows (synthetic key) are inserted so the result does not depend on today's date.
--   * annual civil = frequency 'yearly', projected by beta.project_candidates (strict and rolling), plus weekly with a
--     start collision to compare the conflict behaviour (rolling marker, strict 23505).
-- The monthly Dashami calendar is fixed data (2027-01-01 .. 2028-12-31, CHECK on the table), so LR-01 fails with a clear
-- label if the run date leaves no future calendar day inside today+400 (that is a fixture-window failure, not a regression).
-- Lunar GENERIC rules never reach project_candidates (0012:238-246) and are covered by the other files.
-- Each scenario is rolled back.
--
-- @@BEGIN-GENERATED-HEADER
-- EXPECTED LABELS (22):
--   LR-01-monthly-fixture-window-has-at-least-one-future-calendar-day
--   LR-02-monthly-legacy-oracle-output-has-the-reference-count-and-is-rolled-back
--   LR-03-monthly-installed-projector-equals-the-legacy-oracle-occurrences-and-reminders
--   LR-04-monthly-days-equal-the-independent-calendar-reference
--   LR-05-monthly-reminder-count-is-offsets-times-occurrences-when-all-are-future
--   LR-06-monthly-second-run-adds-nothing
--   LR-07-annual-lunar-fixture-window-has-at-least-one-future-reference-day
--   LR-08-annual-lunar-legacy-oracle-output-has-the-reference-count-and-is-rolled-back
--   LR-09-annual-lunar-installed-projector-equals-the-legacy-oracle
--   LR-10-annual-lunar-days-equal-the-independent-reference-table
--   LR-11-annual-lunar-second-run-adds-nothing
--   LR-12-yearly-reference-has-at-least-one-anniversary
--   LR-13-yearly-strict-installed-equals-the-legacy-oracle
--   LR-14-yearly-strict-days-equal-the-independent-reference
--   LR-15-yearly-strict-second-run-adds-nothing
--   LR-16-yearly-rolling-installed-equals-the-legacy-oracle
--   LR-17-yearly-rolling-days-equal-the-independent-reference
--   LR-18-weekly-strict-start-collision-legacy-oracle-rejects-23505
--   LR-19-weekly-strict-start-collision-installed-rejects-23505
--   LR-20-weekly-strict-failure-installed-wrote-nothing
--   LR-21-weekly-rolling-installed-equals-the-legacy-oracle-including-the-conflict-marker
--   LR-22-weekly-rolling-conflict-candidate-has-no-occurrence
-- EXPECTED REJECTIONS (label -> SQLSTATE):
--   LR-18-weekly-strict-start-collision-legacy-oracle-rejects-23505 -> 23505
--   LR-19-weekly-strict-start-collision-installed-rejects-23505 -> 23505
-- @@END-GENERATED-HEADER

-- L1 monthly Dashami (amanta), through beta.project_lunar.
DO $scn$
DECLARE p beta.proposal; legacy jsonb; installed jsonb; ref date[]; got date[];
        today date:=t_lr.ist_today(); tod time:='06:20';
BEGIN BEGIN
 p:=t_lr.civil('LR-M','once',today+1,tod,ARRAY[0,60],NULL);
 UPDATE beta.proposal SET state='active' WHERE id=p.id;
 INSERT INTO beta.lunar_schedule VALUES(p.id,'delhi-krishna-dashami-monthly-2027-2028-v1','ordinary',false,'sunrise','review');
 INSERT INTO beta.monthly_dashami_rule VALUES(p.id,'amanta');
 p:=t_lr.cur(p.id);
 ref:=ARRAY(SELECT c.day FROM beta.monthly_dashami_calendar c WHERE c.convention='amanta' AND c.day>p.starts
            AND c.day<=today+400 AND (c.day+tod) AT TIME ZONE 'Asia/Kolkata'>now() ORDER BY c.day);
 PERFORM t_lr.chk('LR-01-monthly-fixture-window-has-at-least-one-future-calendar-day',cardinality(ref)>=1);
 BEGIN
   PERFORM t_lr.legacy_project_lunar(p);
   legacy:=t_lr.shape(p.id);
   RAISE EXCEPTION 'probe rollback' USING ERRCODE='T9998';
 EXCEPTION WHEN SQLSTATE 'T9998' THEN NULL; END;
 PERFORM t_lr.chk('LR-02-monthly-legacy-oracle-output-has-the-reference-count-and-is-rolled-back',
   jsonb_array_length(legacy->'occurrences')=cardinality(ref) AND t_lr.occ_count(p.id)=0);
 PERFORM beta.project_lunar(p);
 installed:=t_lr.shape(p.id);
 PERFORM t_lr.chk('LR-03-monthly-installed-projector-equals-the-legacy-oracle-occurrences-and-reminders',installed=legacy);
 got:=ARRAY(SELECT (o.starts AT TIME ZONE 'Asia/Kolkata')::date FROM beta.occurrence o WHERE o.rule=p.id ORDER BY o.starts);
 PERFORM t_lr.chk('LR-04-monthly-days-equal-the-independent-calendar-reference',got=ref);
 PERFORM t_lr.chk('LR-05-monthly-reminder-count-is-offsets-times-occurrences-when-all-are-future',
   t_lr.slot_count(p.id)=(SELECT count(*) FROM beta.occurrence o CROSS JOIN LATERAL unnest(p.offsets) AS u(m)
       WHERE o.rule=p.id AND o.starts-u.m*interval '1 minute'>now()));
 PERFORM beta.project_lunar(p);
 PERFORM t_lr.chk('LR-06-monthly-second-run-adds-nothing',t_lr.shape(p.id)=installed);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- L2 annual lunar (lunar_schedule + lunar_reference), through beta.project_lunar.
DO $scn$
DECLARE p beta.proposal; legacy jsonb; installed jsonb; ref date[]; got date[];
        today date:=t_lr.ist_today(); tod time:='06:25'; ref_key text:='t-lr-annual-key-1';
        d1 date:=t_lr.ist_today()+60; d2 date;
BEGIN BEGIN
 d2:=make_date(extract(year FROM d1)::integer+1,1,11);
 INSERT INTO beta.lunar_reference(lunar_key,month_kind,civil_year,day,selection) VALUES
   (ref_key,'ordinary',extract(year FROM d1)::integer,d1,'single'),
   (ref_key,'ordinary',extract(year FROM d2)::integer,d2,'single');
 p:=t_lr.civil('LR-A','once',today+1,tod,ARRAY[0,15],NULL);
 UPDATE beta.proposal SET state='active' WHERE id=p.id;
 INSERT INTO beta.lunar_schedule VALUES(p.id,ref_key,'ordinary',true,'instant','review');
 p:=t_lr.cur(p.id);
 ref:=ARRAY(SELECT r.day FROM beta.lunar_reference r WHERE r.lunar_key=ref_key AND r.month_kind='ordinary'
            AND (r.selection='single' OR r.selection='review') AND r.day>p.starts AND r.day<=today+400
            AND (r.day+tod) AT TIME ZONE 'Asia/Kolkata'>now() ORDER BY r.day);
 PERFORM t_lr.chk('LR-07-annual-lunar-fixture-window-has-at-least-one-future-reference-day',cardinality(ref)>=1);
 BEGIN
   PERFORM t_lr.legacy_project_lunar(p);
   legacy:=t_lr.shape(p.id);
   RAISE EXCEPTION 'probe rollback' USING ERRCODE='T9998';
 EXCEPTION WHEN SQLSTATE 'T9998' THEN NULL; END;
 PERFORM t_lr.chk('LR-08-annual-lunar-legacy-oracle-output-has-the-reference-count-and-is-rolled-back',
   jsonb_array_length(legacy->'occurrences')=cardinality(ref) AND t_lr.occ_count(p.id)=0);
 PERFORM beta.project_lunar(p);
 installed:=t_lr.shape(p.id);
 PERFORM t_lr.chk('LR-09-annual-lunar-installed-projector-equals-the-legacy-oracle',installed=legacy);
 got:=ARRAY(SELECT (o.starts AT TIME ZONE 'Asia/Kolkata')::date FROM beta.occurrence o WHERE o.rule=p.id ORDER BY o.starts);
 PERFORM t_lr.chk('LR-10-annual-lunar-days-equal-the-independent-reference-table',got=ref);
 PERFORM beta.project_lunar(p);
 PERFORM t_lr.chk('LR-11-annual-lunar-second-run-adds-nothing',t_lr.shape(p.id)=installed);
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- L3 annual civil ('yearly'): strict then rolling, each against its own legacy oracle capture.
DO $scn$
DECLARE p beta.proposal; q beta.proposal; legacy jsonb; installed jsonb; ref date[]; today date:=t_lr.ist_today();
BEGIN BEGIN
 p:=t_lr.civil('LR-Y1','yearly',today+10,time '03:33',ARRAY[0,30],NULL);
 ref:=t_lr.ref_days('yearly',p.starts,p.at_time);
 PERFORM t_lr.chk('LR-12-yearly-reference-has-at-least-one-anniversary',cardinality(ref)>=1);
 BEGIN
   PERFORM t_lr.legacy_project_candidates(p,false);
   legacy:=t_lr.shape(p.id);
   RAISE EXCEPTION 'probe rollback' USING ERRCODE='T9998';
 EXCEPTION WHEN SQLSTATE 'T9998' THEN NULL; END;
 PERFORM beta.project_candidates(p,false);
 installed:=t_lr.shape(p.id);
 PERFORM t_lr.chk('LR-13-yearly-strict-installed-equals-the-legacy-oracle',installed=legacy AND jsonb_array_length(legacy->'occurrences')>=1);
 PERFORM t_lr.chk('LR-14-yearly-strict-days-equal-the-independent-reference',t_lr.written_days(p.id)=ref);
 PERFORM beta.project_candidates(p,false);
 PERFORM t_lr.chk('LR-15-yearly-strict-second-run-adds-nothing',t_lr.shape(p.id)=installed);

 q:=t_lr.civil('LR-Y2','yearly',today+11,time '03:34',ARRAY[0,30],NULL);
 BEGIN
   PERFORM t_lr.legacy_project_candidates(q,true);
   legacy:=t_lr.shape(q.id);
   RAISE EXCEPTION 'probe rollback' USING ERRCODE='T9998';
 EXCEPTION WHEN SQLSTATE 'T9998' THEN NULL; END;
 PERFORM beta.project_candidates(q,true);
 PERFORM t_lr.chk('LR-16-yearly-rolling-installed-equals-the-legacy-oracle',t_lr.shape(q.id)=legacy);
 PERFORM t_lr.chk('LR-17-yearly-rolling-days-equal-the-independent-reference',
   t_lr.written_days(q.id)=t_lr.ref_days('yearly',q.starts,q.at_time));
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;

-- L4 weekly with a start collision on the third candidate: same conflict behaviour as the legacy oracle.
DO $scn$
DECLARE p beta.proposal; q beta.proposal; legacy jsonb; today date:=t_lr.ist_today(); d0 text; s3 timestamptz;
BEGIN BEGIN
 p:=t_lr.civil('LR-W','weekly',today+2,time '03:40',ARRAY[0],NULL);
 q:=t_lr.civil('LR-Wp','once',today+30,time '23:00',ARRAY[0],NULL);
 s3:=((today+2+14)+time '03:40') AT TIME ZONE 'Asia/Kolkata';
 PERFORM t_lr.put_occ(q.id,s3,true,ARRAY[0]);
 d0:=t_lr.state_digest();
 PERFORM t_lr.chk_sqlstate('LR-18-weekly-strict-start-collision-legacy-oracle-rejects-23505','23505',t_lr.legacy_sql('LR-W',false));
 PERFORM t_lr.chk_sqlstate('LR-19-weekly-strict-start-collision-installed-rejects-23505','23505',t_lr.installed_sql('LR-W',false));
 PERFORM t_lr.chk('LR-20-weekly-strict-failure-installed-wrote-nothing',t_lr.state_digest()=d0);
 BEGIN
   PERFORM t_lr.legacy_project_candidates(p,true);
   legacy:=t_lr.shape(p.id);
   RAISE EXCEPTION 'probe rollback' USING ERRCODE='T9998';
 EXCEPTION WHEN SQLSTATE 'T9998' THEN NULL; END;
 PERFORM beta.project_candidates(p,true);
 PERFORM t_lr.chk('LR-21-weekly-rolling-installed-equals-the-legacy-oracle-including-the-conflict-marker',
   t_lr.shape(p.id)=legacy AND jsonb_array_length(legacy->'conflicts')=1);
 PERFORM t_lr.chk('LR-22-weekly-rolling-conflict-candidate-has-no-occurrence',
   NOT EXISTS(SELECT 1 FROM beta.occurrence o WHERE o.rule=p.id AND o.starts=s3));
 RAISE EXCEPTION 'scenario rollback' USING ERRCODE='T9999';
EXCEPTION WHEN SQLSTATE 'T9999' THEN NULL; END; END $scn$;
