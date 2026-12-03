INSERT INTO beta.authority(singleton,recipient,bot,enabled,lookback)
VALUES(true,101,102,true,interval '5 minutes');

DO $$
BEGIN
 IF has_function_privilege('personal_gateway','beta.admit_synthetic_lunar(text,text,text)','EXECUTE')
 OR has_function_privilege('personal_lunar_publisher','beta.ui_decide(bigint,bigint,uuid,bigint,boolean)','EXECUTE')
 OR has_table_privilege('personal_lunar_publisher','beta.lunar_forecast','INSERT')
 OR (SELECT count(*) FROM beta.lunar_forecast WHERE selected_day IS NULL)<>4
 THEN RAISE EXCEPTION 'lunar privilege or disposition failure'; END IF;
END $$;
SET SESSION AUTHORIZATION personal_lunar_publisher;
DO $$ BEGIN
 BEGIN
   PERFORM beta.admit_synthetic_lunar('{}',repeat('0',64),repeat('1',64));
   RAISE EXCEPTION 'invalid digest accepted' USING ERRCODE='P9999';
 EXCEPTION WHEN raise_exception THEN NULL;
 END;
END $$;
RESET SESSION AUTHORIZATION;
SELECT digest AS monthly FROM beta.lunar_profile WHERE frequency='monthly' \gset
SELECT digest AS annual FROM beta.lunar_profile WHERE frequency='annual' \gset
SELECT set_config('lun.fixture_monthly', :'monthly', false);
SELECT set_config('lun.fixture_annual', :'annual', false);

SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.acquire();
DO $$
DECLARE rec record; retry record; state text;
  monthly text:=current_setting('lun.fixture_monthly'); annual text:=current_setting('lun.fixture_annual');
BEGIN
 SELECT * INTO STRICT rec FROM beta.ui_draft_generic_lunar(101,102,901,'Synthetic annual',
    annual,true,'11:00',ARRAY[0,15],60);
 IF NOT beta.ui_finish(101,102,rec.ticket,true,901) THEN RAISE EXCEPTION 'preview receipt missing'; END IF;
 IF EXISTS(SELECT FROM beta.ui_decide(101,102,rec.proposal,999,true)) THEN
   RAISE EXCEPTION 'forged origin accepted';
 END IF;
 BEGIN
   PERFORM beta.ui_draft_generic_lunar(103,102,908,'Forged owner',annual,false,'11:00',ARRAY[0],NULL);
   RAISE EXCEPTION 'forged owner accepted' USING ERRCODE='P9999';
 EXCEPTION WHEN no_data_found THEN NULL;
 END;
 SELECT * INTO STRICT retry FROM beta.ui_draft_generic_lunar(101,102,901,'Synthetic annual',
    annual,true,'11:00',ARRAY[0,15],60);
 IF (retry.proposal,retry.ticket) IS DISTINCT FROM (rec.proposal,NULL::uuid) THEN
   RAISE EXCEPTION 'exact replay mismatch';
 END IF;
 BEGIN
   PERFORM beta.ui_draft_generic_lunar(101,102,901,'Synthetic annual',annual,false,'11:00',ARRAY[0,15],60);
   RAISE EXCEPTION 'altered replay accepted' USING ERRCODE='P9999';
 EXCEPTION WHEN raise_exception THEN NULL;
 END;
 BEGIN
   PERFORM beta.ui_draft_v2(101,102,901,'Synthetic annual','once',rec.first_day,'11:00',ARRAY[0,15],60);
   RAISE EXCEPTION 'civil route replay accepted' USING ERRCODE='P9999';
 EXCEPTION WHEN raise_exception THEN NULL;
 END;

 SELECT d.status INTO state FROM beta.ui_decide(101,102,rec.proposal,901,true) d;
 IF state IS DISTINCT FROM 'active' THEN RAISE EXCEPTION 'annual review failed'; END IF;
 SELECT * INTO STRICT retry FROM beta.ui_draft_generic_lunar(101,102,902,'Initial conflict',
    annual,true,'11:30',ARRAY[0],60);
 PERFORM beta.ui_finish(101,102,retry.ticket,true,902);
 SELECT d.status INTO state FROM beta.ui_decide(101,102,retry.proposal,902,true) d;
 IF state IS DISTINCT FROM 'conflict' THEN RAISE EXCEPTION 'initial overlap accepted'; END IF;

 SELECT * INTO STRICT rec FROM beta.ui_draft_generic_lunar(101,102,903,'Concurrent monthly',
    monthly,true,'08:00',ARRAY[0],NULL);
 PERFORM beta.ui_finish(101,102,rec.ticket,true,903);
 SELECT * INTO STRICT rec FROM beta.ui_draft_generic_lunar(101,102,904,'First only',
    monthly,false,'09:00',ARRAY[0],NULL);
 PERFORM beta.ui_finish(101,102,rec.ticket,true,904);
 SELECT d.status INTO state FROM beta.ui_decide(101,102,rec.proposal,904,true) d;
 IF state IS DISTINCT FROM 'active' THEN RAISE EXCEPTION 'first review failed'; END IF;
 SELECT * INTO STRICT retry FROM beta.ui_change_revision_v2(101,102,905,rec.proposal,1,'cancel',
     NULL,NULL,NULL,NULL,NULL,NULL);
 PERFORM beta.ui_finish(101,102,retry.ticket,true,905);
 SELECT d.status INTO state FROM beta.ui_decide(101,102,retry.proposal,905,true) d;
 IF state IS DISTINCT FROM 'removed' THEN RAISE EXCEPTION 'lunar cancellation failed'; END IF;

 SELECT * INTO STRICT rec FROM beta.ui_draft_generic_lunar(101,102,906,'Pending withdrawal',
    annual,false,'16:00',ARRAY[0],NULL);
 PERFORM beta.ui_finish(101,102,rec.ticket,true,906);
END $$;
SELECT pg_advisory_unlock(943821,1);
RESET SESSION AUTHORIZATION;

DO $$
BEGIN
 IF (SELECT count(*) FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule
     WHERE p.request_id=901 AND o.duration_minutes=60)<>2
 OR EXISTS(SELECT FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule WHERE p.request_id IN (902,903,906))
 OR (SELECT count(*) FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule WHERE p.request_id=904)<>1
 OR EXISTS(SELECT FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence JOIN beta.proposal p ON p.id=o.rule
           WHERE p.request_id=904 AND (s.state<>'cancelled' OR o.enabled))
 THEN RAISE EXCEPTION 'lunar approval atomicity or cancellation failure'; END IF;
END $$;
