#!/usr/bin/env bash
# EXPERIMENTAL STAGE 1 CONTRACT -- NOT EXECUTED. NATIVE-ONLY two-session lock-order test. Requires explicit authorization,
# a DISPOSABLE PostgreSQL 17 candidate (migrations 0001..0033 + e0034_00..09), a superuser connection, and nothing else running
# against that database. It does not touch any protected checkout or evidence directory.
#
#   PGDATABASE=dincharya_personal_candidate PGUSER=<superuser> ./run_two_session.sh [ordinary|override|both]
#
# Scenario ordinary: ordinary approval_consumption (a REPLACE: locks the ACTIVE target row FOR UPDATE) versus roll_forward.
# Scenario override: override approval (offer consume, guard, stamp)                                     versus roll_forward.
# Protocol (per scenario, on a fresh fixture):
#   1. a holder session takes pg_advisory_xact_lock(18890421) and holds it;
#   2. the decision session and the worker session start and BOTH queue on the lock;
#   3. observe.sql records the lock-wait query (wait_event=advisory, queued on 18890421, backend_xid NULL, no row lock) -- the proof
#      that neither contender took a row lock before the advisory lock;
#   4. the holder commits; both contenders must finish with exit status 0, no 40P01 and no "deadlock detected" in any output,
#      and pg_stat_database.deadlocks must be unchanged (statistics can lag ~1 s; the script sleeps before reading).
# Exit status 0 = every check passed. Output: ./run_two_session.log. This script does not claim deadlock freedom; it records
# evidence for two interleavings.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCEN="${1:-both}"
P=(psql -X -q -v ON_ERROR_STOP=1)
TMP="$(mktemp -d)"; LOG="$HERE/run_two_session.log"; : > "$LOG"
fail=0
say(){ echo "$*" | tee -a "$LOG"; }
chk(){ if [ "$2" = "ok" ]; then say "PASS $1"; else say "FAIL $1: $3"; fail=1; fi; }
db_deadlocks(){ "${P[@]}" -At -c "SELECT deadlocks FROM pg_stat_database WHERE datname=current_database()"; }
wait_file(){ for _ in $(seq 1 100); do [ -s "$1" ] || [ -e "$1" ] && return 0; sleep 0.2; done; return 1; }

one_scenario(){   # $1 = ordinary|override
  local sc="$1" decide="$HERE/session_decide_$1.sql" key; key="$([ "$1" = ordinary ] && echo ord_op || echo ovr_op)"
  local before; before="$(db_deadlocks)"
  "${P[@]}" -v hold=20 -v pidfile="$TMP/h.pid" -v readyfile="$TMP/h.ready" -f "$HERE/session_holder.sql" >>"$LOG" 2>&1 & hp=$!
  wait_file "$TMP/h.ready" || { chk "$sc holder ready" bad "holder never took the lock"; return; }
  "${P[@]}" -v pidfile="$TMP/d.pid" -v outfile="$TMP/d.out" -f "$decide" >"$TMP/d.err" 2>&1 & dp=$!
  "${P[@]}" -v pidfile="$TMP/r.pid" -v outfile="$TMP/r.out" -f "$HERE/session_roll_forward.sql" >"$TMP/r.err" 2>&1 & rp=$!
  wait_file "$TMP/d.pid"; wait_file "$TMP/r.pid"
  # poll until both contenders are queued on the advisory lock
  local q=0
  for _ in $(seq 1 60); do
    q="$("${P[@]}" -At -c "SELECT count(*) FROM pg_locks WHERE locktype='advisory' AND NOT granted AND objid=18890421 AND classid=0 AND objsubid=1")"
    [ "$q" = "2" ] && break; sleep 0.2
  done
  chk "$sc both contenders queued on 18890421" "$([ "$q" = 2 ] && echo ok || echo bad)" "queued=$q"
  "${P[@]}" -v holder="$(cat "$TMP/h.pid")" -v d="$(cat "$TMP/d.pid")" -v r="$(cat "$TMP/r.pid")" -f "$HERE/observe.sql" >>"$LOG" 2>&1
  chk "$sc lock-wait query: lock first, no row lock, no xid" "$([ $? = 0 ] && echo ok || echo bad)" "see observe output in $LOG"
  wait "$hp"; wait "$dp"; ed=$?; wait "$rp"; er=$?
  chk "$sc decision session exit status" "$([ "$ed" = 0 ] && echo ok || echo bad)" "exit $ed: $(tail -n 3 "$TMP/d.err")"
  chk "$sc roll_forward session exit status" "$([ "$er" = 0 ] && echo ok || echo bad)" "exit $er: $(tail -n 3 "$TMP/r.err")"
  cat "$TMP/d.err" "$TMP/r.err" >>"$LOG"
  chk "$sc no 40P01 / deadlock text in session output" "$(! grep -Eqi '40P01|deadlock detected' "$TMP/d.err" "$TMP/r.err" && echo ok || echo bad)" "deadlock text found"
  sleep 2
  local after; after="$(db_deadlocks)"
  chk "$sc pg_stat_database.deadlocks unchanged" "$([ "$before" = "$after" ] && echo ok || echo bad)" "$before -> $after"
  local status; status="$(tr -d '[:space:]' < "$TMP/d.out")"
  say "INFO $sc decision status='$status'"
  chk "$sc decision committed exactly one journal marker" "$("${P[@]}" -At -c "SELECT (count(*)=1)::text FROM beta.journal_operation WHERE operation=(SELECT v::uuid FROM t_c.fx WHERE k='$key')" | grep -q t && echo ok || echo bad)" "marker count"
  rm -f "$TMP"/*
}
"${P[@]}" -f "$HERE/../01_setup.sql" >>"$LOG" 2>&1 || { say "FAIL setup"; exit 1; }
"${P[@]}" -f "$HERE/fixture.sql" >>"$LOG" 2>&1 || { say "FAIL fixture"; exit 1; }
[ "$SCEN" = both ] || [ "$SCEN" = ordinary ] && one_scenario ordinary
[ "$SCEN" = both ] || [ "$SCEN" = override ] && one_scenario override
"${P[@]}" -f "$HERE/../99_teardown.sql" >>"$LOG" 2>&1
say "$([ $fail = 0 ] && echo 'ALL CHECKS PASSED (evidence for two interleavings only; NOT a deadlock-freedom proof)' || echo 'FAILED')"
exit $fail
