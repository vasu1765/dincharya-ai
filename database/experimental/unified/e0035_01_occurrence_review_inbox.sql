-- EXPERIMENTAL. Capture recurring conflicts using the existing projection outcome.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
    OR to_regprocedure('beta.recurring_occurrence_plan(uuid,timestamptz)') IS NULL
 THEN RAISE EXCEPTION 'unified PG17 candidate enumeration required'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

CREATE TABLE beta.occurrence_review (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 epoch uuid NOT NULL,
 rule uuid NOT NULL REFERENCES beta.proposal,
 rule_revision integer NOT NULL CHECK(rule_revision>0),
 path text NOT NULL CHECK(path IN ('civil','generic','paired','legacy')),
 conflict_start timestamptz NOT NULL CHECK(isfinite(conflict_start)),
 candidates jsonb NOT NULL CHECK(jsonb_typeof(candidates)='array' AND jsonb_array_length(candidates)>0),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 UNIQUE(rule,rule_revision,conflict_start),
 UNIQUE(id,rule,conflict_start)
);
REVOKE ALL ON beta.occurrence_review FROM PUBLIC;
GRANT SELECT ON beta.occurrence_review TO personal_backup;
CREATE TRIGGER occurrence_review_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON beta.occurrence_review
 FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
CREATE TRIGGER journal_sync BEFORE INSERT ON beta.occurrence_review
 FOR EACH STATEMENT EXECUTE FUNCTION beta.journal_force_sync();

-- The installed worker holds 18890421 before projection. This trigger takes
-- no locks itself. Record the paired set after its failed subtransaction has
-- rolled back, while all candidate identities are still visible and before the
-- historical sticky conflict marker is inserted.
CREATE FUNCTION beta.capture_occurrence_review() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE rule_row beta.proposal; review_path text; batch jsonb; cutoff timestamptz:=clock_timestamp();
BEGIN
 IF NEW.starts<=cutoff THEN RETURN NULL; END IF;
 SELECT p.* INTO rule_row FROM beta.proposal p JOIN beta.authority a ON a.epoch=p.epoch
 WHERE p.id=NEW.rule AND p.revision=NEW.revision AND p.state='active' AND a.enabled;
 IF NOT FOUND THEN RETURN NULL; END IF;

 WITH planned AS MATERIALIZED (
   SELECT x.path,x.member_profile,x.identity,(x.plan).cand_starts AS starts
   FROM beta.recurring_occurrence_plan(rule_row.id,cutoff) x
 ), conflicted AS (
   SELECT p.path FROM planned p WHERE p.starts=NEW.starts
 )
 SELECT c.path,jsonb_agg(jsonb_build_object(
   'profile',p.member_profile,'identity',p.identity,'start',
   to_char(p.starts AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US"Z"'))
   ORDER BY p.starts,p.member_profile,p.identity)
 INTO review_path,batch
 FROM (SELECT DISTINCT path FROM conflicted) c JOIN planned p ON p.path=c.path
 WHERE c.path='paired' OR p.starts=NEW.starts
 GROUP BY c.path;

 IF review_path IS NOT NULL THEN
   INSERT INTO beta.occurrence_review(epoch,rule,rule_revision,path,conflict_start,candidates)
   VALUES(rule_row.epoch,rule_row.id,rule_row.revision,review_path,NEW.starts,batch)
   ON CONFLICT(rule,rule_revision,conflict_start) DO NOTHING;
 END IF;
 RETURN NULL;
END $$;
REVOKE ALL ON FUNCTION beta.capture_occurrence_review() FROM PUBLIC;
CREATE TRIGGER capture_occurrence_review AFTER INSERT OR UPDATE ON beta.projection_conflict
 FOR EACH ROW EXECUTE FUNCTION beta.capture_occurrence_review();
COMMIT;
