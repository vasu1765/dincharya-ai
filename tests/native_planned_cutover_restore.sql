DO $$ BEGIN
 IF (SELECT count(*) FROM beta.cutover_release)<>2
 OR (SELECT count(*) FROM beta.cutover_final)<>2
 OR (SELECT max(cursor_id) FROM beta.cutover_progress)<>5678
 OR (SELECT count(*) FROM beta.proposal WHERE state='active')<>2
 OR (SELECT count(*) FROM beta.occurrence)<>800
 OR (SELECT count(*) FROM beta.slot WHERE state='sent')<>1
 OR (SELECT count(*) FROM beta.slot WHERE state='uncertain')<>1
 OR (SELECT count(*) FROM beta.journal_delivery_outcome WHERE outcome='sent')<>1
 THEN RAISE EXCEPTION 'restored cutover history mismatch'; END IF;
END $$;
SELECT beta.fence_restore();
DO $$ BEGIN
 IF EXISTS(SELECT FROM beta.authority WHERE enabled) OR EXISTS(SELECT FROM beta.slot WHERE state='sending')
 THEN RAISE EXCEPTION 'restored cutover authority not fenced'; END IF;
 BEGIN
  UPDATE beta.authority SET enabled=true;
  RAISE EXCEPTION 'restore fence bypassed';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
END $$;
