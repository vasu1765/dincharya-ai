INSERT INTO beta.authority(singleton,recipient,bot,enabled,lookback)
 VALUES(true,101,102,true,interval '5 minutes');
INSERT INTO beta.proposal(id,request_id,epoch,expires,title,frequency,starts,at_time,offsets,state)
 SELECT '11111111-1111-4111-8111-111111111111',23001,epoch,now()+interval '1 hour',
 'Synthetic restoration fixture','once',current_date,'10:00',ARRAY[0],'active' FROM beta.authority;
INSERT INTO beta.occurrence(rule,starts)
 SELECT id,date_trunc('second',now()-interval '1 second') FROM beta.proposal;
INSERT INTO beta.slot(occurrence,minutes,due) SELECT id,0,starts FROM beta.occurrence;
GRANT personal_journal_delivery_test TO personal_worker,personal_journal_attestor,personal_gateway;
INSERT INTO beta.proposal(id,request_id,epoch,expires,title,frequency,starts,at_time,offsets,state)
 SELECT '22222222-2222-4222-8222-222222222222',23008,epoch,now()+interval '1 hour',
 'Synthetic future restore fixture','daily',current_date+4,'10:00',ARRAY[0],'active' FROM beta.authority;
INSERT INTO beta.occurrence(rule,starts)
 SELECT id,date_trunc('second',now()+interval '4 days') FROM beta.proposal WHERE request_id=23008;
INSERT INTO beta.slot(occurrence,minutes,due)
 SELECT id,0,starts FROM beta.occurrence WHERE rule='22222222-2222-4222-8222-222222222222';
