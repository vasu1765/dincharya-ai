#!/bin/bash
# Attended launcher for ONE disposable native attempt of the unified M2 candidate (owner-authorized, bounded).
#   attended_launch.sh --rem01-only  verify and run the seven original REM-01 assertions on a fresh unified database
#   attended_launch.sh --preflight   verify everything, start nothing (no PostgreSQL, no evidence directory)
#   attended_launch.sh --run         verify, run `run_stage1.sh --unified`, snapshot, clean up
# Required environment: UNIFIED_ATTEMPT (1..3), UNIFIED_REV, UNIFIED_TREE, UNIFIED_PACKET (path of the execution request that
# lists the pinned checksums). Run it from the CLEAN DETACHED checkout of the candidate (git worktree add --detach).
# It never reads a credential, a protected database or an archive, and it only removes resources the attempt created.
set -euo pipefail
umask 077

mode=${1:-}
[[ $mode == --preflight || $mode == --run || $mode == --diagnostic || $mode == --rem01-only ]] || { echo 'Usage: attended_launch.sh --preflight|--run|--diagnostic|--rem01-only' >&2; exit 64; }
attempt=${UNIFIED_ATTEMPT:?attempt number 1..3}
rev=${UNIFIED_REV:?candidate commit}
tree=${UNIFIED_TREE:?candidate tree}
packet=${UNIFIED_PACKET:?path of the execution request with the pinned checksums}
[[ $attempt =~ ^[1-3]$ && $rev =~ ^[0-9a-f]{40}$ && $tree =~ ^[0-9a-f]{40}$ && $packet == /* && -f $packet ]]

# Pinned constants.
max_minutes=60
daemon_id=${UNIFIED_DAEMON_ID:-44c1ef83-c50e-4ecc-8f19-4b112bc40f29}
image=sha256:ff87138949ad9a46f32ff23bd6852b52ce024a13dffe9b4087be98292cdd3b4f
stop_file=$HOME/.local/state/dincharya-personal/operator/STOP
protected=(dincharya-personal-db-1 dincharya-personal-relay-1 dincharya-ai-postgres-1 dincharya-ai-n8n-1)
py=${UNIFIED_PYTHON:-/home/vasu1765/venvs/m2-context-safe/bin/python}
kernel=${UNIFIED_KERNEL:-$HOME/.local/state/dincharya-personal/operator/de440s.bsp}
public_dir=${UNIFIED_PUBLIC_DIR:-/tmp/opencode/oc001-public}
wheel=${UNIFIED_PDF_WHEEL:-/tmp/dincharya-cal006-public-research/pypdf-6.1.1-py3-none-any.whl}
node=${UNIFIED_NODE:-/home/vasu1765/.nvm/versions/node/v26.13.1/bin/node}
evidence_root=${UNIFIED_EVIDENCE_ROOT:-/home/vasu1765/dincharya-native-evidence}
label_key=org.dincharya.stage1.native

fail() { printf 'LAUNCH REFUSED: %s\n' "$*" >&2; exit 1; }
say() { printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*"; }

root=$(git rev-parse --show-toplevel)
[[ $(realpath -- "${BASH_SOURCE[0]}") == "$root/tests/experimental_unified/attended_launch.sh" ]] || fail 'run the launcher from the clean candidate checkout'

check_stop() {
  [[ -f $stop_file && ! -L $stop_file ]] || fail 'STOP file is missing'
  [[ $(stat -c '%a %u' -- "$stop_file") == "600 $(id -u)" ]] || fail 'STOP file is not mode 0600 and owner-only'
  [[ $(stat -c '%a %u' -- "$(dirname -- "$stop_file")") == "700 $(id -u)" ]] || fail 'STOP directory is not owner-only'
}
protected_snapshot() {
  local name
  for name in "${protected[@]}"; do
    docker inspect --format '{{.Name}} {{.Id}} {{.Image}} {{.State.Status}} {{.State.StartedAt}} {{.RestartCount}} {{.HostConfig.NetworkMode}}' \
      "$name" || fail "protected container $name is missing"
  done
}
residue() {
  { docker ps -aq --filter "label=$label_key"; docker network ls -q --filter "label=$label_key"
    docker volume ls -q --filter "label=$label_key"; compgen -G '/tmp/dincharya-stage1-native.*' || true; } | sed '/^$/d'
}

# 1. Authority and identity.
check_stop
[[ $(docker info --format '{{.ID}}') == "$daemon_id" ]] || fail 'Docker daemon ID differs from the pinned daemon'
[[ $(docker image inspect --format '{{.Id}}' "$image") == "$image" ]] || fail 'pinned PostgreSQL 17.11 image is not present locally'
[[ $(git rev-parse HEAD) == "$rev" && $(git rev-parse 'HEAD^{tree}') == "$tree" ]] || fail 'checkout is not the pinned revision and tree'
[[ -z $(git status --porcelain --untracked-files=all) ]] || fail 'checkout is not clean'
git symbolic-ref -q HEAD >/dev/null && fail 'checkout is not detached'
grep -Fq "\`$rev\`, Git tree \`$tree\`" "$packet" || fail 'packet does not pin this revision and tree'

# 2. Every pinned checksum of the packet against the checkout (5 artifacts, 10 e0034 files, 10 e0035 files).
verified=0
while IFS= read -r row; do
  name=${row%%$'\t'*}; want=${row##*$'\t'}
  case $name in
    e0034_*) file=database/experimental/stage1/migration/$name ;;
    e0035_*) file=database/experimental/unified/$name ;;
    *) file=$name ;;
  esac
  [[ -f $file && $(sha256sum < "$file" | cut -d' ' -f1) == "$want" ]] || fail "checksum mismatch: $file"
  verified=$((verified+1))
done < <(sed -nE 's/^\| (tests\/[^ |]+|database\/[^ |]+|e003[45]_[a-z0-9_]+\.sql)( \([^)]*\))? \| ([0-9a-f]{64}) \|$/\1\t\3/p' "$packet")
[[ $verified == 25 ]] || fail "expected 25 pinned checksums, verified $verified"
runner_sha=$(sha256sum < tests/experimental_stage1/native/run_stage1.sh | cut -d' ' -f1)
for flag in '--pull never' '--network none' '--cpus 2' '--memory 2g' '--pids-limit 256' 'size=1g' 'readonly'; do
  grep -Fq -e "$flag" tests/experimental_stage1/native/run_stage1.sh || fail "runner no longer enforces $flag"
done

# 3. Inputs, protected resources, competing operations.
[[ -x $py && -f $kernel && -d $public_dir && -f $wheel && -x $node ]] || fail 'a pinned input is missing'
before_protected=$(protected_snapshot)
if [[ -n ${UNIFIED_PROTECTED_BASELINE:-} ]]; then
  [[ -f $UNIFIED_PROTECTED_BASELINE && $before_protected == "$(<"$UNIFIED_PROTECTED_BASELINE")" ]] ||
    fail 'protected metadata differs from the prior cycle'
fi
if [[ $attempt != 1 ]]; then
  originals=("$evidence_root"/attempt-1-*/protected-before.txt)
  [[ ${#originals[@]} == 1 && -f ${originals[0]} ]] || fail 'attempt 1 protected snapshot missing'
  [[ $before_protected == "$(<"${originals[0]}")" ]] || fail 'protected metadata differs from attempt 1'
fi
[[ -z $(residue) ]] || fail 'labelled or scratch residue exists before the attempt'
pgrep -f 'run_stage1\.sh' >/dev/null && fail 'another Stage 1 runner is running'
docker ps --format '{{.Names}}' | grep -Fvx -f <(printf '%s\n' "${protected[@]}") | grep -q . && fail 'an unprotected container is running'

# 4. Window and attempt budget.
mkdir -p -m 0700 -- "$evidence_root"
window=$evidence_root/WINDOW_START
if [[ $mode != --preflight && ! -e $window ]]; then
  [[ $attempt == 1 ]] || fail 'missing original window for retry'
  date +%s > "$window"
fi
if [[ -e $window ]]; then
  remaining=$(( max_minutes*60 - ($(date +%s) - $(<"$window")) ))
  (( remaining > 600 )) || fail 'the 60 minute attended window is exhausted or has under ten minutes left'
else
  remaining=$(( max_minutes*60 ))
fi
shopt -s nullglob
used=("$evidence_root"/attempt-*)
(( ${#used[@]} < 3 )) || fail 'three attempts are already recorded'
(( attempt == ${#used[@]}+1 )) || fail 'attempt number does not follow the recorded attempts'
[[ $attempt != 3 || $mode == --run || $mode == --preflight ]] || fail 'attempt 3 is reserved for complete verification'
for d in "${used[@]}"; do [[ $d != "$evidence_root/attempt-$attempt-"* ]] || fail "attempt $attempt already has an evidence directory"; done

if [[ $mode == --preflight ]]; then
  say "PREFLIGHT OK rev=$rev tree=$tree runner_sha256=$runner_sha checksums=$verified window_remaining_s=$remaining attempts_recorded=${#used[@]}"
  exit 0
fi

# 5. Evidence and the run.
stamp=$(date -u +%Y%m%dT%H%M%SZ)
evidence=$evidence_root/attempt-$attempt-$stamp
mkdir -m 0700 -- "$evidence"
{
  say "attempt $attempt start rev=$rev tree=$tree runner_sha256=$runner_sha daemon=$daemon_id image=$image"
  say "mode=$mode deadline_utc=$(date -u -d "@$((max_minutes*60 + $(<"$window")))" +%Y-%m-%dT%H:%M:%SZ)"
  printf '%s\n' "$before_protected" > "$evidence/protected-before.txt"
  git rev-parse HEAD 'HEAD^{tree}' > "$evidence/candidate.txt"
  sha256sum tests/experimental_stage1/native/run_stage1.sh tests/experimental_unified/run_native.sh \
    database/experimental/stage1/archive_lifecycle/run_lifecycle.sh database/experimental/stage1/archive_lifecycle/MIGRATION_PINS.txt \
    > "$evidence/checksums.txt"
} | tee "$evidence/launch.log"

cleanup_attempt() {
  local c v rc=0
  for c in $(docker ps -aq --filter "label=$label_key"); do
    for v in $(docker inspect --format '{{range .Mounts}}{{if eq .Type "volume"}}{{.Name}} {{end}}{{end}}' "$c"); do
      printf '%s\n' "$v" >> "$evidence/attempt-volumes.txt"
    done
    docker rm -f "$c" >/dev/null || rc=1
  done
  [[ -s $evidence/attempt-volumes.txt ]] && while read -r v; do docker volume rm "$v" >/dev/null || rc=1; done < "$evidence/attempt-volumes.txt"
  for c in $(docker network ls -q --filter "label=$label_key"); do docker network rm "$c" >/dev/null || rc=1; done
  for c in /tmp/dincharya-stage1-native.*; do [[ -d $c ]] && rm -rf -- "$c"; done
  return "$rc"
}

run_status=0
run_mode=--unified
case $mode in
  --diagnostic) run_mode=--unified-diagnostic ;;
  --rem01-only) run_mode=--rem01-only ;;
esac
remaining=$(( max_minutes*60 + $(<"$window") - $(date +%s) ))
(( remaining > 0 )) || fail 'the attended window expired before execution'
set +e
STAGE1_NATIVE_ALLOW=disposable-only STAGE1_NATIVE_REV=$rev STAGE1_NATIVE_TREE=$tree STAGE1_NATIVE_RUNNER_SHA256=$runner_sha \
  STAGE1_NATIVE_PYTHON=$py STAGE1_NATIVE_KERNEL=$kernel STAGE1_OFFLINE_PUBLIC_DIR=$public_dir STAGE1_OFFLINE_PDF_WHEEL=$wheel \
  STAGE1_OFFLINE_NODE=$node STAGE1_NATIVE_EVIDENCE=$evidence/run \
  timeout --kill-after=60s "${remaining}s" bash tests/experimental_stage1/native/run_stage1.sh "$run_mode" \
  > "$evidence/runner.out" 2>&1
run_status=$?
set -e
[[ $run_status == 124 || $run_status == 137 ]] && say 'attended window expired; run stopped' | tee -a "$evidence/launch.log"

cleanup_status=0
cleanup_attempt >> "$evidence/launch.log" 2>&1 || cleanup_status=1
after_protected=$(protected_snapshot)
printf '%s\n' "$after_protected" > "$evidence/protected-after.txt"
protected_status=0; [[ $before_protected == "$after_protected" ]] || protected_status=1
residue_left=$(residue || true); printf '%s\n' "$residue_left" > "$evidence/residue-after.txt"
stop_status=0; check_stop || stop_status=1
{
  say "attempt $attempt run_exit=$run_status cleanup_exit=$cleanup_status protected_unchanged=$((1-protected_status)) residue_lines=$(grep -c . <<<"$residue_left" || true) stop_present=$((1-stop_status))"
  [[ -f $evidence/run/summary.txt ]] && cat "$evidence/run/summary.txt"
} | tee -a "$evidence/launch.log"
(( run_status == 0 && cleanup_status == 0 && protected_status == 0 && stop_status == 0 )) && [[ -z $residue_left ]]
