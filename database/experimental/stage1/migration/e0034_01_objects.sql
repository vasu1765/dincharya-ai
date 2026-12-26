-- EXPERIMENTAL / NON-AUTHORITATIVE / NOT EXECUTED. Never place in database/personal/. No PostgreSQL parser has run on this file.
-- e0034 migration sequence, file 01 of 09: tables, columns, composite types, indexes and immutability triggers.
-- Apply AFTER database/personal/0001..0033 and e0034_00_restore_validator.sql.
--
-- Consolidated from journal/e0034_journal_override_objects.sql (tables, trigger functions, stamp column) and the pair/offer
-- columns required by restore/e0034_restore_validator.sql and planner/e0034_shared_enumerator.sql (composite row types).
-- SUPERSEDES (historical definitions stay byte-identical; this file changes the live objects):
--   * beta.occurrence (database/personal/0001_civil.sql:44-47, 0011_duration.sql:10-14) gains two columns:
--       generation integer   -- enabling-episode identity, +1 on every false->true transition (assigned only by the guard)
--       override_offer uuid  -- server-assigned stamp (assigned only by the guard)
-- NOT done here: the narrowing of beta_active_start (0001:48) and beta_active_duration (0011:15-16). That happens in
-- e0034_05 in the SAME transaction that installs the guard trigger, so there is never a moment with narrowed constraints and no guard.
--
-- Every object in this file is NEW; nothing here replaces another stream's definition (the journal stream's tables are the
-- single offer/pair/retry model; the restore stream's column contract is met by the columns below).
--
-- LOCK ORDER: this migration takes advisory lock 18890421 before any ALTER TABLE on beta.occurrence (below), so DDL waits
-- behind any lock-holding writer instead of holding ACCESS EXCLUSIVE while a writer waits for the advisory lock.
-- PRIVILEGES: none here (see e0034_09_privileges.sql). Functions created here are trigger functions, never granted.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
 IF to_regprocedure('beta.ui_decision_reminders(bigint,bigint,uuid)') IS NULL
    OR to_regprocedure('beta.journal_force_sync()') IS NULL
    OR to_regclass('beta.journal_intent') IS NULL OR to_regclass('beta.proposal_preference') IS NULL
    OR to_regclass('e0034_restore.validation_run') IS NULL
 THEN RAISE EXCEPTION 'authoritative migrations 0001..0033 and e0034_00 must be applied first'; END IF;
 IF to_regclass('beta.override_offer') IS NOT NULL
 THEN RAISE EXCEPTION 'e0034_01 already applied'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

-- One candidate row of the shared civil enumerator (e0034_02). Column order is the contract of beta.civil_enumerate.
CREATE TYPE beta.civil_plan_row AS (
 cand_ord integer, cand_starts timestamptz, cand_day date, cand_ends timestamptz,
 slot_minutes integer[], slot_due timestamptz[],
 conflict_kind text, conflict_with bigint[], cand_self_excluded bigint[]);

-- One disclosed pair, both sides frozen (e0034_03 builds it, e0034_04 stores it, e0034_00 hashes it).
CREATE TYPE beta.override_pair_row AS (
 ord integer, new_starts timestamptz, new_ends timestamptz, new_duration_minutes integer, new_offsets integer[],
 partner_occurrence bigint, partner_generation integer, partner_rule uuid, partner_revision integer,
 partner_title_sha text, partner_starts timestamptz, partner_ends timestamptz,
 partner_duration_minutes integer, partner_offsets integer[]);

-- One offer = one disclosure the owner was shown, frozen at offer time. Terminal for that offer only.
-- digest = e0034_restore.offer_digest(request_digest, plan_digest, pair_set_digest) (the one formula).
CREATE TABLE beta.override_offer (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 epoch uuid NOT NULL,
 proposal uuid NOT NULL REFERENCES beta.proposal,
 proposal_revision integer NOT NULL,
 preview_call uuid NOT NULL REFERENCES beta.ui_call,
 request_digest text NOT NULL CHECK(request_digest~'^[0-9a-f]{64}$'),
 plan_digest text NOT NULL CHECK(plan_digest~'^[0-9a-f]{64}$'),
 pair_set_digest text NOT NULL CHECK(pair_set_digest~'^[0-9a-f]{64}$'),
 digest text NOT NULL CHECK(digest~'^[0-9a-f]{64}$'),
 pair_count integer NOT NULL CHECK(pair_count BETWEEN 1 AND 50),
 created timestamptz NOT NULL DEFAULT clock_timestamp(),
 expires timestamptz NOT NULL,
 state text NOT NULL DEFAULT 'offered' CHECK(state IN ('offered','consumed','stale','expired','cancelled')),
 operation uuid UNIQUE REFERENCES beta.journal_intent(operation),
 consumed_xid xid8,
 CHECK(state<>'offered' OR operation IS NULL),
 CHECK(state<>'consumed' OR (operation IS NOT NULL AND consumed_xid IS NOT NULL)),
 CHECK(consumed_xid IS NULL OR state='consumed')
);
CREATE UNIQUE INDEX override_offer_one_open ON beta.override_offer(proposal) WHERE state='offered';

-- Only offered -> terminal; the frozen columns can never change. 'cancelled' (owner declined this offer, e0034_07 cancel_offer)
-- is terminal for THIS offer only: the proposal is untouched, so a fresh offer_override on a still-pending proposal is the
-- fresh-review path. 'stale' and 'expired' lead to reoffer_override (new proposal, new request identity).
-- LOCK ORDER: row trigger; always fires inside a function that already holds 18890421 (offer_override, reoffer_override,
-- journal_decide_override). A direct UPDATE by the owner role is unguarded by design (documented open item O-LOCK-1).
CREATE FUNCTION beta.override_offer_transition() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF OLD.state<>'offered' OR NEW.state='offered'
 OR ROW(NEW.id,NEW.epoch,NEW.proposal,NEW.proposal_revision,NEW.preview_call,NEW.request_digest,NEW.plan_digest,
        NEW.pair_set_digest,NEW.digest,NEW.pair_count,NEW.created,NEW.expires)
    IS DISTINCT FROM
    ROW(OLD.id,OLD.epoch,OLD.proposal,OLD.proposal_revision,OLD.preview_call,OLD.request_digest,OLD.plan_digest,
        OLD.pair_set_digest,OLD.digest,OLD.pair_count,OLD.created,OLD.expires)
 THEN RAISE EXCEPTION 'immutable override offer' USING ERRCODE='23000'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER override_offer_transition BEFORE UPDATE ON beta.override_offer
 FOR EACH ROW EXECUTE FUNCTION beta.override_offer_transition();
CREATE TRIGGER override_offer_no_delete BEFORE DELETE OR TRUNCATE ON beta.override_offer
 FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();

-- The exact pairs disclosed with an offer. Only (new_occurrence,new_generation) may be filled, once, by the guard, while the
-- offer is consumed in the CURRENT transaction. The FK is DEFERRABLE INITIALLY DEFERRED because the guard fills it in a
-- BEFORE INSERT trigger, before the occurrence row exists; the check then runs at commit when the row is present.
CREATE TABLE beta.override_pair (
 offer uuid NOT NULL REFERENCES beta.override_offer,
 ord integer NOT NULL CHECK(ord BETWEEN 1 AND 50),
 new_rule uuid NOT NULL REFERENCES beta.proposal,
 new_starts timestamptz NOT NULL,
 new_ends timestamptz,
 new_duration_minutes integer,
 new_offsets integer[] NOT NULL,
 partner_occurrence bigint NOT NULL REFERENCES beta.occurrence,
 partner_generation integer NOT NULL,
 partner_rule uuid NOT NULL REFERENCES beta.proposal,
 partner_revision integer NOT NULL,
 partner_title_sha text NOT NULL CHECK(partner_title_sha~'^[0-9a-f]{64}$'),
 partner_starts timestamptz NOT NULL,
 partner_ends timestamptz,
 partner_duration_minutes integer,
 partner_offsets integer[] NOT NULL,
 new_occurrence bigint,
 new_generation integer,
 PRIMARY KEY(offer,ord),
 UNIQUE(offer,new_starts,partner_occurrence),
 CHECK((new_occurrence IS NULL)=(new_generation IS NULL)),
 FOREIGN KEY(new_occurrence) REFERENCES beta.occurrence(id) DEFERRABLE INITIALLY DEFERRED
);
-- LOCK ORDER: row trigger; fires from the guard (which holds 18890421) inside the consuming transaction.
CREATE FUNCTION beta.override_pair_fill() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF OLD.new_occurrence IS NOT NULL OR NEW.new_occurrence IS NULL OR NEW.new_generation IS NULL
 OR ROW(NEW.offer,NEW.ord,NEW.new_rule,NEW.new_starts,NEW.new_ends,NEW.new_duration_minutes,NEW.new_offsets,
        NEW.partner_occurrence,NEW.partner_generation,NEW.partner_rule,NEW.partner_revision,NEW.partner_title_sha,
        NEW.partner_starts,NEW.partner_ends,NEW.partner_duration_minutes,NEW.partner_offsets)
    IS DISTINCT FROM
    ROW(OLD.offer,OLD.ord,OLD.new_rule,OLD.new_starts,OLD.new_ends,OLD.new_duration_minutes,OLD.new_offsets,
        OLD.partner_occurrence,OLD.partner_generation,OLD.partner_rule,OLD.partner_revision,OLD.partner_title_sha,
        OLD.partner_starts,OLD.partner_ends,OLD.partner_duration_minutes,OLD.partner_offsets)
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

-- Occurrence identity columns. generation DEFAULT 1 applies to every existing row without a rewrite or UPDATE (an UPDATE would
-- be neutralised by the guard, which forces generation to OLD on non-enabling updates). Existing disabled rows therefore start
-- at 1 and receive 2 on their next enabling; ids and generations only need to be unique per episode, not dense.
ALTER TABLE beta.occurrence
 ADD COLUMN generation integer NOT NULL DEFAULT 1 CHECK(generation>=0),
 ADD COLUMN override_offer uuid REFERENCES beta.override_offer(id);

-- Inspection evidence: which pages of an offer's disclosure the owner explicitly opened in full (written only by
-- beta.record_inspection, e0034_07). Insert-only. The page size is gateway-defined; the database bounds the page number only.
CREATE TABLE beta.override_inspection (
 offer uuid NOT NULL REFERENCES beta.override_offer,
 page integer NOT NULL CHECK(page BETWEEN 1 AND 50),
 inspected_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(offer,page)
);
CREATE TRIGGER override_inspection_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON beta.override_inspection
 FOR EACH STATEMENT EXECUTE FUNCTION beta.lunar_immutable();

-- Exact page bytes are represented by their hashes. The gateway persists sending and
-- acknowledgement state before a callback can become a journaled approval.
CREATE TABLE beta.override_disclosure_delivery (
 offer uuid PRIMARY KEY REFERENCES beta.override_offer,
 version bigint NOT NULL CHECK(version>0),
 state jsonb NOT NULL CHECK(jsonb_typeof(state)='object' AND octet_length(state::text)<=65536)
);

-- journal_force_sync coverage (0026:97-110 attaches beta.journal_force_sync, a statement trigger that forces synchronous_commit for the
-- transaction, to the tables that carry authority state). EVERY table this sequence adds to beta, and the evidence table of the
-- restore validator, is covered here, in the same style (the trigger name journal_sync and statement granularity are 0026's).
-- e0034_restore.validation_run is attached HERE and not in e0034_00 because e0034_00 must stay installable on a restored pre-0026
-- archive; a database that only has e0034_00 has no journal_sync on it (recorded in contract/JOURNAL_RECOVERY.md).
-- LOCK ORDER: DDL under 18890421 (taken above) before the table locks of CREATE TRIGGER.
DO $$ DECLARE target text; BEGIN
 FOREACH target IN ARRAY ARRAY['beta.override_offer','beta.override_pair','beta.override_retry','beta.override_inspection','beta.override_disclosure_delivery',
   'e0034_restore.validation_run','e0034_restore.fence_validation'] LOOP
  EXECUTE format('CREATE TRIGGER journal_sync BEFORE INSERT OR UPDATE OR DELETE ON %s
                  FOR EACH STATEMENT EXECUTE FUNCTION beta.journal_force_sync()',target);
 END LOOP;
END $$;

-- Un-narrowed lookup indexes for the guard, the enumerator and the validator (they must see stamped rows too).
CREATE INDEX beta_enabled_starts ON beta.occurrence(starts) WHERE enabled;
CREATE INDEX beta_enabled_range ON beta.occurrence USING gist (tstzrange(starts,ends,'[)')) WHERE enabled AND ends IS NOT NULL;
COMMIT;
