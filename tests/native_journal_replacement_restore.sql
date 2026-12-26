DO $$ BEGIN
 IF (SELECT count(*) FROM beta.pre_activation_key_fence)<>1
 OR (SELECT count(*) FROM beta.pre_activation_key_review)<>1
 OR (SELECT count(*) FROM beta.cutover_final)<>2
 OR (SELECT count(*) FROM beta.cutover_progress WHERE started)<>0
 OR (SELECT min(cursor_id) FROM beta.cutover_progress)<>4567
 OR (SELECT count(*) FROM beta.proposal WHERE state='active')<>2
 OR (SELECT count(*) FROM beta.occurrence)<>800
 OR (SELECT count(*) FROM beta.slot WHERE state='pending')<>800
 THEN RAISE EXCEPTION 'restored replacement history mismatch'; END IF;
END $$;
SELECT beta.fence_restore();
DO $$ BEGIN
 IF EXISTS(SELECT FROM beta.authority WHERE enabled) THEN RAISE EXCEPTION 'restore not fenced'; END IF;
 BEGIN
  UPDATE beta.authority SET enabled=true;
  RAISE EXCEPTION 'restore fence bypassed';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
END $$;
