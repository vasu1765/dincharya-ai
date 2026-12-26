-- Fixture helpers run only inside a disposable scenario transaction.
CREATE FUNCTION t_u.initial_draft(tag text, kind text, day_offset integer)
RETURNS TABLE(proposal uuid,ticket uuid,epoch uuid)
LANGUAGE plpgsql AS $$
DECLARE day0 date:=t_lr.ist_today()+day_offset; pid uuid; partner beta.proposal;
 p beta.proposal; first_monthly date;
BEGIN
 IF kind IN ('monthly','annual','paired','synthetic') THEN
   PERFORM t_lr.mk_profile(tag||'-a',11,CASE WHEN kind='annual' THEN 'annual' ELSE 'monthly' END,
     CASE WHEN kind='annual' THEN 'chaitra' END,1,420,ARRAY[day_offset,day_offset+30],
     CASE WHEN kind='synthetic' THEN 'synthetic' ELSE 'qualified' END);
   IF kind='paired' THEN
     PERFORM t_lr.mk_profile(tag||'-b',26,'monthly',NULL,1,420,ARRAY[day_offset+1,day_offset+31],'qualified');
   END IF;
   pid:=t_lr.mk_rule(tag,tag||'-a',kind='monthly',time '12:30',ARRAY[60,0],30,
                    CASE WHEN kind='paired' THEN tag||'-b' END);
   IF kind='monthly' THEN
     -- An installed guarded sunrise forecast has no selected day or reminder.
     INSERT INTO beta.lunar_forecast(profile,identity,cycle,anchor,selected_day,disposition,margin_seconds)
     VALUES(t_lr.dg(tag||'-a'), '{"guarded":true}', 9, day0+10, NULL, 'guarded',NULL);
   END IF;
 ELSE
   IF kind='legacy-monthly' THEN
     SELECT min(c.day) INTO STRICT first_monthly FROM beta.monthly_dashami_calendar c
      WHERE c.convention='amanta' AND c.day>=day0 AND c.day<=t_lr.ist_today()+400;
     day0:=first_monthly;
   END IF;
   p:=t_lr.civil(tag,'once',day0,time '12:30',ARRAY[60,0],30);
   pid:=p.id;
   IF kind='legacy-monthly' THEN
     INSERT INTO beta.lunar_schedule VALUES(pid,'delhi-krishna-dashami-monthly-2027-2028-v1','ordinary',false,'sunrise','review');
     INSERT INTO beta.monthly_dashami_rule VALUES(pid,'amanta');
   ELSE
     INSERT INTO beta.lunar_reference VALUES('fixture-initial-lunar','ordinary',extract(year FROM day0)::integer,day0,'single');
     INSERT INTO beta.lunar_schedule VALUES(pid,'fixture-initial-lunar','ordinary',true,'sunrise','review');
   END IF;
 END IF;

 p:=t_lr.cur(pid);
 partner:=t_lr.civil(tag||'-partner','once',day0,time '12:40',ARRAY[0],30);
 PERFORM t_lr.put_occ(partner.id,(day0+time '12:40') AT TIME ZONE 'Asia/Kolkata',true,ARRAY[0]);
 INSERT INTO beta.ui_call(epoch,proposal,method) VALUES(p.epoch,p.id,'sendMessage')
 RETURNING id INTO ticket;
 proposal:=pid;
 epoch:=p.epoch;
 RETURN NEXT;
END $$;
