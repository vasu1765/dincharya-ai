SELECT id AS change_id, request AS origin FROM beta.preference_change WHERE request=:req \gset
SET SESSION AUTHORIZATION personal_gateway;
DO $$ BEGIN
 FOR attempt IN 1..100 LOOP
   IF beta.acquire() THEN RETURN; END IF;
   PERFORM pg_sleep(0.03);
 END LOOP;
 RAISE EXCEPTION 'fixture gateway lock unavailable';
END $$;
SELECT beta.ui_decide_preference(101,102,:'change_id',:origin,true);
SELECT pg_sleep(0.1);
