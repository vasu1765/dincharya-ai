#!/usr/bin/env bash
# PROTOTYPE RUNNER. UNEXECUTED. Starts ONE disposable, networkless PostgreSQL 17 container with a unique label,
# loads schema.sql, runs tests/, and removes only what it created. Synthetic data only. No credentials.
# Required environment: ALLOW_EXECUTE=1, EVIDENCE_DIR, EXPECT_REV, EXPECT_RUNNER_SHA, EXPECT_TREE_SHA (see README).
set -euo pipefail
umask 077
export LC_ALL=C
if [[ "${ALLOW_EXECUTE:-}" != 1 ]]; then
  echo 'REFUSED: this prototype has not been authorized to run. Set ALLOW_EXECUTE=1 only after written PM/owner authorization.' >&2
  exit 64
fi
# Enforce the 600 s wall clock for the whole run by re-executing under timeout (TERM is trapped below and cleans up).
if [[ -z "${CDPROTO_INNER:-}" ]]; then
  exec timeout -k 30 600 env CDPROTO_INNER=1 bash "${BASH_SOURCE[0]}" "$@"
fi
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)

refuse() { echo "REFUSED: $*" >&2; exit 65; }

# ---- 1. Revision and checksum binding (git is read-only here) ---------------------------------------------------------
head_rev=$(git -C "$here" rev-parse HEAD)
toplevel=$(git -C "$here" rev-parse --show-toplevel)
runner_sha=$(sha256sum "$here/run_prototype.sh" | cut -d' ' -f1)
tree_list() { ( cd "$here" && printf '%s\n' run_prototype.sh tests_runner/inspect_lib.sh schema.sql tests/*.sql tests/EXPECTED_LABELS.txt | sort ); }
file_sums() { ( cd "$here" && tree_list | xargs -d '\n' sha256sum ); }
tree_sha=$(file_sums | sha256sum | cut -d' ' -f1)
echo "REV=$head_rev"
echo "RUNNER_SHA=$runner_sha"
echo "TREE_SHA=$tree_sha"
file_sums
[[ -n "${EXPECT_REV:-}" && "$EXPECT_REV" == "$head_rev" ]] || refuse "EXPECT_REV does not equal HEAD"
[[ -n "${EXPECT_RUNNER_SHA:-}" && "$EXPECT_RUNNER_SHA" == "$runner_sha" ]] || refuse "EXPECT_RUNNER_SHA does not equal the runner checksum"
[[ -n "${EXPECT_TREE_SHA:-}" && "$EXPECT_TREE_SHA" == "$tree_sha" ]] || refuse "EXPECT_TREE_SHA does not equal the tree checksum"
[[ -z "$(git -C "$here" status --porcelain -- "$here")" ]] || refuse "prototype directory is dirty (modified or untracked files)"

# ---- 5. Evidence directory (outside the prototype, the repository and the run temp directory) --------------------------
[[ -n "${EVIDENCE_DIR:-}" && "$EVIDENCE_DIR" == /* && -d "$EVIDENCE_DIR" && -w "$EVIDENCE_DIR" ]] \
  || refuse "EVIDENCE_DIR must be an existing, writable, absolute directory"
evdir=$(realpath -e -- "$EVIDENCE_DIR")
tmp=$(mktemp -d)
tmpr=$(realpath -e -- "$tmp")
for bad in "$here" "$toplevel" "$tmpr"; do
  badr=$(realpath -e -- "$bad")
  if [[ "$evdir" == "$badr" || "$evdir" == "$badr"/* || "$badr" == "$evdir"/* ]]; then
    rmdir -- "$tmp"; refuse "EVIDENCE_DIR is inside (or contains) $bad"
  fi
done

pg=sha256:ff87138949ad9a46f32ff23bd6852b52ce024a13dffe9b4087be98292cdd3b4f   # pinned by tests/native_fresh_recovery.sh:9; never pulled
label=org.dincharya.cd-proto
nonce=$(openssl rand -hex 12)
name=cdproto-$nonce
db=proto
expected_total=93
protected=(dincharya-personal-db-1 dincharya-personal-relay-1 dincharya-ai-postgres-1 dincharya-ai-n8n-1)
cid=; apid=; bpid=; verdict=FAIL; reasons=(); image_id=; pg_version=; before_taken=0; cleanup_note=
: > "$tmp/seen"; : > "$tmp/states"

inventory() { docker ps -aq --no-trunc | sort; docker volume ls -q | sort; docker network ls -q --no-trunc | sort; }
# Read-only protected-container inspection (JSON parsed with python3; no health check => "nohealth"). Real function lives in the lib.
# shellcheck source=tests_runner/inspect_lib.sh
source "$here/tests_runner/inspect_lib.sh"
snap_all() { local c; for c in "${protected[@]}"; do echo "$c $(snap_one "$c")"; done; }

die() { reasons+=("$*"); echo "FAIL: $*" >&2; exit 1; }

# ---- 8. Cleanup: only the container recorded for this run (verified by nonce label) and this run's tmp directory --------
# No name-pattern removal, no prune, no volumes (tmpfs only) and no networks (the run uses --network none, so it creates none).
cleanup() {
  local rc=$? i
  trap - EXIT INT TERM
  set +e
  [[ -n "$apid" ]] && kill "$apid" 2>/dev/null
  [[ -n "$bpid" ]] && kill "$bpid" 2>/dev/null
  [[ -z "$cid" && -s "$tmp/cid" ]] && cid=$(cat "$tmp/cid")
  if [[ -n "$cid" ]]; then
    if [[ $(docker inspect --type container -f '{{index .Config.Labels "'"$label"'"}}' "$cid" 2>/dev/null) == "$nonce" ]]; then
      if docker rm -fv "$cid" >/dev/null 2>&1; then cleanup_note="removed run container by recorded id"
      else cleanup_note="REMOVAL FAILED"; reasons+=("container removal failed"); rc=1; fi
    else
      cleanup_note="label mismatch; container NOT removed"; reasons+=("container label mismatch; refusing to remove"); rc=1
    fi
  else
    cleanup_note="no container was created"
  fi
  if (( before_taken )); then
    inventory > "$tmp/after" 2>/dev/null
    if ! diff -q "$tmp/before" "$tmp/after" >/dev/null; then reasons+=("container/volume/network inventory changed"); rc=1; fi
    snap_all > "$tmp/prot_after"
    if ! diff -q "$tmp/prot_before" "$tmp/prot_after" >/dev/null; then reasons+=("protected container state changed"); rc=1; fi
    local pn pb pa pv
    while read -r pn pb <&3 && read -r _ pa <&4; do
      pv=$(snap_verdict "$pb" "$pa") || { reasons+=("protected container $pn: $pv"); rc=1; }
    done 3< "$tmp/prot_before" 4< "$tmp/prot_after"
  fi
  if [[ $rc -ne 0 ]]; then verdict=FAIL; elif [[ $verdict != PASS ]]; then rc=1; fi
  local ev="$evdir/cdproto-evidence-$nonce.txt"
  {
    echo "cdproto stage1 prototype evidence (sanitized: no password, no raw logs)"
    echo "verdict: $verdict"; echo "exit_status: $rc"
    echo "utc: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo "git_head: $head_rev"; echo "runner_sha256: $runner_sha"; echo "tree_sha256: $tree_sha"
    echo "image_id: $image_id"; echo "postgresql_version: $pg_version"
    echo "container_label_nonce: $nonce"; echo "cleanup: $cleanup_note"
    echo "labels_expected_total: $expected_total"
    echo "labels_seen_total: $(wc -l < "$tmp/seen")"
    echo "labels_pass: $(grep -c '^PASS ' "$tmp/seen")"; echo "labels_fail: $(grep -c '^FAIL ' "$tmp/seen")"
    for ((i=0; i<${#reasons[@]}; i++)); do echo "failure_reason: ${reasons[$i]}"; done
    echo "--- file checksums"; file_sums
    echo "--- protected containers before"; cat "$tmp/prot_before" 2>/dev/null
    echo "--- protected containers after"; cat "$tmp/prot_after" 2>/dev/null
    echo "--- sqlstate assertions (label got want)"; cat "$tmp/states"
    echo "--- labels"; cat "$tmp/seen"
  } > "$ev" 2>/dev/null || { echo "FAIL: could not write evidence file" >&2; rc=1; }
  echo "EVIDENCE: $ev"
  rm -rf -- "$tmp"
  exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# ---- 7. Protected containers: record before ---------------------------------------------------------------------------
docker info >/dev/null 2>&1 || die "docker daemon not reachable (read-only check)"
snap_all > "$tmp/prot_before"
while read -r pname psnap; do
  pr=$(snap_state_verdict "$psnap") || die "protected container $pname before-state: $pr"
done < "$tmp/prot_before"
inventory > "$tmp/before"; before_taken=1

# ---- 9. Exact image (never pulled) -------------------------------------------------------------------------------------
image_id=$(docker image inspect --format '{{.Id}}' "$pg")
[[ "$image_id" == "$pg" ]] || die "local image ID mismatch"

pw=$(openssl rand -hex 16)
cid=$(POSTGRES_PASSWORD="$pw" docker run -d --pull never --network none --name "$name" --label "$label=$nonce" --cidfile "$tmp/cid" \
  --memory 512m --memory-swap 512m --cpus 1 --pids-limit 256 --security-opt no-new-privileges \
  --tmpfs /var/lib/postgresql/data -e POSTGRES_PASSWORD -e POSTGRES_DB="$db" \
  "$pg" -c listen_addresses='' -c max_connections=20)
psql_() { docker exec -i -e PGOPTIONS='-c search_path=cd_proto,pg_catalog' "$cid" psql -X -q -v ON_ERROR_STOP=1 -U postgres -d "$db" "$@"; }
for _ in $(seq 1 60); do
  if [[ $(docker exec "$cid" cat /proc/1/comm 2>/dev/null) == postgres ]] && psql_ -c 'SELECT 1' </dev/null >/dev/null 2>&1; then ready=1; break; fi
  sleep 1
done
[[ ${ready:-0} == 1 ]] || die "PostgreSQL did not become ready"
pg_version=$(psql_ -At -c 'SELECT version()' </dev/null)
[[ "$pg_version" == "PostgreSQL 17."* ]] || die "unexpected PostgreSQL version"

# ---- 4. Every SQL file must exit 0. Expected rejections are caught INSIDE SQL (t_expect compares SQLSTATE and label). -----
# Any non-zero psql exit is an infrastructure FAIL, never an accepted outcome.
log="$tmp/results.log"; : > "$log"
run_sql() {  # name file
  local rc=0
  psql_ < "$2" >> "$log" 2>&1 || rc=$?
  (( rc == 0 )) || die "INFRASTRUCTURE: $1 exited with status $rc"
}
run_sql schema "$here/schema.sql"
run_sql helpers "$here/tests/00_helpers.sql"
for f in 01 02 03 05 06 07 08 09 10 04_isolation; do
  m=("$here"/tests/${f}_*.sql)
  [[ ${#m[@]} -eq 1 && -f "${m[0]}" ]] || die "test file pattern ${f}_* did not match exactly one file"
  run_sql "$(basename "${m[0]}")" "${m[0]}"
done

# ---- T04 two-session scenario with explicit SQL-side readiness ---------------------------------------------------------
# A holds the scheduling advisory lock in an open transaction and sets flag lock 777. The runner starts B only after the flag is
# visible. A itself polls pg_locks/pg_stat_activity (bounded 60 s) for B queued on the lock, records it in t_barrier, and only then
# commits; if that is not reached A raises and exits non-zero (FAIL). The runner independently requires the t_barrier row.
timeout 150 docker exec -i -e PGOPTIONS='-c search_path=cd_proto,pg_catalog' "$cid" \
  psql -X -q -v ON_ERROR_STOP=1 -U postgres -d "$db" < "$here/tests/04_concurrent_a.sql" > "$tmp/a.log" 2>&1 &
apid=$!
flag=0
for _ in $(seq 1 120); do
  [[ $(psql_ -At -c "SELECT count(*) FROM pg_locks WHERE locktype='advisory' AND objid=777 AND granted" </dev/null) == 1 ]] && { flag=1; break; }
  kill -0 "$apid" 2>/dev/null || break
  sleep 0.5
done
(( flag == 1 )) || die "READINESS: session A did not reach its flag lock within the bound"
timeout 150 docker exec -i -e PGOPTIONS='-c search_path=cd_proto,pg_catalog' "$cid" \
  psql -X -q -v ON_ERROR_STOP=1 -U postgres -d "$db" < "$here/tests/04_concurrent_b.sql" > "$tmp/b.log" 2>&1 &
bpid=$!
barrier=0
for _ in $(seq 1 180); do
  [[ $(psql_ -At -c "SELECT count(*) FROM t_barrier WHERE k='b_queued_before_commit'" </dev/null 2>/dev/null) == 1 ]] && { barrier=1; break; }
  kill -0 "$apid" 2>/dev/null || break
  sleep 0.5
done
# ---- 2. Wait for EVERY background job and check its exit status --------------------------------------------------------
arc=0; brc=0
wait "$apid" || arc=$?; apid=
wait "$bpid" || brc=$?; bpid=
cat "$tmp/a.log" "$tmp/b.log" >> "$log"
(( barrier == 1 )) || die "READINESS: second writer was not seen queued on the lock before session A committed"
(( arc == 0 )) || die "INFRASTRUCTURE: concurrent session A exited with status $arc"
(( brc == 0 )) || die "INFRASTRUCTURE: concurrent session B exited with status $brc"

# ---- 6. Labels and totals against tests/EXPECTED_LABELS.txt --------------------------------------------------------------
grep -ohE '(PASS|FAIL) T[0-9]{2}[a-z]-[A-Za-z0-9-]+' "$log" | sort -k2 > "$tmp/seen" || true
grep -ohE 'SQLSTATE T[0-9]{2}[a-z]-[A-Za-z0-9-]+ [0-9A-Za-z]{4,5} [0-9A-Z]{5}' "$log" | sed 's/^SQLSTATE //' | sort > "$tmp/states" || true
cat "$tmp/seen"
total=$(wc -l < "$tmp/seen")
exp_n=$(wc -l < "$here/tests/EXPECTED_LABELS.txt")
[[ "$exp_n" == "$expected_total" ]] || die "EXPECTED_LABELS.txt has $exp_n lines, runner expects $expected_total"
[[ "$total" == "$expected_total" ]] || die "label total $total != expected $expected_total"
diff <(sed 's/^[A-Z]* //' "$tmp/seen" | sort) "$here/tests/EXPECTED_LABELS.txt" >/dev/null || die "label set differs from EXPECTED_LABELS.txt"
! grep -q '^FAIL ' "$tmp/seen" || die "one or more labels FAILED: $(grep '^FAIL ' "$tmp/seen" | tr '\n' ' ')"
[[ $(grep -c '^PASS ' "$tmp/seen") == "$expected_total" ]] || die "PASS count != expected total"
# Every expected-rejection assertion must report got == want, and only from the documented SQLSTATE set.
while read -r lab got want; do
  [[ "$got" == "$want" ]] || die "SQLSTATE mismatch for $lab (got $got, want $want)"
  case "$got" in 23P01|23505|25000|P0001|22023|55000|22003|42501) ;; *) die "undocumented SQLSTATE $got for $lab" ;; esac
done < "$tmp/states"
[[ $(wc -l < "$tmp/states") == 29 ]] || die "expected 29 SQLSTATE assertions, saw $(wc -l < "$tmp/states")"

verdict=PASS
echo "RESULT: ALL $expected_total LABELS PASS (evidence about the prototype only); protected containers and inventory are checked at cleanup"
