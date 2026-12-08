#!/usr/bin/env bash
# Stage 1 synthetic native runner. The owner must authorize the exact revision and digests before execution.
set -euo pipefail
umask 077

[[ ${STAGE1_NATIVE_ALLOW:-} == disposable-only ]] || { echo 'Exact native authorization required.' >&2; exit 64; }
rev=${STAGE1_NATIVE_REV:?approved full commit ID}
tree=${STAGE1_NATIVE_TREE:?approved Git tree ID}
runner_sha=${STAGE1_NATIVE_RUNNER_SHA256:?approved runner SHA-256}
stage1_python=${STAGE1_NATIVE_PYTHON:?pinned Python 3.12 with psycopg 3.2.13}
kernel=${STAGE1_NATIVE_KERNEL:?pinned public DE440s file}
evidence=${STAGE1_NATIVE_EVIDENCE:?new evidence directory outside the repository}
[[ $rev =~ ^[0-9a-f]{40}$ && $tree =~ ^[0-9a-f]{40}$ && $runner_sha =~ ^[0-9a-f]{64}$ ]]
root=$(git rev-parse --show-toplevel)
[[ $(git -C "$root" rev-parse "${rev}^{tree}") == "$tree" ]]
script=tests/experimental_stage1/native/run_stage1.sh
[[ $(git -C "$root" show "$rev:$script" | sha256sum | cut -d' ' -f1) == "$runner_sha" ]]
[[ $(sha256sum < "${BASH_SOURCE[0]}" | cut -d' ' -f1) == "$runner_sha" ]]
[[ $evidence == /* && ! -e $evidence ]]
evidence=$(realpath -m -- "$evidence")
[[ $evidence != "$root" && $evidence != "$root"/* ]]
mkdir -m 0700 -- "$evidence"

[[ $stage1_python == /* && -x $stage1_python ]]
"$stage1_python" -B -c 'import sys, psycopg; assert sys.version_info[:2] == (3, 12) and psycopg.__version__ == "3.2.13"'
[[ $kernel == /* && -f $kernel && $(sha256sum < "$kernel" | cut -d' ' -f1) == c1c7feeab882263fc493a9d5a5b2ddd71b54826cdf65d8d17a76126b260a49f2 ]]
image=sha256:ff87138949ad9a46f32ff23bd6852b52ce024a13dffe9b4087be98292cdd3b4f
work=$(mktemp -d /tmp/dincharya-stage1-native.XXXXXXXX)
run=${work##*.}
cid=
cleanup() {
  local rc=$?
  if [[ $cid =~ ^[0-9a-f]{64}$ ]]; then
    docker rm -f "$cid" >/dev/null || rc=1
  fi
  rm -rf -- "$work"
  exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
mkdir -m 0700 -- "$work/source"
git -C "$root" archive --format=tar "$rev" | tar -xf - -C "$work/source"
suite=/candidate/tests/experimental_stage1
candidate=dincharya_personal_candidate

boot() {
  local group=$1
  local -a socket_mount=(--tmpfs /var/run/postgresql:rw,nosuid,nodev,size=16m)
  if [[ $group == gateway ]]; then
    mkdir -m 0777 -- "$work/gateway-socket"
    socket_mount=(--mount "type=bind,source=$work/gateway-socket,target=/var/run/postgresql")
  fi
  cid=$(docker run --pull never -d --name "stage1-$run-$group" --network none \
    --label "org.dincharya.stage1.native=$run" --cpus 2 --memory 2g --pids-limit 256 \
    --tmpfs /var/lib/postgresql/data:rw,nosuid,nodev,size=1g "${socket_mount[@]}" \
    --mount "type=bind,source=$work/source,target=/candidate,readonly" \
    -e POSTGRES_HOST_AUTH_METHOD=trust "$image" \
    -c listen_addresses= -c unix_socket_directories=/var/run/postgresql)
  [[ $cid =~ ^[0-9a-f]{64}$ ]]
  for ((t=0; t<90; t++)); do
    if docker exec "$cid" psql -XqAt -U postgres -d postgres -c 'SELECT 1' >/dev/null 2>&1; then
      # During image initialization a temporary postmaster may answer before the final one starts.
      if docker exec "$cid" bash -c 'test "$(cat /proc/1/comm)" = postgres'; then break; fi
    fi
    sleep 1
  done
  [[ $(docker exec "$cid" psql -XqAt -U postgres -d postgres -c 'SHOW server_version_num') == 170011 ]]
  [[ $(docker inspect --format '{{.HostConfig.NetworkMode}} {{.Image}}' "$cid") == "none $image" ]]
}
stop_group() {
  docker rm -f "$cid" >/dev/null
  if docker inspect "$cid" >/dev/null 2>&1; then echo 'Disposable container remained after cleanup.' >&2; return 1; fi
  cid=
}
psql_candidate() {
  docker exec "$cid" psql -Xq -U postgres -v ON_ERROR_STOP=1 -v VERBOSITY=verbose -d "$candidate" "$@"
}
install_exact() {
  docker exec "$cid" createdb -U postgres --template=template0 "$candidate"
  local pin kind hash name file dir applied=0
  while IFS=$'\t' read -r pin kind hash name; do
    [[ -z $pin || $pin == \#* ]] && continue
    [[ $pin == "$(printf '%02d' "$((applied+1))")" && $hash =~ ^[0-9a-f]{64}$ ]]
    if (( applied < 33 )); then
      [[ $kind == personal && $name == "$(printf '%04d' "$((applied+1))")"_*.sql ]]
      dir=database/personal
    else
      [[ $kind == experimental && $name == "e0034_$(printf '%02d' "$((applied-33))")"_*.sql ]]
      dir=database/experimental/stage1/migration
    fi
    file="$work/source/$dir/$name"
    [[ $(sha256sum < "$file" | cut -d' ' -f1) == "$hash" ]]
    psql_candidate -f "/candidate/$dir/$name"
    applied=$((applied+1))
  done < "$work/source/database/experimental/stage1/archive_lifecycle/MIGRATION_PINS.txt"
  [[ $applied == 43 ]]
}
require_label() { grep -qF "$1" "$2"; }

printf 'commit %s\ntree %s\nrunner_sha256 %s\npg_image %s\npg_version_num %s\n' \
  "$rev" "$tree" "$runner_sha" "$image" 170011 > "$evidence/source.txt"

# The authoritative offline suite has loopback/TLS tests. Give it only its own loopback interface.
# The native runner stops here if the namespace or any offline gate fails.
timeout --kill-after=30s 35m unshare --user --map-root-user --net -- \
  env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin TMPDIR="$work" DINCHARYA_PUBLIC_DE440S="$kernel" \
  PYTHONPATH="$work/source:$work/source/tests" bash -e -c '
    ip link set dev lo up
    exec "$@"
  ' stage1-offline "$stage1_python" -B "$work/source/tests/run_offline_gates.py" \
  > "$evidence/offline.log" 2>&1
require_label 'GATES: OK' "$evidence/offline.log"
[[ $(docker image inspect --format '{{.Id}}' "$image") == "$image" ]]

boot contract
install_exact > "$evidence/contract-migrations.log" 2>&1
psql_candidate -f "$suite/contract/run_all.psql" > "$evidence/contract.log" 2>&1
sed -nE 's/^(.*NOTICE: +([0-9A-Z]{5}: )?)?PASS ((C0|OD|OV|WH|JR|JS|DG|PRV)-[0-9]+[a-z]*)( |$).*/\3/p' \
  "$evidence/contract.log" | LC_ALL=C sort > "$evidence/contract-labels.txt"
LC_ALL=C sort "$work/source/tests/experimental_stage1/contract/EXPECTED_LABEL_IDS.txt" |
  diff - "$evidence/contract-labels.txt"
require_label 'PASS LC-DEF-99' "$evidence/contract.log"
stop_group

boot lunar
install_exact > "$evidence/lunar-migrations.log" 2>&1
psql_candidate -f "$suite/planner/00_run_all.sql" > "$evidence/planner.log" 2>&1
sed -nE 's/^.*NOTICE: +([0-9A-Z]{5}: )?PASS ([^ ]+).*$/\2/p' "$evidence/planner.log" | LC_ALL=C sort > "$evidence/planner-labels.txt"
LC_ALL=C sort "$work/source/tests/experimental_stage1/planner/EXPECTED_LABELS.txt" |
  diff - "$evidence/planner-labels.txt"
psql_candidate -f "$suite/lunar_regression/run_lunar_regression.sql" > "$evidence/lunar.log" 2>&1
psql_candidate -f "$suite/contract/lunar/run_lunar_contract.sql" > "$evidence/lunar-guard.log" 2>&1
sed -nE 's/^.*NOTICE: +([0-9A-Z]{5}: )?PASS ([^ ]+).*$/\2/p' "$evidence/lunar.log" | LC_ALL=C sort > "$evidence/lunar-labels.txt"
LC_ALL=C sort "$work/source/tests/experimental_stage1/lunar_regression/sql/EXPECTED_LABELS.txt" |
  diff - "$evidence/lunar-labels.txt"
sed -nE 's/^.*NOTICE: +([0-9A-Z]{5}: )?PASS (LU-[^ ]+).*$/\2/p' "$evidence/lunar-guard.log" |
  LC_ALL=C sort > "$evidence/lunar-guard-labels.txt"
LC_ALL=C sort "$work/source/tests/experimental_stage1/contract/lunar/EXPECTED_LABELS.txt" |
  diff - "$evidence/lunar-guard-labels.txt"
stop_group

boot concurrency
install_exact > "$evidence/concurrency-migrations.log" 2>&1
docker exec -e STAGE1_NATIVE_ALLOW=disposable-only -e PGHOST=/var/run/postgresql -e PGPORT=5432 \
  -e PGDATABASE="$candidate" -e PGUSER=postgres "$cid" \
  bash "$suite/contract/concurrency/run_two_session.sh" > "$evidence/concurrency.log" 2>&1
for label in ordinary override; do require_label "PASS concurrency-$label" "$evidence/concurrency.log"; done
stop_group

boot gateway
install_exact > "$evidence/gateway-migrations.log" 2>&1
env -i PATH=/usr/bin:/bin TMPDIR="$work" STAGE1_NATIVE_ALLOW=disposable-only \
  PYTHONPATH="$work/source" "$stage1_python" -B \
  "$work/source/tests/experimental_stage1/native/gateway_journey.py" "$work/gateway-socket" > "$evidence/gateway.log" 2>&1
require_label 'PASS gateway-occurrence-slots-journal-single-commit' "$evidence/gateway.log"
[[ $(grep -c '^PASS gateway-' "$evidence/gateway.log") == 11 ]]
stop_group

boot archive
archive=/candidate/database/experimental/stage1/archive_lifecycle
manifest=$(sha256sum < "$work/source/database/experimental/stage1/archive_lifecycle/MANIFEST.sha256" | cut -d' ' -f1)
docker exec "$cid" mkdir -m 0700 /tmp/stage1-scratch
docker exec -e LC_ALLOW=I_UNDERSTAND_DISPOSABLE_TARGETS_ONLY -e LC_RUN_ID=archive01 \
  -e LC_SOURCE_DB=rh_disposable_s1src -e LC_RESTORE_DB=rh_disposable_s1target \
  -e PGHOST=/var/run/postgresql -e PGPORT=5432 -e PGUSER=postgres \
  -e LC_EXACT_SOURCE=1 -e LC_ARCHIVE_FORMAT=custom -e LC_SCRATCH_PARENT=/tmp/stage1-scratch -e LC_REPO_ROOT=/candidate \
  -e LC_PG_DUMP_VERSION=17.11 -e LC_PG_RESTORE_VERSION=17.11 \
  -e LC_MIGRATION_DIR=/candidate/database/personal -e LC_EXPERIMENTAL_MIGRATION_DIR=/candidate/database/experimental/stage1/migration \
  -e "LC_MANIFEST_SHA256=$manifest" "$cid" bash "$archive/run_lifecycle.sh" > "$evidence/archive.log" 2>&1
require_label 'Archive source migration mode: exact' "$evidence/archive.log"
require_label 'ARCHIVE LIFECYCLE PASS:' "$evidence/archive.log"
stop_group

printf 'PASS native groups with all disposable containers removed\n' > "$evidence/summary.txt"
