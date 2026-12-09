-- Effective grants on the migration-installed database, including inherited and PUBLIC rights.
\ir ../_prelude.sql
WITH api(signature,expected) AS (VALUES
 ('beta.journal_decide(uuid,bigint,bigint,uuid,bigint,boolean)','personal_gateway'),
 ('beta.offer_override(bigint,bigint,uuid)','personal_gateway'),
 ('beta.ui_override_disclosure(bigint,bigint,uuid)','personal_gateway'),
 ('beta.journal_replay_decision(bigint,bigint,uuid,bigint,boolean)','personal_gateway'),
 ('beta.recover_approval_intent(uuid,bigint,bigint)','personal_gateway'),
 ('beta.ui_change_revision_v2(bigint,bigint,bigint,uuid,integer,text,text,text,date,time,integer[],integer)','personal_gateway'),
 ('beta.ui_change_draft_v2(bigint,bigint,bigint,uuid,text,text,text,date,time,integer[],integer,integer)',NULL),
 ('beta.roll_forward()','personal_worker'),
 ('beta.attest_journal_intent(uuid,text,uuid,text,text,text)','personal_journal_attestor'),
 ('beta.activate_recovered_epoch(uuid,integer,text,text)','personal_operator'),
 ('beta.decide(bigint,uuid,boolean)',NULL),
 ('beta.override_guard()',NULL),
 ('beta.ui_decide(bigint,bigint,uuid,bigint,boolean)',NULL),
 ('e0034_restore.fence_with_validation(name,text,uuid,name)',NULL)
), runtime_roles(role_name) AS (VALUES('personal_gateway'),('personal_worker'),('personal_operator'),
    ('personal_journal_attestor'),('personal_observer'),('personal_backup'),
    ('personal_lunar_publisher'),('personal_lunar_reviewer'))
SELECT t_c.ok('PRV-01 effective EXECUTE is scoped to the designated roles',bool_and(
 has_function_privilege(role_name::name,signature,'EXECUTE') IS NOT DISTINCT FROM coalesce(role_name=expected,false)))
FROM api CROSS JOIN runtime_roles;

WITH runtime_roles(role_name) AS (VALUES('personal_gateway'),('personal_worker'),('personal_operator'),
    ('personal_journal_attestor'),('personal_observer'),('personal_backup'),
    ('personal_lunar_publisher'),('personal_lunar_reviewer'))
SELECT t_c.ok('PRV-02 all runtime roles lack effective direct DML on scheduling and recovery tables',bool_and(
 NOT has_table_privilege(role_name::name,rel,'INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER')
 AND NOT has_any_column_privilege(role_name::name,rel,'INSERT,UPDATE')))
FROM runtime_roles CROSS JOIN (VALUES('beta.proposal'),('beta.occurrence'),('beta.slot'),('beta.authority'),
 ('beta.journal_intent'),('beta.journal_operation'),('beta.override_offer'),('beta.override_pair'),
 ('e0034_restore.validation_run'),('e0034_restore.fence_validation')) r(rel);

SELECT t_c.ok('PRV-03 public search paths and owner identities are pinned on Stage 1 definer APIs',
 count(*)=5 AND bool_and(p.prosecdef AND p.proowner='personal_executor'::regrole
 AND p.proconfig @> ARRAY['search_path=pg_catalog, pg_temp']))
FROM pg_proc p
WHERE p.oid IN ('beta.journal_decide(uuid,bigint,bigint,uuid,bigint,boolean)'::regprocedure,
 'beta.journal_decide_override(uuid,bigint,bigint,uuid,bigint)'::regprocedure,
 'beta.journal_replay_decision(bigint,bigint,uuid,bigint,boolean)'::regprocedure,
 'beta.ui_override_disclosure(bigint,bigint,uuid)'::regprocedure,
 'e0034_restore.require_prefence_evidence()'::regprocedure);

:gw
SELECT beta.acquire() AS owns_gateway \gset
SELECT t_c.try('UPDATE beta.occurrence SET enabled=false') AS direct_dml \gset
BEGIN ISOLATION LEVEL REPEATABLE READ;
SELECT t_c.try('SELECT * FROM beta.journal_decide(gen_random_uuid(),101,102,gen_random_uuid(),100,true)') AS bad_level \gset
SELECT t_c.try('SELECT * FROM beta.journal_decide_override(gen_random_uuid(),101,102,gen_random_uuid(),100)') AS bad_override_level \gset
ROLLBACK;
:su
SELECT t_c.ok('PRV-04 actual gateway direct DML is rejected even with an owned session',
 :'owns_gateway'='t' AND :'direct_dml'='42501');
SELECT t_c.ok('PRV-05 decision surfaces reject non-READ COMMITTED transactions',
 :'bad_level'='25000' AND :'bad_override_level'='25000');
