-- EXPERIMENTAL STAGE 1 CONTRACT -- NOT EXECUTED. journal_force_sync coverage (0026:97-110). Every table this sequence adds, and the
-- restore validator's evidence table, must carry the journal_sync statement trigger, enabled, firing beta.journal_force_sync().
\ir ../_prelude.sql
DO $$
DECLARE t text; n integer:=0;
BEGIN
 FOREACH t IN ARRAY ARRAY['beta.override_offer','beta.override_pair','beta.override_retry','beta.override_inspection','beta.override_disclosure_delivery',
   'e0034_restore.validation_run','e0034_restore.fence_validation'] LOOP
  n:=n+1;
  PERFORM t_c.must(EXISTS(SELECT FROM pg_trigger g WHERE g.tgrelid=t::regclass AND g.tgname='journal_sync' AND g.tgenabled='O'
     AND g.tgfoid='beta.journal_force_sync()'::regprocedure AND NOT g.tgisinternal
     AND (g.tgtype & 1)=0),'journal_sync on '||t);   -- bit 0 of tgtype = FOR EACH ROW; statement-level means 0
 END LOOP;
 RAISE NOTICE 'PASS JS-01 journal_sync (statement-level, enabled) is attached to all % new tables',n;
END $$;
-- the 0026 set is intact
SELECT t_c.ok('JS-02 the historical journal_sync set (0026) is intact',
 (SELECT count(*) FROM pg_trigger g WHERE g.tgname='journal_sync' AND g.tgrelid IN(
   'beta.authority'::regclass,'beta.journal_intent'::regclass,'beta.journal_operation'::regclass,'beta.slot'::regclass,'beta.ui_call'::regclass))=5);
-- behaviour: a write to a new table forces synchronous_commit on, even when the session turned it off
BEGIN;
SET LOCAL synchronous_commit=off;
SELECT current_setting('synchronous_commit') AS before_sync \gset
SELECT t_c.eq('JS-03 control: session value is off before the write',:'before_sync','off');
INSERT INTO beta.override_inspection(offer,page) SELECT id,1 FROM beta.override_offer LIMIT 1;
SELECT current_setting('synchronous_commit') AS after_sync \gset
SELECT t_c.eq('JS-04 writing override_inspection forces synchronous_commit on for the transaction',:'after_sync','on');
ROLLBACK;
-- coverage of tables that THIS sequence did not attach (documented gaps, asserted so a change is noticed)
SELECT t_c.ok('JS-05 documented non-coverage: beta.proposal and beta.occurrence carry no journal_sync (their commit durability is the decision transaction itself, via the marker row in journal_operation which IS covered)',
 NOT EXISTS(SELECT FROM pg_trigger g WHERE g.tgname='journal_sync' AND g.tgrelid IN('beta.proposal'::regclass,'beta.occurrence'::regclass)));
