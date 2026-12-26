# Archive lifecycle harness plan (EXPERIMENTAL, NOT EXECUTED)

Owned paths: this directory and tests/experimental_stage1/archive_lifecycle/. Nothing else edited.
Static checks only (bash -n, python3 -I -c pass). No PostgreSQL, Docker, network or Codex was run.

Order of work (each file saved as soon as finished):
1. PLAN.md (this file)
2. CONTRACT_ENV.md (validated inputs replacing EXP_MIGRATION_*)
3. SQL: lc_00_assert_helpers.sql, lc_10_seed_0032.sql, lc_20_seed_scenarios.sql, lc_30_prefence_checks.sql,
   lc_40_fence_and_postfence.sql, lc_50_backup_role.sql (small, parameterised by psql variables)
4. run_lifecycle.sh (driver: guards, provisioning, schema, seed, dump, TOC, section restore, validation, labels, cleanup)
5. CONTRACT_GAPS.md, README.md, tests/.../EXPECTED_LABELS.txt, MANIFEST.sha256
6. Self-review (in README.md) and static checks.
