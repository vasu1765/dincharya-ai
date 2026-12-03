-- Run in the same transaction as the decrypted restore, before granting logins.
DO $$
BEGIN
 IF NOT EXISTS(SELECT FROM beta.authority WHERE enabled)
 OR (SELECT count(*) FROM beta.slot WHERE state='pending' AND attempts=0)<>2
 OR (SELECT count(*) FROM beta.slot)<>2
 OR (SELECT count(*) FROM beta.occurrence WHERE enabled AND starts>now())<>1
 OR EXISTS(SELECT FROM beta.journal_delivery_outcome)
 THEN RAISE EXCEPTION 'pre-send restore fixture mismatch'; END IF;
END $$;
INSERT INTO beta.slot(occurrence,minutes,due,state,attempts,lease,deadline)
 SELECT id,5,now(),'sending',1,gen_random_uuid(),now()+interval '1 minute'
 FROM beta.occurrence WHERE rule='11111111-1111-4111-8111-111111111111';
SELECT beta.fence_restore();
DO $$
BEGIN
 IF EXISTS(SELECT FROM beta.authority WHERE enabled)
 OR EXISTS(SELECT FROM beta.occurrence WHERE enabled AND starts>now())
 OR (SELECT count(*) FROM beta.slot WHERE state='cancelled')<>2
 OR (SELECT count(*) FROM beta.slot WHERE state='uncertain')<>1
 THEN RAISE EXCEPTION 'fresh restore authority fence mismatch'; END IF;
END $$;
