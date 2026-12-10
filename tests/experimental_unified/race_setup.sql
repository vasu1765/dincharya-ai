-- EXPERIMENTAL / NOT EXECUTED. Committed fixture of the two-session paired post-write, pre-commit contention (run_paired_race.sh).
-- Runs LAST in run_native.sh on the disposable candidate: unlike every other group it COMMITS, so two real sessions can see it.
-- Same fixtures and real entry points as run_occurrence_decisions.sql scenario H: a withheld four-member paired lunar batch,
-- the offer reserved and acknowledged through the gateway entry points, and the approval intent attested through the attestor.
\set ON_ERROR_STOP on
BEGIN;
\ir _unified_prelude.sql
SELECT t_u.mk_paired_review('pr') AS review \gset
\set tag pr
\set origin 710001
\ir _reserve.sql
\set op '00000000-0000-4c35-8000-0000000000a1'
\set req 810101
\set decision accept_override
:at
SELECT t_u.attest(:'op'::uuid,:'offer'::uuid,:'decision',:req);
:su
-- Probe: true when ANOTHER session holds the proposal row lock (FOR UPDATE NOWAIT refused with 55P03).
CREATE FUNCTION t_u.row_locked(rule_id uuid) RETURNS boolean LANGUAGE plpgsql AS $$
BEGIN
 PERFORM 1 FROM beta.proposal x WHERE x.id=rule_id FOR UPDATE NOWAIT;
 RETURN false;
EXCEPTION WHEN lock_not_available THEN RETURN true;
END $$;
COMMIT;
