-- Gate session: holds advisory key 7770001 so the approving session stays post-write, pre-commit (all writes done, transaction open) until the
-- driver cancels this session (SQLSTATE 57014, which ON_ERROR_STOP turns into a disconnect and releases the key).
\set ON_ERROR_STOP on
\pset tuples_only on
\pset format unaligned
SELECT pg_advisory_lock(7770001);
\o :pidfile
SELECT pg_backend_pid();
\o
SELECT pg_sleep(120);
