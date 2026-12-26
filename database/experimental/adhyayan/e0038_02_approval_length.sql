-- A daily approval may last 7 or 35 days (BL-19). Only this one check changes; the function keeps its owner and grants.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR to_regprocedure('beta.valid_learning(jsonb)') IS NULL
 THEN RAISE EXCEPTION 'e0038_01 candidate required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;
DO $$
DECLARE body text:=pg_get_functiondef('beta.review_cutover(uuid,text,text,text)'::regprocedure);
        old text:='(p->>''closes'')::bigint-(p->>''opens'')::bigint<>604800';
BEGIN
 IF (length(body)-length(replace(body,old,'')))<>length(old) THEN RAISE EXCEPTION 'unexpected cutover review'; END IF;
 EXECUTE replace(body,old,'(p->>''closes'')::bigint-(p->>''opens'')::bigint NOT IN (604800,3024000)');
END $$;
COMMIT;
