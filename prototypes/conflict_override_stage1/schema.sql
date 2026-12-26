-- PROTOTYPE / UNEXECUTED. Synthetic schema cd_proto. Not a migration; never applied to any real database.
-- Models Stage 1 (civil) only: guard trigger, offers, pairs, planner, override consumption, restore validator.
\set ON_ERROR_STOP on
DROP SCHEMA IF EXISTS cd_proto CASCADE;
CREATE SCHEMA cd_proto;
SET search_path = cd_proto, pg_catalog;

CREATE TABLE authority(owner bigint PRIMARY KEY, epoch int NOT NULL, enabled boolean NOT NULL, fenced boolean NOT NULL DEFAULT false);
CREATE TABLE rule(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), label text, duration_minutes int CHECK(duration_minutes BETWEEN 1 AND 1440),
 offsets int[] NOT NULL DEFAULT '{}', revision int NOT NULL DEFAULT 1, state text NOT NULL DEFAULT 'active',
 retries int NOT NULL DEFAULT 0);               -- retries: the proposal's own attempt counter; stale offers never touch it
CREATE TABLE offer(
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), owner bigint NOT NULL, epoch int NOT NULL,
 rule uuid NOT NULL REFERENCES rule, candidates timestamptz[] NOT NULL, replaced uuid REFERENCES rule,
 state text NOT NULL DEFAULT 'offered' CHECK(state IN ('offered','consumed','stale','expired','declined')),
 digest text, pair_count int NOT NULL DEFAULT 0, served int[] NOT NULL DEFAULT '{}',
 expires timestamptz NOT NULL, attempts int NOT NULL DEFAULT 0,   -- attempts: the OFFER's counter
 consumed_xid xid8);
CREATE UNIQUE INDEX offer_one_open ON offer(rule) WHERE state='offered';

CREATE TABLE occurrence(
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, rule uuid NOT NULL REFERENCES rule,
 starts timestamptz NOT NULL, duration_minutes int, ends timestamptz,
 enabled boolean NOT NULL DEFAULT true,
 generation int NOT NULL DEFAULT 0,                      -- enabling episode id; +1 on every false->true transition
 override_offer uuid REFERENCES offer,                   -- server-assigned stamp; set only by occ_before
 delivered boolean NOT NULL DEFAULT false,               -- stand-in for allowed non-scheduling updates
 UNIQUE(rule,starts), CHECK((ends IS NULL)=(duration_minutes IS NULL)));
-- Narrowed native constraints (same shape as beta_active_start / beta_active_duration plus the stamp test).
CREATE UNIQUE INDEX proto_active_start ON occurrence(starts) WHERE enabled AND override_offer IS NULL;
ALTER TABLE occurrence ADD CONSTRAINT proto_active_duration
 EXCLUDE USING gist (tstzrange(starts,ends,'[)') WITH &&) WHERE (enabled AND ends IS NOT NULL AND override_offer IS NULL);
-- Un-narrowed lookup indexes for the guard and the planner (they must see stamped rows too).
CREATE INDEX proto_enabled_starts ON occurrence(starts) WHERE enabled;
CREATE INDEX proto_enabled_range ON occurrence USING gist (tstzrange(starts,ends,'[)')) WHERE enabled AND ends IS NOT NULL;

-- One disclosed conflict: both sides' local date, time, duration (0 = point) and reminder offsets.
CREATE TYPE plan_row AS (
 new_starts timestamptz, new_duration int, new_offsets int[], new_local_date date, new_local_time time,
 partner_occ bigint, partner_gen int, partner_rule uuid, partner_starts timestamptz, partner_duration int,
 partner_offsets int[], partner_local_date date, partner_local_time time);
CREATE TABLE pair(
 offer uuid NOT NULL REFERENCES offer, ord int NOT NULL, new_rule uuid NOT NULL,
 new_occ bigint, new_gen int,                            -- NULL until the consuming insert binds the REAL row id and generation
 body plan_row NOT NULL, PRIMARY KEY(offer,ord), CHECK((new_occ IS NULL)=(new_gen IS NULL)),
 CHECK(num_nonnulls((body).new_starts,(body).new_duration,(body).new_offsets,(body).new_local_date,(body).new_local_time,
   (body).partner_occ,(body).partner_gen,(body).partner_starts,(body).partner_duration,(body).partner_offsets,
   (body).partner_local_date,(body).partner_local_time)=12));   -- renderable by construction
CREATE TABLE marker(                                    -- stand-in for the journal operation marker
 operation text PRIMARY KEY, offer uuid NOT NULL REFERENCES offer, decision text NOT NULL, receipt text NOT NULL,
 epoch int NOT NULL, owner bigint NOT NULL, digest text,
 outcome text NOT NULL CHECK(outcome IN ('accepted','stale','expired','declined')));

CREATE FUNCTION require_rc() RETURNS void LANGUAGE plpgsql AS $$
BEGIN IF current_setting('transaction_isolation')<>'read committed' THEN
 RAISE EXCEPTION 'read committed required' USING ERRCODE='25000'; END IF; END $$;

CREATE FUNCTION no_delete() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'delete forbidden'; END $$;
CREATE TRIGGER occ_nodelete BEFORE DELETE ON occurrence FOR EACH ROW EXECUTE FUNCTION no_delete();
CREATE TRIGGER pair_nodelete BEFORE DELETE ON pair FOR EACH ROW EXECUTE FUNCTION no_delete();
CREATE TRIGGER offer_nodelete BEFORE DELETE ON offer FOR EACH ROW EXECUTE FUNCTION no_delete();
CREATE TRIGGER marker_nodelete BEFORE DELETE ON marker FOR EACH ROW EXECUTE FUNCTION no_delete();

CREATE FUNCTION offer_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN IF OLD.state<>'offered' AND to_jsonb(NEW)<>to_jsonb(OLD) THEN RAISE EXCEPTION 'terminal offer is immutable'; END IF;
 RETURN NEW; END $$;
CREATE TRIGGER offer_guard BEFORE UPDATE ON offer FOR EACH ROW EXECUTE FUNCTION offer_guard();

CREATE FUNCTION pair_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN IF (OLD.offer,OLD.ord,OLD.new_rule,OLD.body::text) IS DISTINCT FROM (NEW.offer,NEW.ord,NEW.new_rule,NEW.body::text)
    OR OLD.new_occ IS NOT NULL THEN RAISE EXCEPTION 'pair is immutable except the single binding fill'; END IF;
 RETURN NEW; END $$;
CREATE TRIGGER pair_guard BEFORE UPDATE ON pair FOR EACH ROW EXECUTE FUNCTION pair_guard();

-- THE trigger. One function, one BEFORE INSERT OR UPDATE row trigger: snapshot first, guard second, so a
-- different-start duration is never judged as a point. Trigger-name ordering is therefore irrelevant.
CREATE FUNCTION occ_before() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path=cd_proto,pg_catalog,pg_temp AS $$
DECLARE r rule; q occurrence; used uuid[]:='{}'; o uuid; k int;
BEGIN
 -- STEP1 snapshot: duration and ends come from the rule BEFORE any overlap test; caller values are discarded.
 IF TG_OP='INSERT' THEN
  SELECT * INTO STRICT r FROM rule WHERE id=NEW.rule;
  NEW.duration_minutes:=r.duration_minutes;
  NEW.ends:=NEW.starts+r.duration_minutes*interval '1 minute';
  NEW.generation:=CASE WHEN NEW.enabled THEN 1 ELSE 0 END;
  NEW.override_offer:=NULL;                              -- a stamp can never be supplied
 ELSE
  IF (NEW.id,NEW.rule,NEW.starts,NEW.duration_minutes,NEW.ends) IS DISTINCT FROM
     (OLD.id,OLD.rule,OLD.starts,OLD.duration_minutes,OLD.ends) THEN RAISE EXCEPTION 'immutable occurrence timing'; END IF;
  NEW.generation:=OLD.generation; NEW.override_offer:=OLD.override_offer;
  IF NEW.enabled=OLD.enabled THEN RETURN NEW; END IF;    -- allowed update: stamp and generation forced to OLD, no revalidation
  IF NOT NEW.enabled THEN NEW.override_offer:=NULL; RETURN NEW; END IF;   -- disable: always allowed, episode ends
  NEW.generation:=OLD.generation+1; NEW.override_offer:=NULL;             -- re-enable: new episode, no inherited grant
 END IF;
 IF NOT NEW.enabled THEN RETURN NEW; END IF;
 -- STEP2 guard: reached only by enabling transitions.
 PERFORM require_rc();
 PERFORM pg_advisory_xact_lock(18890421);                -- the partner scan below starts after the lock: fresh snapshot
 FOR q IN SELECT * FROM occurrence x WHERE x.enabled AND x.id IS DISTINCT FROM NEW.id AND
   (x.starts=NEW.starts OR (x.ends IS NOT NULL AND NEW.ends IS NOT NULL AND
     tstzrange(x.starts,x.ends,'[)') && tstzrange(NEW.starts,NEW.ends,'[)'))) ORDER BY x.id LOOP
  SELECT pr.offer,pr.ord INTO o,k FROM pair pr JOIN offer f ON f.id=pr.offer
   WHERE f.state='consumed' AND f.consumed_xid=pg_current_xact_id()       -- only the exact consuming transaction
     AND pr.new_rule=NEW.rule AND (pr.body).new_starts=NEW.starts          -- provisional new-side identity
     AND (pr.body).partner_occ=q.id AND (pr.body).partner_gen=q.generation -- partner: immutable row id + episode
     AND pr.new_occ IS NULL LIMIT 1;                                       -- each pair authorizes exactly once
  IF o IS NULL THEN
   RAISE EXCEPTION 'unauthorized overlap with occurrence %',q.id
    USING ERRCODE=CASE WHEN q.starts=NEW.starts THEN '23505' ELSE '23P01' END,
          CONSTRAINT=CASE WHEN q.starts=NEW.starts THEN 'proto_active_start' ELSE 'proto_active_duration' END;
  END IF;
  IF NEW.id IS NULL THEN RAISE EXCEPTION 'identity not assigned before BEFORE trigger'; END IF;
  UPDATE pair SET new_occ=NEW.id,new_gen=NEW.generation WHERE offer=o AND ord=k;   -- bind REAL id and generation
  used:=used||o;
 END LOOP;
 IF cardinality(used)=0 THEN NEW.override_offer:=NULL;
 ELSIF (SELECT count(DISTINCT u) FROM unnest(used) u)<>1 THEN RAISE EXCEPTION 'one offer per stamped row';
 ELSE NEW.override_offer:=used[1]; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER occ_before BEFORE INSERT OR UPDATE ON occurrence FOR EACH ROW EXECUTE FUNCTION occ_before();

-- Planner: VOLATILE plpgsql, run only after the advisory lock, read-only. Predicates are exactly the two SQL ones.
CREATE FUNCTION plan(p_rule uuid,p_cands timestamptz[],p_replaced uuid DEFAULT NULL) RETURNS SETOF plan_row
LANGUAGE plpgsql VOLATILE SET search_path=cd_proto,pg_catalog,pg_temp AS $$
DECLARE r rule;
BEGIN
 SELECT * INTO STRICT r FROM rule WHERE id=p_rule;
 RETURN QUERY
 SELECT u.c,coalesce(r.duration_minutes,0),r.offsets,(u.c AT TIME ZONE 'Asia/Kolkata')::date,(u.c AT TIME ZONE 'Asia/Kolkata')::time,
        q.id,q.generation,q.rule,q.starts,coalesce(q.duration_minutes,0),qr.offsets,
        (q.starts AT TIME ZONE 'Asia/Kolkata')::date,(q.starts AT TIME ZONE 'Asia/Kolkata')::time
 FROM unnest(p_cands) AS u(c)
 JOIN occurrence q ON q.enabled AND (q.starts=u.c OR (q.ends IS NOT NULL AND r.duration_minutes IS NOT NULL AND
      tstzrange(q.starts,q.ends,'[)') && tstzrange(u.c,u.c+r.duration_minutes*interval '1 minute','[)')))
 JOIN rule qr ON qr.id=q.rule
 WHERE NOT (q.rule IS NOT DISTINCT FROM p_replaced AND q.starts>clock_timestamp());   -- rows this transaction will disable
END $$;

CREATE FUNCTION canon(b plan_row) RETURNS text LANGUAGE sql STABLE SET TimeZone='UTC' SET DateStyle='ISO' AS $$
 SELECT concat_ws('|',extract(epoch FROM b.new_starts),b.new_duration,b.new_offsets,b.new_local_date,b.new_local_time,
  b.partner_occ,b.partner_gen,b.partner_rule,extract(epoch FROM b.partner_starts),b.partner_duration,b.partner_offsets,
  b.partner_local_date,b.partner_local_time) $$;
CREATE FUNCTION plan_digest(p_rule uuid,p_cands timestamptz[],p_replaced uuid) RETURNS text LANGUAGE sql VOLATILE AS $$
 SELECT encode(sha256(convert_to(coalesce(string_agg(canon(p),';' ORDER BY p.new_starts,p.partner_occ),''),'UTF8')),'hex')
 FROM plan(p_rule,p_cands,p_replaced) p $$;
CREATE FUNCTION pair_digest(p_offer uuid) RETURNS text LANGUAGE sql STABLE AS $$
 SELECT encode(sha256(convert_to(coalesce(string_agg(canon(body),';' ORDER BY (body).new_starts,(body).partner_occ),''),'UTF8')),'hex')
 FROM pair WHERE offer=p_offer $$;

CREATE FUNCTION make_offer(p_owner bigint,p_rule uuid,p_cands timestamptz[],p_replaced uuid DEFAULT NULL) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path=cd_proto,pg_catalog,pg_temp AS $$
DECLARE a authority; f uuid:=gen_random_uuid(); n int;
BEGIN
 PERFORM require_rc();
 PERFORM pg_advisory_xact_lock(18890421);
 SELECT * INTO STRICT a FROM authority FOR SHARE;
 IF p_owner IS DISTINCT FROM a.owner OR NOT a.enabled OR a.fenced THEN RAISE EXCEPTION 'owner, enabled or fence' USING ERRCODE='42501'; END IF;
 UPDATE offer SET state='declined' WHERE rule=p_rule AND state='offered';
 INSERT INTO offer(id,owner,epoch,rule,candidates,replaced,expires) VALUES(f,p_owner,a.epoch,p_rule,p_cands,p_replaced,clock_timestamp()+interval '15 minutes');
 INSERT INTO pair(offer,ord,new_rule,body)       -- ONE plan call: the frozen page set and the digest come from the same rows
  SELECT f,row_number() OVER (ORDER BY p.new_starts,p.partner_occ),p_rule,p FROM plan(p_rule,p_cands,p_replaced) p;
 SELECT count(*) INTO n FROM pair WHERE offer=f;
 IF n=0 THEN RAISE EXCEPTION 'no conflict: ordinary path applies' USING ERRCODE='55000'; END IF;
 IF n>50 THEN RAISE EXCEPTION 'pair cap exceeded' USING ERRCODE='54000'; END IF;
 UPDATE offer SET pair_count=n,digest=pair_digest(f) WHERE id=f;
 RETURN f;
END $$;

CREATE FUNCTION details(p_owner bigint,p_offer uuid,p_page int) RETURNS SETOF plan_row
LANGUAGE plpgsql SECURITY DEFINER SET search_path=cd_proto,pg_catalog,pg_temp AS $$
DECLARE f offer;
BEGIN
 SELECT * INTO STRICT f FROM offer WHERE id=p_offer FOR UPDATE;
 IF f.owner IS DISTINCT FROM p_owner OR f.state<>'offered' THEN RAISE EXCEPTION 'not available' USING ERRCODE='42501'; END IF;
 IF p_page NOT BETWEEN 1 AND ceil(f.pair_count/10.0)::int THEN RAISE EXCEPTION 'page out of bounds' USING ERRCODE='22003'; END IF;
 UPDATE offer SET served=served||p_page WHERE id=f.id;
 RETURN QUERY SELECT (body).* FROM pair WHERE offer=p_offer ORDER BY ord OFFSET (p_page-1)*10 LIMIT 10;
END $$;

CREATE FUNCTION consume(p_op text,p_owner bigint,p_offer uuid,p_decision text,p_receipt text) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=cd_proto,pg_catalog,pg_temp AS $$
DECLARE a authority; f offer; m marker; c timestamptz;
BEGIN
 PERFORM require_rc();
 PERFORM pg_advisory_xact_lock(18890421);                -- 1 advisory, then 2 offer row, then 3 occurrence rows
 SELECT * INTO STRICT a FROM authority FOR SHARE;
 SELECT * INTO STRICT f FROM offer WHERE id=p_offer FOR UPDATE;
 IF p_receipt IS NULL OR p_decision NOT IN ('accept_override','reject') THEN RAISE EXCEPTION 'bad binding' USING ERRCODE='22023'; END IF;
 SELECT * INTO m FROM marker WHERE operation=p_op;
 IF FOUND THEN                                           -- exact replay: stored outcome, ZERO writes
  IF m.offer=p_offer AND m.decision=p_decision AND m.receipt=p_receipt AND m.epoch=a.epoch AND m.owner=p_owner THEN RETURN m.outcome; END IF;
  RAISE EXCEPTION 'replay does not match attested operation' USING ERRCODE='22023';
 END IF;
 IF f.state<>'offered' THEN RAISE EXCEPTION 'offer is terminal' USING ERRCODE='55000'; END IF;
 IF p_owner IS DISTINCT FROM a.owner OR f.owner<>p_owner OR f.epoch<>a.epoch THEN RAISE EXCEPTION 'owner or epoch' USING ERRCODE='42501'; END IF;
 IF p_decision='reject' THEN
  UPDATE offer SET state='declined' WHERE id=f.id;
  INSERT INTO marker VALUES(p_op,f.id,p_decision,p_receipt,a.epoch,p_owner,f.digest,'declined'); RETURN 'declined';
 END IF;
 IF f.expires<=clock_timestamp() THEN                    -- wall clock, after the lock: terminal, no mutation, offer-level attempt only
  UPDATE offer SET state='expired',attempts=attempts+1 WHERE id=f.id;
  INSERT INTO marker VALUES(p_op,f.id,p_decision,p_receipt,a.epoch,p_owner,f.digest,'expired'); RETURN 'expired';
 END IF;
 IF plan_digest(f.rule,f.candidates,f.replaced) IS DISTINCT FROM f.digest THEN   -- live set must equal the frozen set
  UPDATE offer SET state='stale',attempts=attempts+1 WHERE id=f.id;
  INSERT INTO marker VALUES(p_op,f.id,p_decision,p_receipt,a.epoch,p_owner,f.digest,'stale'); RETURN 'stale';
 END IF;
 IF f.pair_count NOT BETWEEN 1 AND 50 OR (SELECT count(*) FROM pair WHERE offer=f.id)<>f.pair_count OR pair_digest(f.id)<>f.digest
    OR (SELECT count(DISTINCT x) FROM unnest(f.served) x)<>ceil(f.pair_count/10.0)::int THEN
  RAISE EXCEPTION 'disclosure incomplete: not every bounded page was served' USING ERRCODE='55000';   -- abort: nothing burned
 END IF;
 UPDATE offer SET state='consumed',consumed_xid=pg_current_xact_id() WHERE id=f.id;
 IF f.replaced IS NOT NULL THEN
  UPDATE occurrence SET enabled=false WHERE rule=f.replaced AND enabled AND starts>clock_timestamp();
  UPDATE rule SET state='cancelled' WHERE id=f.replaced;
 END IF;
 FOR c IN SELECT x FROM unnest(f.candidates) x ORDER BY x LOOP
  UPDATE occurrence SET enabled=true WHERE rule=f.rule AND starts=c AND NOT enabled;   -- re-enable path: new generation
  IF NOT FOUND THEN INSERT INTO occurrence(rule,starts) VALUES(f.rule,c); END IF;
 END LOOP;
 IF (SELECT count(*) FROM pair WHERE offer=f.id AND new_occ IS NOT NULL)<>f.pair_count THEN
  RAISE EXCEPTION 'a disclosed pair was not bound to a real row' USING ERRCODE='55000'; END IF;
 INSERT INTO marker VALUES(p_op,f.id,p_decision,p_receipt,a.epoch,p_owner,f.digest,'accepted');
 RETURN 'accepted';
END $$;

-- Restore/activation invariant: every enabled pair needs consumed-offer + marker + digest + exact id/generation evidence.
CREATE FUNCTION violations() RETURNS TABLE(kind text,a bigint,b bigint) LANGUAGE sql STABLE AS $$
 SELECT 'unbacked_pair',x.id,y.id FROM occurrence x JOIN occurrence y ON x.id<y.id AND x.enabled AND y.enabled AND
   (x.starts=y.starts OR (x.ends IS NOT NULL AND y.ends IS NOT NULL AND tstzrange(x.starts,x.ends,'[)') && tstzrange(y.starts,y.ends,'[)')))
  WHERE NOT EXISTS (SELECT 1 FROM pair pr JOIN offer f ON f.id=pr.offer AND f.state='consumed' AND pair_digest(f.id)=f.digest
    JOIN marker m ON m.offer=f.id AND m.outcome='accepted' AND m.digest=f.digest
    WHERE (pr.new_occ,pr.new_gen,(pr.body).partner_occ,(pr.body).partner_gen) IN ((x.id,x.generation,y.id,y.generation),(y.id,y.generation,x.id,x.generation)))
 UNION ALL
 SELECT 'orphan_stamp',o.id,NULL::bigint FROM occurrence o WHERE o.override_offer IS NOT NULL AND NOT EXISTS (
  SELECT 1 FROM pair pr JOIN offer f ON f.id=pr.offer AND f.state='consumed' AND pair_digest(f.id)=f.digest
  JOIN marker m ON m.offer=f.id AND m.outcome='accepted' AND m.digest=f.digest
  WHERE f.id=o.override_offer AND pr.new_occ=o.id AND pr.new_gen=o.generation) $$;

CREATE FUNCTION fence_restore() RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=cd_proto,pg_catalog,pg_temp AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 UPDATE authority SET enabled=false,fenced=true,epoch=epoch+1;
 UPDATE occurrence SET enabled=false WHERE enabled AND starts>clock_timestamp();   -- same effect as 0020: can erase future evidence
END $$;
CREATE FUNCTION activate(p_epoch int) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=cd_proto,pg_catalog,pg_temp AS $$
DECLARE a authority;
BEGIN
 PERFORM pg_advisory_xact_lock(18890421);
 SELECT * INTO STRICT a FROM authority FOR UPDATE;
 IF NOT (a.fenced AND NOT a.enabled AND a.epoch=p_epoch) THEN RAISE EXCEPTION 'not fenced at the expected epoch' USING ERRCODE='42501'; END IF;
 IF EXISTS(SELECT 1 FROM violations()) THEN RAISE EXCEPTION 'override invariant violations block activation' USING ERRCODE='42501'; END IF;
 UPDATE authority SET enabled=true,fenced=false;
END $$;
