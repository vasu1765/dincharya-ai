INSERT INTO beta.authority(singleton,recipient,bot,enabled,lookback)
VALUES(true,101,102,true,interval '5 minutes');
SELECT beta.draft(101,100,'Legacy','once',(now() AT TIME ZONE 'Asia/Kolkata')::date+3,'06:00',ARRAY[0]);
SELECT beta.decide(101,(SELECT id FROM beta.proposal WHERE request_id=100),true);
