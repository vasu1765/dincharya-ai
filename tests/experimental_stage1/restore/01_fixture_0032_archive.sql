-- EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE. Synthetic archive builders.
-- An "archive" is a scratch schema that models ONLY the tables the validator reads, loaded without constraints (as pg_restore
-- loads data before post-data) and then given its post-data indexes by rh_t.post_data(). No real migration is applied and no
-- personal object is named. The 0033 and 0034 steps below are FIXTURE stand-ins: the real 0034 migration does not exist yet.
\set ON_ERROR_STOP on
\set QUIET on
\o /dev/null

CREATE FUNCTION rh_t.rid(n integer) RETURNS uuid LANGUAGE sql IMMUTABLE AS $$
 SELECT ('00000000-0000-0000-0000-'||lpad(n::text,12,'0'))::uuid $$;
CREATE FUNCTION rh_t.t_past() RETURNS timestamptz LANGUAGE sql STABLE AS $$ SELECT date_trunc('hour',now())-interval '40 days' $$;
CREATE FUNCTION rh_t.t_future() RETURNS timestamptz LANGUAGE sql STABLE AS $$ SELECT date_trunc('hour',now())+interval '40 days' $$;
CREATE FUNCTION rh_t.fcol(arch name,rel name,col name) RETURNS boolean LANGUAGE sql STABLE AS $$
 SELECT EXISTS(SELECT FROM pg_attribute WHERE attrelid=to_regclass(format('%I.%I',arch,rel)) AND attname=col AND attnum>0
  AND NOT attisdropped) $$;
CREATE FUNCTION rh_t.pin(n text) RETURNS text LANGUAGE sql STABLE AS $$ SELECT value FROM rh_t.pins WHERE name=n $$;

-- A 0032-shaped archive: authority, fence table, occurrence, journal tables, a migration ledger and a copy of the fence logic
-- of 0020:28-41 (epoch renewal, future enabled rows disabled). Not the original function.
CREATE FUNCTION rh_t.new_archive(arch name) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
 EXECUTE format($f$
 CREATE SCHEMA %1$I;
 CREATE TABLE %1$I.authority(singleton boolean PRIMARY KEY CHECK(singleton),enabled boolean NOT NULL,epoch uuid NOT NULL);
 INSERT INTO %1$I.authority VALUES(true,true,gen_random_uuid());
 CREATE TABLE %1$I.recovery_epoch_fence(epoch uuid PRIMARY KEY,prior_epoch uuid NOT NULL UNIQUE,
  fenced_at timestamptz NOT NULL DEFAULT clock_timestamp());
 CREATE TABLE %1$I.occurrence(id bigint PRIMARY KEY,rule uuid NOT NULL,starts timestamptz NOT NULL,duration_minutes integer,
  ends timestamptz,enabled boolean NOT NULL);
 CREATE TABLE %1$I.journal_intent(operation uuid PRIMARY KEY,event text NOT NULL,epoch uuid NOT NULL,binding_text text NOT NULL);
 CREATE TABLE %1$I.journal_operation(operation uuid PRIMARY KEY,outcome text NOT NULL);
 CREATE TABLE %1$I.migration_ledger(seq integer PRIMARY KEY,version text NOT NULL UNIQUE,checksum text NOT NULL,
  applied_at timestamptz NOT NULL DEFAULT clock_timestamp());
 INSERT INTO %1$I.migration_ledger(seq,version,checksum) VALUES(1,'0032',%2$L);
 CREATE FUNCTION %1$I.fence_restore() RETURNS void LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $b$
 DECLARE prior uuid; renewed uuid:=gen_random_uuid();
 BEGIN
  PERFORM pg_advisory_xact_lock(18890421);
  SELECT epoch INTO STRICT prior FROM %1$I.authority FOR UPDATE;
  INSERT INTO %1$I.recovery_epoch_fence(epoch,prior_epoch) VALUES(renewed,prior);
  UPDATE %1$I.authority SET enabled=false,epoch=renewed;
  UPDATE %1$I.occurrence SET enabled=false WHERE enabled AND starts>clock_timestamp();
 END $b$;
 REVOKE ALL ON FUNCTION %1$I.fence_restore() FROM PUBLIC;
 $f$,arch,rh_t.pin('mig0032_file'));
END $$;

CREATE FUNCTION rh_t.ledger_tip(arch name) RETURNS text LANGUAGE plpgsql AS $$
DECLARE v text;
BEGIN EXECUTE format('SELECT version FROM %I.migration_ledger ORDER BY seq DESC LIMIT 1',arch) INTO v; RETURN v; END $$;

-- Fixture 0033: refused unless the ledger tip is exactly 0032 (55000).
CREATE FUNCTION rh_t.apply_0033(arch name) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
 IF rh_t.ledger_tip(arch) IS DISTINCT FROM '0032' THEN
  RAISE EXCEPTION '0033 requires ledger tip 0032, found %',rh_t.ledger_tip(arch) USING ERRCODE='55000'; END IF;
 EXECUTE format($f$
 CREATE FUNCTION %1$I.ui_decision_reminders_stub() RETURNS boolean LANGUAGE sql AS $b$ SELECT true $b$;
 INSERT INTO %1$I.migration_ledger(seq,version,checksum) VALUES(2,'0033',%2$L);
 $f$,arch,rh_t.pin('mig0033_file'));
END $$;

-- Fixture 0034 (stand-in for the future experimental migration): generation + stamp columns, offer and pair tables, SELECT for
-- the backup stand-in. Refused unless the ledger tip is exactly 0033 (55000), so 0032 -> 0034 is impossible.
CREATE FUNCTION rh_t.apply_0034(arch name) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
 IF rh_t.ledger_tip(arch) IS DISTINCT FROM '0033' THEN
  RAISE EXCEPTION '0034 requires ledger tip 0033, found %',rh_t.ledger_tip(arch) USING ERRCODE='55000'; END IF;
 EXECUTE format($f$
 ALTER TABLE %1$I.occurrence ADD COLUMN generation integer NOT NULL DEFAULT 1, ADD COLUMN override_offer uuid;
 CREATE TABLE %1$I.override_offer(id uuid PRIMARY KEY,epoch uuid NOT NULL,
  state text NOT NULL CHECK(state IN ('offered','consumed','stale','expired','declined')),digest text,operation uuid);
 CREATE TABLE %1$I.override_pair(offer uuid NOT NULL,ord integer NOT NULL,new_rule uuid NOT NULL,new_starts timestamptz NOT NULL,
  new_occurrence bigint,new_generation integer,partner_occurrence bigint NOT NULL,partner_generation integer NOT NULL,
  partner_starts timestamptz NOT NULL,partner_ends timestamptz,PRIMARY KEY(offer,ord));
 INSERT INTO %1$I.migration_ledger(seq,version,checksum) VALUES(3,'0034',%2$L);
 $f$,arch,repeat('e',64));
 PERFORM e0034_restore.grant_backup_read('rh_backup',ARRAY[arch]::name[]);
END $$;

CREATE FUNCTION rh_t.mk0034(arch name) RETURNS void LANGUAGE plpgsql AS $$
BEGIN PERFORM rh_t.new_archive(arch); PERFORM rh_t.apply_0033(arch); PERFORM rh_t.apply_0034(arch); END $$;

-- Post-data of a restore: the narrowed (0034) or plain (0032) native constraints. Unstamped overlaps cannot survive this step.
CREATE FUNCTION rh_t.post_data(arch name) RETURNS void LANGUAGE plpgsql AS $$
DECLARE pred text:=CASE WHEN rh_t.fcol(arch,'occurrence','override_offer') THEN ' AND override_offer IS NULL' ELSE '' END;
BEGIN
 EXECUTE format('CREATE UNIQUE INDEX beta_active_start ON %I.occurrence(starts) WHERE enabled%s',arch,pred);
 EXECUTE format('ALTER TABLE %I.occurrence ADD CONSTRAINT beta_active_duration EXCLUDE USING gist '
  '(tstzrange(starts,ends,''[)'') WITH &&) WHERE (enabled AND ends IS NOT NULL%s)',arch,pred);
END $$;

-- Load one occurrence row exactly as an archive would carry it.
CREATE FUNCTION rh_t.occ(arch name,id_arg bigint,rule_arg uuid,starts_arg timestamptz,mins integer,
 enabled_arg boolean DEFAULT true,gen integer DEFAULT 1,stamp uuid DEFAULT NULL) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
 EXECUTE format('INSERT INTO %I.occurrence(id,rule,starts,duration_minutes,ends,enabled) VALUES($1,$2,$3,$4,$5,$6)',arch)
  USING id_arg,rule_arg,starts_arg,mins,CASE WHEN mins IS NULL THEN NULL ELSE starts_arg+mins*interval '1 minute' END,enabled_arg;
 IF rh_t.fcol(arch,'occurrence','generation') THEN
  EXECUTE format('UPDATE %I.occurrence SET generation=$1,override_offer=$2 WHERE id=$3',arch) USING gen,stamp,id_arg;
 END IF;
END $$;

-- Archive one authorization for the pair (partner, new): offer, pair row, stamp, journal intent and marker.
-- fault: NULL valid | gen (pair records a wrong partner generation) | unconsumed | digest | wrongstamp | no_intent |
--        intent_digest | no_marker | marker_declined
CREATE FUNCTION rh_t.grant_overlap(arch name,partner_id bigint,new_id bigint,fault text DEFAULT NULL) RETURNS uuid
LANGUAGE plpgsql AS $$
DECLARE ep uuid; f uuid:=gen_random_uuid(); op uuid:=gen_random_uuid(); dg text; p record; n record;
BEGIN
 EXECUTE format('SELECT epoch FROM %I.authority',arch) INTO ep;
 EXECUTE format('SELECT id,rule,starts,ends,generation FROM %I.occurrence WHERE id=$1',arch) INTO p USING partner_id;
 EXECUTE format('SELECT id,rule,starts,ends,generation FROM %I.occurrence WHERE id=$1',arch) INTO n USING new_id;
 EXECUTE format('INSERT INTO %I.override_pair VALUES($1,1,$2,$3,$4,$5,$6,$7,$8,$9)',arch)
  USING f,n.rule,n.starts,n.id,n.generation,p.id,p.generation+CASE WHEN fault='gen' THEN 1 ELSE 0 END,p.starts,p.ends;
 dg:=CASE WHEN fault='digest' THEN repeat('0',64) ELSE e0034_restore.pair_set_digest(arch,f) END;
 EXECUTE format('INSERT INTO %I.override_offer VALUES($1,$2,$3,$4,$5)',arch)
  USING f,ep,CASE WHEN fault='unconsumed' THEN 'offered' ELSE 'consumed' END,dg,op;
 EXECUTE format('UPDATE %I.occurrence SET override_offer=$1 WHERE id=$2',arch)
  USING CASE WHEN fault='wrongstamp' THEN gen_random_uuid() ELSE f END,new_id;
 IF fault IS DISTINCT FROM 'no_intent' THEN
  EXECUTE format('INSERT INTO %I.journal_intent VALUES($1,''approval_consumption'',$2,$3)',arch)
   USING op,ep,jsonb_build_object('object',jsonb_build_object('proposal_id',gen_random_uuid(),'revision',1,
     'decision','accept_override','offer_id',f,
     'digest_sha256',CASE WHEN fault='intent_digest' THEN repeat('1',64) ELSE dg END,'digest_version','override-v2'),
     'evidence','{}'::jsonb)::text;
 END IF;
 IF fault IS DISTINCT FROM 'no_marker' THEN
  EXECUTE format('INSERT INTO %I.journal_operation VALUES($1,$2)',arch)
   USING op,CASE WHEN fault='marker_declined' THEN 'declined' ELSE 'accept_override' END;
 END IF;
 RETURN f;
END $$;

CREATE FUNCTION rh_t.overlap_count(arch name) RETURNS integer LANGUAGE plpgsql AS $$
DECLARE n integer;
BEGIN
 EXECUTE format($q$SELECT count(*) FROM %1$I.occurrence x JOIN %1$I.occurrence y ON x.id<y.id AND x.enabled AND y.enabled
  AND (x.starts=y.starts OR (x.ends IS NOT NULL AND y.ends IS NOT NULL
       AND tstzrange(x.starts,x.ends,'[)') && tstzrange(y.starts,y.ends,'[)')))$q$,arch) INTO n;
 RETURN n;
END $$;

CREATE FUNCTION rh_t.vcount(arch name,kind_arg text DEFAULT NULL,reason_arg text DEFAULT NULL) RETURNS integer
LANGUAGE sql VOLATILE AS $$
 SELECT count(*)::integer FROM e0034_restore.violations(arch) v
  WHERE (kind_arg IS NULL OR v.kind=kind_arg) AND (reason_arg IS NULL OR v.reason=reason_arg) $$;

-- Models check_activation_plan (replaced) followed by activate_recovered_epoch: the guard runs first, then the enable.
CREATE FUNCTION rh_t.activate(arch name) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
 PERFORM e0034_restore.activation_guard(arch);
 EXECUTE format('UPDATE %I.authority SET enabled=true',arch);
END $$;
