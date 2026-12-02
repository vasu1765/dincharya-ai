DO $$
BEGIN
 IF (SELECT count(*) FROM beta.lunar_generic_occurrence g JOIN beta.proposal p ON p.id=g.rule
     WHERE p.request_id=903 AND g.occurrence IS NOT NULL)<>2
 OR (SELECT count(*) FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence
     JOIN beta.proposal p ON p.id=o.rule WHERE p.request_id=903)<>2
 THEN RAISE EXCEPTION 'concurrent projection or deduplication failure'; END IF;
END $$;

-- Simulate a future candidate discovered by the rolling worker after the
-- original approval window. The fixture alone removes its first materialization
-- by setting up a fresh approved-state rule without preprojecting it.
SELECT digest AS monthly FROM beta.lunar_profile WHERE frequency='monthly' \gset
SELECT digest AS annual FROM beta.lunar_profile WHERE frequency='annual' \gset
SELECT id AS pending FROM beta.proposal WHERE request_id=906 \gset
SELECT beta.draft_v2(101,907,'Rolling conflict','once',
    (now() AT TIME ZONE 'Asia/Kolkata')::date+7,'08:00',ARRAY[0],NULL) AS rolling \gset
INSERT INTO beta.lunar_generic_rule
 SELECT :'rolling', profile, identity, true FROM beta.lunar_forecast
 WHERE profile=:'monthly' AND cycle=1;
UPDATE beta.proposal SET state='active' WHERE id=:'rolling';
SET SESSION AUTHORIZATION personal_worker;
SELECT beta.acquire();
SELECT beta.roll_forward();
SELECT pg_advisory_unlock(943821,2);
RESET SESSION AUTHORIZATION;
-- Free the conflicting time with a fixture-only disable, then run again.
UPDATE beta.occurrence SET enabled=false WHERE rule=(SELECT id FROM beta.proposal WHERE request_id=903);
SET SESSION AUTHORIZATION personal_worker;
SELECT beta.acquire();
SELECT beta.roll_forward();
SELECT pg_advisory_unlock(943821,2);
RESET SESSION AUTHORIZATION;

DO $$
BEGIN
 IF (SELECT count(*) FROM beta.lunar_generic_occurrence g JOIN beta.proposal p ON p.id=g.rule
     WHERE p.request_id=907 AND g.disposition='conflict')<>2
 OR EXISTS(SELECT FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule WHERE p.request_id=907)
 THEN RAISE EXCEPTION 'withheld conflict retried'; END IF;
END $$;

-- Preserve uncertain attempt history as well as a delivered receipt.
UPDATE beta.slot s SET state='uncertain'
 WHERE minutes=15 AND s.occurrence=(
   SELECT min(o.id) FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule WHERE p.request_id=901);
-- Preserve a delivered receipt and fence all other work during withdrawal.
UPDATE beta.slot s SET state='sent',chat=101,message=991
 WHERE minutes=0 AND s.occurrence=(
   SELECT min(o.id) FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule WHERE p.request_id=901);
SET SESSION AUTHORIZATION personal_lunar_publisher;
SELECT beta.withdraw_synthetic_lunar(:'annual');
SELECT beta.withdraw_synthetic_lunar(:'annual');
RESET SESSION AUTHORIZATION;

SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.acquire();
SELECT status AS withdrawn_outcome FROM beta.ui_decide(101,102,:'pending',906,true) \gset
SELECT set_config('lun.fixture_withdrawn_outcome', :'withdrawn_outcome', false);
SELECT pg_advisory_unlock(943821,1);
RESET SESSION AUTHORIZATION;

DO $$ BEGIN
 IF current_setting('lun.fixture_withdrawn_outcome')<>'expired'
 OR EXISTS(SELECT FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule
           WHERE p.request_id=906 OR (p.request_id=901 AND o.enabled))
 OR (SELECT count(*) FROM beta.slot WHERE state='sent' AND chat=101 AND message=991)<>1
 OR (SELECT count(*) FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence JOIN beta.proposal p ON p.id=o.rule WHERE p.request_id=901 AND s.state='uncertain')<>1
 OR EXISTS(SELECT FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence
           JOIN beta.proposal p ON p.id=o.rule WHERE p.request_id=901 AND s.state='pending')
 THEN RAISE EXCEPTION 'profile withdrawal or receipt preservation failure'; END IF;
END $$;
