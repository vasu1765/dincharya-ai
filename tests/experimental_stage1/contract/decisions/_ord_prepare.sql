-- Include: preview + ORDINARY approval binding (no offer). In: :req :day_off :'tod' :dur :msg :acc ('true'|'false').
-- Out: :np :tk :bind
\ir ../_draft.sql
:gw
SELECT b::text AS bind FROM (SELECT beta.journal_approval_binding(101,102,:'np',:msg,:acc::boolean) b) q \gset
:su
