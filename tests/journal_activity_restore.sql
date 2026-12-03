SELECT set_config('fixture.old_epoch',(SELECT epoch::text FROM beta.authority),false);
DO $$ BEGIN
 IF (SELECT count(*) FROM beta.proposal WHERE request_id=1901 AND state='active')<>1
 OR (SELECT count(*) FROM beta.journal_operation WHERE outcome='active')<>1
 OR (SELECT count(*) FROM beta.slot WHERE state='sent' AND message=2001)<>1
 OR (SELECT count(*) FROM beta.slot WHERE state='sending' AND lease IS NOT NULL)<>1
 OR (SELECT count(*) FROM beta.slot WHERE state='pending')<>1
 THEN RAISE EXCEPTION 'activity archive counts'; END IF;
END $$;
SELECT beta.fence_restore();
DO $$ BEGIN
 IF EXISTS(SELECT FROM beta.authority WHERE enabled OR epoch=current_setting('fixture.old_epoch')::uuid)
 OR (SELECT count(*) FROM beta.journal_operation WHERE outcome='active')<>1
 OR (SELECT count(*) FROM beta.ui_call WHERE state='received' AND message=1901)<>1
 OR (SELECT count(*) FROM beta.slot WHERE state='sent' AND message=2001)<>1
 OR (SELECT count(*) FROM beta.slot WHERE state='uncertain' AND lease IS NULL)<>1
 OR (SELECT count(*) FROM beta.slot WHERE state='cancelled')<>1
 OR EXISTS(SELECT FROM beta.occurrence WHERE enabled)
 THEN RAISE EXCEPTION 'activity archive changed authority or wrong final counts'; END IF;
END $$;
SET SESSION AUTHORIZATION personal_gateway;
DO $$ BEGIN
 BEGIN
  PERFORM beta.journal_decide('00000000-0000-0000-0000-000000000004',101,102,
     '00000000-0000-0000-0000-000000000099',1901,true);
  RAISE EXCEPTION 'restored approval could be reused' USING ERRCODE='P9999';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
END $$;
RESET SESSION AUTHORIZATION;
