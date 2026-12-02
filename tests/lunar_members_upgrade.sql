-- Before 0015, create a historical single-profile rule, occurrence and slots.
INSERT INTO beta.authority(singleton,recipient,bot,enabled,lookback)
 VALUES(true,101,102,true,interval '5 minutes');
SELECT digest AS legacy FROM beta.lunar_profile WHERE ordinal=14 \gset
SELECT set_config('lun.legacy', :'legacy', false);
SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.acquire();
DO $$
DECLARE rec record; outcome text;
BEGIN
 SELECT * INTO STRICT rec FROM beta.ui_draft_generic_lunar(101,102,1401,'Legacy single profile',
     current_setting('lun.legacy'),false,'11:00',ARRAY[0,15],60);
 IF NOT beta.ui_finish(101,102,rec.ticket,true,1401) THEN RAISE EXCEPTION 'legacy receipt'; END IF;
 SELECT status INTO STRICT outcome FROM beta.ui_decide(101,102,rec.proposal,1401,true);
 IF outcome<>'active' THEN RAISE EXCEPTION 'legacy approval'; END IF;
END $$;
SELECT pg_advisory_unlock(943821,1);
RESET SESSION AUTHORIZATION;
UPDATE beta.slot SET state='sent',chat=101,message=1400,attempts=1
 WHERE minutes=0 AND occurrence IN (SELECT o.id FROM beta.occurrence o
                                    JOIN beta.proposal p ON p.id=o.rule WHERE p.request_id=1401);
