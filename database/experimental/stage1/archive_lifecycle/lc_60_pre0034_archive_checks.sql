-- EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE. Archive lifecycle harness, lineage: the 0032 archive after restore.
-- Runs on the restore target of the archive dumped from the 0032-level database (0001..0032 only), read-only. Label LC-80.
-- A 0032 archive has neither the 0033 object, nor the 0034 layout, nor the validator schema; the restored copy must say so, so the
-- later upgrade steps (0033, then e0034_00..09) are real upgrades and not no-ops.
\set ON_ERROR_STOP on
\ir lc_00_assert_helpers.sql
\o /dev/null
SELECT pg_temp.lc_ok('LC-80-0032-archive-restores-with-the-pre-0034-layout-and-without-the-0033-object',
 to_regprocedure('beta.ui_decision_reminders(bigint,bigint,uuid)') IS NULL
 AND to_regclass('beta.override_offer') IS NULL AND to_regclass('beta.override_pair') IS NULL
 AND to_regnamespace('e0034_restore') IS NULL
 AND (SELECT count(*) FROM pg_attribute WHERE attrelid='beta.occurrence'::regclass AND attname IN ('generation','override_offer')
      AND NOT attisdropped)=0
 AND NOT EXISTS(SELECT FROM pg_trigger WHERE tgrelid='beta.occurrence'::regclass AND tgname='zz_override_guard')
 AND to_regclass('beta.recovery_epoch_fence') IS NOT NULL AND to_regprocedure('beta.fence_restore()') IS NOT NULL
 AND to_regprocedure('beta.check_activation_plan(uuid,jsonb)') IS NOT NULL);
\o
