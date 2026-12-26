DO $$ BEGIN
 IF (SELECT count(*) FROM beta.lunar_profile)<>60 OR (SELECT count(*) FROM beta.journal_grant_abort)<>1
 OR (SELECT count(*) FROM beta.proposal WHERE state='active')<>2
 OR (SELECT count(*) FROM beta.occurrence)<>800 OR (SELECT count(*) FROM beta.slot)<>800
 OR (SELECT count(*) FROM beta.cutover_final)<>3 OR (SELECT min(cursor_id) FROM beta.cutover_progress)<>4567
 THEN RAISE EXCEPTION 'restored publication history mismatch'; END IF;
END $$;
SELECT beta.fence_restore();
DO $$ BEGIN
 BEGIN
  UPDATE beta.authority SET enabled=true;
  RAISE EXCEPTION 'restore fence bypassed';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
END $$;
