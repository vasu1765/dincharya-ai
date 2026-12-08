#!/usr/bin/env bash
# EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE. Stage 1 restore rehearsal driver (Blocker 3).
# Runs the synthetic SQL rehearsal against a DISPOSABLE PostgreSQL 17 target only. It never reads or restores any personal
# database or archive: every archive is a scratch schema built inside the target by the SQL files.
#
# Required environment (all of it; nothing is defaulted):
#   RESTORE_REHEARSAL_ALLOW=I_UNDERSTAND_DISPOSABLE_TARGET_ONLY   explicit ALLOW flag
#   RH_TARGET_DB       empty database named rh_disposable_<lowercase letters, digits, underscore>
#   RH_CONFIRM_TARGET  the same name again (typed confirmation)
#   PGHOST             a unix-socket directory or localhost / 127.0.0.1 / ::1
#   PGPORT PGUSER      connection details of the throwaway cluster (superuser is expected; PGPASSWORD may be set)
# Optional: RH_EVIDENCE_DIR (absolute, outside the repository) receives a sanitized PASS list.
set -euo pipefail
umask 077
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
repo=$(cd -- "$here/../../.." && pwd -P)
die() { echo "REFUSED: $*" >&2; exit 64; }

[[ ${RESTORE_REHEARSAL_ALLOW:-} == I_UNDERSTAND_DISPOSABLE_TARGET_ONLY ]] || die "explicit ALLOW flag missing"
db=${RH_TARGET_DB:-}
[[ -n $db ]] || die "RH_TARGET_DB not set"
[[ $db =~ ^rh_disposable_[a-z0-9_]{1,40}$ ]] || die "target database must match ^rh_disposable_[a-z0-9_]{1,40}$"
if printf '%s' "$db" | grep -Eiq 'personal|dincharya|candidate|prod|live|n8n|ai_postgres|template|^postgres$'; then
  die "target database name matches a personal or protected name"
fi
[[ ${RH_CONFIRM_TARGET:-} == "$db" ]] || die "RH_CONFIRM_TARGET must repeat the target database name"
host=${PGHOST:-}
[[ -n $host ]] || die "PGHOST must be set to a local socket directory or loopback"
[[ $host == /* || $host == localhost || $host == 127.0.0.1 || $host == ::1 ]] || die "PGHOST must be local"
if printf '%s' "${PGUSER:-}" | grep -Eiq 'personal'; then die "PGUSER names a personal role"; fi
unset PGSERVICE PGSERVICEFILE PGOPTIONS PGSYSCONFDIR PGPASSFILE
export PGDATABASE=$db
command -v psql >/dev/null || die "psql not found"
psqlx=(psql -X -q -v ON_ERROR_STOP=1)

# Target must be a fresh disposable PG17 cluster with nothing personal in it, and local.
guard=$("${psqlx[@]}" -At -c "SELECT concat_ws('|',current_database(),current_setting('server_version_num')::int/10000,
 (SELECT count(*) FROM pg_database WHERE datname ~* '(personal|dincharya)'),
 (SELECT count(*) FROM pg_roles WHERE rolname ~ '^personal_' OR rolname IN ('rh_backup')),
 (SELECT count(*) FROM pg_namespace WHERE nspname !~ '^(pg_|information_schema\$|public\$)'),
 (SELECT count(*) FROM pg_class WHERE relnamespace='public'::regnamespace),
 coalesce(inet_server_addr()::text,'local'))")
IFS='|' read -r g_db g_ver g_pdb g_prole g_ns g_pub g_addr <<<"$guard"
[[ $g_db == "$db" ]] || die "connected database differs from RH_TARGET_DB"
[[ $g_ver -ge 17 ]] || die "PostgreSQL 17 or later required"
[[ $g_pdb == 0 ]] || die "cluster contains a personal database"
[[ $g_prole == 0 ]] || die "cluster contains personal_* or leftover rh_ roles"
[[ $g_ns == 0 && $g_pub == 0 ]] || die "target database is not empty"
[[ $g_addr == local || $g_addr == 127.0.0.1/32 || $g_addr == ::1/128 ]] || die "server address is not local"

# Lineage pins: hash the REAL 0032 and 0033 files read-only and require them to equal docs/daily-release.sha256.
m32=database/personal/0032_lunar_shared_forecast_and_grant_abort.sql
m33=database/personal/0033_one_off_confirmation_reminders.sql
manifest=$repo/docs/daily-release.sha256
for m in "$m32" "$m33"; do [[ -f $repo/$m && ! -L $repo/$m ]] || die "missing $m"; done
h32=$(sha256sum < "$repo/$m32" | cut -d' ' -f1); h33=$(sha256sum < "$repo/$m33" | cut -d' ' -f1)
p32=$(awk -v f="$m32" '$2==f{print $1}' "$manifest"); p33=$(awk -v f="$m33" '$2==f{print $1}' "$manifest")
[[ $h32 == "$p32" && $h33 == "$p33" && ${#h32} == 64 && ${#h33} == 64 ]] || die "migration file hash differs from docs/daily-release.sha256"

work=$(mktemp -d); trap 'rm -rf -- "$work"' EXIT
log=$work/rehearsal.log
cd -- "$here"
files=(00_helpers.sql "$repo/database/experimental/stage1/restore/e0034_restore_validator.sql"
       01_fixture_0032_archive.sql 10_validator_scenarios.sql 20_fence_ordering_and_activation.sql
       30_upgrade_lineage.sql 40_backup_role.sql 90_summary.sql)
for f in "${files[@]}"; do
  [[ -f $f && ! -L $f ]] || die "missing SQL file $f"
  echo "== $f" >>"$log"
  if ! timeout -k 20 300 "${psqlx[@]}" -v mig0032_sha="$h32" -v mig0033_sha="$h33" -v pin0032="$p32" -v pin0033="$p33" \
       -f "$f" >>"$log" 2>&1; then
    echo "INFRASTRUCTURE OR ASSERTION FAILURE in $f" >&2; grep -E 'FAIL|ERROR' "$log" | tail -n 20 >&2; exit 1
  fi
done

grep -o 'NOTICE:  PASS [^ ]*' "$log" | sed 's/^NOTICE:  PASS //' | sort > "$work/pass.txt"
if grep -q 'NOTICE:  FAIL' "$log"; then echo "FAIL labels present" >&2; exit 1; fi
sort "$here/EXPECTED_LABELS.txt" | diff - "$work/pass.txt" >&2 || { echo "PASS label set differs from EXPECTED_LABELS.txt" >&2; exit 1; }
echo "REHEARSAL PASS: $(wc -l < "$work/pass.txt") labels (synthetic, disposable target, non-authoritative)"
if [[ -n ${RH_EVIDENCE_DIR:-} ]]; then
  [[ $RH_EVIDENCE_DIR == /* && $RH_EVIDENCE_DIR != "$repo"* && -d $RH_EVIDENCE_DIR ]] || die "RH_EVIDENCE_DIR must be an existing absolute directory outside the repository"
  cp -- "$work/pass.txt" "$RH_EVIDENCE_DIR/restore-rehearsal-pass-labels.txt"
fi
