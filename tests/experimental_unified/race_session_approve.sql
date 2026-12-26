-- Session A: the gateway session. The REAL approval entry point beta.journal_decide_occurrence writes the whole paired batch,
-- then the session stays in its open transaction (advisory 18890421 and the proposal and offer row locks held) until the gate
-- key 7770001 is released. No trigger is disabled and no failure is injected.
\set ON_ERROR_STOP on
\pset tuples_only on
\pset format unaligned
\o :pidfile
SELECT pg_backend_pid();
\o
SET SESSION AUTHORIZATION personal_gateway;
SELECT beta.acquire() AS acquired \gset
\if :acquired
\else
DO $$ BEGIN RAISE EXCEPTION 'race approver could not acquire its owned session'; END $$;
\endif
SET lock_timeout='100s';
BEGIN;
\o :outfile
SELECT concat_ws('|',d.status,d.applied,coalesce(d.reason,'-'))
FROM beta.journal_decide_occurrence(:'op'::uuid,9001,9002,:'offer'::uuid,710001,'accept_override',810101) d;
\o
RESET SESSION AUTHORIZATION;
\o :seenfile
SELECT concat_ws('|',(SELECT count(*) FROM beta.occurrence o WHERE o.rule=:'rule'::uuid),
 (SELECT count(*) FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=:'rule'::uuid));
\o
SELECT pg_advisory_lock(7770001);
COMMIT;
