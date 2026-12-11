-- EXPERIMENTAL STAGE 1 -- NOT EXECUTED. Verification helpers only.
--
-- Everything here lives in pg_temp (session-local). Nothing persistent is created
-- in the database under test, and nothing here writes to any beta.* table.
-- Include with:  \ir <relative path>/database/experimental/stage1/locks/helpers.sql
-- (outside any transaction: temp objects must survive the test's own BEGIN/ROLLBACK).
-- Requires PostgreSQL >= 15 (regexp_instr) and a superuser session.

\set ON_ERROR_STOP on

-- PASS/FAIL label. Raises on anything other than ok IS TRUE (NULL fails).
CREATE OR REPLACE FUNCTION pg_temp.lk_label(id text, ok boolean, detail text DEFAULT '') RETURNS void
LANGUAGE plpgsql AS $f$
BEGIN
 IF ok IS TRUE THEN RAISE NOTICE 'PASS %: %', id, detail;
 ELSE RAISE EXCEPTION 'FAIL %: %', id, detail; END IF;
END $f$;

-- Informational line. Never a pass criterion.
CREATE OR REPLACE FUNCTION pg_temp.lk_info(id text, detail text) RETURNS void
LANGUAGE plpgsql AS $f$
BEGIN RAISE NOTICE 'INFO %: %', id, detail; END $f$;

-- Remove SQL comments so a lock call that exists only in a comment does not count.
-- Limitation: a '--' inside a string literal truncates the rest of that line.
CREATE OR REPLACE FUNCTION pg_temp.lk_strip(src text) RETURNS text LANGUAGE sql AS $f$
 SELECT regexp_replace(regexp_replace(src, '/\*.*?\*/', '', 'g'), '--[^\n]*', '', 'g')
$f$;

-- 1-based position of the advisory call in the comment-stripped text; 0 when absent.
CREATE OR REPLACE FUNCTION pg_temp.lk_lock_pos(def text) RETURNS integer LANGUAGE sql AS $f$
 SELECT regexp_instr(pg_temp.lk_strip(def), 'pg_advisory_xact_lock\s*\(\s*18890421\s*\)', 1, 1, 0, 'i')
$f$;

-- Position of the first row lock, DML or table lock; 0 when none.
CREATE OR REPLACE FUNCTION pg_temp.lk_effect_pos(def text) RETURNS integer LANGUAGE sql AS $f$
 SELECT regexp_instr(pg_temp.lk_strip(def),
  '(\mfor\s+(update|share|no\s+key\s+update|key\s+share)\M|\minsert\s+into\M|\mupdate\s+(only\s+)?[a-z_]+\.|\mdelete\s+from\M|\mlock\s+table\M)',
  1, 1, 0, 'i')
$f$;

-- Unclosed IF or LOOP constructs before a position (>0 means the position is conditional or looped).
CREATE OR REPLACE FUNCTION pg_temp.lk_open_blocks_before(def text, pos integer) RETURNS integer LANGUAGE sql AS $f$
 WITH s AS (SELECT substr(pg_temp.lk_strip(def), 1, greatest(pos - 1, 0)) AS t)
 SELECT ((SELECT count(*) FROM regexp_matches(t, '\mif\M', 'gi'))
       - 2 * (SELECT count(*) FROM regexp_matches(t, '\mend\s+if\M', 'gi'))
       + (SELECT count(*) FROM regexp_matches(t, '\mloop\M', 'gi'))
       - 2 * (SELECT count(*) FROM regexp_matches(t, '\mend\s+loop\M', 'gi')))::integer
 FROM s
$f$;

-- Calls to beta.* functions between the start of the body and the advisory call,
-- other than beta.owned(), which only reads pg_locks and takes no row lock.
CREATE OR REPLACE FUNCTION pg_temp.lk_prelock_foreign_calls(def text) RETURNS integer LANGUAGE sql AS $f$
 WITH s AS (SELECT pg_temp.lk_strip(def) AS t),
 b AS (SELECT t, regexp_instr(t, '\$[a-z_]*\$', 1, 1, 1, 'i') AS body_start FROM s),
 p AS (SELECT substr(t, body_start, greatest(pg_temp.lk_lock_pos(def) - body_start, 0)) AS pre FROM b)
 SELECT count(*)::integer FROM p, regexp_matches(p.pre, '\mbeta\.[a-z_0-9]+\s*\(', 'gi') m
 WHERE m[1] !~* '^beta\.owned\s*\('
$f$;

-- 'OK' or the reason the definition is not lock-first.
CREATE OR REPLACE FUNCTION pg_temp.lk_lock_first(def text) RETURNS text LANGUAGE sql AS $f$
 SELECT CASE
  WHEN pg_temp.lk_lock_pos(def) = 0 THEN 'pg_advisory_xact_lock(18890421) is absent'
  WHEN pg_temp.lk_effect_pos(def) <> 0 AND pg_temp.lk_effect_pos(def) < pg_temp.lk_lock_pos(def)
   THEN 'a DML statement or row lock precedes the advisory lock'
  WHEN pg_temp.lk_open_blocks_before(def, pg_temp.lk_lock_pos(def)) <> 0
   THEN 'the advisory lock is inside a conditional or loop'
  WHEN pg_temp.lk_prelock_foreign_calls(def) <> 0
   THEN 'a beta.* function other than beta.owned() is called before the advisory lock'
  ELSE 'OK' END
$f$;

-- For a writer that delegates its lock to a callee: the callee call must exist and come
-- before any DML or row lock, unconditionally.
CREATE OR REPLACE FUNCTION pg_temp.lk_delegate_first(def text, callee text) RETURNS text LANGUAGE sql AS $f$
 SELECT CASE
  WHEN regexp_instr(pg_temp.lk_strip(def), '\m' || replace(callee, '.', '\.') || '\s*\(', 1, 1, 0, 'i') = 0
   THEN 'delegate call ' || callee || ' is absent'
  WHEN pg_temp.lk_effect_pos(def) <> 0 AND pg_temp.lk_effect_pos(def) <
       regexp_instr(pg_temp.lk_strip(def), '\m' || replace(callee, '.', '\.') || '\s*\(', 1, 1, 0, 'i')
   THEN 'a DML statement or row lock precedes the delegate call'
  WHEN pg_temp.lk_open_blocks_before(def,
       regexp_instr(pg_temp.lk_strip(def), '\m' || replace(callee, '.', '\.') || '\s*\(', 1, 1, 0, 'i')) <> 0
   THEN 'the delegate call is inside a conditional or loop'
  ELSE 'OK' END
$f$;

-- Writer inventory, derived from docs/M2_STAGE1_WRITER_LOCK_AUDIT*.md and database/personal/0001..0033.
--  cls own       : takes pg_advisory_xact_lock(18890421) itself, before any DML or row lock.
--  cls delegated : takes it only through `via`, which must itself be an own-class function.
--  cls inherit   : takes no lock; safe only if no non-owner role can call it and every caller
--                  is itself in this table.
--  expect_exec   : the complete set of non-superuser roles (outside the owner and its members)
--                  that may EXECUTE the function. These are EXPECTATIONS taken from source
--                  grants; a mismatch is a FAIL that a human must reconcile, not an auto-update.
--  expect_secdef : NULL = not asserted.
DROP TABLE IF EXISTS pg_temp.lk_writer;
CREATE TEMP TABLE lk_writer(
 sig text PRIMARY KEY,
 cls text NOT NULL CHECK (cls IN ('own', 'delegated', 'inherit')),
 via text,
 expect_secdef boolean,
 expect_exec name[] NOT NULL,
 note text NOT NULL DEFAULT ''
);
INSERT INTO lk_writer(sig, cls, via, expect_secdef, expect_exec, note) VALUES
 ('beta.roll_forward()', 'own', NULL, true, ARRAY['personal_worker']::name[], 'worker projection; 0012:311'),
 ('beta.apply_change(bigint,uuid)', 'own', NULL, true, ARRAY[]::name[], 'only via ui_decide; 0001:134'),
 ('beta.ui_decide(bigint,bigint,uuid,bigint,boolean)', 'own', NULL, true, ARRAY[]::name[], 'gateway EXECUTE revoked 0019:74; 0012:248'),
 ('beta.journal_decide(uuid,bigint,bigint,uuid,bigint,boolean)', 'own', NULL, true, ARRAY['personal_gateway']::name[], '0019:132'),
 ('beta.journal_replay_decision(bigint,bigint,uuid,bigint,boolean)', 'own', NULL, true, ARRAY['personal_gateway']::name[], '0025:14'),
 ('beta.withdraw_lunar_unbound(text)', 'own', NULL, true, ARRAY[]::name[], 'renamed 0019:70; publisher EXECUTE revoked'),
 ('beta.fence_restore()', 'own', NULL, false, ARRAY[]::name[], 'invoker; operator/superuser only; 0020:28'),
 ('beta.require_journal_intent(uuid,text,jsonb)', 'own', NULL, false, ARRAY[]::name[], 'lock provider; 0032:44'),
 ('beta.attest_journal_intent(uuid,text,uuid,text,text,text)', 'own', NULL, true, ARRAY['personal_journal_attestor']::name[], 'same lock domain, not an occurrence writer; 0019:31'),
 ('beta.ui_decide_v2(bigint,bigint,uuid,bigint,boolean)', 'delegated', 'beta.ui_decide', true, ARRAY[]::name[], 'wrapper; 0011:233; gateway revoked 0019:75'),
 ('beta.journal_withdraw_lunar(uuid,text,text)', 'delegated', 'beta.require_journal_intent', true, ARRAY['personal_lunar_publisher']::name[], '0019:103'),
 ('beta.decide(bigint,uuid,boolean)', 'inherit', NULL, true, ARRAY[]::name[], 'no lock of its own; 0001:98'),
 ('beta.project(beta.proposal)', 'inherit', NULL, NULL, ARRAY[]::name[], '0012:238'),
 ('beta.project_candidates(beta.proposal,boolean)', 'inherit', NULL, NULL, ARRAY[]::name[], '0011:150'),
 ('beta.materialize_candidate(beta.proposal,timestamptz,boolean)', 'inherit', NULL, NULL, ARRAY[]::name[], '0011:130 INSERT occurrence'),
 ('beta.project_lunar(beta.proposal)', 'inherit', NULL, NULL, ARRAY[]::name[], '0011:241'),
 ('beta.project_lunar_members(beta.proposal,boolean)', 'inherit', NULL, NULL, ARRAY[]::name[], '0015:153'),
 ('beta.project_generic_lunar(beta.proposal,boolean)', 'inherit', NULL, NULL, ARRAY[]::name[], 'wrapper 0017:128 UPDATE occurrence'),
 ('beta.project_generic_lunar_scope_base(beta.proposal,boolean)', 'inherit', NULL, NULL, ARRAY[]::name[], 'renamed base 0017:126');

-- Gate. Every test file calls this FIRST. It reads pg_get_functiondef of every own-class
-- writer from the INSTALLED catalogue and raises unless the advisory call is present and first.
-- A database where scripts/daily-feedback-compat.sql was applied fails here.
CREATE OR REPLACE FUNCTION pg_temp.lk_gate(who text) RETURNS void LANGUAGE plpgsql AS $f$
DECLARE w record; fn regprocedure; def text; verdict text;
BEGIN
 FOR w IN SELECT sig FROM pg_temp.lk_writer WHERE cls = 'own' ORDER BY sig LOOP
  fn := to_regprocedure(w.sig);
  IF fn IS NULL THEN
   RAISE EXCEPTION 'FAIL LK-GATE (%): installed function % is missing', who, w.sig;
  END IF;
  def := pg_get_functiondef(fn::oid);
  verdict := pg_temp.lk_lock_first(def);
  IF verdict <> 'OK' THEN
   RAISE EXCEPTION 'FAIL LK-GATE (%): installed definition of %: %. This database is NOT an authoritative target (compatibility-modified or otherwise altered).', who, w.sig, verdict;
  END IF;
 END LOOP;
 RAISE NOTICE 'PASS LK-GATE (%): installed definitions of all own-lock writers carry pg_advisory_xact_lock(18890421) before any DML or row lock', who;
END $f$;
