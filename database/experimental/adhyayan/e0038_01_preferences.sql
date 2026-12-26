-- Preference version two: optional learning settings and enabled domains. Version-one rows and their bytes stay unchanged.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR to_regclass('adhyayan.goal') IS NULL
 THEN RAISE EXCEPTION 'e0038_00 candidate required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

-- Keep the accepted version-one check as it is, under its own name.
DO $$ BEGIN
 EXECUTE replace(pg_get_functiondef('beta.valid_preferences(jsonb)'::regprocedure),
                 'beta.valid_preferences(','beta.valid_preferences_v1(');
END $$;

CREATE FUNCTION beta.valid_learning(v jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,pg_temp AS $$
DECLARE field text; item jsonb; w jsonb; n integer; prior integer:=0; up integer:=80; low integer:=50;
BEGIN
 IF jsonb_typeof(v) IS DISTINCT FROM 'object' THEN RETURN false; END IF;
 FOR field,item IN SELECT e.key,e.value FROM jsonb_each(v) e LOOP
   IF field IN ('session_minutes','max_sessions_per_day','quiz_length','up_percent','reset_percent') THEN
     IF item::text !~ '^[0-9]{1,3}$' THEN RETURN false; END IF;
     n:=item::text::integer;
     IF NOT (CASE field WHEN 'session_minutes' THEN n BETWEEN 5 AND 480 WHEN 'max_sessions_per_day' THEN n BETWEEN 1 AND 6
        WHEN 'quiz_length' THEN n BETWEEN 1 AND 10 WHEN 'up_percent' THEN n BETWEEN 1 AND 100 ELSE n BETWEEN 0 AND 99 END)
     THEN RETURN false; END IF;
     IF field='up_percent' THEN up:=n; ELSIF field='reset_percent' THEN low:=n; END IF;
   ELSIF field='revision_enabled' THEN
     IF jsonb_typeof(item)<>'boolean' THEN RETURN false; END IF;
   ELSIF field='revision_intervals' THEN
     IF jsonb_typeof(item)<>'array' OR jsonb_array_length(item) NOT BETWEEN 1 AND 10 THEN RETURN false; END IF;
     FOR w IN SELECT x FROM jsonb_array_elements(item) x LOOP
       IF w::text !~ '^[0-9]{1,4}$' OR w::text::integer<=prior OR w::text::integer>3650 THEN RETURN false; END IF;
       prior:=w::text::integer;
     END LOOP;
   ELSIF field='study_windows' THEN
     IF jsonb_typeof(item)<>'array' OR jsonb_array_length(item)>14 THEN RETURN false; END IF;
     FOR w IN SELECT x FROM jsonb_array_elements(item) x LOOP
       IF w::text !~ '^\[\[[0-6](, [0-6]){0,6}\], "([01][0-9]|2[0-3]):[0-5][0-9]", "([01][0-9]|2[0-3]):[0-5][0-9]"\]$'
          OR w->>1>=w->>2 THEN RETURN false; END IF;
     END LOOP;
   ELSE RETURN false; END IF;
 END LOOP;
 RETURN low<=up;
END $$;

CREATE OR REPLACE FUNCTION beta.valid_preferences(settings jsonb) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF jsonb_typeof(settings) IS DISTINCT FROM 'object' OR octet_length(settings::text)>8192 THEN RETURN false; END IF;
 RETURN beta.valid_preferences_v1(settings-ARRAY['learning','enabled_domains'])
   AND (NOT settings ? 'learning' OR beta.valid_learning(settings->'learning'))
   AND (NOT settings ? 'enabled_domains' OR settings->'enabled_domains' IN ('[]'::jsonb,'["adhyayan"]'::jsonb));
END $$;

ALTER TABLE beta.preference_revision DROP CONSTRAINT preference_revision_schema_version_check;
ALTER TABLE beta.preference_revision ADD CONSTRAINT preference_revision_schema_version_check
 CHECK(schema_version=CASE WHEN settings ?| ARRAY['learning','enabled_domains'] THEN 2 ELSE 1 END);
CREATE FUNCTION beta.preference_version() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 NEW.schema_version:=CASE WHEN NEW.settings ?| ARRAY['learning','enabled_domains'] THEN 2 ELSE 1 END;
 RETURN NEW;
END $$;
CREATE TRIGGER preference_revision_version BEFORE INSERT ON beta.preference_revision
 FOR EACH ROW EXECUTE FUNCTION beta.preference_version();
REVOKE ALL ON FUNCTION beta.valid_preferences_v1(jsonb),beta.valid_learning(jsonb),beta.preference_version() FROM PUBLIC;
COMMIT;
