DO $$ BEGIN
 IF (SELECT count(*) FROM beta.preference_revision)<>2
 OR (SELECT count(*) FROM beta.preference_change WHERE request IN (810,811) AND outcome='applied')<>1
 OR (SELECT count(*) FROM beta.preference_change WHERE request IN (810,811) AND outcome='stale')<>1
 OR EXISTS(SELECT FROM public.preference_fixture_history h WHERE NOT EXISTS(
   SELECT FROM beta.proposal p JOIN beta.occurrence o ON o.rule=p.id JOIN beta.slot s ON s.occurrence=o.id
   WHERE (to_jsonb(p),to_jsonb(o),to_jsonb(s))=(h.proposal,h.occurrence,h.slot)))
 THEN RAISE EXCEPTION 'concurrent review or history mismatch'; END IF;
END $$;
SELECT id AS change_id FROM beta.preference_change WHERE request=803 \gset
SELECT id AS proposal_id FROM beta.proposal WHERE request_id=804 \gset
SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.acquire();
SELECT beta.ui_decide_preference(101,102,:'change_id',803,true) AS expired \gset
SELECT status FROM beta.ui_decide_v2(101,102,:'proposal_id',804,true) \gset
SELECT set_config('pref.fixture_outcomes', :'expired' || '/' || :'status',false);
RESET SESSION AUTHORIZATION;
DO $$ BEGIN
 IF current_setting('pref.fixture_outcomes')<>'expired/active'
 OR NOT EXISTS(SELECT FROM beta.proposal p JOIN beta.proposal_preference b ON p.id=b.proposal
   JOIN beta.occurrence o ON o.rule=p.id JOIN beta.slot s ON o.id=s.occurrence
   WHERE p.request_id=804 AND b.revision=1 AND o.duration_minutes=45 AND s.minutes=15)
 THEN RAISE EXCEPTION 'expired review or frozen schedule mismatch'; END IF;
END $$;

DO $$
BEGIN
 IF beta.valid_preferences('{"reminder_offsets":[],"default_duration":null}') IS DISTINCT FROM true
 OR beta.valid_preferences('{"reminder_offsets":[10,10]}') IS DISTINCT FROM false
 OR beta.valid_preferences('{"default_duration":true}') IS DISTINCT FROM false
 OR beta.valid_preferences('{"observance_preferences":{"ekadashi":"smarta"}}') IS DISTINCT FROM false
 OR beta.valid_preferences('{"calendar_profile":"all"}') IS DISTINCT FROM false
 OR has_function_privilege('personal_gateway','beta.admit_synthetic_lunar(text,text,text)','EXECUTE')
 OR has_table_privilege('personal_gateway','beta.proposal_preference','UPDATE')
 THEN RAISE EXCEPTION 'invalid values or privilege boundary'; END IF;
 BEGIN
   UPDATE beta.preference_revision SET settings='{}';
   RAISE EXCEPTION 'revision mutable' USING ERRCODE='P9999';
 EXCEPTION WHEN raise_exception THEN NULL;
 END;
 BEGIN
   UPDATE beta.proposal_preference SET revision=0;
   RAISE EXCEPTION 'proposal binding mutable' USING ERRCODE='P9999';
 EXCEPTION WHEN raise_exception THEN NULL;
 END;
END $$;
SELECT id AS old_change FROM beta.preference_change WHERE request=801 \gset
SELECT beta.fence_restore();
UPDATE beta.authority SET enabled=true;
SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.acquire();
SELECT beta.ui_decide_preference(101,102,:'old_change',801,true) IS NULL AS fenced \gset
SELECT set_config('pref.cross_epoch_fenced', :'fenced',false);
RESET SESSION AUTHORIZATION;
DO $$ BEGIN
 IF current_setting('pref.cross_epoch_fenced')::boolean IS DISTINCT FROM true THEN RAISE EXCEPTION 'old epoch accepted'; END IF;
END $$;
