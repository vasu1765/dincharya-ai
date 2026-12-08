-- EXPERIMENTAL STAGE 1 -- NOT EXECUTED. Lock order and deadlock-avoidance preconditions,
-- read from the INSTALLED function definitions (pg_get_functiondef / pg_proc.prosrc).
--   psql -X -v ON_ERROR_STOP=1 -d <database> -f 40_lock_order_installed_definitions.sql
--
-- These are TEXT checks on installed definitions. They establish that no inventoried writer, as
-- installed, acquires a row lock or issues DML before taking pg_advisory_xact_lock(18890421), and
-- that the inventory of occurrence writers is complete as far as static text can show. They do NOT
-- prove deadlock freedom: that needs the two-session scenarios in the README (S1-S6) and is open.

\set ON_ERROR_STOP on
\ir ../../../database/experimental/stage1/locks/helpers.sql

BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';
SELECT pg_temp.lk_gate('40_lock_order');

-- LK-ORD-01: own-lock writers are lock-first in the installed text (advisory call exists, is
-- unconditional, precedes any DML or row lock, and only beta.owned() runs before it).
DO $d$
DECLARE w record; v text;
BEGIN
 FOR w IN SELECT sig FROM pg_temp.lk_writer WHERE cls = 'own' ORDER BY sig LOOP
  v := pg_temp.lk_lock_first(pg_get_functiondef(to_regprocedure(w.sig)::oid));
  PERFORM pg_temp.lk_label('LK-ORD-01[' || w.sig || ']', v = 'OK',
   'installed text is lock-first: ' || v);
 END LOOP;
END $d$;

-- LK-ORD-02: delegated writers call their lock provider before any DML or row lock.
DO $d$
DECLARE w record; v text;
BEGIN
 FOR w IN SELECT sig, via FROM pg_temp.lk_writer WHERE cls = 'delegated' ORDER BY sig LOOP
  v := pg_temp.lk_delegate_first(pg_get_functiondef(to_regprocedure(w.sig)::oid), w.via);
  PERFORM pg_temp.lk_label('LK-ORD-02[' || w.sig || ']', v = 'OK', 'delegate ' || w.via || ': ' || v);
 END LOOP;
END $d$;

-- LK-ORD-03: lock-free (inherit) writers have no caller outside the inventory. A caller that is not
-- in the inventory would be an entry point that reaches occurrence DML without a verified lock.
DO $d$
DECLARE w record; fname text; callers text;
BEGIN
 FOR w IN SELECT sig FROM pg_temp.lk_writer WHERE cls = 'inherit' ORDER BY sig LOOP
  fname := split_part(split_part(w.sig, '(', 1), '.', 2);
  SELECT string_agg(p.oid::regprocedure::text, '; ' ORDER BY p.oid::regprocedure::text) INTO callers
  FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
  JOIN pg_language l ON l.oid = p.prolang
  WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema' AND l.lanname IN ('sql', 'plpgsql')
  AND p.oid <> to_regprocedure(w.sig)::oid
  AND pg_temp.lk_strip(p.prosrc) ~* ('\mbeta\.' || fname || '\s*\(')
  AND p.oid NOT IN (SELECT to_regprocedure(x.sig)::oid FROM pg_temp.lk_writer x WHERE to_regprocedure(x.sig) IS NOT NULL);
  PERFORM pg_temp.lk_label('LK-ORD-03[' || w.sig || ']', callers IS NULL,
   'callers outside the inventory: ' || coalesce(callers, 'none'));
 END LOOP;
END $d$;

-- LK-ORD-04: completeness. Every sql/plpgsql function that contains literal DML or TRUNCATE on
-- beta.occurrence is in the inventory. Dynamic SQL (EXECUTE) is listed separately as INFO.
SELECT pg_temp.lk_label('LK-ORD-04',
 NOT EXISTS (
  SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace JOIN pg_language l ON l.oid = p.prolang
  WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema' AND l.lanname IN ('sql', 'plpgsql')
  AND pg_temp.lk_strip(p.prosrc) ~*
   '(\minsert\s+into\s+(only\s+)?beta\.occurrence\M|\mupdate\s+(only\s+)?beta\.occurrence\M|\mdelete\s+from\s+(only\s+)?beta\.occurrence\M|\mtruncate\s+(table\s+)?(only\s+)?beta\.occurrence\M)'
  AND p.oid NOT IN (SELECT to_regprocedure(x.sig)::oid FROM pg_temp.lk_writer x WHERE to_regprocedure(x.sig) IS NOT NULL)),
 'functions with literal occurrence DML but outside the inventory: ' || coalesce((
  SELECT string_agg(p.oid::regprocedure::text, '; ' ORDER BY p.oid::regprocedure::text)
  FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace JOIN pg_language l ON l.oid = p.prolang
  WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema' AND l.lanname IN ('sql', 'plpgsql')
  AND pg_temp.lk_strip(p.prosrc) ~*
   '(\minsert\s+into\s+(only\s+)?beta\.occurrence\M|\mupdate\s+(only\s+)?beta\.occurrence\M|\mdelete\s+from\s+(only\s+)?beta\.occurrence\M|\mtruncate\s+(table\s+)?(only\s+)?beta\.occurrence\M)'
  AND p.oid NOT IN (SELECT to_regprocedure(x.sig)::oid FROM pg_temp.lk_writer x WHERE to_regprocedure(x.sig) IS NOT NULL)), 'none'));

DO $d$
DECLARE s text;
BEGIN
 SELECT string_agg(p.oid::regprocedure::text, '; ' ORDER BY p.oid::regprocedure::text) INTO s
 FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace JOIN pg_language l ON l.oid = p.prolang
 WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema' AND l.lanname IN ('sql', 'plpgsql')
 AND pg_temp.lk_strip(p.prosrc) ~* '\mexecute\M' AND pg_temp.lk_strip(p.prosrc) ~* 'occurrence';
 PERFORM pg_temp.lk_info('LK-ORD-04b', 'functions mixing EXECUTE and the word occurrence (dynamic SQL cannot be classified by text; review by hand): '
  || coalesce(s, 'none'));
END $d$;

-- LK-ORD-05: the trigger set on beta.occurrence is exactly the two known BEFORE row triggers, both enabled
-- for origin sessions. Neither takes a lock. A disabled or additional trigger is a maintenance signal.
SELECT pg_temp.lk_label('LK-ORD-05',
 (SELECT coalesce(array_agg(tgname::text ORDER BY tgname), ARRAY[]::text[]) = ARRAY['fence_generic_enable', 'snapshot_duration']::text[]
    AND coalesce(bool_and(tgenabled = 'O'), false)
  FROM pg_trigger WHERE tgrelid = 'beta.occurrence'::regclass AND NOT tgisinternal),
 'non-internal triggers on beta.occurrence are exactly {fence_generic_enable, snapshot_duration}, both ENABLE (origin); found: ' ||
 coalesce((SELECT string_agg(tgname || ':' || tgenabled, ', ' ORDER BY tgname) FROM pg_trigger
  WHERE tgrelid = 'beta.occurrence'::regclass AND NOT tgisinternal), 'none'));

-- LK-ORD-06: row order inside roll_forward. proposal rows are locked in id order, the only
-- ordering argument made for the worker loop (the advisory lock is the real serialiser).
SELECT pg_temp.lk_label('LK-ORD-06',
 pg_temp.lk_strip(pg_get_functiondef('beta.roll_forward()'::regprocedure::oid)) ~* 'order\s+by\s+r\.id\s+for\s+update\s+of\s+r',
 'installed roll_forward locks proposal rows ORDER BY r.id FOR UPDATE OF r');

-- LK-ORD-07: nobody in schema beta takes the lock key at session level (pg_advisory_lock would survive COMMIT
-- and turn the transaction-scoped design into a held lock).
SELECT pg_temp.lk_label('LK-ORD-07',
 NOT EXISTS (SELECT 1 FROM pg_proc p WHERE p.pronamespace = 'beta'::regnamespace
  AND pg_temp.lk_strip(p.prosrc) ~* 'pg_(try_)?advisory_lock(_shared)?\s*\(\s*18890421'),
 'no function in schema beta takes key 18890421 with a session-level advisory lock');

-- LK-ORD-90 / 91: evidence for the open deadlock question. INFO only; a human must classify them.
-- (a) every advisory-lock call in schema beta, grouped by call text;
DO $d$
DECLARE r record;
BEGIN
 FOR r IN SELECT m[1] AS call, count(DISTINCT p.oid) AS fns
          FROM pg_proc p, regexp_matches(pg_temp.lk_strip(p.prosrc),
           '(pg_(?:try_)?advisory_(?:xact_)?lock(?:_shared)?\s*\([^)]*\))', 'gi') m
          WHERE p.pronamespace = 'beta'::regnamespace GROUP BY 1 ORDER BY 1 LOOP
  PERFORM pg_temp.lk_info('LK-ORD-90', r.fns || ' function(s) call ' || regexp_replace(r.call, '\s+', ' ', 'g'));
 END LOOP;
END $d$;
-- (b) functions in schema beta that take row locks or write proposal/authority/occurrence/slot with NO
-- advisory call of their own and are not in the inventory. Such a function can hold a proposal row while
-- roll_forward (advisory lock held) waits for it: a candidate lock cycle the occurrence-only audit did not
-- cover. Their callers (not their text) decide whether the advisory lock is already held.
DO $d$
DECLARE r record; n integer := 0;
BEGIN
 FOR r IN SELECT p.oid::regprocedure::text AS sig FROM pg_proc p
          WHERE p.pronamespace = 'beta'::regnamespace AND p.prokind = 'f'
          AND p.oid NOT IN (SELECT to_regprocedure(x.sig)::oid FROM pg_temp.lk_writer x WHERE to_regprocedure(x.sig) IS NOT NULL)
          AND pg_temp.lk_lock_pos(p.prosrc) = 0
          AND pg_temp.lk_effect_pos(p.prosrc) <> 0
          AND pg_temp.lk_strip(p.prosrc) ~* 'beta\.(proposal|authority|occurrence|slot)\M'
          ORDER BY 1 LOOP
  n := n + 1;
  PERFORM pg_temp.lk_info('LK-ORD-91', r.sig || ' has DML or row locks, no advisory call, not inventoried: classify by hand');
 END LOOP;
 PERFORM pg_temp.lk_info('LK-ORD-91', n || ' such function(s). OPEN until each is classified (caller holds lock, or touches disjoint rows)');
END $d$;
ROLLBACK;
