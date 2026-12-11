-- PROTOTYPE / UNEXECUTED test helpers (synthetic data only). Loaded once by run_prototype.sh after schema.sql.
\set ON_ERROR_STOP on
SET search_path=cd_proto,pg_catalog;
CREATE FUNCTION t_assert(label text,ok boolean) RETURNS void LANGUAGE plpgsql AS $$
BEGIN RAISE NOTICE '% %',CASE WHEN ok IS TRUE THEN 'PASS' ELSE 'FAIL' END,label; END $$;
CREATE FUNCTION t_expect(label text,stmt text,want text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN EXECUTE stmt; RAISE NOTICE 'SQLSTATE % none %',label,want; PERFORM t_assert(label,false);
EXCEPTION WHEN OTHERS THEN RAISE NOTICE 'SQLSTATE % % %',label,SQLSTATE,want; PERFORM t_assert(label,SQLSTATE=want); END $$;
CREATE FUNCTION t_expect_ok(label text,stmt text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN EXECUTE stmt; PERFORM t_assert(label,true);
EXCEPTION WHEN OTHERS THEN PERFORM t_assert(label,false); END $$;
CREATE FUNCTION t_expect_msg(label text,stmt text,want text,msg_like text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN EXECUTE stmt; RAISE NOTICE 'SQLSTATE % none %',label,want; PERFORM t_assert(label,false);
EXCEPTION WHEN OTHERS THEN RAISE NOTICE 'SQLSTATE % % %',label,SQLSTATE,want; PERFORM t_assert(label,SQLSTATE=want AND SQLERRM LIKE msg_like); END $$;
-- Readiness barrier for T04: session A records that B was seen queued on the scheduling lock BEFORE A commits.
CREATE TABLE t_barrier(k text PRIMARY KEY, waiter_pid int NOT NULL);
CREATE FUNCTION t_rid(label text) RETURNS uuid LANGUAGE sql IMMUTABLE AS $$ SELECT md5(label)::uuid $$;
CREATE FUNCTION t_ts(h int,m int DEFAULT 0) RETURNS timestamptz LANGUAGE sql IMMUTABLE AS
$$ SELECT timestamptz '2031-03-01 00:00+00'+h*interval '1 hour'+m*interval '1 minute' $$;
CREATE FUNCTION t_rule(label text,dur int,offs int[] DEFAULT ARRAY[15]) RETURNS void LANGUAGE sql AS
$$ INSERT INTO rule(id,label,duration_minutes,offsets) VALUES(t_rid(label),label,dur,offs) $$;
CREATE FUNCTION t_ins(label text,ts timestamptz) RETURNS text LANGUAGE sql AS
$$ SELECT format('INSERT INTO occurrence(rule,starts) VALUES(%L,%L)',t_rid(label),ts) $$;
CREATE FUNCTION t_reset() RETURNS void LANGUAGE plpgsql AS $$
BEGIN
 ALTER TABLE occurrence ENABLE TRIGGER occ_before;
 TRUNCATE marker,pair,offer,occurrence,rule,authority RESTART IDENTITY CASCADE;
 INSERT INTO authority VALUES(1,1,true,false);
END $$;
CREATE FUNCTION t_serve(p_offer uuid) RETURNS void LANGUAGE plpgsql AS $$
DECLARE n int; i int;
BEGIN SELECT pair_count INTO n FROM offer WHERE id=p_offer;
 FOR i IN 1..ceil(n/10.0)::int LOOP PERFORM count(*) FROM details(1,p_offer,i); END LOOP; END $$;
-- Whole happy path in one transaction: offer, serve every page, consume. Returns the outcome.
CREATE FUNCTION t_override(p_rule uuid,p_cands timestamptz[],p_replaced uuid DEFAULT NULL) RETURNS text LANGUAGE plpgsql AS $$
DECLARE f uuid;
BEGIN f:=make_offer(1,p_rule,p_cands,p_replaced); PERFORM t_serve(f);
 RETURN consume('op-'||gen_random_uuid(),1,f,'accept_override','rcpt-'||f); END $$;
