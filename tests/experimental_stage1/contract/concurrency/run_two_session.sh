#!/usr/bin/env bash
# Native-only synthetic concurrency test. The consolidated runner supplies a dedicated private socket.
set -euo pipefail
umask 077
scenario=${1:-both}
case "$scenario" in
  ordinary|override|both) [[ ${PGDATABASE:-} == dincharya_personal_candidate ]] || exit 64 ;;
  claim-fence)
    [[ ${PGDATABASE:-} =~ ^rh_disposable_[a-z0-9_]{1,40}$ && ${STAGE1_ARCHIVE_SHA:-} =~ ^[0-9a-f]{64}$
       && ${STAGE1_RESTORE_OPERATION:-} =~ ^[0-9a-f-]{36}$ ]] || exit 64 ;;
  *) exit 64 ;;
esac
[[ ${STAGE1_NATIVE_ALLOW:-} == disposable-only
   && ${PGHOST:-} == /* && -S $PGHOST/.s.PGSQL.${PGPORT:-} && ${PGUSER:-} == postgres ]] || {
  echo 'Disposable Stage 1 PostgreSQL socket required.' >&2
  exit 64
}
unset PGSERVICE PGSERVICEFILE PGHOSTADDR PGOPTIONS
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
psql_cmd=(psql -Xq -v ON_ERROR_STOP=1 -v VERBOSITY=verbose)
work=$(mktemp -d "${TMPDIR:-/tmp}/stage1-concurrency.XXXXXXXX")
declare -A children=()
claim_membership=0

wait_child() {
  local pid=$1 status=0
  wait "$pid" || status=$?
  printf 'child %s exit %s\n' "${children[$pid]}" "$status"
  unset 'children[$pid]'
  return "$status"
}

cleanup() {
  local child log rc=$?
  for child in "${!children[@]}"; do
    kill "$child" 2>/dev/null || true
    wait_child "$child" || true
  done
  for log in "$work"/*.log; do
    [[ -s $log ]] || continue
    printf 'child log %s\n' "${log##*/}"
    cat -- "$log"
  done
  if (( claim_membership )); then
    query 'REVOKE personal_journal_delivery_test FROM personal_worker' || rc=1
  fi
  rm -rf -- "$work" || rc=1
  return "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

query() { "${psql_cmd[@]}" -At -c "$1"; }
fail() { printf 'FAIL %s\n' "$*" >&2; exit 1; }
await_pid() {
  local value
  for ((i=0; i<80; i++)); do
    if [[ -s $1 ]]; then
      read -r value < "$1" || continue
      [[ $value =~ ^[1-9][0-9]*$ ]] || fail 'malformed session PID'
      echo "$value"
      return
    fi
    sleep .2
  done
  fail 'session PID was never recorded'
}

run_pair() {
  local name=$1 key=$2 expected=$3 base="$work/$1"
  local hpid dpid wpid holder decision worker queued=0 before
  local second=session_roll_forward.sql
  local -a extra=()
  if [[ $name == claim-fence ]]; then
    second=session_fence.sql
    extra=(-v "digest=$STAGE1_ARCHIVE_SHA" -v "operation=$STAGE1_RESTORE_OPERATION")
  fi
  before=$(query 'SELECT deadlocks FROM pg_stat_database WHERE datname=current_database()')
  "${psql_cmd[@]}" -v "pidfile=$base.h.pid" -f "$here/session_holder.sql" >"$base.h.log" 2>&1 &
  hpid=$!; children[$hpid]="$name holder"
  holder=$(await_pid "$base.h.pid")

  "${psql_cmd[@]}" -v "pidfile=$base.d.pid" -v "outfile=$base.d.out" -f "$here/session_decide_$name.sql" >"$base.d.log" 2>&1 &
  dpid=$!; children[$dpid]="$name decision"
  decision=$(await_pid "$base.d.pid")
  if [[ $name == claim-fence ]]; then
    # Ensure the claim runs before authority is fenced, while observing both waiters.
    for ((i=0; i<60; i++)); do
      queued=$(query "SELECT count(*) FROM pg_locks WHERE pid=$decision AND locktype='advisory'
        AND NOT granted AND objid=18890421 AND classid=0 AND objsubid=1")
      [[ $queued == 1 ]] && break
      if ! kill -0 "$dpid" 2>/dev/null; then
        wait_child "$dpid" || true
        fail 'claim exited before reaching the advisory queue'
      fi
      sleep .2
    done
    [[ $queued == 1 ]] || fail 'claim did not queue'
  fi
  "${psql_cmd[@]}" -v "pidfile=$base.w.pid" -v "outfile=$base.w.out" "${extra[@]}" -f "$here/$second" >"$base.w.log" 2>&1 &
  wpid=$!; children[$wpid]="$name counterpart"
  worker=$(await_pid "$base.w.pid")
  for ((i=0; i<60; i++)); do
    queued=$(query "SELECT count(*) FROM pg_locks WHERE pid IN ($decision,$worker) AND locktype='advisory'
       AND NOT granted AND objid=18890421 AND classid=0 AND objsubid=1")
    [[ $queued == 2 ]] && break
    sleep .2
  done
  [[ $queued == 2 ]] || fail "$name: both contenders did not queue"
  "${psql_cmd[@]}" -v "holder=$holder" -v "d=$decision" -v "r=$worker" -f "$here/observe.sql"
  [[ $(query "SELECT pg_cancel_backend($holder)") == t ]] || fail 'holder cancellation failed'
  if wait_child "$hpid"; then fail 'holder did not report cancellation'; fi
  grep -q '57014' "$base.h.log" || fail 'holder exited for a reason other than cancellation'
  wait_child "$dpid" || fail "$name decision failed"
  wait_child "$wpid" || fail "$name counterpart failed"
  if grep -Eqi '40P01|deadlock detected' "$base.d.log" "$base.w.log"; then fail "$name deadlock"; fi
  [[ $(<"$base.d.out") == "$expected" ]] || fail "$name unexpected response status"
  if [[ $name == claim-fence ]]; then
    [[ $(query "SELECT count(*) FROM beta.authority a
      JOIN beta.recovery_epoch_fence f ON f.epoch=a.epoch
      JOIN e0034_restore.fence_validation b ON b.archive='beta' AND b.prior_epoch=f.prior_epoch
      JOIN e0034_restore.validation_run v ON v.id=b.validation_id
      WHERE NOT a.enabled AND v.operation_id='$STAGE1_RESTORE_OPERATION' AND v.archive_sha256='$STAGE1_ARCHIVE_SHA'") == 1 ]] \
      || fail 'claim-fence missing committed archive-bound fence'
  else
    [[ $(query "SELECT outcome FROM beta.journal_operation WHERE operation=(SELECT v::uuid FROM t_c.fx WHERE k='$key')") == "$expected" ]] \
      || fail "$name missing or unexpected journal marker"
  fi
  sleep 2
  [[ $(query 'SELECT deadlocks FROM pg_stat_database WHERE datname=current_database()') == "$before" ]] || fail "$name deadlock count"
  printf 'PASS concurrency-%s\n' "$name"
}

[[ $(query "SELECT (current_setting('server_version_num')::int/10000=17 AND current_setting('is_superuser')='on'
 AND inet_server_addr() IS NULL AND to_regprocedure('beta.journal_decide_override(uuid,bigint,bigint,uuid,bigint)') IS NOT NULL)::int") == 1 ]]   || fail 'expected installed experimental schema on a private PG17 socket'
if [[ $scenario == claim-fence ]]; then
  [[ $(query "SELECT (has_function_privilege('personal_worker','beta.journal_test_claim()','EXECUTE')
    AND NOT has_function_privilege('personal_worker','beta.claim()','EXECUTE')
    AND NOT pg_has_role('personal_worker','personal_journal_delivery_test','MEMBER'))::int") == 1 ]] \
    || fail 'unexpected worker claim privileges or test membership'
  query 'GRANT personal_journal_delivery_test TO personal_worker'
  claim_membership=1
  run_pair claim-fence none 0
  query 'REVOKE personal_journal_delivery_test FROM personal_worker'
  claim_membership=0
  exit 0
fi
"${psql_cmd[@]}" -f "$here/../01_setup.sql"
"${psql_cmd[@]}" -f "$here/fixture.sql"
if [[ $scenario == both || $scenario == ordinary ]]; then run_pair ordinary ord_op replaced; fi
if [[ $scenario == both || $scenario == override ]]; then run_pair override ovr_op active; fi
"${psql_cmd[@]}" -f "$here/../99_teardown.sql"
