-- EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE. Final comparison with EXPECTED_LABELS.txt (run from this directory).
\set ON_ERROR_STOP on
\set QUIET on
\o /dev/null
\set expected `cat EXPECTED_LABELS.txt`
SELECT rh_t.t_summary(:'expected');
