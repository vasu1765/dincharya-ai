-- Teardown: drop the fixture schema only. The candidate database is disposable; fixtures in beta.* are not removed.
\ir _prelude.sql
DROP SCHEMA t_c CASCADE;
