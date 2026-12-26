-- EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE. Archive lifecycle harness, step: inject defective archived overlaps into a
-- CLONE of the base source (the clone is made by the driver with CREATE DATABASE ... TEMPLATE <source>; synthetic data only).
-- psql variables: variant = future | elapsed ; lbl = the unique PASS label for this seeding (passed by the driver).
--   future  seven defective overlaps on future days (each is disabled by a fence, so a fence would hide every one of them):
--           bf-unconsumed (offer never consumed)   bf-gen (partner enabling generation advanced after authorization)
--           bf-marker (no journal marker)           bf-intent (journal intent receipt does not match the offer)
--   elapsed one defective overlap in the past (an elapsed row is NOT disabled by a fence): be-unconsumed.
-- The trusted-administrator boundary of lc_05_fixture_builders.sql applies: a superuser writes these rows with the guard
-- disabled; the guard is re-enabled and verified before this file ends, and lc_fix is dropped.
\set ON_ERROR_STOP on
\ir lc_00_assert_helpers.sql
\o /dev/null
\ir lc_05_fixture_builders.sql
SELECT (:'variant'='future') AS is_future, (:'variant'='elapsed') AS is_elapsed \gset
SELECT pg_temp.lc_require(:'is_future'::boolean OR :'is_elapsed'::boolean,'variant must be future or elapsed');
ALTER TABLE beta.occurrence DISABLE TRIGGER zz_override_guard;
\if :is_future
 SELECT lc_fix.mk_chain('bf-unconsumed',50,'10:00','10:30',60,'unconsumed',7740001);
 SELECT lc_fix.mk_chain('bf-gen',52,'10:00','10:30',60,'gen',7740011);
 SELECT lc_fix.mk_chain('bf-marker',54,'10:00','10:30',60,'marker',7740021);
 SELECT lc_fix.mk_chain('bf-intent',56,'10:00','10:30',60,'intent',7740031);
 SELECT lc_fix.mk_chain('bf-no-grant',58,'10:00','10:30',60,'no_grant',7740041);
 SELECT lc_fix.mk_chain('bf-bad-stamp',60,'10:00','10:30',60,'stamp_mismatch',7740051);
 SELECT lc_fix.mk_chain('bf-bad-digest',62,'10:00','10:30',60,'digest_mismatch',7740061);
\else
 SELECT lc_fix.mk_chain('be-unconsumed',-50,'10:00','10:30',60,'unconsumed',7750001);
\endif
ALTER TABLE beta.occurrence ENABLE TRIGGER zz_override_guard;
DROP SCHEMA lc_fix CASCADE;
SELECT pg_temp.lc_ok(:'lbl',
 (SELECT tgenabled FROM pg_trigger WHERE tgrelid='beta.occurrence'::regclass AND tgname='zz_override_guard')='O'
 AND to_regnamespace('lc_fix') IS NULL
 AND (SELECT count(*) FROM beta.proposal WHERE title LIKE 'LC new b%')=CASE WHEN :'is_future'::boolean THEN 7 ELSE 1 END);
\o
