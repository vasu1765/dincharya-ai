#!/usr/bin/env bash
# Read-only protected-container inspection helpers (sourced by run_prototype.sh and tests_runner/check_inspection.sh).
# Only `docker inspect` is called. A missing .State.Health maps to "nohealth", never to an error.

# snap_one NAME -> prints id|status|health|restarts|startedAt, or "absent" (no such object), or "ERROR" (anything else).
snap_one() {
  local out rc=0
  out=$(docker inspect --type container -f '{{json .}}' "$1" 2>&1) || rc=$?
  if (( rc != 0 )); then
    if [[ "$out" == *"No such"* ]]; then echo absent; else echo ERROR; fi
    return 0
  fi
  printf '%s' "$out" | python3 -I -c '
import json, sys
try:
    d = json.load(sys.stdin)
    if isinstance(d, list):
        d = d[0]
    st = d.get("State") or {}
    h = st.get("Health")
    health = (h.get("Status") if isinstance(h, dict) else None) or "nohealth"
    f = [d["Id"], st["Status"], health, d["RestartCount"], st["StartedAt"]]
    s = "|".join(str(x) for x in f)
    assert "\n" not in s
    print(s)
except Exception:
    print("ERROR")
' 2>/dev/null || echo ERROR
}

# snap_state_verdict SNAP -> 0 if acceptable on its own; reason on stdout otherwise.
snap_state_verdict() {
  local s=$1 id status health rs started
  case "$s" in absent) return 0 ;; ERROR|"") echo "inspection failed"; return 1 ;; esac
  IFS='|' read -r id status health rs started <<< "$s"
  [[ "$status" == running ]] || { echo "unexpected state $status"; return 1; }
  case "$health" in unhealthy|starting) echo "health $health"; return 1 ;; esac
  return 0
}

# snap_verdict BEFORE AFTER -> prints PASS, or FAIL: reason; returns 0/1.
snap_verdict() {
  local b=$1 a=$2 r
  if ! r=$(snap_state_verdict "$b"); then echo "FAIL: before: $r"; return 1; fi
  if ! r=$(snap_state_verdict "$a"); then echo "FAIL: after: $r"; return 1; fi
  if [[ "$b" == absent || "$a" == absent ]]; then
    [[ "$b" == "$a" ]] && { echo PASS; return 0; }
    echo "FAIL: presence changed (before=$([[ $b == absent ]] && echo absent || echo present), after=$([[ $a == absent ]] && echo absent || echo present))"; return 1
  fi
  local bi bs bh br bt ai as ah ar at
  IFS='|' read -r bi bs bh br bt <<< "$b"
  IFS='|' read -r ai as ah ar at <<< "$a"
  [[ "$bi" == "$ai" ]] || { echo "FAIL: container Id changed"; return 1; }
  [[ "$br" == "$ar" ]] || { echo "FAIL: RestartCount changed"; return 1; }
  [[ "$bt" == "$at" ]] || { echo "FAIL: StartedAt changed"; return 1; }
  [[ "$bh" == "$ah" ]] || { echo "FAIL: health changed"; return 1; }
  echo PASS
}
