#!/usr/bin/env bash
# PROTOTYPE RUNNER. UNEXECUTED. Starts ONE disposable, networkless PostgreSQL 17 container with a unique label,
# loads schema.sql, runs tests/, and removes everything it created. Synthetic data only. No credentials.
set -euo pipefail
umask 077
if [[ "${ALLOW_EXECUTE:-}" != 1 ]]; then
  echo 'REFUSED: this prototype has not been authorized to run. Set ALLOW_EXECUTE=1 only after written PM/owner authorization.' >&2
  exit 64
fi
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
# Local image ID pinned by the existing native harness (tests/native_fresh_recovery.sh:9); --pull never means no network use.
pg=sha256:ff87138949ad9a46f32ff23bd6852b52ce024a13dffe9b4087be98292cdd3b4f
label=org.dincharya.cd-proto
nonce=$(openssl rand -hex 12)
name=cdproto-$nonce
db=proto
tmp=$(mktemp -d)
cid=
inventory() { docker ps -aq --no-trunc | sort; docker volume ls -q | sort; docker network ls -q --no-trunc | sort; }
inventory > "$tmp/before"

cleanup() {
  local rc=$?
  if [[ -n "$cid" ]]; then
    if [[ $(docker inspect -f '{{index .Config.Labels "'"$label"'"}}' "$cid" 2>/dev/null) == "$nonce" ]]; then
      docker rm -fv "$cid" >/dev/null || rc=1
    else
      echo 'FAIL: container label mismatch; refusing to remove it' >&2; rc=1
    fi
  fi
  inventory > "$tmp/after"
  if ! diff -q "$tmp/before" "$tmp/after" >/dev/null; then echo 'FAIL: container/volume/network inventory changed' >&2; rc=1; fi
  rm -rf -- "$tmp"
  exit "$rc"
}
trap cleanup EXIT

[[ $(docker image inspect --format '{{.Id}}' "$pg") == "$pg" ]]
pw=$(openssl rand -hex 16)
cid=$(POSTGRES_PASSWORD="$pw" docker run -d --pull never --network none --name "$name" --label "$label=$nonce" \
  --memory 512m --memory-swap 512m --cpus 1 --pids-limit 256 --security-opt no-new-privileges \
  --tmpfs /var/lib/postgresql/data -e POSTGRES_PASSWORD -e POSTGRES_DB="$db" \
  "$pg" -c listen_addresses='' -c max_connections=20)
psql_() { docker exec -i -e PGOPTIONS='-c search_path=cd_proto,pg_catalog' "$cid" psql -X -q -v ON_ERROR_STOP=1 -U postgres -d "$db" "$@"; }
for _ in $(seq 1 60); do
  if [[ $(docker exec "$cid" cat /proc/1/comm 2>/dev/null) == postgres ]] && psql_ -c 'SELECT 1' </dev/null >/dev/null 2>&1; then ready=1; break; fi
  sleep 1
done
[[ ${ready:-0} == 1 ]]
[[ $(psql_ -At -c 'SHOW server_version_num' </dev/null) == 17* ]]

log="$tmp/results.log"; : > "$log"
psql_ < "$here/schema.sql" >> "$log" 2>&1
psql_ < "$here/tests/00_helpers.sql" >> "$log" 2>&1
for f in 01 02 03 05 06 07 08 09 10 04_isolation; do
  for t in "$here"/tests/${f}_*.sql "$here"/tests/${f}.sql; do
    [[ -f "$t" ]] && psql_ < "$t" >> "$log" 2>&1
  done
done

# T04 two-session scenario. A holds the scheduling advisory lock inside an open transaction and raises readiness flag 777;
# B starts only afterwards and queues on the same lock; A commits once it sees B waiting.
psql_ < "$here/tests/04_concurrent_a.sql" > "$tmp/a.log" 2>&1 &
apid=$!
for _ in $(seq 1 120); do
  [[ $(psql_ -At -c "SELECT count(*) FROM pg_locks WHERE locktype='advisory' AND objid=777 AND granted" </dev/null) == 1 ]] && break
  sleep 0.5
done
timeout 120 docker exec -i -e PGOPTIONS='-c search_path=cd_proto,pg_catalog' "$cid" \
  psql -X -q -v ON_ERROR_STOP=1 -U postgres -d "$db" < "$here/tests/04_concurrent_b.sql" > "$tmp/b.log" 2>&1 || true
wait "$apid" || true
cat "$tmp/a.log" "$tmp/b.log" >> "$log"

grep -E '(PASS|FAIL) T[0-9]{2}' "$log" | sed 's/^.*\(PASS\|FAIL\)/\1/' | sort > "$tmp/seen"
cat "$tmp/seen"
grep -ohE "'T[0-9]{2}[a-z]-[A-Za-z0-9-]+'" "$here"/tests/[0-9]*.sql | tr -d "'" | sort -u > "$tmp/expected"
missing=$(comm -13 <(sed -n 's/^PASS //p' "$tmp/seen" | sort -u) "$tmp/expected")
if grep -q '^FAIL ' "$tmp/seen" || [[ -n "$missing" ]]; then
  echo "RESULT: FAIL (missing or failing labels: ${missing:-none})"; grep -iE 'error|fatal' "$log" | head -20 || true; exit 1
fi
echo "RESULT: ALL $(wc -l < "$tmp/expected") LABELS PASS (this is evidence about the prototype only)"
