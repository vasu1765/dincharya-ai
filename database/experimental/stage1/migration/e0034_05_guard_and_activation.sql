-- EXPERIMENTAL / NON-AUTHORITATIVE / NOT EXECUTED. Never place in database/personal/. No PostgreSQL parser has run on this file.
-- e0034 migration sequence, file 05 of 09: the ONE authorization guard, the narrowed native constraints, and the ONE activation guard hook.
-- Apply AFTER e0034_04_journal.sql.
--
-- Consolidated from journal/e0034_journal_override_objects.sql (the minimal override_guard and the narrowing; lines 105-111,
-- 113-153) and the generation/real-id design of docs/M2_CONFLICT_STAGE1_PACKET.md section A and
-- prototypes/conflict_override_stage1/schema.sql:78-123 (the "full" guard). The minimal guard is REMOVED, not kept beside it:
-- there is exactly one trigger on beta.occurrence that this migration adds (zz_override_guard) and exactly one function behind it.
-- Differences against the minimal guard: partner identity includes the enabling generation; every disclosed pair is bound to the
-- REAL occurrence id and generation inside the insert (the old post-hoc fill in the decision function is gone); each pair
-- authorizes exactly once; a row's timing is re-derived from the proposal, so correctness does not depend on trigger name order.
-- historical trigger beta.snapshot_duration (0011:30-31) and beta.fence_generic_enable (0012:429-430) stay as they are; the
-- historical function beta.snapshot_duration (0011:18-29) is NOT replaced (the packet's merged trigger is rejected, see decisions).
--
-- SUPERSEDES (live objects; historical files stay byte-identical):
--   * index beta_active_start     database/personal/0001_civil.sql:48            recreated under the same name, AND override_offer IS NULL
--   * constraint beta_active_duration  database/personal/0011_duration.sql:15-16  recreated under the same name, AND override_offer IS NULL
--   * beta.check_activation_plan(uuid,jsonb)  database/personal/0024_reviewed_recovery_activation.sql:66-92  CREATE OR REPLACE:
--       the body is the 0024 body unchanged, plus one final call to e0034_restore.activation_guard('beta') (the one activation guard).
--       0026 (activate_recovered_epoch, 0026:27-) and 0024:94-113 (attest_recovery_activation) reach it unchanged.
-- Handlers matching CONSTRAINT_NAME IN ('beta_active_start','beta_active_duration') (0011:144,200,219; 0012:275,294; 0015:205)
-- keep working: the guard raises the same SQLSTATE (23505 / 23P01) with the same constraint names.
--
-- LOCK ORDER: the guard takes pg_advisory_xact_lock(18890421) before scanning occurrence rows, but it runs INSIDE an occurrence
-- INSERT/UPDATE. Every authoritative writer already holds the lock before it writes (see the lock audit); a DIRECT update by the
-- owner role locks the row first (the row lock precedes a BEFORE ROW trigger): open item O-LOCK-1, not claimed closed.
-- The migration transaction itself takes the lock FIRST, then ACCESS EXCLUSIVE on beta.occurrence (LOCK TABLE below).
-- PRIVILEGES: override_guard is SECURITY DEFINER (so the pair binding UPDATE needs no caller privilege), search_path pinned,
-- EXECUTE granted to nobody (a trigger function is never called by a role). See e0034_09.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'dincharya_personal_candidate' OR current_setting('server_version_num')::int/10000<>17
 THEN RAISE EXCEPTION 'personal PG17 required'; END IF;
 IF to_regclass('beta.override_pair') IS NULL
    OR to_regprocedure('beta.journal_decide_override(uuid,bigint,bigint,uuid,bigint)') IS NULL
    OR to_regprocedure('e0034_restore.activation_guard(name)') IS NULL
    OR to_regprocedure('beta.check_activation_plan(uuid,jsonb)') IS NULL
 THEN RAISE EXCEPTION 'e0034_01..04 and authoritative migrations 0001..0033 must be applied first'; END IF;
 IF EXISTS(SELECT 1 FROM pg_trigger t WHERE t.tgrelid='beta.occurrence'::regclass AND t.tgname='zz_override_guard')
 THEN RAISE EXCEPTION 'e0034_05 already applied'; END IF;
END $$;
SELECT pg_advisory_xact_lock(18890421);
SET LOCAL ROLE personal_executor;

-- THE guard. One BEFORE INSERT OR UPDATE row trigger. Every ENABLING transition (INSERT enabled, UPDATE false->true) is checked
-- against ALL enabled rows (stamped or not) under exactly the two SQL predicates (identical start; both durations overlapping [) ).
--   * A stamp and a generation are server-assigned here and never accepted from the caller.
--   * A partner is covered only by a pair of an offer consumed in THIS transaction (state consumed, consumed_xid = current xid)
--     for exactly this new rule and start, naming the partner's real row id AND current generation, not yet bound.
--   * Every covered pair is bound to the real NEW.id and NEW.generation (a BEFORE INSERT trigger already sees the identity value).
--   * An uncovered partner raises 23505 (CONSTRAINT beta_active_start) when any partner shares the start, else 23P01
--     (CONSTRAINT beta_active_duration), so existing handlers and rolling projection behave exactly as today.
--   * UPDATE with enabled unchanged: stamp and generation forced to OLD, no revalidation, authorization neither broadened nor
--     invalidated (timing is immutable via snapshot_duration). UPDATE true->false: always allowed; the stamp episode ends.
--   * Resume (false->true) is a new episode (generation+1, stamp cleared) and needs a fresh consumed offer, else it fails closed.
--   * Not READ COMMITTED: refused with 25000 on enabling transitions (an advisory lock does not refresh a snapshot).
--   * LUNAR (minimum Stage 1 mechanism): (a) false->true on a generic/paired lunar rule's occurrence is refused (same text as the 0012
--     fence), so no enabling generation is ever issued to it; (b) an enabling write of a lunar-member rule that is not
--     lunar_rule_allowed is refused with P2001 (defence in depth over 0017); (c) a lunar occurrence is never covered by an
--     override pair (offers exist only for civil series, e0034_04 P2105), so an existing unapproved lunar overlap is neither
--     enabled nor authorised by this feature. See contract/STAGE1_VS_STAGE3.md.
-- LOCK ORDER: enabling transitions take pg_advisory_xact_lock(18890421) before the partner scan (see header for the direct-DML caveat).
CREATE FUNCTION beta.override_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE q beta.occurrence; dur integer; used uuid[]:='{}'; hit_offer uuid; hit_ord integer;
 same_start boolean:=false; denied boolean:=false;
BEGIN
 IF TG_OP='INSERT' THEN
   SELECT p.duration_minutes INTO dur FROM beta.proposal p WHERE p.id=NEW.rule;
   IF NEW.ends IS DISTINCT FROM NEW.starts+dur*interval '1 minute' THEN
     RAISE EXCEPTION 'occurrence timing was not snapshotted before the override guard' USING ERRCODE='55000';
   END IF;
   NEW.generation:=CASE WHEN NEW.enabled THEN 1 ELSE 0 END;
   NEW.override_offer:=NULL;
 ELSE
   NEW.generation:=OLD.generation;
   NEW.override_offer:=OLD.override_offer;
   IF NEW.enabled=OLD.enabled THEN RETURN NEW; END IF;
   IF NOT NEW.enabled THEN NEW.override_offer:=NULL; RETURN NEW; END IF;
   -- ENABLING GENERATION (Stage 1, lunar non-regression; contract/STAGE1_VS_STAGE3.md). A generic or paired lunar occurrence can never be
   -- re-enabled (0012:421-430 fence_generic_enable, same message, same SQLSTATE). It is repeated here so that the refusal does not
   -- depend on trigger NAME order (fence_generic_enable < snapshot_duration < zz_override_guard): this guard never grants a new
   -- enabling generation to a lunar occurrence, with or without an override offer.
   IF EXISTS(SELECT 1 FROM beta.lunar_generic_rule g WHERE g.rule=NEW.rule) THEN
     RAISE EXCEPTION 'generic lunar occurrence requires a new review';
   END IF;
   NEW.generation:=OLD.generation+1;
   NEW.override_offer:=NULL;
 END IF;
 IF NOT NEW.enabled THEN RETURN NEW; END IF;
 IF current_setting('transaction_isolation')<>'read committed' THEN
   RAISE EXCEPTION 'override guard requires READ COMMITTED' USING ERRCODE='25000';
 END IF;
 PERFORM pg_advisory_xact_lock(18890421);
 -- QUALIFICATION GATE: an occurrence of a rule bound to lunar profiles that lack deployment authority (0017:39-42 lunar_rule_allowed)
 -- is never enabled here. Existing paths already refuse it earlier (0017:128-140 wrapper: P2001 strict, rolling disables); this is
 -- the same refusal at the one place every enabling write passes, so an unqualified lunar occurrence cannot become enabled through
 -- any writer, including the override path. It does not grant, approve or qualify anything (Stage 3 owns that).
 IF EXISTS(SELECT 1 FROM beta.lunar_rule_member m WHERE m.rule=NEW.rule) AND NOT beta.lunar_rule_allowed(NEW.rule) THEN
   RAISE EXCEPTION 'lunar profile lacks deployment authority' USING ERRCODE='P2001';
 END IF;
 IF TG_OP='INSERT' AND EXISTS(SELECT 1 FROM beta.occurrence x WHERE x.rule=NEW.rule AND x.starts=NEW.starts) THEN
   RETURN NEW;  -- the insert will be discarded by ON CONFLICT DO NOTHING or fail on UNIQUE(rule,starts); never bind a pair to it
 END IF;
 IF NEW.id IS NULL THEN RAISE EXCEPTION 'occurrence identity not assigned before the override guard' USING ERRCODE='55000'; END IF;
 FOR q IN SELECT x.* FROM beta.occurrence x
   WHERE x.enabled AND x.id IS DISTINCT FROM NEW.id AND NOT (x.rule=NEW.rule AND x.starts=NEW.starts)
   AND (x.starts=NEW.starts OR (NEW.ends IS NOT NULL AND x.ends IS NOT NULL
        AND tstzrange(x.starts,x.ends,'[)') && tstzrange(NEW.starts,NEW.ends,'[)')))
   ORDER BY x.id
 LOOP
   same_start:=same_start OR q.starts=NEW.starts;
   hit_offer:=NULL;
   SELECT pr.offer,pr.ord INTO hit_offer,hit_ord
   FROM beta.override_pair pr JOIN beta.override_offer f ON f.id=pr.offer
   WHERE f.state='consumed' AND f.consumed_xid=pg_current_xact_id()
     AND pr.new_rule=NEW.rule AND pr.new_starts=NEW.starts
     AND pr.partner_occurrence=q.id AND pr.partner_generation=q.generation
     AND pr.new_occurrence IS NULL
   ORDER BY pr.offer,pr.ord LIMIT 1;
   IF hit_offer IS NULL THEN
     denied:=true;
   ELSE
     UPDATE beta.override_pair SET new_occurrence=NEW.id,new_generation=NEW.generation
      WHERE offer=hit_offer AND ord=hit_ord;
     used:=used||hit_offer;
   END IF;
 END LOOP;
 IF denied THEN
   IF same_start THEN
     RAISE EXCEPTION 'conflicting schedule row' USING ERRCODE='23505', CONSTRAINT='beta_active_start';
   END IF;
   RAISE EXCEPTION 'conflicting schedule range' USING ERRCODE='23P01', CONSTRAINT='beta_active_duration';
 END IF;
 IF cardinality(used)=0 THEN
   NEW.override_offer:=NULL;
 ELSIF (SELECT count(DISTINCT u) FROM unnest(used) AS u)<>1 THEN
   RAISE EXCEPTION 'one offer per stamped occurrence' USING ERRCODE='42501';
 ELSE
   NEW.override_offer:=used[1];
 END IF;
 RETURN NEW;
END $$;

-- Narrowing and trigger installation are ONE atomic step: the lock is held, the table is locked, and there is no committed
-- state with narrowed constraints and no guard. Ordinary rows keep native protection; stamped rows are protected by the guard.
LOCK TABLE beta.occurrence IN ACCESS EXCLUSIVE MODE;
DROP INDEX beta.beta_active_start;
CREATE UNIQUE INDEX beta_active_start ON beta.occurrence(starts) WHERE enabled AND override_offer IS NULL;
ALTER TABLE beta.occurrence DROP CONSTRAINT beta_active_duration;
ALTER TABLE beta.occurrence ADD CONSTRAINT beta_active_duration
 EXCLUDE USING gist (tstzrange(starts,ends,'[)') WITH &&) WHERE (enabled AND ends IS NOT NULL AND override_offer IS NULL);
-- Named zz_ so it sorts after fence_generic_enable and snapshot_duration; the guard does not depend on that order for correctness.
CREATE TRIGGER zz_override_guard BEFORE INSERT OR UPDATE ON beta.occurrence
 FOR EACH ROW EXECUTE FUNCTION beta.override_guard();

-- Supersedes database/personal/0024_reviewed_recovery_activation.sql:66-92. Body identical to 0024 up to the final statement;
-- the single addition is the call to the ONE activation guard, which re-runs the validator over every enabled row (elapsed and
-- future) and checks the pre-fence and post-fence evidence. Reached by attest_recovery_activation (0024:94) and by
-- activate_recovered_epoch (0026:27) before authority is enabled.
-- LOCK ORDER: callers (0024:94-113, 0026) take 18890421 first; the authority row lock inside is taken after it. The guard
-- takes the lock again (re-entrant) before reading archive rows.
CREATE OR REPLACE FUNCTION beta.check_activation_plan(ep uuid,p jsonb) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
BEGIN
 IF NOT beta.lunar_json_fields(p,ARRAY['withdrawals','sent_operations','burned_requests'])
 OR jsonb_typeof(p->'withdrawals') IS DISTINCT FROM 'array'
 OR jsonb_typeof(p->'sent_operations') IS DISTINCT FROM 'array'
 OR jsonb_typeof(p->'burned_requests') IS DISTINCT FROM 'array'
 THEN RAISE EXCEPTION 'invalid recovery activation plan' USING ERRCODE='42501'; END IF;
 IF NOT EXISTS(SELECT FROM beta.authority a JOIN beta.recovery_epoch_fence f USING(epoch)
               WHERE a.epoch=ep AND NOT a.enabled FOR UPDATE OF a)
 OR EXISTS(SELECT FROM beta.occurrence WHERE enabled AND starts>clock_timestamp())
 OR EXISTS(SELECT FROM beta.slot WHERE state IN ('pending','sending'))
 OR EXISTS(SELECT FROM jsonb_array_elements_text(p->'withdrawals') expected(profile)
    WHERE NOT EXISTS(SELECT FROM beta.recovery_withdrawal r WHERE r.profile=expected.profile))
 OR EXISTS(SELECT FROM jsonb_array_elements_text(p->'sent_operations') expected(op)
    WHERE NOT EXISTS(
       SELECT FROM beta.recovered_delivery_resolution r JOIN beta.recovered_delivery_evidence e USING(operation)
          JOIN beta.slot s ON s.id=r.slot
          WHERE r.operation=expected.op::uuid AND e.epoch=ep AND s.state='sent'
       UNION ALL
       SELECT FROM beta.journal_delivery_outcome o JOIN beta.journal_delivery_reservation j USING(operation)
          JOIN beta.occurrence c ON (c.rule,c.starts)=(j.rule,j.starts)
          JOIN beta.slot s ON s.occurrence=c.id AND s.minutes=j.minutes
          WHERE o.operation=expected.op::uuid AND o.outcome='sent' AND s.state='sent'
            AND (s.chat,s.message)=(o.chat,o.message)))
 THEN RAISE EXCEPTION 'recovery plan is incomplete or future work remains enabled' USING ERRCODE='42501'; END IF;
 PERFORM e0034_restore.activation_guard('beta');
END $$;

-- A bare fence_restore() on this database now requires matching pre-fence evidence (use e0034_restore.fence_with_validation).
-- Intentional and fail-closed; scripts/daily-restore.sh is not updated by this migration (open item O-RESTORE-1).
SELECT e0034_restore.install_fence_precondition('beta');
CREATE TRIGGER e0034_review_archive BEFORE INSERT ON beta.recovery_activation_review
 FOR EACH ROW EXECUTE FUNCTION e0034_restore.require_review_archive();
COMMIT;
