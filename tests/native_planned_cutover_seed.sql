INSERT INTO beta.authority(singleton,recipient,bot,enabled,lookback)
VALUES(true,101,102,true,interval '5 minutes');
INSERT INTO beta.live_release(epoch,digest,profile,opens,closes,started,cursor_id)
 SELECT epoch,repeat('a',64),'daily',now()-interval '1 hour',now()+interval '1 hour',true,4567
 FROM beta.authority;
INSERT INTO beta.proposal(request_id,epoch,expires,title,frequency,starts,at_time,offsets,state)
 SELECT n,a.epoch,now()+interval '1 day','Invented rule '||n,'daily',current_date,
 make_time(6+n,0,0),ARRAY[0],CASE WHEN n=3 THEN 'expired' ELSE 'active' END
 FROM generate_series(1,3) n CROSS JOIN beta.authority a;
INSERT INTO beta.occurrence(rule,starts)
 SELECT p.id,CASE WHEN n=0 AND p.request_id=1 THEN date_trunc('second',now())-interval '1 minute'
   ELSE date_trunc('second',now()) + make_interval(days=>n-2,hours=>p.request_id::int) END
 FROM beta.proposal p CROSS JOIN generate_series(0,399) n WHERE p.state='active';
INSERT INTO beta.slot(occurrence,minutes,due) SELECT id,0,starts FROM beta.occurrence;
INSERT INTO beta.ui_call(proposal,epoch,method,state,chat,message)
 SELECT id,epoch,'sendMessage','received',101,11 FROM beta.proposal WHERE request_id=1;
