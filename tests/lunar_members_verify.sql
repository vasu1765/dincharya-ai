-- Emit every count before checking any individual predicate.
SELECT set_config('lun.fixture_day', :'fixture_day', false);
DO $$
DECLARE fixture_day date:=current_setting('lun.fixture_day');
 effective_day date:=(clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date;
 eligible_offsets text;
 projected_offsets integer[];
 automatic_occurrences bigint:=(SELECT count(*) FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule WHERE p.request_id=1405);
 distinct_profiles bigint:=(SELECT count(DISTINCT g.profile) FROM beta.lunar_generic_occurrence g JOIN beta.proposal p ON p.id=g.rule WHERE p.request_id=1405);
 reminder_slots bigint:=(SELECT count(*) FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence JOIN beta.proposal p ON p.id=o.rule WHERE p.request_id=1405);
 unexpected_occurrences bigint:=(SELECT count(*) FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule WHERE p.request_id IN (1404,1407,1408,1412));
 sticky_conflicts bigint:=(SELECT count(*) FROM beta.lunar_generic_occurrence g JOIN beta.proposal p ON p.id=g.rule WHERE p.request_id=1408 AND g.disposition='conflict');
BEGIN
 SELECT string_agg((f.selected_day-fixture_day)::text,',' ORDER BY f.selected_day)
 INTO eligible_offsets FROM beta.lunar_forecast f
 JOIN beta.lunar_rule_member m USING(profile) JOIN beta.proposal p ON p.id=m.rule
 WHERE p.request_id=1405 AND f.selected_day BETWEEN effective_day AND effective_day+400
 AND (f.selected_day+p.at_time) AT TIME ZONE 'Asia/Kolkata'>clock_timestamp();
 SELECT array_agg((o.starts AT TIME ZONE 'Asia/Kolkata')::date-fixture_day ORDER BY o.starts)
 INTO projected_offsets FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule
 WHERE p.request_id=1405;
 RAISE NOTICE 'LUN002D fixture_day=% effective_day=% horizon_day=% eligible_offsets=%',
   fixture_day,effective_day,effective_day+400,coalesce(eligible_offsets,'none');
 RAISE NOTICE 'LUN002D automatic_occurrences actual=% expected=4',automatic_occurrences;
 RAISE NOTICE 'LUN002D distinct_profiles actual=% expected=2',distinct_profiles;
 RAISE NOTICE 'LUN002D reminder_slots actual=% expected=8',reminder_slots;
 RAISE NOTICE 'LUN002D unexpected_occurrences actual=% expected=0',unexpected_occurrences;
 RAISE NOTICE 'LUN002D sticky_conflicts actual=% expected=1',sticky_conflicts;
 IF automatic_occurrences<>4 THEN RAISE EXCEPTION 'LUN002D failed=automatic_occurrences'; END IF;
 IF distinct_profiles<>2 THEN RAISE EXCEPTION 'LUN002D failed=distinct_profiles'; END IF;
 IF reminder_slots<>8 THEN RAISE EXCEPTION 'LUN002D failed=reminder_slots'; END IF;
 IF unexpected_occurrences<>0 THEN RAISE EXCEPTION 'LUN002D failed=unexpected_occurrences'; END IF;
 IF sticky_conflicts<>1 THEN RAISE EXCEPTION 'LUN002D failed=sticky_conflicts'; END IF;
 IF projected_offsets IS DISTINCT FROM ARRAY[10,24,39,53]
 THEN RAISE EXCEPTION 'LUN002D failed=initial_horizon'; END IF;
END $$;

-- Advance only the projection clock in the disposable database. DDL and
-- projected work roll back together before cancellation and withdrawal checks.
BEGIN;
DO $$
DECLARE definition text:=pg_get_functiondef('beta.project_lunar_members(beta.proposal,boolean)'::regprocedure);
 clock_expression constant text:='cutoff timestamptz:=clock_timestamp()';
BEGIN
 IF cardinality(string_to_array(definition,clock_expression))<>2
 THEN RAISE EXCEPTION 'projector clock substitution mismatch'; END IF;
 EXECUTE replace(definition,clock_expression,
   $clock$cutoff timestamptz:=(current_setting('lun.fixture_day')::date::timestamp AT TIME ZONE 'Asia/Kolkata')
     +current_setting('lun.advance_days')::integer*interval '24 hours'$clock$);
END $$;

SELECT set_config('lun.advance_days','1',true);
SET LOCAL SESSION AUTHORIZATION personal_worker;
SELECT beta.acquire();
SELECT beta.roll_forward();
RESET SESSION AUTHORIZATION;
DO $$
DECLARE projected_offsets integer[];
BEGIN
 SELECT array_agg((o.starts AT TIME ZONE 'Asia/Kolkata')::date-current_setting('lun.fixture_day')::date ORDER BY o.starts)
 INTO projected_offsets FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule
 WHERE p.request_id=1405;
 IF projected_offsets IS DISTINCT FROM ARRAY[10,24,39,53,401]
 THEN RAISE EXCEPTION 'LUN002D failed=horizon_after_one_day'; END IF;
END $$;

SELECT set_config('lun.advance_days','15',true);
SET LOCAL SESSION AUTHORIZATION personal_worker;
SELECT beta.roll_forward();
SELECT beta.roll_forward();
SELECT pg_advisory_unlock(943821,2);
RESET SESSION AUTHORIZATION;
DO $$
DECLARE projected_offsets integer[]; slot_count bigint;
BEGIN
 SELECT array_agg((o.starts AT TIME ZONE 'Asia/Kolkata')::date-current_setting('lun.fixture_day')::date ORDER BY o.starts)
 INTO projected_offsets FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule
 WHERE p.request_id=1405;
 SELECT count(*) INTO slot_count FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence
 JOIN beta.proposal p ON p.id=o.rule WHERE p.request_id=1405;
 IF projected_offsets IS DISTINCT FROM ARRAY[10,24,39,53,401,415]
 THEN RAISE EXCEPTION 'LUN002D failed=horizon_after_fifteen_days'; END IF;
 IF slot_count<>12 THEN RAISE EXCEPTION 'LUN002D failed=rolling_slot_deduplication'; END IF;
 RAISE NOTICE 'LUN002D rolling_occurrences actual=6 expected=6';
 RAISE NOTICE 'LUN002D rolling_reminder_slots actual=% expected=12',slot_count;
END $$;
ROLLBACK;

SELECT id AS automatic FROM beta.proposal WHERE request_id=1405 \gset
SELECT id AS pending FROM beta.proposal WHERE request_id=1407 \gset
SELECT digest AS krishna FROM beta.lunar_profile WHERE ordinal=26 \gset
SELECT set_config('lun.automatic', :'automatic', false);
SELECT set_config('lun.pending', :'pending', false);
SELECT set_config('lun.krishna', :'krishna', false);
SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.acquire();
DO $$
DECLARE target uuid:=current_setting('lun.automatic'); rec record; outcome text;
BEGIN
 IF NOT beta.ui_is_lunar(101,102,target)
 OR NOT EXISTS(SELECT FROM beta.ui_rule_page_v2(101,102,1) r
               WHERE r.id=target AND r.frequency='lunar monthly · both Pakshas')
 THEN RAISE EXCEPTION 'compound rule missing from owner list'; END IF;
 SELECT status INTO STRICT outcome FROM beta.ui_decide(101,102,target,1405,true);
 IF outcome<>'active' THEN RAISE EXCEPTION 'approval replay mismatch'; END IF;
 SELECT * INTO STRICT rec FROM beta.ui_change_revision_v2(101,102,1409,target,1,'cancel',
      NULL,NULL,NULL,NULL,NULL,NULL);
 PERFORM beta.ui_finish(101,102,rec.ticket,true,1409);
 SELECT status INTO STRICT outcome FROM beta.ui_decide(101,102,rec.proposal,1409,true);
 IF outcome<>'removed' THEN RAISE EXCEPTION 'pair cancellation failed'; END IF;
END $$;
SELECT pg_advisory_unlock(943821,1);
RESET SESSION AUTHORIZATION;

-- Clearing the unrelated civil overlap must not silently retry a held pair.
UPDATE beta.occurrence SET enabled=false WHERE rule=(SELECT id FROM beta.proposal WHERE request_id=1403);
SET SESSION AUTHORIZATION personal_worker;
SELECT beta.acquire();
SELECT beta.roll_forward();
SELECT pg_advisory_unlock(943821,2);
RESET SESSION AUTHORIZATION;
DO $$ BEGIN
 IF EXISTS(SELECT FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule WHERE p.request_id=1408)
 THEN RAISE EXCEPTION 'rolling conflict was retried'; END IF;
END $$;

-- Put one member in flight and ensure withdrawing the other is refused.
UPDATE beta.slot SET state='sending',lease=gen_random_uuid(),deadline=now()+interval '30 seconds',attempts=1
 WHERE minutes=0 AND occurrence=(SELECT min(o.id) FROM beta.occurrence o
                               JOIN beta.proposal p ON p.id=o.rule WHERE p.request_id=1406);
SET SESSION AUTHORIZATION personal_lunar_publisher;
DO $$ BEGIN
 BEGIN
   PERFORM beta.withdraw_synthetic_lunar(current_setting('lun.krishna'));
   RAISE EXCEPTION 'withdrawal ignored companion in flight' USING ERRCODE='P9999';
 EXCEPTION WHEN raise_exception THEN NULL;
 END;
END $$;
RESET SESSION AUTHORIZATION;
UPDATE beta.slot SET state='sent',lease=NULL,deadline=NULL,chat=101,message=1410 WHERE state='sending';
UPDATE beta.slot SET state='uncertain',attempts=2
 WHERE minutes=15 AND occurrence=(SELECT max(o.id) FROM beta.occurrence o
                                JOIN beta.proposal p ON p.id=o.rule WHERE p.request_id=1406);
SET SESSION AUTHORIZATION personal_lunar_publisher;
DO $$ BEGIN
 IF NOT beta.withdraw_synthetic_lunar(current_setting('lun.krishna'))
 OR beta.withdraw_synthetic_lunar(current_setting('lun.krishna'))
 THEN RAISE EXCEPTION 'withdrawal replay mismatch'; END IF;
END $$;
RESET SESSION AUTHORIZATION;

SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.acquire();
DO $$
DECLARE outcome text;
BEGIN
 IF EXISTS(SELECT FROM beta.ui_matching_lunar_profiles(101,102,'monthly',26,
       NULL,'purnimanta','ordinary','review','explicit_rule','06:00'))
 OR EXISTS(SELECT FROM beta.ui_draft_lunar_pair(101,102,1411,'Withdrawn pair',
       'monthly',11,NULL,'purnimanta','ordinary','review','explicit_rule',true,'08:00',ARRAY[0],60))
 THEN RAISE EXCEPTION 'withdrawn match offered'; END IF;
 SELECT status INTO STRICT outcome FROM beta.ui_decide(101,102,current_setting('lun.pending')::uuid,1407,true);
 IF outcome<>'expired' THEN RAISE EXCEPTION 'withdrawn pending pair approved'; END IF;
END $$;
SELECT pg_advisory_unlock(943821,1);
RESET SESSION AUTHORIZATION;

SET SESSION AUTHORIZATION personal_worker;
SELECT beta.acquire();
SELECT beta.roll_forward();
SELECT pg_advisory_unlock(943821,2);
RESET SESSION AUTHORIZATION;

DO $$ BEGIN
 IF EXISTS(SELECT FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule
           WHERE (p.request_id IN (1405,1406,1408) AND o.enabled) OR p.request_id=1407)
 OR EXISTS(SELECT FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence
           JOIN beta.proposal p ON p.id=o.rule WHERE p.request_id IN (1405,1406) AND s.state='pending')
 OR EXISTS(SELECT FROM beta.proposal WHERE request_id=1411)
 OR (SELECT count(*) FROM beta.slot WHERE state='sent' AND chat=101 AND message IN (1400,1410) AND attempts=1)<>2
 OR (SELECT count(*) FROM beta.slot WHERE state='uncertain' AND attempts=2)<>1
 OR (SELECT count(*) FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule
       WHERE p.request_id=1401 AND o.enabled)<>1
 THEN RAISE EXCEPTION 'withdrawal, cancellation or history preservation failure'; END IF;
END $$;
