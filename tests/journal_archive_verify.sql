SELECT set_config('fixture.publications',:'expected_publications',false);
SELECT set_config('fixture.original_epoch',(SELECT epoch::text FROM beta.authority),false);

DO $$ BEGIN
 IF (SELECT count(*) FROM beta.lunar_qualification_grant WHERE authority_epoch=current_setting('fixture.original_epoch')::uuid)<>1
 OR (SELECT count(*) FROM beta.lunar_profile)<>current_setting('fixture.publications')::int
 OR (SELECT count(*) FROM beta.journal_operation)<>1+current_setting('fixture.publications')::int
 OR EXISTS(SELECT FROM beta.lunar_profile_withdrawal)
 THEN RAISE EXCEPTION 'restore archive initial profile or operation counts'; END IF;
END $$;

SELECT beta.fence_restore();
DO $$ BEGIN
 IF EXISTS(SELECT FROM beta.authority WHERE enabled OR epoch=current_setting('fixture.original_epoch')::uuid)
 OR (SELECT count(*) FROM beta.recovery_epoch_fence WHERE prior_epoch=current_setting('fixture.original_epoch')::uuid)<>1
 OR (SELECT count(*) FROM beta.journal_operation)<>1+current_setting('fixture.publications')::int
 THEN RAISE EXCEPTION 'archived authority fence or operation counts'; END IF;
 BEGIN
  UPDATE beta.authority SET enabled=true;
  RAISE EXCEPTION 'old archive reenabled authority' USING ERRCODE='P9999';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
END $$;
SET SESSION AUTHORIZATION personal_gateway;
DO $$ BEGIN
 IF beta.acquire() THEN RAISE EXCEPTION 'restored gateway lock acquired'; END IF;
END $$;
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION personal_worker;
DO $$ BEGIN
 IF beta.acquire() THEN RAISE EXCEPTION 'restored worker lock acquired'; END IF;
END $$;
RESET SESSION AUTHORIZATION;
