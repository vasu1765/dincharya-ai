-- Same golden vector as gateway/test_sql_digest.py, run after 01_setup.sql.
\ir ../_prelude.sql
DO $vector$
DECLARE
 p beta.proposal;
 partner uuid:='00000000-0000-4000-8000-000000000002';
 epoch_arg uuid:='00000000-0000-4000-8000-000000000003';
 s timestamptz:='2027-01-15 23:45:17.123456+05:30';
 e timestamptz:='2027-01-16 00:30:17.123456+05:30';
 title_sha text:=encode(sha256(convert_to('पाठ 📚','UTF8')),'hex');
 first_pair text; second_pair text; pairs text; plan text; request text; offer text;
BEGIN
 p.id:='00000000-0000-4000-8000-000000000001';
 p.revision:=8;
 p.epoch:=epoch_arg;
 p.title:='पाठ 📚';
 p.frequency:='once';
 p.starts:='2027-01-15';
 p.at_time:='23:45:17';
 p.duration_minutes:=45;
 p.offsets:=ARRAY[30,0];
 first_pair:=e0034_restore.pair_canon(1,p.id,s,e,45,ARRAY[30,0],9,2,partner,4,title_sha,
   timestamptz '2027-01-15 18:25:00+00',timestamptz '2027-01-15 19:25:00+00',60,ARRAY[15]);
 second_pair:=e0034_restore.pair_canon(2,p.id,s,e,45,ARRAY[30,0],10,1,partner,4,title_sha,s,NULL,NULL,'{}');
 pairs:=e0034_restore.pair_set_digest_of(ARRAY[first_pair,second_pair]);
 PERFORM t_c.eq('DG-01 canonical pair identities, Unicode, timing and offsets',pairs,
  '797d9b65a00d20fee7bd835dc8f239eba635c1e53d9131cfe3a74ed3b972d0ca');
 PERFORM t_c.ok('DG-02 different pair ordering changes digest',
  pairs<>e0034_restore.pair_set_digest_of(ARRAY[second_pair,first_pair]));
 request:=beta.override_request_digest(p);
 PERFORM t_c.eq('DG-03 canonical proposal date, revision and epoch',request,
  '40c860efd4d11c86792f870fe51a7ef24adeb545b37c533191d92eda9d296698');
 plan:=beta.civil_plan_digest_of(ARRAY[
  ROW(2,s+interval '24 hours',date '2027-01-16',NULL,'{}','{}',NULL,'{}','{}')::beta.civil_plan_row,
  ROW(1,s,date '2027-01-15',e,ARRAY[30,0],ARRAY[s-interval '30 minutes',s],'range',ARRAY[9,10]::bigint[],'{}')::beta.civil_plan_row
 ]);
 PERFORM t_c.eq('DG-04 canonical plan ordering and UTC reminder deadlines',plan,
  '69959cb2a969cb811975364c4b840f84b07b3e716b2934c3172bc2530579d22a');
 offer:=e0034_restore.offer_digest(request,plan,pairs);
 PERFORM t_c.eq('DG-05 canonical offer digest',offer,
  '76b753f713952e6eb92a6a49385df0c6202ecfd3707be1754fdefac95232995e');
 PERFORM t_c.eq('DG-06 exact callback receipt',e0034_restore.override_receipt(partner,101,9000,epoch_arg,offer),
  '5acba49274752fbf0ba32a9f3ffab16466b364f47e82339d644888705b75be60');
END $vector$;
SELECT 'PASS '||lbl FROM t_c.labels WHERE lbl LIKE 'DG-%' ORDER BY lbl;
