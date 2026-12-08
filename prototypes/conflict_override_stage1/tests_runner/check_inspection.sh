#!/usr/bin/env bash
# Fixture test for tests_runner/inspect_lib.sh. `docker` is a shell-function stub returning canned JSON; the real docker is never called.
set -uo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source "$here/inspect_lib.sh"
CASE=
docker() {
  [[ "$1" == inspect ]] || { echo "stub: unexpected docker subcommand $1" >&2; return 99; }
  local base='"Id":"aaa111","RestartCount":0'
  case "$CASE" in
    healthy)   echo '{'"$base"',"State":{"Status":"running","StartedAt":"T1","Health":{"Status":"healthy"}}}' ;;
    nohealth)  echo '{'"$base"',"State":{"Status":"running","StartedAt":"T1"}}' ;;
    nullhealth) echo '{'"$base"',"State":{"Status":"running","StartedAt":"T1","Health":null}}' ;;
    unhealthy) echo '{'"$base"',"State":{"Status":"running","StartedAt":"T1","Health":{"Status":"unhealthy"}}}' ;;
    starting)  echo '{'"$base"',"State":{"Status":"running","StartedAt":"T1","Health":{"Status":"starting"}}}' ;;
    missing)   echo "Error: No such container: x" >&2; return 1 ;;
    failed)    echo "Cannot connect to the Docker daemon" >&2; return 1 ;;
    newid)     echo '{"Id":"bbb222","RestartCount":0,"State":{"Status":"running","StartedAt":"T1"}}' ;;
    restart)   echo '{"Id":"aaa111","RestartCount":1,"State":{"Status":"running","StartedAt":"T1"}}' ;;
    started)   echo '{"Id":"aaa111","RestartCount":0,"State":{"Status":"running","StartedAt":"T2"}}' ;;
    exited)    echo '{"Id":"aaa111","RestartCount":0,"State":{"Status":"exited","StartedAt":"T1"}}' ;;
    garbage)   echo 'not json' ;;
  esac
}
snap() { CASE=$1; snap_one x; }
fails=0
check() {  # name expected(PASS|FAIL) before-case after-case
  local b a v got
  b=$(snap "$3"); a=$(snap "$4"); v=$(snap_verdict "$b" "$a"); got=${v%%:*}
  if [[ "$got" == "$2" ]]; then echo "PASS  $1 -> $v"; else echo "FAIL  $1: expected $2, got $v"; fails=1; fi
}
check healthy              PASS healthy healthy
check no-health-check      PASS nohealth nohealth
check null-health          PASS nullhealth nullhealth
check unhealthy            FAIL healthy unhealthy
check starting             FAIL healthy starting
check missing-both         PASS missing missing
check missing-appears      FAIL missing healthy
check present-disappears   FAIL healthy missing
check failed-inspection    FAIL failed failed
check failed-after         FAIL healthy failed
check changed-id           FAIL nohealth newid
check changed-restartcount FAIL nohealth restart
check changed-startedat    FAIL nohealth started
check unexpected-state     FAIL nohealth exited
check unparseable-output   FAIL healthy garbage
exit "$fails"
