#!/bin/bash
# Two-session paired post-write, pre-commit contention on a freshly migrated disposable candidate. Called LAST by run_native.sh.
# Session A (gateway) runs the real approval beta.journal_decide_occurrence for a four-member paired batch and, after ALL
# member writes, stays in its open transaction (post-write, pre-commit). Session B (worker) runs the real beta.roll_forward() and queues on A's advisory lock. A third
# session observes pg_locks and pg_stat_activity. No failure is injected and no trigger is disabled. Labels are printed by
# the SQL files as NOTICE lines. Synthetic data only.
set -euo pipefail
umask 077
[[ ${STAGE1_NATIVE_ALLOW:-} == disposable-only &&
   ${PGDATABASE:-} == dincharya_personal_candidate && ${PGUSER:-} == postgres && ${PGPORT:-} == 5432 &&
   ${PGHOST:-} == /var/run/postgresql && -S $PGHOST/.s.PGSQL.$PGPORT ]] || {
  printf 'A separately authorized disposable Stage 1 runner socket is required.\n' >&2
  exit 64
}
unset PGSERVICE PGSERVICEFILE PGOPTIONS PGHOSTADDR
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
psql_cmd=(psql -Xq -v ON_ERROR_STOP=1 -v VERBOSITY=verbose)
work=$(mktemp -d "${TMPDIR:-/tmp}/paired-race.XXXXXXXX")
gate=7770001
declare -A children=()
cleanup() {
  local rc=$? child
  for child in "${!children[@]}"; do kill "$child" 2>/dev/null || true; wait "$child" 2>/dev/null || true; done
  if [[ $rc != 0 ]]; then
    for log in "$work"/*.log; do
      if [[ -s $log ]]; then printf 'race log %s\n' "${log##*/}"; cat -- "$log"; fi
    done
  fi
  rm -rf -- "$work"
  return "$rc"
}
trap cleanup EXIT
query() { "${psql_cmd[@]}" -At -c "$1"; }
fail() { printf 'FAIL paired-race: %s\n' "$*" >&2; exit 1; }
await_file() {
  local i
  for ((i=0; i<150; i++)); do [[ -s $1 ]] && return 0; sleep .2; done
  fail "file never written: ${1##*/}"
}
await_count() {
  local want=$1 sql=$2 got i
  for ((i=0; i<150; i++)); do
    got=$(query "$sql")
    [[ $got == "$want" ]] && return 0
    sleep .2
  done
  fail "condition not reached: $sql"
}

"${psql_cmd[@]}" -f "$here/race_setup.sql"
offer=$(query 'SELECT id FROM beta.occurrence_offer')
rule=$(query "SELECT t_lr.fid('pr')")
[[ $offer =~ ^[0-9a-f-]{36}$ && $rule =~ ^[0-9a-f-]{36}$ ]] || fail 'fixture identifiers missing'
op=00000000-0000-4c35-8000-0000000000a1
deadlocks0=$(query 'SELECT deadlocks FROM pg_stat_database WHERE datname=current_database()')

"${psql_cmd[@]}" -v "pidfile=$work/h.pid" -f "$here/race_session_holder.sql" > "$work/h.log" 2>&1 &
hpid=$!; children[$hpid]=holder
await_file "$work/h.pid"; holder=$(<"$work/h.pid")

"${psql_cmd[@]}" -v "pidfile=$work/a.pid" -v "outfile=$work/a.out" -v "seenfile=$work/a.seen" \
  -v "op=$op" -v "offer=$offer" -v "rule=$rule" -f "$here/race_session_approve.sql" > "$work/a.log" 2>&1 &
apid_job=$!; children[$apid_job]=approver
await_file "$work/a.pid"; apid=$(<"$work/a.pid")
await_file "$work/a.seen"
# A is post-write, pre-commit: all its writes exist, its transaction is open, and it waits on the gate key (not on 18890421).
await_count 1 "SELECT count(*) FROM pg_locks WHERE pid=$apid AND NOT granted AND locktype='advisory' AND objid=$gate"

"${psql_cmd[@]}" -v "pidfile=$work/b.pid" -v "outfile=$work/b.out" -f "$here/race_session_worker.sql" > "$work/b.log" 2>&1 &
bpid_job=$!; children[$bpid_job]=worker
await_file "$work/b.pid"; bpid=$(<"$work/b.pid")
await_count 1 "SELECT count(*) FROM pg_locks WHERE pid=$bpid AND NOT granted AND locktype='advisory' AND classid=0
  AND objid=18890421 AND objsubid=1"

"${psql_cmd[@]}" -v "apid=$apid" -v "bpid=$bpid" -v "rule=$rule" -v "gate=$gate" -f "$here/race_observe.sql"

# Release A: cancel the gate holder; A commits and B proceeds.
[[ $(query "SELECT pg_cancel_backend($holder)") == t ]] || fail 'gate holder cancellation failed'
holder_status=0; wait "$hpid" || holder_status=$?; unset 'children[$hpid]'
[[ $holder_status != 0 ]] && grep -q '57014' "$work/h.log" || fail 'gate holder did not end by cancellation'
astatus=0; wait "$apid_job" || astatus=$?; unset 'children[$apid_job]'
bstatus=0; wait "$bpid_job" || bstatus=$?; unset 'children[$bpid_job]'
aout=$(<"$work/a.out"); seen=$(<"$work/a.seen")
bout=$(cat "$work/b.out" 2>/dev/null || true)
if grep -Eqi '40P01|deadlock detected' "$work/a.log" "$work/b.log"; then fail 'deadlock reported'; fi
"${psql_cmd[@]}" -v "rule=$rule" -v "astatus=$astatus" -v "bstatus=$bstatus" -v "aout=$aout" -v "bout=$bout" \
  -v "seen=$seen" -v "deadlocks0=$deadlocks0" -f "$here/race_verify.sql"
