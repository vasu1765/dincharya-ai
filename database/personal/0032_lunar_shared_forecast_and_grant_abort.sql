-- Algorithm candidate digests identify forecast evidence shared by exact profiles.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
SET LOCAL ROLE personal_executor;

CREATE UNIQUE INDEX lunar_direct_candidate_version_unique
 ON beta.lunar_qualification_grant(candidate_digest,authorization_version)
 WHERE (artifact::jsonb->>'evidence') IS DISTINCT FROM 'algorithm';
ALTER TABLE beta.lunar_qualification_grant
 DROP CONSTRAINT lunar_qualification_grant_candidate_digest_authorization_ve_key;
-- The qualification/version primary key and profile/version uniqueness remain.

CREATE TABLE beta.journal_grant_abort (
 operation uuid PRIMARY KEY REFERENCES beta.journal_intent,
 review_sha256 text NOT NULL CHECK(review_sha256~'^[0-9a-f]{64}$')
);
CREATE TRIGGER journal_grant_abort_immutable BEFORE UPDATE OR DELETE OR TRUNCATE
 ON beta.journal_grant_abort FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
CREATE TRIGGER journal_grant_abort_sync BEFORE INSERT
 ON beta.journal_grant_abort FOR EACH STATEMENT EXECUTE FUNCTION beta.journal_force_sync();
GRANT SELECT ON beta.journal_grant_abort TO personal_backup;

CREATE FUNCTION beta.abandon_lunar_grant(op uuid, ep uuid, intent_sha text, review_sha text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF session_user<>'personal_operator' OR review_sha IS NULL OR review_sha !~ '^[0-9a-f]{64}$' THEN
  RAISE EXCEPTION 'scoped operator and exact grant-abort review required' USING ERRCODE='42501'; END IF;
 IF NOT pg_try_advisory_xact_lock(943821,1) OR NOT pg_try_advisory_xact_lock(943821,2) THEN
  RAISE EXCEPTION 'operator and worker must be parked' USING ERRCODE='42501'; END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 IF NOT EXISTS(SELECT FROM beta.journal_intent i JOIN beta.authority a USING(epoch)
    WHERE a.enabled AND i.operation=op AND i.epoch=ep AND i.intent_sha256=intent_sha
    AND i.event='grant_authorization' FOR SHARE OF a)
 OR EXISTS(SELECT FROM beta.journal_operation WHERE operation=op) THEN
  RAISE EXCEPTION 'exact uncommitted grant intent required' USING ERRCODE='42501'; END IF;
 INSERT INTO beta.journal_grant_abort VALUES(op,review_sha) ON CONFLICT(operation) DO NOTHING;
 IF NOT EXISTS(SELECT FROM beta.journal_grant_abort WHERE operation=op AND review_sha256=review_sha) THEN
  RAISE EXCEPTION 'conflicting grant-abort review' USING ERRCODE='42501'; END IF;
END $$;

CREATE OR REPLACE FUNCTION beta.require_journal_intent(op uuid, kind text, expected_binding jsonb) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 IF NOT EXISTS(SELECT FROM beta.journal_intent j JOIN beta.authority a ON a.epoch=j.epoch
      WHERE a.enabled AND j.operation=op AND j.event=kind AND j.binding_text::jsonb=expected_binding
      FOR SHARE OF a)
 OR EXISTS(SELECT FROM beta.journal_operation m WHERE m.operation=op)
 OR EXISTS(SELECT FROM beta.journal_grant_abort x WHERE x.operation=op)
 THEN RAISE EXCEPTION 'fresh exact journal intent required' USING ERRCODE='42501'; END IF;
END $$;
GRANT EXECUTE ON FUNCTION beta.abandon_lunar_grant(uuid,uuid,text,text) TO personal_operator;
COMMIT;
