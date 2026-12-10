#!/usr/bin/env bash
# Stage 1 synthetic native runner. The owner must authorize the exact revision and digests before execution.
set -euo pipefail
umask 077

mode=${1:---native}
case "$mode" in
  --native|--offline-only|--archive-only|--unified|--unified-diagnostic|--rem01-only) [[ $# -le 1 ]] ;;
  *) printf 'Usage: %s [--offline-only|--archive-only|--native|--unified|--unified-diagnostic|--rem01-only]\n' "$0" >&2; exit 64 ;;
esac

[[ $mode == --offline-only || ${STAGE1_NATIVE_ALLOW:-} == disposable-only ]] || { echo 'Exact native authorization required.' >&2; exit 64; }
rev=${STAGE1_NATIVE_REV:?approved full commit ID}
tree=${STAGE1_NATIVE_TREE:?approved Git tree ID}
runner_sha=${STAGE1_NATIVE_RUNNER_SHA256:?approved runner SHA-256}
stage1_python=${STAGE1_NATIVE_PYTHON:?pinned Python 3.12 with psycopg 3.2.13}
kernel=${STAGE1_NATIVE_KERNEL:?pinned public DE440s file}
public_dir=${STAGE1_OFFLINE_PUBLIC_DIR:?directory containing the pinned OC-001 publications}
pdf_wheel=${STAGE1_OFFLINE_PDF_WHEEL:?pinned pypdf 6.1.1 wheel}
node=${STAGE1_OFFLINE_NODE:?exact Node executable for the offline VM regression}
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
[[ $public_dir == /* && -d $public_dir ]]
[[ $pdf_wheel == /* && -f $pdf_wheel ]]
[[ $node == /*/node && -f $node && -x $node ]]
[[ $(sha256sum < "$public_dir/EnglishRP2627.zip" | cut -d' ' -f1) == fe3cb9fc27647fafc92cedfab3e25d53d19bbfb49e4949a8436312641174a835 ]]
[[ $(sha256sum < "$public_dir/iskcon-2026.html" | cut -d' ' -f1) == fb5c572c1a6b9e19e7b4ac0f2a1aee8381017ac9c23b7f4d47bbe76e789d200b ]]
[[ $(sha256sum < "$pdf_wheel" | cut -d' ' -f1) == 7781f99493208a37a7d4275601d883e19af24e62a525c25844d22157c2e4cde7 ]]
[[ $(sha256sum < "$node" | cut -d' ' -f1) == d931c649850ffa7155b8ceffb400dc916ef325866e509cc52ae36e33e8fbb9a9 ]]
image=sha256:ff87138949ad9a46f32ff23bd6852b52ce024a13dffe9b4087be98292cdd3b4f
work=$(mktemp -d /tmp/dincharya-stage1-native.XXXXXXXX)
run=${work##*.}
cid=
cleanup() {
  local rc=$?
  if [[ $cid =~ ^[0-9a-f]{64}$ ]]; then
    docker stop --time 20 "$cid" >/dev/null || rc=1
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
  if [[ $group == gateway || $group == unified-stage1-gateway ||
        $group == unified-gateway || $group == unified-rem01 ]]; then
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
  # PostgreSQL removes its socket and lock file during shutdown. Force-removing
  # the process leaves both files in the gateway's sticky host bind directory.
  docker stop --time 20 "$cid" >/dev/null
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
install_unified() {
  install_exact
  local ext=database/experimental/unified ordinal=0 pin migration
  local -a migration_files=("$work/source/$ext/"*.sql)
  [[ ${#migration_files[@]} -ge 8 ]]
  while read -r pin migration; do
    [[ $ordinal -lt ${#migration_files[@]} && "$work/source/$ext/$migration" == "${migration_files[ordinal]}" ]]
    [[ $migration == "e0035_$(printf '%02d' "$ordinal")"_*.sql && $migration =~ ^e0035_[0-9]{2}_[a-z0-9_]+\.sql$ ]]
    [[ $pin =~ ^[0-9a-f]{64}$ && $(sha256sum < "$work/source/$ext/$migration" | cut -d' ' -f1) == "$pin" ]]
    psql_candidate -f "/candidate/$ext/$migration"
    ordinal=$((ordinal+1))
  done < "$work/source/$ext/MANIFEST.sha256"
  [[ $ordinal == ${#migration_files[@]} ]]
}

require_label() { grep -qF "$1" "$2"; }

printf 'commit %s\ntree %s\nrunner_sha256 %s\npg_image %s\npg_version_num %s\n' \
  "$rev" "$tree" "$runner_sha" "$image" 170011 > "$evidence/source.txt"

run_archive() {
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
}
if [[ $mode == --archive-only ]]; then
  [[ $(docker image inspect --format '{{.Id}}' "$image") == "$image" ]]
  run_archive
  printf 'PASS targeted archive group with disposable container removed\n' > "$evidence/summary.txt"
  exit 0
fi

run_rem01() {
  boot unified-rem01
  install_unified > "$evidence/unified-rem01-migrations.log" 2>&1
  env -i PATH=/usr/bin:/bin TMPDIR="$work" STAGE1_NATIVE_ALLOW=disposable-only \
    PYTHONPATH="$work/source" "$stage1_python" -B \
    "$work/source/tests/experimental_unified/rem01_on_runner_socket.py" "$work/gateway-socket" \
    > "$evidence/unified-rem01.log" 2>&1
  stop_group
  rmdir -- "$work/gateway-socket"
}
if [[ $mode == --rem01-only ]]; then
  [[ $(docker image inspect --format '{{.Id}}' "$image") == "$image" ]]
  run_rem01
  printf 'PASS targeted REM-01 group with disposable container removed\n' > "$evidence/summary.txt"
  exit 0
fi

# The authoritative suite exercises actual synthetic sockets inside a fresh loopback-only namespace.
offline_sets=()
if [[ $mode == --unified || $mode == --unified-diagnostic ]]; then offline_sets=(tests tests/panchang tests/experimental_unified); fi
timeout --kill-after=30s 35m unshare --user --map-root-user --net -- \
  env -i PATH="${node%/*}:/usr/sbin:/usr/bin:/sbin:/bin" TMPDIR="$work" PYTHONDONTWRITEBYTECODE=1 \
  DINCHARYA_PUBLIC_DE440S="$kernel" DINCHARYA_OC001_PUBLIC_DIR="$public_dir" \
  PYTHONPATH="$work/source:$work/source/tests:$pdf_wheel" /bin/bash --noprofile --norc -e -c '
    ip link set dev lo up
    test "$(ip -o link show | cut -d: -f2 | tr -d " ")" = lo
    test -z "$(ip route show)"
    exec "$@"
  ' stage1-offline "$stage1_python" -Bu "$work/source/tests/run_offline_gates.py" "${offline_sets[@]}" \
  > "$evidence/offline.log" 2>&1
grep -Fxq 'GATES: OK' "$evidence/offline.log"
grep -Fxq 'SET tests: Ran 871 tests (failures=0 errors=0 skipped=0)' "$evidence/offline.log"
grep -Fxq 'SET tests/panchang: Ran 86 tests (failures=0 errors=0 skipped=0)' "$evidence/offline.log"
if [[ $mode == --unified || $mode == --unified-diagnostic ]]; then
  grep -Fxq 'SET tests/experimental_unified: Ran 164 tests (failures=0 errors=0 skipped=0)' "$evidence/offline.log"
fi
if [[ $mode == --offline-only ]]; then
  printf 'PASS offline gate with no skipped tests\n' > "$evidence/summary.txt"
  exit 0
fi
[[ $(docker image inspect --format '{{.Id}}' "$image") == "$image" ]]

check_contract_labels() {
  sed -nE 's/^(.*NOTICE: +([0-9A-Z]{5}: )?)?PASS ((C0|OD|OV|WH|JR|JS|DG|PRV)-[0-9]+[a-z]*)( |$).*/\3/p' \
    "$1" | LC_ALL=C sort > "$2"
  LC_ALL=C sort "$work/source/tests/experimental_stage1/contract/EXPECTED_LABEL_IDS.txt" |
    diff - "$2"
}

boot contract
install_exact > "$evidence/contract-migrations.log" 2>&1
psql_candidate -f "$suite/contract/run_all.psql" > "$evidence/contract.log" 2>&1
check_contract_labels "$evidence/contract.log" "$evidence/contract-labels.txt"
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
  LC_ALL=C sort > "$evidence/lunar-guard-observed.txt"
lu10=LU-10-unqualified-lunar-occurrence-enabling-write-refused-P2001-for-a-production-like-session
{
  cat "$work/source/tests/experimental_stage1/contract/lunar/EXPECTED_LABELS.txt"
  printf '%s\n' "$lu10"
} | LC_ALL=C sort | diff - "$evidence/lunar-guard-observed.txt"
grep -Fxv "$lu10" "$evidence/lunar-guard-observed.txt" > "$evidence/lunar-guard-labels.txt"
sed -nE 's/^.*NOTICE: +([0-9A-Z]{5}: )?(SQLSTATE LU-10-.*)$/\2/p' "$evidence/lunar-guard.log" \
  > "$evidence/lunar-required-gates.txt"
[[ $(<"$evidence/lunar-required-gates.txt") == "SQLSTATE $lu10 got P2001 want P2001 message [lunar profile lacks deployment authority]" ]]
stop_group

run_contention() {
  local group=$1 install=$2
  boot "$group"
  "$install" > "$evidence/$group-migrations.log" 2>&1
  docker exec -e STAGE1_NATIVE_ALLOW=disposable-only -e PGHOST=/var/run/postgresql -e PGPORT=5432 \
    -e PGDATABASE="$candidate" -e PGUSER=postgres "$cid" \
    bash "$suite/contract/concurrency/run_two_session.sh" > "$evidence/$group.log" 2>&1
  sed -n 's/^PASS \(concurrency-.*\)$/\1/p' "$evidence/$group.log" |
    LC_ALL=C sort > "$evidence/$group-labels.txt"
  printf '%s\n' concurrency-ordinary concurrency-override | diff - "$evidence/$group-labels.txt"
  stop_group
}
run_gateway() {
  local group=$1 install=$2
  boot "$group"
  "$install" > "$evidence/$group-migrations.log" 2>&1
  env -i PATH=/usr/bin:/bin TMPDIR="$work" STAGE1_NATIVE_ALLOW=disposable-only \
    PYTHONPATH="$work/source" "$stage1_python" -B \
    "$work/source/tests/experimental_stage1/native/gateway_journey.py" "$work/gateway-socket" > "$evidence/$group.log" 2>&1
  sed -n 's/^PASS \(gateway-.*\)$/\1/p' "$evidence/$group.log" |
    LC_ALL=C sort > "$evidence/$group-labels.txt"
  LC_ALL=C sort "$work/source/tests/experimental_stage1/native/GATEWAY_EXPECTED_LABELS.txt" |
    diff - "$evidence/$group-labels.txt"
  [[ $(wc -l < "$evidence/$group-labels.txt") == 11 ]]
  stop_group
  rmdir -- "$work/gateway-socket"
}
run_contention concurrency install_exact
run_gateway gateway install_exact

run_archive

if [[ $mode == --unified || $mode == --unified-diagnostic ]]; then
  boot unified-stage1-contract
  install_unified > "$evidence/unified-stage1-contract-migrations.log" 2>&1
  psql_candidate -f /candidate/tests/experimental_unified/stage1_contract_regression.sql \
    > "$evidence/unified-stage1-contract.log" 2>&1
  check_contract_labels "$evidence/unified-stage1-contract.log" "$evidence/unified-stage1-contract-labels.txt"
  stop_group
  run_contention unified-stage1-concurrency install_unified
  run_gateway unified-stage1-gateway install_unified

  boot unified
  install_unified > "$evidence/unified-migrations.log" 2>&1
  psql_candidate -f "$suite/planner/00_run_all.sql" > "$evidence/unified-stage1-planner.log" 2>&1
  psql_candidate -f "$suite/lunar_regression/run_lunar_regression.sql" > "$evidence/unified-stage1-lunar.log" 2>&1
  psql_candidate -f "$suite/contract/lunar/run_lunar_contract.sql" > "$evidence/unified-stage1-lunar-guard.log" 2>&1
  for group in planner lunar lunar-guard; do
    sed -nE 's/^.*NOTICE: +([0-9A-Z]{5}: )?PASS ([^ ]+).*$/\2/p' "$evidence/unified-stage1-$group.log" |
      LC_ALL=C sort > "$evidence/unified-stage1-$group-labels.txt"
    if [[ $group == lunar-guard ]]; then
      printf '%s\n' "$lu10" > "$evidence/unified-lunar-required-label.txt"
      cat "$evidence/lunar-guard-labels.txt" "$evidence/unified-lunar-required-label.txt" |
        LC_ALL=C sort | diff - "$evidence/unified-stage1-$group-labels.txt"
      grep -Fq "SQLSTATE $lu10 got P2001 want P2001 message [lunar profile lacks deployment authority]" \
        "$evidence/unified-stage1-$group.log"
    else
      diff "$evidence/$group-labels.txt" "$evidence/unified-stage1-$group-labels.txt"
    fi
  done
  diagnostic=()
  diagnostic_status=0
  if [[ $mode == --unified-diagnostic ]]; then diagnostic=(--diagnostic); fi
  docker exec -e STAGE1_NATIVE_ALLOW=disposable-only -e PGHOST=/var/run/postgresql -e PGPORT=5432 \
    -e PGDATABASE="$candidate" -e PGUSER=postgres "$cid" \
    bash /candidate/tests/experimental_unified/run_native.sh "${diagnostic[@]}" > "$evidence/unified-review.log" 2>&1 ||
    { [[ $mode == --unified-diagnostic ]] || exit 1; diagnostic_status=1; }
  stop_group

  boot unified-gateway
  install_unified > "$evidence/unified-gateway-migrations.log" 2>&1
  env -i PATH=/usr/bin:/bin TMPDIR="$work" STAGE1_NATIVE_ALLOW=disposable-only \
    PYTHONPATH="$work/source" "$stage1_python" -B \
    "$work/source/tests/experimental_unified/gateway_journey.py" "$work/gateway-socket" \
    > "$evidence/unified-gateway.log" 2>&1 ||
    { [[ $mode == --unified-diagnostic ]] || exit 1; gateway_failed=1; diagnostic_status=1; }
  if [[ ${gateway_failed:-0} == 0 ]]; then
    docker exec -e STAGE1_NATIVE_ALLOW=disposable-only -e PGHOST=/var/run/postgresql -e PGPORT=5432 \
    -e PGUSER=postgres "$cid" bash /candidate/tests/experimental_unified/archive_roundtrip.sh \
    > "$evidence/unified-archive.log" 2>&1 ||
    { [[ $mode == --unified-diagnostic ]] || exit 1; diagnostic_status=1; }
  else
    printf 'Archive diagnostic requires the completed gateway journey fixture.\n' > "$evidence/unified-archive.log"
  fi
  sed -nE 's/^(.*NOTICE: +([0-9A-Z]{5}: )?)?PASS (UN-[^ ]+)( |$).*/\3/p' \
    "$evidence/unified-gateway.log" "$evidence/unified-archive.log" | LC_ALL=C sort > "$evidence/unified-journey-labels.txt"
  LC_ALL=C sort "$work/source/tests/experimental_unified/JOURNEY_EXPECTED_LABELS.txt" |
    diff - "$evidence/unified-journey-labels.txt" ||
    { [[ $mode == --unified-diagnostic ]] || exit 1; diagnostic_status=1; }
  stop_group

  rmdir -- "$work/gateway-socket"
  run_rem01
  if [[ $mode == --unified-diagnostic ]]; then
    printf 'DIAGNOSTIC only, incomplete acceptance evidence, result %s\n' "$diagnostic_status" > "$evidence/unified-summary.txt"
    exit "$diagnostic_status"
  fi
  printf 'PASS unified development groups and seven REM-01 assertions\n' > "$evidence/unified-summary.txt"
fi

printf 'PASS native groups with all disposable containers removed\n' > "$evidence/summary.txt"
