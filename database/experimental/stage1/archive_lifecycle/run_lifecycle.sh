#!/usr/bin/env bash
# EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE. Archive lifecycle harness driver. bash -n only; never run by its author.
#
# Provisions fresh disposable PostgreSQL 17 databases (rh_disposable_*), applies the pinned migrations 0001..0033 and the
# experimental e0034_00..09 to the SOURCE only, seeds synthetic data, takes a pg_dump -Fc as the backup role into a private 0700
# scratch directory, records the archive SHA-256, lists the TOC, restores by section into FRESH targets, validates BEFORE the fence,
# fences only through e0034_restore.fence_with_validation, validates after the fence, runs the activation guard and the real
# activation functions, and writes a success marker ONLY after activation was accepted. Defective archives are refused before the
# fence and their targets discarded. Finally every disposable database, role and the scratch directory are removed.
# Required environment: see CONTRACT_ENV.md. Trusted-administrator boundary: see README.md (a superuser can edit anything; this
# harness guards against accidental or unauthorized-role mistakes, not against a malicious superuser).
set -euo pipefail
umask 077
shopt -s inherit_errexit 2>/dev/null || true

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
repo_guess=$(cd -- "$here/../../../.." && pwd -P)

LABELS=(); declare -A SEEN=(); CREATED_DBS=(); SCRATCH=""; OWN_ROLES=0; CLEANED=0; SEQNO=0
NCREATED=0; NEMPTY=0; ARCH_FILE=""; ARCH_SHA=""; MAINT_DB=postgres

die()  { printf 'REFUSED: %s\n' "$*" >&2; exit 64; }
fail() { printf 'FAILED: %s\n' "$*" >&2; exit 1; }
emit() {
  local l=$1
  [[ $l =~ ^LC-[0-9]{2}[a-z]?-[a-z0-9-]+$ ]] || fail "malformed label"
  [[ -z ${SEEN[$l]:-} ]] || fail "duplicate label $l"
  SEEN[$l]=1; LABELS+=("$l"); printf 'PASS %s\n' "$l"
}

# ---------------------------------------------------------------------------------------------------------------------------
# 1. Validated inputs (CONTRACT_ENV.md). Nothing below contacts a database until every refusal that needs none has been made.
# ---------------------------------------------------------------------------------------------------------------------------
[[ ${LC_ALLOW:-} == I_UNDERSTAND_DISPOSABLE_TARGETS_ONLY ]] || die "explicit ALLOW flag missing"
run=${LC_RUN_ID:-}; [[ $run =~ ^[a-z0-9]{4,10}$ ]] || die "LC_RUN_ID must match ^[a-z0-9]{4,10}\$"
SRC=${LC_SOURCE_DB:-}; RST=${LC_RESTORE_DB:-}
protected_name() { printf '%s' "$1" | grep -Eiq 'personal|dincharya|candidate|prod|live|n8n|ai_postgres|template|^postgres$'; }
[[ $SRC =~ ^rh_disposable_[a-z0-9_]{1,24}$ ]] || die "LC_SOURCE_DB must match ^rh_disposable_[a-z0-9_]{1,24}\$"
[[ $RST =~ ^rh_disposable_[a-z0-9_]{1,24}$ ]] || die "LC_RESTORE_DB must match ^rh_disposable_[a-z0-9_]{1,24}\$"
! protected_name "$SRC" || die "source database name matches a personal or protected name"
! protected_name "$RST" || die "restore database name matches a personal or protected name"
[[ $SRC != "$RST" && $SRC != "$RST"* && $RST != "$SRC"* ]] || die "source and restore names must differ and not be prefixes of each other"
L32=${SRC}_l32; BF=${SRC}_bf; BE=${SRC}_be
R32=${RST}_r32; RBF=${RST}_bf; RBE=${RST}_be; RHF=${RST}_rhf; RHE=${RST}_rhe
EXACT_DB=dincharya_personal_candidate
EXACT_SOURCE=${LC_EXACT_SOURCE:-0}
[[ $EXACT_SOURCE == 0 || $EXACT_SOURCE == 1 ]] || die "LC_EXACT_SOURCE must be 0 or 1"
derived_ok() {
  if [[ $EXACT_SOURCE == 1 && $1 == "$EXACT_DB" ]]; then return 0; fi
  [[ $1 =~ ^rh_disposable_[a-z0-9_]{1,40}$ && ${#1} -le 63 ]] && ! protected_name "$1"
}
for n in "$L32" "$BF" "$BE" "$R32" "$RBF" "$RBE" "$RHF" "$RHE"; do derived_ok "$n" || die "derived database name refused: $n"; done

host=${PGHOST:-}
[[ -n $host ]] || die "PGHOST must be set to a local socket directory or loopback"
[[ $EXACT_SOURCE == 0 || $host == /var/run/postgresql ]] || die "exact source mode requires the isolated runner socket"
[[ $host == /* || $host == localhost || $host == 127.0.0.1 || $host == ::1 ]] || die "PGHOST must be local"
[[ -n ${PGPORT:-} && -n ${PGUSER:-} ]] || die "PGPORT and PGUSER must be set"
! printf '%s' "$PGUSER" | grep -Eiq 'personal' || die "PGUSER names a personal role"
unset PGSERVICE PGSERVICEFILE PGOPTIONS PGSYSCONFDIR PGPASSFILE PGDATABASE PGHOSTADDR
MAINT_DB=${LC_MAINT_DB:-postgres}; [[ $MAINT_DB == postgres || $MAINT_DB == template1 ]] || die "LC_MAINT_DB must be postgres or template1"

[[ ${LC_ARCHIVE_FORMAT:-} == custom ]] || die "LC_ARCHIVE_FORMAT must be custom"
BROLE=${LC_BACKUP_ROLE:-personal_backup}
[[ $BROLE =~ ^[a-z_][a-z0-9_]{0,62}$ ]] || die "backup role name malformed"
[[ $BROLE == personal_backup ]] || die "the pinned migrations grant only to personal_backup"

PSQL=${LC_PSQL:-$(command -v psql || true)}; PG_DUMP=${LC_PG_DUMP:-$(command -v pg_dump || true)}
PG_RESTORE=${LC_PG_RESTORE:-$(command -v pg_restore || true)}
for t in "$PSQL" "$PG_DUMP" "$PG_RESTORE"; do [[ $t == /* && -f $t && -x $t ]] || die "psql, pg_dump and pg_restore must be absolute executables"; done
dump_pin=${LC_PG_DUMP_VERSION:-}; restore_pin=${LC_PG_RESTORE_VERSION:-}
[[ $dump_pin =~ ^17\.[0-9]+$ && $restore_pin =~ ^17\.[0-9]+$ ]] || die "LC_PG_DUMP_VERSION and LC_PG_RESTORE_VERSION must be pinned 17.x"
ver_ok() { # <binary> <tool name> <pin>
  local line re
  line=$("$1" --version | head -n 1)
  re='^'"$2"' \(PostgreSQL\) '"${3//./\\.}"'( .*)?$'
  [[ $line =~ $re ]]
}
ver_ok "$PG_DUMP" pg_dump "$dump_pin" || die "pg_dump is not the pinned version $dump_pin"
ver_ok "$PG_RESTORE" pg_restore "$restore_pin" || die "pg_restore is not the pinned version $restore_pin"
[[ $("$PSQL" --version | head -n 1) =~ ^psql\ \(PostgreSQL\)\ 17\. ]] || die "psql must be PostgreSQL 17"

MIGDIR=${LC_MIGRATION_DIR:-}; EXPDIR=${LC_EXPERIMENTAL_MIGRATION_DIR:-}
[[ $MIGDIR == /* && -d $MIGDIR && $EXPDIR == /* && -d $EXPDIR ]] || die "LC_MIGRATION_DIR and LC_EXPERIMENTAL_MIGRATION_DIR must be absolute directories"
PINFILE=${LC_MIGRATION_PINS:-$here/MIGRATION_PINS.txt}
[[ -f $PINFILE && ! -L $PINFILE ]] || die "migration pin list missing"

# Driver self-integrity: the manifest hash is supplied independently, then every pinned file of this harness is checked.
want_manifest=${LC_MANIFEST_SHA256:-}; [[ $want_manifest =~ ^[0-9a-f]{64}$ ]] || die "LC_MANIFEST_SHA256 must be 64 hex"
[[ -f $here/MANIFEST.sha256 && ! -L $here/MANIFEST.sha256 ]] || die "MANIFEST.sha256 missing"
[[ $(sha256sum < "$here/MANIFEST.sha256" | cut -d' ' -f1) == "$want_manifest" ]] || die "MANIFEST.sha256 differs from LC_MANIFEST_SHA256"
( cd -- "$here" && sha256sum --check --strict --quiet MANIFEST.sha256 ) || die "a harness file differs from MANIFEST.sha256"
EXPECTED_LABELS=$here/../../../../tests/experimental_stage1/archive_lifecycle/EXPECTED_LABELS.txt
[[ -f $EXPECTED_LABELS && ! -L $EXPECTED_LABELS ]] || die "EXPECTED_LABELS.txt missing"

# Ordered migration pins. Order is the list order and nothing else.
declare -a PIN_KIND=() PIN_SHA=() PIN_FILE=()
expect_seq=1
while IFS=$'\t' read -r seq kind sha file; do
  [[ -z $seq || $seq == \#* ]] && continue
  [[ $seq == "$(printf '%02d' "$expect_seq")" ]] || die "pin list out of order at $seq"
  [[ $sha =~ ^[0-9a-f]{64}$ ]] || die "pin $seq has a malformed hash"
  if (( expect_seq <= 33 )); then
    [[ $kind == personal && $file == "$(printf '%04d' "$expect_seq")"_*.sql && $file =~ ^[0-9]{4}_[a-z0-9_]+\.sql$ ]] || die "pin $seq must be the personal migration $(printf '%04d' "$expect_seq")"
  else
    [[ $kind == experimental && $file == "e0034_$(printf '%02d' $((expect_seq-34)))"_*.sql && $file =~ ^e0034_[0-9]{2}_[a-z0-9_]+\.sql$ ]] || die "pin $seq must be experimental e0034_$(printf '%02d' $((expect_seq-34)))"
  fi
  PIN_KIND[expect_seq]=$kind; PIN_SHA[expect_seq]=$sha; PIN_FILE[expect_seq]=$file
  expect_seq=$((expect_seq+1))
done < "$PINFILE"
(( expect_seq == 44 )) || die "pin list must hold exactly 43 migrations"
pin_path() { if [[ ${PIN_KIND[$1]} == personal ]]; then printf '%s/%s' "$MIGDIR" "${PIN_FILE[$1]}"; else printf '%s/%s' "$EXPDIR" "${PIN_FILE[$1]}"; fi; }
for i in $(seq 1 43); do
  p=$(pin_path "$i"); [[ -f $p && ! -L $p ]] || die "migration file missing or a symlink: ${PIN_FILE[$i]}"
  [[ $(sha256sum < "$p" | cut -d' ' -f1) == "${PIN_SHA[$i]}" ]] || die "migration ${PIN_FILE[$i]} differs from its pin"
  if [[ -n ${LC_REPO_ROOT:-} && ${PIN_KIND[$i]} == personal ]]; then
    second=$(awk -v f="database/personal/${PIN_FILE[$i]}" '$2==f{print $1}' "$LC_REPO_ROOT/docs/daily-release.sha256")
    [[ $second == "${PIN_SHA[$i]}" ]] || die "migration ${PIN_FILE[$i]} differs from docs/daily-release.sha256"
  fi
done

# Private scratch directory.
parent=${LC_SCRATCH_PARENT:-}
[[ $parent == /* && -d $parent && ! -L $parent ]] || die "LC_SCRATCH_PARENT must be an absolute existing directory"
parent=$(cd -- "$parent" && pwd -P)
[[ $parent != "$repo_guess" && $parent != "$repo_guess"/* ]] || die "scratch parent must be outside the repository"
[[ $(stat -c %u "$parent") == "$(id -u)" ]] || die "scratch parent must be owned by the current user"
pmode=$(stat -c %a "$parent"); (( (8#$pmode & 8#022) == 0 )) || die "scratch parent must not be group or other writable"
if [[ -n ${LC_EVIDENCE_DIR:-} ]]; then
  [[ $LC_EVIDENCE_DIR == /* && -d $LC_EVIDENCE_DIR && $LC_EVIDENCE_DIR != "$repo_guess"* ]] || die "LC_EVIDENCE_DIR must be an existing absolute directory outside the repository"
fi
SCRATCH=$(mktemp -d "$parent/lc.$run.XXXXXX")
chmod 0700 "$SCRATCH"
[[ -d $SCRATCH && ! -L $SCRATCH && $(stat -c %a "$SCRATCH") == 700 && $(stat -c %u "$SCRATCH") == "$(id -u)" ]] || { rmdir -- "$SCRATCH" 2>/dev/null || true; fail "scratch directory is not private 0700"; }

# ---------------------------------------------------------------------------------------------------------------------------
# 2. Helpers
# ---------------------------------------------------------------------------------------------------------------------------
psql_admin() { "$PSQL" -X -q -At -v ON_ERROR_STOP=1 -d "$MAINT_DB" "$@"; }
psql_db()    { local db=$1; shift; "$PSQL" -X -q -At -v ON_ERROR_STOP=1 -d "$db" "$@"; }
in_created() { local x; for x in "${CREATED_DBS[@]}"; do [[ $x == "$1" ]] && return 0; done; return 1; }

# Runs one SQL file of this directory against <db>; every "NOTICE:  PASS <label>" becomes a label; a failure stops the run.
run_sql() { # <db> <file> [psql args...]
  local db=$1 file=$2 out l; shift 2
  in_created "$db" || fail "run_sql target $db was not created by this run"
  [[ -f $here/$file && ! -L $here/$file ]] || fail "missing SQL file $file"
  SEQNO=$((SEQNO+1)); out="$SCRATCH/out.$SEQNO.$file.log"
  if ! timeout -k 20 900 "$PSQL" -X -q -v ON_ERROR_STOP=1 -d "$db" "$@" -f "$here/$file" >"$out" 2>&1; then
    grep -E 'FAIL|ERROR|precondition' "$out" | tail -n 20 >&2 || true
    fail "SQL step $file failed on $db"
  fi
  if grep -q 'NOTICE:  FAIL' "$out"; then fail "FAIL label printed by $file"; fi
  while IFS= read -r l; do emit "$l"; done < <(sed -n 's/.*NOTICE:  PASS \(LC-[0-9][0-9][a-z]*-[a-z0-9-]*\).*/\1/p' "$out")
}

exists_db() { [[ $(psql_admin -c "SELECT count(*) FROM pg_database WHERE datname='$1'") != 0 ]]; }
wait_idle() { # no other session may be connected to a template database
  local n i
  for i in 1 2 3 4 5 6 7 8 9 10; do
    n=$(psql_admin -c "SELECT count(*) FROM pg_stat_activity WHERE datname='$1' AND pid<>pg_backend_pid()")
    [[ $n == 0 ]] && return 0; sleep 1
  done
  fail "sessions are still connected to $1"
}
assert_empty() {
  local r
  r=$(psql_db "$1" -c "SELECT concat_ws('|',
    (SELECT count(*) FROM pg_namespace WHERE nspname !~ '^(pg_|information_schema\$)' AND nspname<>'public'),
    (SELECT count(*) FROM pg_class WHERE relnamespace='public'::regnamespace),
    (SELECT count(*) FROM pg_proc WHERE pronamespace='public'::regnamespace),
    (SELECT count(*) FROM pg_extension WHERE extname<>'plpgsql'))")
  [[ $r == 0\|0\|0\|0 ]] || fail "database $1 is not empty after creation"
}
create_db() { # <name> [template]; refuses an existing name; a template0 target must be empty
  local db=$1 tmpl=${2:-template0}
  derived_ok "$db" || die "refusing to create $db"
  if exists_db "$db"; then die "database $db already exists; refusing to adopt it"; fi
  [[ $tmpl == template0 ]] || { in_created "$tmpl" || fail "clone template $tmpl was not created by this run"; wait_idle "$tmpl"; }
  psql_admin -c "CREATE DATABASE \"$db\" TEMPLATE \"$tmpl\""
  CREATED_DBS+=("$db"); NCREATED=$((NCREATED+1))
  if [[ $tmpl == template0 ]]; then assert_empty "$db"; NEMPTY=$((NEMPTY+1)); fi
}
drop_db() {
  in_created "$1" || fail "refusing to drop $1: not created by this run"
  psql_admin -c "DROP DATABASE IF EXISTS \"$1\" WITH (FORCE)"
  ! exists_db "$1" || fail "database $1 still exists after DROP"
}

rename_source() { # <existing source> <disposable destination>
  local before=$1 after=$2 index
  in_created "$before" && derived_ok "$after" && ! exists_db "$after" || fail "refused source rename"
  wait_idle "$before"
  psql_admin -c "ALTER DATABASE \"$before\" RENAME TO \"$after\""
  for index in "${!CREATED_DBS[@]}"; do
    if [[ ${CREATED_DBS[$index]} == "$before" ]]; then CREATED_DBS[$index]=$after; return; fi
  done
  fail "source database tracking failed"
}

# The isolated exact mode runs unmodified bytes. Standalone compatibility mode verifies its one name substitution.
apply_pinned() { # <db> <seq>
  local db=$1 i=$2 p lit n_lit n_diff n_after
  p=$(pin_path "$i")
  [[ $(sha256sum < "$p" | cut -d' ' -f1) == "${PIN_SHA[$i]}" ]] || fail "migration ${PIN_FILE[$i]} changed after preflight"
  SEQNO=$((SEQNO+1))
  if [[ $EXACT_SOURCE == 1 && $db == "$EXACT_DB" ]]; then
    "$PSQL" -X -q -v ON_ERROR_STOP=1 -d "$db" -f "$p" >"$SCRATCH/mig.$SEQNO.log" 2>&1 \
      || { tail -n 12 "$SCRATCH/mig.$SEQNO.log" >&2; fail "exact migration ${PIN_FILE[$i]} failed"; }
    return
  fi
  lit=dincharya_personal_candidate
  n_lit=$(grep -c "$lit" "$p" || true)
  n_diff=$(diff <(sed "s/$lit/$db/g" "$p") "$p" | grep -c '^<' || true)
  n_after=$(sed "s/$lit/$db/g" "$p" | grep -c "$lit" || true)
  [[ $n_diff == "$n_lit" && $n_after == 0 ]] || fail "database-name transform of ${PIN_FILE[$i]} is not mechanical"
  [[ $(sed "s/$lit/$db/g" "$p" | wc -l) == "$(wc -l < "$p")" ]] || fail "transform changed the line count of ${PIN_FILE[$i]}"
  if ! sed "s/$lit/$db/g" "$p" | "$PSQL" -X -q -v ON_ERROR_STOP=1 -d "$db" -f - >"$SCRATCH/mig.$SEQNO.log" 2>&1; then
    tail -n 12 "$SCRATCH/mig.$SEQNO.log" >&2; fail "migration ${PIN_FILE[$i]} failed on $db"
  fi
}
apply_range() { local db=$1 i; for ((i=$2; i<=$3; i++)); do apply_pinned "$db" "$i"; done; }

# Expected refusal of one pinned migration (non-zero exit, message present, nothing changed is asserted by the caller).
expect_migration_refused() { # <db> <seq> <message fragment>
  local db=$1 i=$2 frag=$3 p lit=dincharya_personal_candidate rc=0
  p=$(pin_path "$i"); SEQNO=$((SEQNO+1))
  [[ $(sha256sum < "$p" | cut -d' ' -f1) == "${PIN_SHA[$i]}" ]] || fail "refusal-test migration changed"
  if [[ $EXACT_SOURCE == 1 && $db == "$EXACT_DB" ]]; then
    "$PSQL" -X -q -v ON_ERROR_STOP=1 -d "$db" -f "$p" >"$SCRATCH/mig.$SEQNO.log" 2>&1 || rc=$?
  else
    sed "s/$lit/$db/g" "$p" | "$PSQL" -X -q -v ON_ERROR_STOP=1 -d "$db" -f - >"$SCRATCH/mig.$SEQNO.log" 2>&1 || rc=$?
  fi
  [[ $rc != 0 ]] || fail "migration ${PIN_FILE[$i]} was not refused"
  grep -qF "$frag" "$SCRATCH/mig.$SEQNO.log" || fail "migration ${PIN_FILE[$i]} was refused for another reason"
}

dump_at_snapshot() ( # <db> <tag> <file> [capture full source fingerprints]
  # Keep the exporting read-only transaction open until both the dump and the fingerprints finish.
  local db=$1 tag=$2 f=$3 fingerprints=${4:-0} snapshot exporter input output
  coproc LC_EXPORT { psql_db "$db" -f -; }
  exporter=$LC_EXPORT_PID input=${LC_EXPORT[1]} output=${LC_EXPORT[0]}
  trap 'kill "$exporter" 2>/dev/null || true; wait "$exporter" 2>/dev/null || true' EXIT
  printf '%s\n' 'BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;' 'SELECT pg_export_snapshot();' >&"$input"
  IFS= read -r -t 15 -u "$output" snapshot || fail "snapshot exporter did not respond"
  [[ $snapshot =~ ^[0-9A-Fa-f]+-[0-9A-Fa-f]+-[0-9]+$ ]] || fail "snapshot exporter returned an invalid identifier"
  "$PG_DUMP" --format=custom --no-password --role="$BROLE" --snapshot="$snapshot" --lock-wait-timeout=5000     --file="$f" --dbname="$db" 2>"$SCRATCH/dump.$tag.err"     || { tail -n 5 "$SCRATCH/dump.$tag.err" >&2; fail "pg_dump as $BROLE failed for $db"; }
  if [[ $fingerprints == 1 ]]; then
    snapshot_fingerprint "$db" "$snapshot" lc_21_fingerprint.sql "$SCRATCH/fp.$tag.txt"
    snapshot_fingerprint "$db" "$snapshot" lc_22_lunar_fingerprint.sql "$SCRATCH/lunar.$tag.txt"
  fi
  printf '%s\n' 'ROLLBACK;' '\q' >&"$input"
  wait "$exporter"
  trap - EXIT
)
snapshot_fingerprint() { # <db> <snapshot> <pinned SQL filename> <output>
  {
    printf "BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;\nSET TRANSACTION SNAPSHOT '%s';\n" "$2"
    cat "$here/$3"
    printf '\nROLLBACK;\n'
  } | psql_db "$1" -f - > "$4"
  [[ -s $4 ]] || fail "empty snapshot fingerprint"
}
dump_archive() { # <db> <tag> [capture full source fingerprints] -> ARCH_FILE ARCH_SHA
  local db=$1 tag=$2 f="$SCRATCH/$2.dump"
  [[ ! -e $f ]] || fail "archive file already exists"
  dump_at_snapshot "$db" "$tag" "$f" "${3:-0}"
  [[ -f $f && ! -L $f && -s $f ]] || fail "archive missing or empty"
  chmod 0400 "$f"; [[ $(stat -c %a "$f") == 400 ]] || fail "archive is not mode 0400"
  ARCH_FILE=$f; ARCH_SHA=$(sha256sum < "$f" | cut -d' ' -f1)
  [[ $ARCH_SHA =~ ^[0-9a-f]{64}$ ]] || fail "archive digest malformed"
  printf '%s  %s.dump\n' "$ARCH_SHA" "$tag" >> "$SCRATCH/archives.sha256"
}
verify_archive_hash() { # <file> <sha>
  [[ -f $1 && ! -L $1 && $(stat -c %a "$1") == 400 && $(sha256sum < "$1" | cut -d' ' -f1) == "$2" ]] || fail "archive changed or lost its protection"
}

# pg_restore --list first: TOC section ordering. Entry classes (pg_dump section boundaries): pre-data = SCHEMA, TABLE, TYPE, FUNCTION,
# SEQUENCE, DOMAIN, EXTENSION; data = TABLE DATA, SEQUENCE SET; post-data = INDEX, TRIGGER, FK CONSTRAINT, CONSTRAINT, RULE.
check_toc() { # <archive> <tag>
  local toc="$SCRATCH/toc.$2.txt" r
  "$PG_RESTORE" --list "$1" > "$toc" || fail "pg_restore --list failed"
  r=$(awk '
    /^;/ {next}
    /^[0-9]+; [0-9]+ [0-9]+ / {
      n++; s=$0; sub(/^[0-9]+; [0-9]+ [0-9]+ /,"",s); c=""
      if (s ~ /^TABLE DATA / || s ~ /^SEQUENCE SET /) c="data"
      else if (s ~ /^(INDEX|TRIGGER|FK CONSTRAINT|CONSTRAINT|RULE) /) c="post"
      else if (s ~ /^SEQUENCE OWNED BY /) c=""
      else if (s ~ /^(SCHEMA|TABLE|TYPE|FUNCTION|SEQUENCE|DOMAIN|EXTENSION) /) c="pre"
      if (c=="pre")  { pre_last=n; npre++ }
      if (c=="data") { if (!data_first) data_first=n; data_last=n; ndata++ }
      if (c=="post") { if (!post_first) post_first=n; npost++ }
      if (s ~ /^TRIGGER .*zz_override_guard/) guard=n
      if (s ~ /^TRIGGER .*e0034_prefence_evidence/) fence=n
    }
    END { printf "%d %d %d %d %d %d %d %d %d\n", npre, ndata, npost, pre_last, data_first, data_last, post_first, guard, fence }' "$toc")
  local npre ndata npost pre_last data_first data_last post_first guard fence
  read -r npre ndata npost pre_last data_first data_last post_first guard fence <<<"$r"
  (( npre > 0 && ndata > 0 && npost > 0 )) || fail "TOC lacks pre-data, data or post-data entries"
  (( pre_last < data_first && data_last < post_first )) || fail "TOC section order is not pre-data, data, post-data"
  if [[ $2 != l32 && $2 != 0032 ]]; then
    (( guard > data_last && fence > data_last )) || fail "guard or fence-precondition trigger is not listed in post-data"
  fi
}

# Restore by section into a FRESH target; the observed order is recorded and checked from timestamps and pg_restore --verbose logs.
restore_sections() { # <archive> <db> <tag>
  local sec t0 t1 prev=0 log
  : > "$SCRATCH/order.$3.txt"
  for sec in pre-data data post-data; do
    log="$SCRATCH/restore.$3.$sec.log"; t0=$(date +%s%N)
    "$PG_RESTORE" --exit-on-error --single-transaction --no-password --verbose --section="$sec" --dbname="$2" "$1" 2>"$log" \
      || { tail -n 8 "$log" >&2; fail "pg_restore --section=$sec failed on $2"; }
    t1=$(date +%s%N); printf '%s %s %s\n' "$sec" "$t0" "$t1" >> "$SCRATCH/order.$3.txt"
    (( t0 >= prev )) || fail "section timestamps out of order"; prev=$t1
  done
  ! grep -q 'processing data for table' "$SCRATCH/restore.$3.pre-data.log" || fail "pre-data restore loaded data"
  ! grep -Eq 'creating (TRIGGER|INDEX|FK CONSTRAINT|CONSTRAINT)' "$SCRATCH/restore.$3.pre-data.log" || fail "pre-data restore created post-data objects"
  grep -q 'processing data for table' "$SCRATCH/restore.$3.data.log" || fail "data section loaded no table data"
  ! grep -Eq 'creating (TABLE "|FUNCTION|TRIGGER|INDEX|FK CONSTRAINT|CONSTRAINT)' "$SCRATCH/restore.$3.data.log" || fail "data section created schema objects"
  grep -q 'creating TRIGGER' "$SCRATCH/restore.$3.post-data.log" || fail "post-data section created no trigger"
  ! grep -q 'processing data for table' "$SCRATCH/restore.$3.post-data.log" || fail "post-data section loaded data"
}

fingerprint() { psql_db "$1" -f "$here/lc_21_fingerprint.sql" > "$2"; [[ -s $2 ]] || fail "empty fingerprint"; }
lunar_fingerprint() { psql_db "$1" -f "$here/lc_22_lunar_fingerprint.sql" > "$2"; [[ -s $2 ]] || fail "empty lunar fingerprint"; }
fp_field() { awk -F'|' -v k="$2" '$1==k{print $2}' "$1"; }

# Success marker: only after activation was accepted. It re-derives the whole evidence chain from the database (so no other
# fencing path can produce it) and binds the archive digest.
marker_path() { printf '%s/markers/%s.activated' "$SCRATCH" "$1"; }
write_success_marker() { # <db> <archive sha>
  local db=$1 sha=$2 m chk
  [[ $sha =~ ^[0-9a-f]{64}$ ]] || fail "marker needs a 64-hex archive digest"
  m=$(marker_path "$db"); mkdir -p -- "$SCRATCH/markers"
  [[ ! -e $m ]] || fail "marker already exists for $db"
  chk=$(psql_db "$db" -c "SELECT CASE WHEN (SELECT enabled FROM beta.authority)
      AND (SELECT count(*) FROM beta.recovery_activation_commit)=1
      AND (SELECT archive_sha256 FROM beta.recovery_activation_review)='$sha'
      AND EXISTS(SELECT FROM e0034_restore.fence_validation f JOIN e0034_restore.validation_run r ON r.id=f.validation_id
        JOIN beta.recovery_epoch_fence e ON e.prior_epoch=f.prior_epoch JOIN beta.authority a ON a.epoch=e.epoch
        WHERE r.archive_sha256='$sha' AND r.stage='pre_fence' AND r.violation_count=0
          AND r.target_database=current_database())
      AND EXISTS(SELECT FROM e0034_restore.validation_run WHERE stage='post_fence' AND violation_count=0)
      AND EXISTS(SELECT FROM e0034_restore.validation_run WHERE stage='activation' AND violation_count=0)
      AND NOT EXISTS(SELECT FROM e0034_restore.validation_run WHERE violation_count>0)
      THEN 'yes' ELSE 'no' END" 2>/dev/null) || chk=no
  [[ $chk == yes ]] || return 1
  printf 'run=%s database=%s archive_sha256=%s\n' "$run" "$db" "$sha" > "$m"; chmod 0400 "$m"
}

# Common front half of every pipeline: hash, TOC, section restore, hash again, fingerprints equal to the source.
restore_and_verify() { # <archive> <sha> <target> <tag> <source fingerprint file> <label switch 0|1>
  local archive=$1 sha=$2 target=$3 tag=$4 srcfp=$5 lab=$6
  verify_archive_hash "$archive" "$sha"
  check_toc "$archive" "$tag"
  [[ $lab == 1 ]] && emit LC-31-pg-restore-list-toc-orders-pre-data-then-data-then-post-data-and-lists-both-guard-triggers-in-post-data
  create_db "$target"
  restore_sections "$archive" "$target" "$tag"
  [[ $lab == 1 ]] && emit LC-32-restore-by-section-observed-pre-data-then-data-then-post-data-in-timestamps-and-pg-restore-logs
  verify_archive_hash "$archive" "$sha"
  [[ $lab == 1 ]] && emit LC-33-archive-sha256-unchanged-before-and-after-the-restore
  fingerprint "$target" "$SCRATCH/fp.$tag.restored.txt"
  diff -q "$srcfp" "$SCRATCH/fp.$tag.restored.txt" >/dev/null || fail "restored contents differ from the source ($tag)"
  [[ $lab == 1 ]] && emit LC-34-restored-contents-equal-the-source-table-fingerprints-and-occurrence-digest
  return 0
}

# ---------------------------------------------------------------------------------------------------------------------------
# 3. Cleanup (idempotent; also the EXIT trap). Drops only databases this run created and, if this run created them, the roles.
# ---------------------------------------------------------------------------------------------------------------------------
do_cleanup() {
  [[ $CLEANED == 1 ]] && return 0
  CLEANED=1
  set +e
  local i db
  for ((i=${#CREATED_DBS[@]}-1; i>=0; i--)); do
    db=${CREATED_DBS[$i]}
    derived_ok "$db" || continue
    psql_admin -c "DROP DATABASE IF EXISTS \"$db\" WITH (FORCE)" >/dev/null 2>&1
  done
  if [[ $OWN_ROLES == 1 ]]; then
    local roles
    roles=$(psql_admin -c "SELECT string_agg(quote_ident(rolname),',' ORDER BY rolname) FROM pg_roles WHERE rolname ~ '^personal_'" 2>/dev/null)
    [[ -z $roles ]] || psql_admin -c "DROP ROLE IF EXISTS $roles" >/dev/null 2>&1
  fi
  if [[ -n $SCRATCH && $SCRATCH == "$parent"/lc."$run".* && -d $SCRATCH && ! -L $SCRATCH ]]; then rm -rf -- "$SCRATCH"; fi
  set -e
  return 0
}
trap 'rc=$?; do_cleanup; exit $rc' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# ---------------------------------------------------------------------------------------------------------------------------
# 4. Preflight that needs the server: throwaway cluster guards.
# ---------------------------------------------------------------------------------------------------------------------------
g=$(psql_admin -c "SELECT concat_ws('|',current_setting('server_version_num')::int/10000,
   (SELECT count(*) FROM pg_database WHERE datname ~* '(personal|dincharya|candidate)'),
   (SELECT count(*) FROM pg_roles WHERE rolname ~ '^personal_'),
   coalesce(inet_server_addr()::text,'local'),current_setting('is_superuser'))") || die "cannot reach the maintenance database"
IFS='|' read -r g_ver g_pdb g_roles g_addr g_super <<<"$g"
[[ $g_ver == 17 ]] || die "PostgreSQL 17 server required"
[[ $g_pdb == 0 ]] || die "cluster contains a personal-looking database; this is not a throwaway cluster"
[[ $g_roles == 0 ]] || die "cluster already has personal_* roles; not a fresh throwaway cluster"
[[ $g_addr == local || $g_addr == 127.0.0.1/32 || $g_addr == ::1/128 ]] || die "server address is not local"
[[ $g_super == on ]] || die "PGUSER must be a superuser of the throwaway cluster"
OWN_ROLES=1   # no personal_* role existed: every one that appears from now on was created by this run's migrations
for n in "$SRC" "$L32" "$BF" "$BE" "$RST" "$R32" "$RBF" "$RBE" "$RHF" "$RHE"; do
  if exists_db "$n"; then die "database $n already exists; refusing to adopt it"; fi
done
emit LC-01-gate-names-local-host-pinned-17x-tools-custom-format-private-0700-scratch-and-manifest-verified
emit LC-02-all-43-migrations-hash-equal-to-their-ordered-pins
emit LC-04-cluster-is-a-local-throwaway-17-with-no-personal-database-and-no-personal-role

# ---------------------------------------------------------------------------------------------------------------------------
# 5. Source provisioning: 0001..0032 on the first database (the 0032 archive), then a CLONE receives 0033 and e0034_00..09.
#    The cluster-wide CREATE ROLE statements therefore run exactly once.
# ---------------------------------------------------------------------------------------------------------------------------
base_source=$L32
upgrade_source=$SRC
if [[ $EXACT_SOURCE == 1 ]]; then base_source=$EXACT_DB; upgrade_source=$EXACT_DB; fi
create_db "$base_source"
apply_range "$base_source" 1 32
[[ $(psql_db "$base_source" -c "SELECT count(*) FROM pg_roles WHERE rolname='$BROLE' AND NOT rolsuper AND NOT rolcanlogin") == 1 ]] || fail "backup role missing or privileged after 0005"
dump_archive "$base_source" l32; ARCH32=$ARCH_FILE; SHA32=$ARCH_SHA
check_toc "$ARCH32" l32
create_db "$R32"
restore_sections "$ARCH32" "$R32" r32
verify_archive_hash "$ARCH32" "$SHA32"
run_sql "$R32" lc_60_pre0034_archive_checks.sql          # LC-80
drop_db "$R32"
# The upgrade lineage: 0033 and the experimental steps are refused out of order, then applied in order to the clone.
expect_migration_refused "$base_source" 35 "authoritative migrations 0001..0033 and e0034_00 must be applied first"   # e0034_01 on a 0032 database
[[ $(psql_db "$base_source" -c "SELECT (to_regclass('beta.override_offer') IS NULL AND to_regprocedure('beta.ui_decision_reminders(bigint,bigint,uuid)') IS NULL)::text") == true ]] \
  || fail "the refused e0034_01 changed the 0032 database"
emit LC-81-experimental-step-01-refused-on-a-0032-database-before-0033-and-changed-nothing
if [[ $base_source != "$L32" ]]; then rename_source "$base_source" "$L32"; fi
create_db "$upgrade_source" "$L32"
apply_pinned "$upgrade_source" 33
apply_range "$upgrade_source" 34 43
[[ $(psql_db "$upgrade_source" -c "SELECT (to_regprocedure('beta.ui_decision_reminders(bigint,bigint,uuid)') IS NOT NULL
   AND to_regprocedure('e0034_restore.activation_guard(name)') IS NOT NULL
   AND EXISTS(SELECT FROM pg_trigger WHERE tgrelid='beta.occurrence'::regclass AND tgname='zz_override_guard')
   AND EXISTS(SELECT FROM pg_trigger WHERE tgrelid='beta.recovery_epoch_fence'::regclass AND tgname='e0034_prefence_evidence'))::text") == true ]] \
  || fail "the upgraded source lacks the 0033 or 0034 objects"
emit LC-82-0033-then-experimental-00-to-09-applied-in-pinned-order-to-the-clone-of-the-0032-database
expect_migration_refused "$upgrade_source" 35 "e0034_01 already applied"
emit LC-83-reapplying-experimental-step-01-is-refused-already-applied
if [[ $upgrade_source != "$SRC" ]]; then rename_source "$upgrade_source" "$SRC"; fi
printf 'Archive source migration mode: %s\n' "$([[ $EXACT_SOURCE == 1 ]] && echo exact || echo compatibility)"

# ---------------------------------------------------------------------------------------------------------------------------
# 6. Seed, check, clone defective sources, fingerprint, dump.
# ---------------------------------------------------------------------------------------------------------------------------
run_sql "$SRC" lc_10_seed_base.sql                        # LC-10 .. LC-14
run_sql "$SRC" lc_20_source_checks.sql -v "brole=$BROLE"  # LC-15 .. LC-22
create_db "$BF" "$SRC"; run_sql "$BF" lc_11_seed_bad.sql -v variant=future -v lbl=LC-23-defective-future-source-seeded-seven-faults-guard-re-enabled-fixture-dropped
create_db "$BE" "$SRC"; run_sql "$BE" lc_11_seed_bad.sql -v variant=elapsed -v lbl=LC-24-defective-elapsed-source-seeded-one-fault-guard-re-enabled-fixture-dropped
dump_archive "$SRC" base 1; ARCH_BASE=$ARCH_FILE; SHA_BASE=$ARCH_SHA
SRC_DIGEST=$(fp_field "$SCRATCH/fp.base.txt" occurrence_digest); [[ $SRC_DIGEST =~ ^[0-9a-f]{64}$ ]] || fail "source occurrence digest malformed"
[[ $(fp_field "$SCRATCH/lunar.base.txt" lunar_stamped_count) == 0 && $(fp_field "$SCRATCH/lunar.base.txt" lunar_occurrence_count) -ge 1 ]] || fail "lunar fixture shape"
emit LC-30-pg-dump-custom-format-taken-as-the-backup-role-private-0400-sha256-recorded
[[ $SHA_BASE != "$SHA32" ]] || fail "upgraded archive equals the 0032 archive"
emit LC-84-upgraded-archive-digest-differs-from-the-0032-archive-digest
dump_archive "$BF" bf 1; ARCH_BF=$ARCH_FILE; SHA_BF=$ARCH_SHA
dump_archive "$BE" be 1; ARCH_BE=$ARCH_FILE; SHA_BE=$ARCH_SHA

# ---------------------------------------------------------------------------------------------------------------------------
# 7. Pipeline A: the CLEAN archive. Every step is a precondition of the next; the marker is last.
# ---------------------------------------------------------------------------------------------------------------------------
restore_and_verify "$ARCH_BASE" "$SHA_BASE" "$RST" base "$SCRATCH/fp.base.txt" 1
lunar_fingerprint "$RST" "$SCRATCH/lunar.pre.txt"; diff -q "$SCRATCH/lunar.base.txt" "$SCRATCH/lunar.pre.txt" >/dev/null || fail "lunar rows differ after restore"
nviol=$(psql_db "$RST" -c "SELECT count(*) FROM e0034_restore.violations('beta')")
[[ $nviol == 0 ]] || fail "clean archive was refused pre-fence with $nviol violation(s)"
run_sql "$RST" lc_30_prefence_clean.sql                   # LC-40 .. LC-42
run_sql "$RST" lc_40_bare_fence_refused.sql               # LC-43
[[ ! -e $(marker_path "$RST") ]] || fail "marker exists before activation"
operation=$(psql_db "$RST" -c "SELECT gen_random_uuid()")
run_sql "$RST" lc_41_fence_validated.sql -v prepare=on -v "arch_sha=$SHA_BASE" -v "operation=$operation"
concurrency="$repo_guess/tests/experimental_stage1/contract/concurrency/run_two_session.sh"
STAGE1_NATIVE_ALLOW=disposable-only PGDATABASE="$RST" STAGE1_ARCHIVE_SHA="$SHA_BASE" STAGE1_RESTORE_OPERATION="$operation" \
 TMPDIR="$SCRATCH" bash "$concurrency" claim-fence > "$SCRATCH/claim-fence.log" 2>&1 \
 || { cat "$SCRATCH/claim-fence.log" >&2; fail "claim/fence contention failed"; }
grep -q '^PASS concurrency-claim-fence$' "$SCRATCH/claim-fence.log" || fail 'claim/fence evidence missing'
cat "$SCRATCH/claim-fence.log"
emit LC-88-worker-claim-and-strict-fence-queue-before-authority-row-locks
run_sql "$RST" lc_41_fence_validated.sql -v prepare=off -v "arch_sha=$SHA_BASE" -v "operation=$operation" -v "src_occ_digest=$SRC_DIGEST"   # LC-44 .. LC-46
run_sql "$RST" lc_42_postfence_and_guard.sql -v "arch_sha=$SHA_BASE" -v "operation=$operation"              # LC-47 .. LC-49
[[ ! -e $(marker_path "$RST") ]] || fail "marker exists before activation"
run_sql "$RST" lc_43_activate_real.sql -v "arch_sha=$SHA_BASE"   # LC-50, LC-51, LC-54
verify_archive_hash "$ARCH_BASE" "$SHA_BASE"
write_success_marker "$RST" "$SHA_BASE" || fail "activation evidence chain incomplete: marker refused"
[[ -f $(marker_path "$RST") ]] || fail "marker was not written"
emit LC-53-success-marker-written-only-after-activation-accepted-and-bound-to-the-archive-sha256
lunar_fingerprint "$RST" "$SCRATCH/lunar.post.txt"; diff -q "$SCRATCH/lunar.base.txt" "$SCRATCH/lunar.post.txt" >/dev/null || fail "lunar rows changed through fence and activation"
[[ $(psql_db "$RST" -c "SELECT count(*) FROM beta.occurrence o JOIN beta.monthly_dashami_rule m ON m.rule=o.rule WHERE o.enabled") == 0 ]] \
  || fail "a future lunar occurrence stayed enabled through the fence"
[[ $(psql_db "$RST" -c "SELECT state FROM beta.proposal p JOIN beta.monthly_dashami_rule m ON m.rule=p.id") == active ]] || fail "lunar rule changed state"
emit LC-52-qualified-unrelated-lunar-schedule-survives-restore-fence-and-activation-with-identical-rows-and-no-stamp

# ---------------------------------------------------------------------------------------------------------------------------
# 8. Pipelines B and C: DEFECTIVE archives are refused BEFORE the fence; the target is discarded; no marker.
# ---------------------------------------------------------------------------------------------------------------------------
refused_pipeline() { # <archive> <sha> <target> <tag> <fp> <variant>
  local nv st
  restore_and_verify "$1" "$2" "$3" "$4" "$5" 0
  nv=$(psql_db "$3" -c "SELECT count(*) FROM e0034_restore.violations('beta')")
  [[ $nv =~ ^[0-9]+$ && $nv -gt 0 ]] || fail "defective archive $4 was not refused pre-fence"
  run_sql "$3" lc_31_prefence_refused.sql -v "variant=$6"
  st=$(psql_db "$3" -c "SELECT (SELECT count(*) FROM beta.recovery_epoch_fence)||':'||(SELECT count(*) FROM e0034_restore.validation_run)||':'||(SELECT enabled::int FROM beta.authority)")
  [[ $st == 0:0:1 ]] || fail "refused target $3 was fenced or carries evidence ($st)"
  [[ ! -e $(marker_path "$3") ]] || fail "marker exists for a refused archive"
  drop_db "$3"
}
refused_pipeline "$ARCH_BF" "$SHA_BF" "$RBF" bf "$SCRATCH/fp.bf.txt" future   # LC-60 .. LC-64
emit LC-66-defective-future-archive-refused-pre-fence-before-any-fence-or-evidence-row
refused_pipeline "$ARCH_BE" "$SHA_BE" "$RBE" be "$SCRATCH/fp.be.txt" elapsed  # LC-65
emit LC-67-defective-elapsed-archive-refused-pre-fence-before-any-fence-or-evidence-row
! exists_db "$RBF" && ! exists_db "$RBE" || fail "a refused target survived"
emit LC-68-refused-targets-discarded-the-databases-no-longer-exist
[[ ! -e $(marker_path "$RBF") && ! -e $(marker_path "$RBE") ]] || fail "marker for a refused archive"
emit LC-69-no-success-marker-exists-for-any-refused-archive

# ---------------------------------------------------------------------------------------------------------------------------
# 9. Exercise strict entry-point and activation refusals on independent defective restores.
#    No fence row or activation marker can result.
# ---------------------------------------------------------------------------------------------------------------------------
assert_fence_refusal() { # <archive> <sha> <target> <tag> <fp> <variant>
  restore_and_verify "$1" "$2" "$3" "$4" "$5" 0
  run_sql "$3" lc_50_unsafe_fence_path.sql -v "variant=$6" -v "arch_sha=$2"
  if write_success_marker "$3" "$2"; then fail "a rejected recovery produced a success marker"; fi
  [[ ! -e $(marker_path "$3") ]] || fail "marker exists after a rejected recovery"
}
assert_fence_refusal "$ARCH_BF" "$SHA_BF" "$RHF" rhf "$SCRATCH/fp.bf.txt" future      # LC-70, LC-71
assert_fence_refusal "$ARCH_BE" "$SHA_BE" "$RHE" rhe "$SCRATCH/fp.be.txt" elapsed     # LC-72, LC-73
emit LC-74-no-alternate-fencing-path-can-produce-the-success-marker-evidence-chain-and-activation-required
drop_db "$RHF"; drop_db "$RHE"

# ---------------------------------------------------------------------------------------------------------------------------
# 10. Cleanup and residue verification, then the exact label comparison.
# ---------------------------------------------------------------------------------------------------------------------------
(( NCREATED == 10 && NEMPTY == 7 )) || fail "provisioning counters differ from the plan ($NCREATED/$NEMPTY)"
emit LC-03-every-disposable-database-was-created-by-the-harness-and-every-restore-target-was-empty

summary_shas=$(cat "$SCRATCH/archives.sha256")
do_cleanup
residue=$(psql_admin -c "SELECT count(*) FROM pg_database WHERE datname ~ '^rh_disposable_' AND datname IN ('$SRC','$L32','$BF','$BE','$RST','$R32','$RBF','$RBE','$RHF','$RHE')")
[[ $residue == 0 ]] || fail "disposable databases remain"
emit LC-90-every-disposable-database-dropped-and-no-residue-remains
[[ ! -e $SCRATCH ]] || fail "scratch directory remains"
emit LC-91-private-scratch-directory-removed-with-every-archive-log-and-marker
[[ $(psql_admin -c "SELECT count(*) FROM pg_roles WHERE rolname ~ '^personal_'") == 0 ]] || fail "personal_* roles remain"
emit LC-92-roles-created-by-the-migrations-removed-and-no-container-or-protected-database-was-touched

sort "$EXPECTED_LABELS" | diff - <(printf '%s\n' "${LABELS[@]}" | sort) >&2 || fail "PASS label set differs from EXPECTED_LABELS.txt"
if [[ -n ${LC_EVIDENCE_DIR:-} ]]; then
  printf '%s\n' "${LABELS[@]}" | sort > "$LC_EVIDENCE_DIR/archive-lifecycle-pass-labels.txt"
  printf '%s\n' "$summary_shas" > "$LC_EVIDENCE_DIR/archive-lifecycle-archive-sha256.txt"
fi
echo "ARCHIVE LIFECYCLE PASS: ${#LABELS[@]} labels (synthetic, disposable, non-authoritative; NOT a production claim)"
