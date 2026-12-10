#!/bin/bash
# Run only inside the consolidated runner's disposable gateway container.
set -euo pipefail
umask 077
[[ ${STAGE1_NATIVE_ALLOW:-} == disposable-only && ${PGHOST:-} == /var/run/postgresql
   && ${PGUSER:-} == postgres && ${PGPORT:-} == 5432 && -S $PGHOST/.s.PGSQL.$PGPORT ]] || exit 64
unset PGSERVICE PGSERVICEFILE PGOPTIONS PGHOSTADDR PGDATABASE
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
stage1="$here/../../database/experimental/stage1/archive_lifecycle"
source_db=dincharya_personal_candidate
scratch=$(mktemp -d)
created=()
cleanup() {
  local db rc=$?
  for db in "${created[@]}"; do
    dropdb --no-password --force "$db" || rc=1
  done
  rm -rf -- "$scratch" || rc=1
  exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

query() {
  psql -XqAt --no-password -v ON_ERROR_STOP=1 -v VERBOSITY=verbose -d "$@"
}

pass() { printf 'PASS %s\n' "$1"; }

[[ $(query "$source_db" -c "SHOW server_version_num") == 170011 ]]
for executable in pg_dump pg_restore; do
  [[ $("$executable" --version) =~ ^"$executable (PostgreSQL) 17.11"($|[[:space:]]) ]]
done
[[ $(query "$source_db" -c "SELECT inet_server_addr() IS NULL AND current_database()='dincharya_personal_candidate'
 AND (SELECT count(*) FROM beta.occurrence_decision)=2
 AND (SELECT count(*) FROM beta.occurrence_offer WHERE state IN ('approved','skipped','stale'))=3
 AND (SELECT count(*) FROM beta.journal_operation)=3") == t ]]

dump_and_fingerprint() (
  local archive=$1 exporter input output snapshot
  coproc EXPORTER { query "$source_db" -f -; }
  exporter=$EXPORTER_PID input=${EXPORTER[1]} output=${EXPORTER[0]}
  trap 'kill "$exporter" 2>/dev/null || true; wait "$exporter" 2>/dev/null || true' EXIT
  printf '%s\n' 'BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;' 'SELECT pg_export_snapshot();' >&"$input"
  IFS= read -r -t 15 -u "$output" snapshot
  [[ $snapshot =~ ^[0-9A-Fa-f]+-[0-9A-Fa-f]+-[0-9]+$ ]]
  pg_dump --no-password --role=personal_backup --format=custom --snapshot="$snapshot" \
    --lock-wait-timeout=5000 --file="$archive" "$source_db"
  {
    printf "BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;\nSET TRANSACTION SNAPSHOT '%s';\n" "$snapshot"
    cat "$here/archive_fingerprint.sql"
    printf '\nROLLBACK;\n'
  } | query "$source_db" -f -
  printf '%s\n' 'ROLLBACK;' '\q' >&"$input"
  wait "$exporter"
  trap - EXIT
)

roundtrip() {
  local name=$1 clean=$2 target="rh_disposable_unified_${1}" digest fingerprint operation
  local archive="$scratch/$name.dump"
  fingerprint=$(dump_and_fingerprint "$archive")
  [[ $fingerprint =~ ^[0-9a-f]{64}$ && -s $archive ]]
  chmod 0400 "$archive"
  digest=$(sha256sum < "$archive" | cut -d' ' -f1)
  [[ $digest =~ ^[0-9a-f]{64}$ ]]
  printf 'ARCHIVE %s sha256=%s state_sha256=%s target=%s\n' "$name" "$digest" "$fingerprint" "$target"
  pg_restore --list "$archive" > "$scratch/$name.toc"
  grep -E ' TABLE DATA beta occurrence_decision ' "$scratch/$name.toc" >/dev/null
  grep -E ' TABLE DATA beta journal_intent ' "$scratch/$name.toc" >/dev/null
  grep -E ' TRIGGER beta occurrence_offer journal_sync ' "$scratch/$name.toc" >/dev/null
  createdb --no-password --template=template0 "$target"
  created+=("$target")
  pg_restore --exit-on-error --single-transaction --no-password --dbname="$target" "$archive"
  [[ $(sha256sum < "$archive" | cut -d' ' -f1) == "$digest" ]]
  [[ $(query "$target" -f "$here/archive_fingerprint.sql") == "$fingerprint" ]]
  pass "UN-archive-$name-dump-restore-preserves-exact-fingerprint"
  operation=$(query "$target" -c 'SELECT gen_random_uuid()')
  query "$target" -v "clean=$clean" -v "arch_sha=$digest" -v "operation=$operation" -f "$here/archive_checks.sql"
  if [[ $clean == on ]]; then
    query "$target" -v "arch_sha=$digest" -v "operation=$operation" -f "$stage1/lc_42_postfence_and_guard.sql"
    query "$target" -v refusal=on -f "$here/archive_activation_checks.sql"
    query "$target" -v "arch_sha=$digest" -v refusal=off -f "$here/archive_activation_checks.sql"
  fi
  dropdb --no-password -- "$target"
  created=()
  [[ $(query "$source_db" -c "SELECT count(*) FROM pg_database WHERE datname='$target'") == 0 ]]
}

roundtrip clean on
# Build and dump a separate negative artifact with a genuine mismatched
# skip receipt. Only the disposable synthetic source is changed.
query "$source_db" <<'SQL'
BEGIN;
ALTER TABLE beta.occurrence_offer DISABLE TRIGGER occurrence_offer_transition;
UPDATE beta.occurrence_offer SET origin=999100 WHERE state='skipped';
ALTER TABLE beta.occurrence_offer ENABLE TRIGGER occurrence_offer_transition;
COMMIT;
SQL
roundtrip damaged off
pass 'UN-archive-both-restore-targets-removed'
