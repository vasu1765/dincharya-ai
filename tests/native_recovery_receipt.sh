#!/usr/bin/env bash
# A disposable PostgreSQL and Python pair sharing only a fresh Unix socket volume.
set -euo pipefail
umask 077
mode=${1:-journey}
[[ "$mode" == journey || "$mode" == upgrade ]]
[[ $(git rev-parse HEAD) == "${REV:?exact revision required}" && -z $(git status --porcelain) ]]
sha256sum --quiet -c docs/daily-release.sha256
pg=sha256:ff87138949ad9a46f32ff23bd6852b52ce024a13dffe9b4087be98292cdd3b4f
app=sha256:fff0b1b58321339ad0de04804548cb8ff14c9a929e6eead08ce3cd96535493ca
[[ $(docker info --format '{{.ID}}') == 44c1ef83-c50e-4ecc-8f19-4b112bc40f29 ]]
for image in "$pg" "$app"; do [[ $(docker image inspect --format '{{.Id}}' "$image") == "$image" ]]; done

tmp=$(mktemp -d)
mark=$(openssl rand -hex 12)
volume="dincharya-recovery-$mark"
db=
volume_created=false
stage=inventory
inventory() {
  docker ps -aq --no-trunc | sort
  docker volume ls -q | sort
  docker network ls -q --no-trunc | sort
  docker image ls --no-trunc --format '{{.ID}} {{.Repository}}:{{.Tag}}' | sort
}
inventory > "$tmp/before"
cleanup() {
  local rc=$?
  if [[ $rc != 0 ]]; then printf 'FAIL stage=%s exit=%s\n' "$stage" "$rc"; fi
  if [[ -n "$db" ]]; then
    if [[ $(docker inspect -f '{{index .Config.Labels "org.dincharya.recovery-fixture"}}' "$db") == "$mark" ]]; then
      docker rm -fv "$db" >/dev/null || { [[ $rc != 0 ]] || rc=1; }
    else
      [[ $rc != 0 ]] || rc=1
    fi
  fi
  if [[ $volume_created == true ]]; then
    if [[ $(docker volume inspect -f '{{index .Labels "org.dincharya.recovery-fixture"}}' "$volume") == "$mark" ]]; then
      docker volume rm "$volume" >/dev/null || { [[ $rc != 0 ]] || rc=1; }
    else
      [[ $rc != 0 ]] || rc=1
    fi
  fi
  if inventory > "$tmp/after" && cmp -s "$tmp/before" "$tmp/after"; then
    echo 'PASS disposable cleanup and unchanged Docker inventory'
  else
    echo 'FAIL disposable cleanup or inventory'; [[ $rc != 0 ]] || rc=1
  fi
  rm -rf -- "$tmp"
  exit "$rc"
}
trap cleanup EXIT
stage=socket_volume
docker volume create --label "org.dincharya.recovery-fixture=$mark" --opt type=tmpfs --opt device=tmpfs \
  --opt o=size=32m,nosuid,nodev,noexec "$volume" >/dev/null
volume_created=true
stage=pg_start
POSTGRES_PASSWORD=$(openssl rand -hex 32) docker run --network none --pull never -d \
  --label "org.dincharya.recovery-fixture=$mark" --tmpfs /var/lib/postgresql/data \
  --mount "type=volume,src=$volume,dst=/var/run/postgresql" \
  -e POSTGRES_PASSWORD -e POSTGRES_DB=dincharya_personal_candidate "$pg" -c listen_addresses='' > "$tmp/id"
db=$(<"$tmp/id")
sql() {
  docker exec -i "$db" psql -XqAt -v ON_ERROR_STOP=1 -v VERBOSITY=verbose -U postgres \
    -d dincharya_personal_candidate "$@"
}
ready=false
for _ in {1..45}; do
  if [[ $(docker exec "$db" cat /proc/1/comm 2>/dev/null) == postgres ]] && sql -c 'SELECT 1' >/dev/null 2>&1; then ready=true; break; fi
  sleep 1
done
[[ $ready == true ]]
migration() {
  local item=$1 rc
  stage=${item##*/}
  if sql -f - < "$item" > "$tmp/result" 2> "$tmp/error"; then
    printf 'PASS %s\n' "$stage"
  else
    rc=$?
    sed -nE 's/^psql:[^:]*:([0-9]+): ERROR:[[:space:]]+([0-9A-Z]{5}):.*/input_line=\1 SQLSTATE=\2/p' "$tmp/error" >&2
    exit "$rc"
  fi
}
phase() {
  stage="python_$1"
  docker run --rm --network none --pull never --read-only --user 0:0 \
    --cap-drop ALL --security-opt no-new-privileges \
    --label "org.dincharya.recovery-fixture=$mark" \
    --mount "type=volume,src=$volume,dst=/var/run/postgresql" \
    --mount "type=bind,src=$PWD,dst=/repo,readonly" -w /repo -e PYTHONPATH=/repo \
    --entrypoint python "$app" -B tests/native_recovery_receipt.py "$1" "${archive:-}"
}
for item in database/personal/00{01..18}_*.sql; do migration "$item"; done
if [[ "$mode" == upgrade ]]; then
  stage=populated_baseline
  today=$(sql -c "SELECT (now() AT TIME ZONE 'Asia/Kolkata')::date")
  PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 python3 -B tests/lunar_qualification_fixture.py "$today" > "$tmp/qualification.sql"
  cat "$tmp/qualification.sql" tests/native_recovery_upgrade_seed.sql > "$tmp/upgrade-seed.sql"
  migration "$tmp/upgrade-seed.sql"
  sql -f - < tests/native_recovery_upgrade_digest.sql > "$tmp/before-upgrade"
fi
for item in database/personal/00{19..25}_*.sql; do migration "$item"; done
if [[ "$mode" == upgrade ]]; then
  stage=compare_populated_upgrade
  sql -f - < tests/native_recovery_upgrade_digest.sql > "$tmp/after-upgrade"
  cmp -s "$tmp/before-upgrade" "$tmp/after-upgrade"
  phase upgrade
  exit 0
fi
migration tests/native_recovery_receipt_seed.sql
stage=backup_pre_send
docker exec "$db" pg_dump -Fc -U postgres -d dincharya_personal_candidate -f /tmp/recovery-receipt.dump
archive=$(docker exec "$db" sha256sum /tmp/recovery-receipt.dump | cut -d' ' -f1)
phase send
stage=restore_pre_send
docker exec "$db" createdb -U postgres dincharya_recovery_fixture_receipt
docker exec "$db" pg_restore --exit-on-error -U postgres -d dincharya_recovery_fixture_receipt /tmp/recovery-receipt.dump
phase recover
