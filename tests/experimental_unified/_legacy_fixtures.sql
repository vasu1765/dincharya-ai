-- Include (after _unified_prelude.sql): fixtures of the legacy-recurrence review scenarios (run_legacy_paths.sql). Emits no label.
-- Fixture-only writes, never the asserted action: the synthetic lunar reference row, the partner occurrences (t_lr.put_occ) and
-- the rule preview call row (beta.ui_call, the row reserve_duration_draft writes). Everything else is the real projector:
-- beta.project_lunar writes the occurrences, records the withheld conflict, and the installed capture trigger writes the review.

-- A legacy rule (no lunar_generic_rule) whose first reference day is withheld by one partner. kind 'annual' = one synthetic
-- lunar_reference row at today+60 (date independent); kind 'monthly' = the earliest future day of the fixed monthly Dashami
-- calendar (fails with T0003 when the run date leaves no calendar day inside the 400 day projection window).
-- The rule: 30 minutes at 06:30, offsets {0}. The partner (30 minutes, 10 minutes later) overlaps the withheld start.
-- Returns the occurrence review id.
CREATE FUNCTION t_u.mk_legacy_review(tag text, kind text) RETURNS uuid LANGUAGE plpgsql AS $$
DECLARE today date:=t_lr.ist_today(); tod time:=time '06:30'; r beta.proposal; pt beta.proposal; d date; ref_key text;
 blocked timestamptz; rv uuid;
BEGIN
 r:=t_lr.civil(tag,'once',today+1,tod,ARRAY[0],30);
 UPDATE beta.proposal SET state='active' WHERE id=r.id;
 IF kind='annual' THEN
   d:=today+60; ref_key:='t-u-annual-'||tag;
   INSERT INTO beta.lunar_reference(lunar_key,month_kind,civil_year,day,selection)
   VALUES(ref_key,'ordinary',extract(year FROM d)::integer,d,'single');
   INSERT INTO beta.lunar_schedule VALUES(r.id,ref_key,'ordinary',true,'instant','review');
 ELSE
   SELECT min(c.day) INTO d FROM beta.monthly_dashami_calendar c
   WHERE c.convention='amanta' AND c.day>today+1 AND c.day<=today+400 AND (c.day+tod) AT TIME ZONE 'Asia/Kolkata'>now();
   IF d IS NULL THEN RAISE EXCEPTION 'fixture window: no future monthly Dashami calendar day' USING ERRCODE='T0003'; END IF;
   INSERT INTO beta.lunar_schedule VALUES(r.id,'delhi-krishna-dashami-monthly-2027-2028-v1','ordinary',false,'sunrise','review');
   INSERT INTO beta.monthly_dashami_rule VALUES(r.id,'amanta');
 END IF;
 r:=t_lr.cur(r.id);
 blocked:=(d+tod) AT TIME ZONE 'Asia/Kolkata';
 pt:=t_lr.civil(tag||'-partner','once',d,time '06:40',ARRAY[0],30);
 PERFORM t_lr.put_occ(pt.id,blocked+interval '10 minutes',true,ARRAY[0]);
 INSERT INTO beta.ui_call(epoch,proposal,method) VALUES(r.epoch,r.id,'sendMessage');
 PERFORM beta.project_lunar(r);
 SELECT x.id INTO STRICT rv FROM beta.occurrence_review x WHERE x.rule=r.id AND x.conflict_start=blocked;
 RETURN rv;
END $$;

-- Fixture: one more partner (30 minutes at tod) on the IST day of the review's withheld start (a changed conflict set). tod must
-- overlap the withheld 06:30-07:00 window without overlapping the first partner (06:40-07:10), for example 06:05.
CREATE FUNCTION t_u.add_partner_for_review(nm text, rv uuid, tod time) RETURNS bigint LANGUAGE plpgsql AS $$
DECLARE d date; pt beta.proposal;
BEGIN
 SELECT (x.conflict_start AT TIME ZONE 'Asia/Kolkata')::date INTO STRICT d FROM beta.occurrence_review x WHERE x.id=rv;
 pt:=t_lr.civil(nm,'once',d,tod,ARRAY[0],30);
 RETURN t_lr.put_occ(pt.id,(d+tod) AT TIME ZONE 'Asia/Kolkata',true,ARRAY[0]);
END $$;
