-- EXPERIMENTAL, NON-AUTHORITATIVE, NOT EXECUTED. Never place this file in database/personal/.
-- e0034 part 1 of 2: objects for journal-bound conflict override (Blocker 1, journal binding).
-- Apply AFTER authoritative database/personal/0001..0033, BEFORE e0034_journal_override_replay.sql.
--
-- SUPERSEDES (historical files stay byte-identical; this file changes the live objects they created):
--   * database/personal/0001_civil.sql:48        index beta_active_start (UNIQUE(starts) WHERE enabled)
--       -> recreated under the same name with "AND override_offer IS NULL".
--   * database/personal/0011_duration.sql:14-16  constraint beta_active_duration (EXCLUDE gist WHERE enabled AND ends IS NOT NULL)
--       -> recreated under the same name with "AND override_offer IS NULL".
--   * beta.occurrence (0001:44-47, 0011:10-14) gains one nullable column, override_offer, and trigger zz_override_guard.
-- Handlers that match CONSTRAINT_NAME IN ('beta_active_start','beta_active_duration') (0011:144,200,219; 0012:275,294;
-- 0015:205) keep working: the guard raises the same SQLSTATE (23505 / 23P01) with the same constraint names.
--
-- OVERLAP WITH THE GUARD STREAM: architecture rev 3 section C1/C5 describes the full guard. This file is the MINIMAL
-- subset needed to make the journal binding testable end to end (civil series only, see README). If the guard stream
-- ships its own objects, reconcile table/column names before either is applied; do not apply both unreconciled.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
END $$;
SET LOCAL ROLE personal_executor;

-- One offer = one disclosure the owner was shown, frozen at offer time. Terminal for that offer only.
CREATE TABLE beta.override_offer (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 epoch uuid NOT NULL,
 proposal uuid NOT NULL REFERENCES beta.proposal,
 proposal_revision integer NOT NULL,
 preview_call uuid NOT NULL REFERENCES beta.ui_call,
 digest text NOT NULL CHECK(digest~'^[0-9a-f]{64}$'),
 pair_count integer NOT NULL CHECK(pair_count BETWEEN 1 AND 50),
 created timestamptz NOT NULL DEFAULT clock_timestamp(),
 expires timestamptz NOT NULL,
 state text NOT NULL DEFAULT 'offered' CHECK(state IN ('offered','consumed','stale','expired')),
 operation uuid UNIQUE REFERENCES beta.journal_intent(operation),
 consumed_xid xid8,
 CHECK(state<>'offered' OR operation IS NULL),
 CHECK(state<>'consumed' OR (operation IS NOT NULL AND consumed_xid IS NOT NULL)),
 CHECK(consumed_xid IS NULL OR state='consumed')
);
CREATE UNIQUE INDEX override_offer_one_open ON beta.override_offer(proposal) WHERE state='offered';

CREATE FUNCTION beta.override_offer_transition() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF OLD.state<>'offered' OR NEW.state='offered'
 OR ROW(NEW.id,NEW.epoch,NEW.proposal,NEW.proposal_revision,NEW.preview_call,NEW.digest,NEW.pair_count,NEW.created,NEW.expires)
    IS DISTINCT FROM
    ROW(OLD.id,OLD.epoch,OLD.proposal,OLD.proposal_revision,OLD.preview_call,OLD.digest,OLD.pair_count,OLD.created,OLD.expires)
 THEN RAISE EXCEPTION 'immutable override offer' USING ERRCODE='23000'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER override_offer_transition BEFORE UPDATE ON beta.override_offer
 FOR EACH ROW EXECUTE FUNCTION beta.override_offer_transition();
CREATE TRIGGER override_offer_no_delete BEFORE DELETE OR TRUNCATE ON beta.override_offer
 FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();

-- The exact pairs disclosed with an offer. Only new_occurrence may be filled, once, while the offer is consumed.
CREATE TABLE beta.override_pair (
 offer uuid NOT NULL REFERENCES beta.override_offer,
 ord integer NOT NULL CHECK(ord BETWEEN 1 AND 50),
 new_rule uuid NOT NULL REFERENCES beta.proposal,
 new_starts timestamptz NOT NULL,
 new_ends timestamptz,
 partner_occurrence bigint NOT NULL REFERENCES beta.occurrence,
 partner_rule uuid NOT NULL REFERENCES beta.proposal,
 partner_revision integer NOT NULL,
 partner_starts timestamptz NOT NULL,
 partner_ends timestamptz,
 new_occurrence bigint REFERENCES beta.occurrence,
 PRIMARY KEY(offer,ord),
 UNIQUE(offer,new_starts,partner_occurrence)
);
CREATE FUNCTION beta.override_pair_fill() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF OLD.new_occurrence IS NOT NULL OR NEW.new_occurrence IS NULL
 OR ROW(NEW.offer,NEW.ord,NEW.new_rule,NEW.new_starts,NEW.new_ends,NEW.partner_occurrence,NEW.partner_rule,
        NEW.partner_revision,NEW.partner_starts,NEW.partner_ends)
    IS DISTINCT FROM
    ROW(OLD.offer,OLD.ord,OLD.new_rule,OLD.new_starts,OLD.new_ends,OLD.partner_occurrence,OLD.partner_rule,
        OLD.partner_revision,OLD.partner_starts,OLD.partner_ends)
 OR NOT EXISTS(SELECT FROM beta.override_offer g WHERE g.id=NEW.offer AND g.state='consumed'
               AND g.consumed_xid=pg_current_xact_id())
 THEN RAISE EXCEPTION 'immutable override pair' USING ERRCODE='23000'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER override_pair_fill BEFORE UPDATE ON beta.override_pair
 FOR EACH ROW EXECUTE FUNCTION beta.override_pair_fill();
CREATE TRIGGER override_pair_no_delete BEFORE DELETE OR TRUNCATE ON beta.override_pair
 FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();

-- A stale offer is retried by a NEW proposal (new request identity). This link makes the retry single and idempotent.
CREATE TABLE beta.override_retry (
 prior_offer uuid PRIMARY KEY REFERENCES beta.override_offer,
 proposal uuid NOT NULL UNIQUE REFERENCES beta.proposal
);
CREATE TRIGGER override_retry_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON beta.override_retry
 FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();
GRANT SELECT ON beta.override_offer,beta.override_pair,beta.override_retry TO personal_backup;

-- Stamp column + narrowed native constraints. Ordinary rows keep native protection; stamped rows are protected by the guard.
ALTER TABLE beta.occurrence ADD COLUMN override_offer uuid REFERENCES beta.override_offer(id);
DROP INDEX beta.beta_active_start;
CREATE UNIQUE INDEX beta_active_start ON beta.occurrence(starts) WHERE enabled AND override_offer IS NULL;
ALTER TABLE beta.occurrence DROP CONSTRAINT beta_active_duration;
ALTER TABLE beta.occurrence ADD CONSTRAINT beta_active_duration
 EXCLUDE USING gist (tstzrange(starts,ends,'[)') WITH &&) WHERE (enabled AND ends IS NOT NULL AND override_offer IS NULL);
CREATE INDEX beta_enabled_starts ON beta.occurrence(starts) WHERE enabled;
CREATE INDEX beta_enabled_range ON beta.occurrence USING gist (tstzrange(starts,ends,'[)')) WHERE enabled AND ends IS NOT NULL;

-- Guard: every enabling transition is checked against ALL enabled rows (stamped or not). The stamp is server-assigned,
-- never accepted from the caller, and exists only when every partner is covered by the pairs of an offer consumed in THIS
-- transaction for exactly this new rule and start. Named zz_ so it fires after snapshot_duration (which fills ends).
CREATE FUNCTION beta.override_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE partners bigint[]; grant_offer uuid; same_start boolean;
BEGIN
 IF TG_OP='UPDATE' THEN
   IF NOT (NEW.enabled AND NOT OLD.enabled) THEN
     NEW.override_offer:=OLD.override_offer;
     RETURN NEW;
   END IF;
 ELSIF NOT NEW.enabled THEN
   NEW.override_offer:=NULL;
   RETURN NEW;
 END IF;
 NEW.override_offer:=NULL;
 IF current_setting('transaction_isolation')<>'read committed' THEN
   RAISE EXCEPTION 'override guard requires READ COMMITTED' USING ERRCODE='25000';
 END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 SELECT array_agg(o.id ORDER BY o.id),coalesce(bool_or(o.starts=NEW.starts),false) INTO partners,same_start
 FROM beta.occurrence o
 WHERE o.enabled AND o.id IS DISTINCT FROM NEW.id AND NOT (o.rule=NEW.rule AND o.starts=NEW.starts)
 AND (o.starts=NEW.starts OR (NEW.ends IS NOT NULL AND o.ends IS NOT NULL
      AND tstzrange(o.starts,o.ends,'[)') && tstzrange(NEW.starts,NEW.ends,'[)')));
 IF partners IS NULL THEN RETURN NEW; END IF;
 SELECT f.offer INTO grant_offer
 FROM beta.override_pair f JOIN beta.override_offer g ON g.id=f.offer
 WHERE g.state='consumed' AND g.consumed_xid=pg_current_xact_id() AND f.new_rule=NEW.rule AND f.new_starts=NEW.starts
 GROUP BY f.offer HAVING array_agg(f.partner_occurrence ORDER BY f.partner_occurrence)=partners;
 IF grant_offer IS NULL THEN
   IF same_start THEN
     RAISE EXCEPTION 'conflicting schedule row' USING ERRCODE='23505', CONSTRAINT='beta_active_start';
   END IF;
   RAISE EXCEPTION 'conflicting schedule range' USING ERRCODE='23P01', CONSTRAINT='beta_active_duration';
 END IF;
 NEW.override_offer:=grant_offer;
 RETURN NEW;
END $$;
CREATE TRIGGER zz_override_guard BEFORE INSERT OR UPDATE ON beta.occurrence
 FOR EACH ROW EXECUTE FUNCTION beta.override_guard();
REVOKE ALL ON FUNCTION beta.override_guard(),beta.override_offer_transition(),beta.override_pair_fill() FROM PUBLIC;
COMMIT;
