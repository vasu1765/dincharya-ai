-- In: op and the reserved offer. Out: status via the standard journal route.
\ir ../experimental_stage1/contract/_attest.sql
:gw
SELECT status FROM beta.journal_decide(:'op',9001,9002,:'proposal',:msg,true) \gset
:su
