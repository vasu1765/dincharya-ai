# CONTRACT_ENV: validated inputs of the archive lifecycle harness (EXPERIMENTAL, NOT EXECUTED)

This file replaces the provisional `EXP_MIGRATION_*`, `EXP_VALIDATOR_*`, `EXP_TARGET_DB` variables of
`../recovery/daily-restore.experimental.sh` for `run_lifecycle.sh`. Nothing here was executed: no PostgreSQL, psql, pg_dump,
pg_restore, Docker or network was used to write it. Every variable below is required unless a default is stated, and
`run_lifecycle.sh` refuses (exit 64, before any database is contacted for a refusal that needs none) when one is missing,
malformed or contradicts another. No variable is ever echoed if it could carry a secret; `PGPASSWORD` is passed through the
environment only and is never printed or logged.

## 1. Gate and identity

| Variable | Rule |
|---|---|
| `LC_ALLOW` | Must equal `I_UNDERSTAND_DISPOSABLE_TARGETS_ONLY`. Missing or different: refuse. |
| `LC_RUN_ID` | `^[a-z0-9]{4,10}$`. Appears in every derived database name and the scratch directory name. |
| `LC_SOURCE_DB` | `^rh_disposable_[a-z0-9_]{1,24}$`. The seeded source database (0001..0033 + experimental 00..09 + synthetic data). |
| `LC_RESTORE_DB` | Same pattern. Must differ from `LC_SOURCE_DB`, and neither may be a prefix of the other. The restore target for the clean archive. |

Names are lowercased-compared and refused when they contain `personal`, `dincharya`, `candidate`, `prod`, `live`, `n8n`,
`ai_postgres`, `template`, or equal `postgres`. All derived names append a suffix (`_l32`, `_bf`, `_be`, `_r32`, `_rhf`, `_rhe`)
to one of the two validated names, so a derived name is at most 63 characters by construction (the base is at most 38).
The harness creates every database itself from `template0` (or, for scenario sources, from its own seeded source) and refuses
when a name already exists, so a pre-existing database can never be adopted. A restore target that is not empty after
creation is refused.

## 2. Server connection (a throwaway cluster only)

| Variable | Rule |
|---|---|
| `PGHOST` | A unix-socket directory (starts with `/`) or `localhost`, `127.0.0.1`, `::1`. Anything else: refuse. |
| `PGPORT`, `PGUSER` | Set by the caller. `PGUSER` must not contain `personal`. The user must be a superuser of the throwaway cluster. |
| `LC_MAINT_DB` | `postgres` (default) or `template1`. Used only to issue `CREATE DATABASE` / `DROP DATABASE` and cluster guards. |

Cluster guards (checked on the maintenance connection before anything is created): server major version 17; no database
whose name matches `personal|dincharya|candidate` exists; no role named `personal_*` exists
(the historical migrations `CREATE ROLE` without `IF NOT EXISTS`, so a cluster that already has them is neither fresh nor safe to
share); the connection address is local. These are cluster-wide roles: the harness creates them through the migrations, and
removes exactly the `personal_*` roles it created at cleanup (it could create them only because there were none).
`PGSERVICE`, `PGSERVICEFILE`, `PGOPTIONS`, `PGSYSCONFDIR`, `PGPASSFILE` are unset by the driver.

## 3. Migrations: directory, order, pins

| Variable | Rule |
|---|---|
| `LC_MIGRATION_DIR` | Absolute directory holding `0001_*.sql` .. `0033_*.sql` (normally `<repo>/database/personal`). Regular files only, no symlinks. |
| `LC_EXPERIMENTAL_MIGRATION_DIR` | Absolute directory holding `e0034_00_*.sql` .. `e0034_09_*.sql` (normally `<repo>/database/experimental/stage1/migration`). |
| `LC_MIGRATION_PINS` | Default `MIGRATION_PINS.txt` beside the driver. The ordered list: `seq<TAB>kind<TAB>sha256<TAB>file-name`, 43 lines, `seq` 01..43 with kind `personal` for 01..33 and `experimental` for 34..43. |
| `LC_MANIFEST_SHA256` | 64 hex. The independently retained SHA-256 of `MANIFEST.sha256`. The driver refuses unless it equals the file, then runs `sha256sum -c MANIFEST.sha256` (which pins the driver, every `.sql` file, the pin list and `EXPECTED_LABELS.txt`). |

Order is the list order and nothing else (never a glob at run time). Each migration file is hashed first; its hash must equal
the pin, and for `0001..0033` also the line for `database/personal/<file>` in `docs/daily-release.sha256` when
`LC_REPO_ROOT` is set (optional second pin, `LC_REPO_ROOT` an absolute repository root; read-only).
`0001..0032` are applied to the first disposable database `<LC_SOURCE_DB>_l32`; the source `LC_SOURCE_DB` is a clone of that
database (so the cluster-wide `CREATE ROLE` statements run exactly once), and `0033` followed by experimental `00..09` are
applied to the clone only. They are never applied to a restore target.

**Database-name transform (gap G2, see `CONTRACT_GAPS.md`).** Every historical migration and several experimental ones refuse to run
unless `current_database()` is the literal `dincharya_personal_candidate`, and `0001` also issues `REVOKE`/`GRANT ... ON DATABASE`
with that literal. That literal is a personal-looking name, which this harness must never create. The driver therefore streams
each pinned file through one mechanical substitution of the identifier `dincharya_personal_candidate` with the disposable
database name, and verifies (a) the original hash first, (b) the line count is unchanged, (c) only lines that contained the
literal differ, (d) no occurrence of the literal remains. No other byte changes. The transformed text is never written to disk.

## 4. Tools and archive

| Variable | Rule |
|---|---|
| `LC_PG_DUMP`, `LC_PG_RESTORE`, `LC_PSQL` | Absolute paths (default: `command -v`). Regular executables. |
| `LC_PG_DUMP_VERSION`, `LC_PG_RESTORE_VERSION` | Version pins, `^17\.[0-9]+$` (for example `17.5`). The binary's `--version` first line must match `^<tool> \(PostgreSQL\) <pin>( .*)?$`. Another major or minor: refuse. |
| `LC_ARCHIVE_FORMAT` | Must be `custom` (driver passes `-Fc`, restores with `pg_restore`, never plain SQL). |
| `LC_BACKUP_ROLE` | Default and ONLY accepted value `personal_backup` (pattern `^[a-z_][a-z0-9_]{0,62}$` first, then equality): the pinned migrations 0005, 0029 and e0034_09 grant to that exact role, so another name would have no grants and would test nothing. After 0005 the role must exist, must not be superuser, createdb, createrole, replication or bypassrls, and must not have LOGIN: `pg_dump` connects as `PGUSER` and uses `--role=<role>`, so the dump runs with exactly that role's privileges. |

## 5. Scratch directory

| Variable | Rule |
|---|---|
| `LC_SCRATCH_PARENT` | Absolute existing directory, owned by the current user, not group/other writable, and not inside the repository. The driver creates `<parent>/lc.<run-id>.XXXXXX` with `mktemp -d`, `chmod 0700`, and verifies owner, mode `700` and that it is not a symlink. Archives (mode 0400), logs, markers and fingerprints live only there and are removed by the cleanup trap. No raw dump, log or transcript leaves it. |
| `LC_EVIDENCE_DIR` | Optional. Absolute existing directory outside the repository. Receives only the sanitized PASS label list, the archive SHA-256 values and the run summary. |

## 6. What `run_lifecycle.sh` never accepts

Any database or role named in a personal way, a non-local host, a missing or wrong ALLOW flag, a target that already exists or is
not empty, a version other than the pinned 17.x for either tool, an archive format other than custom, a scratch directory that is
not 0700 and private, a migration whose hash differs from its pin, a manifest whose hash differs from `LC_MANIFEST_SHA256`.
