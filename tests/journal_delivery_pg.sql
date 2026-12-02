DO $$ BEGIN
 IF has_function_privilege('personal_worker','beta.recording_claim()','EXECUTE')
 OR has_function_privilege('personal_worker','beta.finish(bigint,uuid,text,bigint,bigint)','EXECUTE')
 OR has_function_privilege('personal_worker','beta.journal_test_reserve(uuid,uuid,uuid,timestamptz,integer,uuid,integer,text)','EXECUTE')
 THEN RAISE EXCEPTION 'worker bypassed journal claim boundaries'; END IF;
END $$;

SET SESSION AUTHORIZATION personal_worker;
DO $$ BEGIN
 BEGIN
  PERFORM beta.journal_test_claim();
  RAISE EXCEPTION 'production-role fixture had synthetic claim authority' USING ERRCODE='P9999';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
END $$;
RESET SESSION AUTHORIZATION;

UPDATE beta.slot SET due=now()-interval '1 second' WHERE minutes=0;
GRANT personal_journal_delivery_test TO personal_worker,personal_journal_attestor;
SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.acquire();
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION personal_worker;
SELECT beta.acquire();
SELECT * FROM beta.journal_test_claim() \gset send_
SELECT set_config('send.rule',:'send_rule_id',false);
SELECT set_config('send.start',:'send_starts',false);
SELECT set_config('send.lease',:'send_lease',false);
RESET SESSION AUTHORIZATION;

SET SESSION AUTHORIZATION personal_journal_attestor;
DO $$
DECLARE ep uuid:=current_setting('j.epoch')::uuid; r uuid:=current_setting('send.rule')::uuid;
 s timestamptz:=current_setting('send.start')::timestamptz; lease uuid:=current_setting('send.lease')::uuid;
BEGIN
 IF beta.journal_test_reserve('00000000-0000-0000-0000-000000000009',ep,r,s,0,lease,2,repeat('9',64))
 OR NOT beta.journal_test_reserve('00000000-0000-0000-0000-000000000010',ep,r,s,0,lease,1,repeat('a',64))
 OR beta.journal_test_reserve('00000000-0000-0000-0000-000000000011',ep,r,s,0,lease,1,repeat('b',64))
 THEN RAISE EXCEPTION 'synthetic transport reservation identity or count'; END IF;
END $$;
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION personal_worker;
DO $$ BEGIN
 BEGIN
  PERFORM beta.journal_test_finish('00000000-0000-0000-0000-000000000010');
  RAISE EXCEPTION 'settled a lease without a durable outcome' USING ERRCODE='P9999';
 EXCEPTION WHEN no_data_found THEN NULL;
 END;
END $$;
RESET SESSION AUTHORIZATION;

SET SESSION AUTHORIZATION personal_journal_attestor;
SELECT beta.journal_test_attest_outcome('00000000-0000-0000-0000-000000000010',current_setting('j.epoch')::uuid,
 'sent',repeat('c',64),101,2001);
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION personal_worker;
DO $$ BEGIN
 IF NOT beta.journal_test_finish('00000000-0000-0000-0000-000000000010')
 OR EXISTS(SELECT FROM beta.journal_test_claim())
 THEN RAISE EXCEPTION 'synthetic receipt settlement or duplicate claim'; END IF;
END $$;
SELECT pg_advisory_unlock(943821,2);
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION personal_gateway;
SELECT pg_advisory_unlock(943821,1);
RESET SESSION AUTHORIZATION;

DO $$ BEGIN
 IF (SELECT count(*) FROM beta.journal_delivery_reservation)<>1
 OR (SELECT count(*) FROM beta.journal_delivery_outcome WHERE outcome='sent' AND message=2001)<>1
 OR (SELECT count(*) FROM beta.attempt WHERE outcome='sent' AND message=2001)<>1
 THEN RAISE EXCEPTION 'synthetic receipt or reservation counts'; END IF;
END $$;
