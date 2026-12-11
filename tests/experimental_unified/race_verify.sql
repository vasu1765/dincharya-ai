-- Final verification after A committed and B finished. Variables: rule astatus bstatus aout bout seen deadlocks0.
\set ON_ERROR_STOP on
\pset tuples_only on
\pset format unaligned
SELECT t_lr.chk('UD-race-first-session-commits-the-complete-paired-batch',
 :astatus=0 AND :'aout'='approved|4|-'
 AND (SELECT count(*) FROM beta.occurrence o WHERE o.rule=:'rule'::uuid AND o.enabled)=4
 AND (SELECT count(*) FROM beta.occurrence_decision d WHERE d.decision='approved')=1
 AND (SELECT count(*) FROM beta.occurrence_decision_row)=4
 AND (SELECT outcome FROM beta.journal_operation WHERE operation='00000000-0000-4c35-8000-0000000000a1')='approved');
SELECT t_lr.chk('UD-race-second-session-completes-after-the-first-commit',
 :bstatus=0 AND :'bout'='rolled-forward');
SELECT t_lr.chk('UD-race-second-session-leaves-the-committed-batch-unchanged',
 (SELECT count(*) FROM beta.occurrence o WHERE o.rule=:'rule'::uuid)=split_part(:'seen','|',1)::bigint
 AND (SELECT count(*) FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=:'rule'::uuid)
     =split_part(:'seen','|',2)::bigint
 AND (SELECT count(*) FROM beta.occurrence o WHERE o.rule=:'rule'::uuid AND o.enabled)=4
 AND (SELECT count(*) FROM beta.occurrence_decision)=1);
SELECT t_lr.chk('UD-race-ran-with-no-deadlock-and-no-injected-failure',
 (SELECT deadlocks FROM pg_stat_database WHERE datname=current_database())=:deadlocks0
 AND NOT EXISTS(SELECT 1 FROM pg_trigger t WHERE NOT t.tgisinternal AND t.tgenabled='D')
 AND NOT EXISTS(SELECT 1 FROM pg_trigger t JOIN pg_proc p ON p.oid=t.tgfoid
                WHERE NOT t.tgisinternal AND p.pronamespace IN ('t_u'::regnamespace,'t_lr'::regnamespace)));
