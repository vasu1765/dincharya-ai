\set ON_ERROR_STOP on
\pset tuples_only on
\pset format unaligned
\o :pidfile
SELECT pg_backend_pid();
\o
SET lock_timeout='60s';
\o :outfile
SELECT e0034_restore.fence_with_validation('beta',:'digest',:'operation',current_database());
\o
