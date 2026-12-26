#!/usr/bin/env bash
# Two independently initialized, networkless PG17 clusters. Synthetic data only.
set -euo pipefail
umask 077
mode=${1:?journey, upgrade, functional, algorithm, checkpoint, relay, cutover, replacement or publication}
[[ "$mode" == journey || "$mode" == upgrade || "$mode" == functional || "$mode" == algorithm || "$mode" == checkpoint || "$mode" == relay || "$mode" == cutover || "$mode" == replacement || "$mode" == publication ]]
[[ $(git rev-parse HEAD) == "${REV:?exact revision required}" && -z $(git status --porcelain) ]]
sha256sum --quiet -c docs/daily-release.sha256
pg=sha256:ff87138949ad9a46f32ff23bd6852b52ce024a13dffe9b4087be98292cdd3b4f
app=sha256:fff0b1b58321339ad0de04804548cb8ff14c9a929e6eead08ce3cd96535493ca
[[ $(docker info --format '{{.ID}}') == 44c1ef83-c50e-4ecc-8f19-4b112bc40f29 ]]
images=("$pg" "$app")
if [[ "$mode" == relay ]]; then
  n8n=sha256:6723b440354bb8e1395a1ecee12685fe03923f897bf6e4d5bb2c6c2bd2051697
  images+=("$n8n")
fi
for image in "${images[@]}"; do [[ $(docker image inspect --format '{{.Id}}' "$image") == "$image" ]]; done

tmp=$(mktemp -d)
label=org.dincharya.fresh-recovery
nonce=$(openssl rand -hex 12)
declare -a containers=() volumes=() networks=()
stage=inventory_before
inventory() {
  docker ps -aq --no-trunc | sort
  docker volume ls -q | sort
  docker network ls -q --no-trunc | sort
  docker image ls --no-trunc --format '{{.ID}} {{.Repository}}:{{.Tag}}' | sort
}
inventory > "$tmp/before"
cleanup() {
  local rc=$? resource
  if [[ $rc != 0 ]]; then printf 'FAIL stage=%s exit=%s\n' "$stage" "$rc"; fi
  for resource in "${containers[@]}"; do
    if [[ $(docker inspect -f '{{index .Config.Labels "org.dincharya.fresh-recovery"}}' "$resource") == "$nonce" ]]; then
      docker rm -fv "$resource" >/dev/null || { [[ $rc != 0 ]] || rc=1; }
    else
      [[ $rc != 0 ]] || rc=1
    fi
  done
  for resource in "${volumes[@]}"; do
    if [[ $(docker volume inspect -f '{{index .Labels "org.dincharya.fresh-recovery"}}' "$resource") == "$nonce" ]]; then
      docker volume rm "$resource" >/dev/null || { [[ $rc != 0 ]] || rc=1; }
    else
      [[ $rc != 0 ]] || rc=1
    fi
  done
  for resource in "${networks[@]}"; do
    if [[ $(docker network inspect -f '{{index .Labels "org.dincharya.fresh-recovery"}}' "$resource") == "$nonce" ]]; then
      docker network rm "$resource" >/dev/null || { [[ $rc != 0 ]] || rc=1; }
    else
      [[ $rc != 0 ]] || rc=1
    fi
  done
  if inventory > "$tmp/after" && cmp -s "$tmp/before" "$tmp/after"; then
    echo 'PASS disposable clusters, custody volumes and unchanged Docker inventory'
  else
    echo 'FAIL disposable cleanup or inventory'
    [[ $rc != 0 ]] || rc=1
  fi
  rm -rf -- "$tmp"
  exit "$rc"
}
trap cleanup EXIT

volume() {
  local chosen="dincharya-fresh-$nonce-$1"
  docker volume create --label "$label=$nonce" --opt type=tmpfs --opt device=tmpfs \
    --opt o=size=32m,nosuid,nodev,noexec "$chosen" >/dev/null
  volumes+=("$chosen")
  made_volume="$chosen"
}
sql() {
  docker exec -i "$db" sh -c 'export PGPASSWORD="$POSTGRES_PASSWORD"; exec "$@"' shell \
    psql -XqAt -v ON_ERROR_STOP=1 -v VERBOSITY=verbose -U postgres -d "$database" "$@"
}
database=dincharya_personal_candidate
cluster() {
  stage="cluster_$1"
  volume "socket-$1"
  socket_vol=$made_volume
  RECOVERY_FIXTURE_ADMIN=$(openssl rand -hex 32)
  RECOVERY_FIXTURE_ROLE_SEED=$(openssl rand -hex 32)
  export RECOVERY_FIXTURE_ADMIN RECOVERY_FIXTURE_ROLE_SEED
  POSTGRES_PASSWORD="$RECOVERY_FIXTURE_ADMIN" docker run --network none --pull never -d \
    --label "$label=$nonce" --tmpfs /var/lib/postgresql/data \
    --mount "type=volume,src=$socket_vol,dst=/var/run/postgresql" \
    -e POSTGRES_PASSWORD -e POSTGRES_DB="$database" \
    -e 'POSTGRES_INITDB_ARGS=--auth-local=scram-sha-256 --auth-host=scram-sha-256' \
    "$pg" -c listen_addresses='' > "$tmp/id" 2> "$tmp/start-error"
  db=$(<"$tmp/id")
  containers+=("$db")
  for _ in {1..45}; do
    if [[ $(docker exec "$db" cat /proc/1/comm 2>/dev/null) == postgres ]] && sql -c 'SELECT 1' >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
  done
  return 1
}
sanitized_error() {
  sed -nE 's/^psql:[^:]*:([0-9]+): ERROR:[[:space:]]+([0-9A-Z]{5}):.*/input_line=\1 SQLSTATE=\2/p' "$tmp/error" >&2
}
migration() {
  local file=$1 rc
  stage=${file##*/}
  if sql -f - < "$file" > "$tmp/result" 2> "$tmp/error"; then
    printf 'PASS %s\n' "$stage"
  else
    rc=$?
    sanitized_error
    return "$rc"
  fi
}
phase() {
  local lifetime=(--rm)
  if [[ ${3:-} == detached ]]; then lifetime=(-d); fi
  stage="python_$1"
  local network=(--network none)
  if [[ $1 == relay-* ]]; then network=(--network "$relay_net" --network-alias dincharya-lunar); fi
  docker run "${lifetime[@]}" "${network[@]}" --pull never --read-only --user 0:0 \
    --cap-drop ALL --security-opt no-new-privileges --label "$label=$nonce" \
    --tmpfs /tmp:mode=1777,size=32m,nosuid,nodev,noexec \
    --mount "type=volume,src=$socket_vol,dst=/var/run/postgresql" \
    --mount "type=volume,src=$custody_vol,dst=/fixture-custody" \
    --mount "type=bind,src=$PWD,dst=/repo,readonly" -w /repo -e PYTHONPATH=/repo \
    -e RECOVERY_FRESH_CLUSTER=1 -e RECOVERY_FIXTURE_ADMIN -e RECOVERY_FIXTURE_ROLE_SEED \
    --entrypoint python "$app" -B tests/native_recovery_receipt.py "$1" "${2:-}"
}
volume custody
custody_vol=$made_volume
stage=keep_tmpfs_custody_mounted
keeper_mount="type=volume,src=$custody_vol,dst=/fixture-custody"
if [[ "$mode" != cutover && "$mode" != replacement && "$mode" != publication ]]; then keeper_mount+=",readonly"; fi
# Docker unmounts a local tmpfs volume when its last container exits.
# Hold the mount across phases without exposing custody to either database.
docker run --network none --pull never --read-only --cap-drop ALL --security-opt no-new-privileges \
  --user 65534:65534 -d --label "$label=$nonce" \
  --mount "$keeper_mount" \
  --entrypoint python "$app" -B -c 'import signal; signal.pause()' > "$tmp/keeper"
containers+=("$(<"$tmp/keeper")")
cluster origin
origin_system=$(sql -c 'SELECT system_identifier FROM pg_control_system()')
if [[ "$mode" == cutover || "$mode" == replacement || "$mode" == publication ]]; then
  for migration_file in database/personal/00{01..07}_*.sql; do migration "$migration_file"; done
  migration tests/native_planned_cutover_seed.sql
  stage=cutover_legacy_archive
  if [[ "$mode" == replacement || "$mode" == publication ]]; then
    openssl rand -hex 32 > "$tmp/recovery-passfile"
    openssl req -x509 -newkey rsa:3072 -days 1 -subj '/CN=Dincharya cutover fixture' \
      -keyout "$tmp/recipient.key" -out "$tmp/recipient.crt" -passout fd:3 \
      3< "$tmp/recovery-passfile" > "$tmp/openssl" 2>&1
  else
    openssl req -x509 -newkey rsa:3072 -nodes -days 1 -subj '/CN=Dincharya cutover fixture' \
      -keyout "$tmp/recipient.key" -out "$tmp/recipient.crt" > "$tmp/openssl" 2>&1
  fi
  decrypt_cutover() {
    if [[ "$mode" == replacement || "$mode" == publication ]]; then
      PYTHONPATH=. python3 -B scripts/m2-cms-decrypt.py "$1" "$tmp/recipient.crt" "$tmp/recipient.key" \
        < "$tmp/recovery-passfile"
    else
      openssl cms -decrypt -binary -inform DER -in "$1" -recip "$tmp/recipient.crt" -inkey "$tmp/recipient.key"
    fi
  }
  chmod 600 "$tmp/recipient.crt" "$tmp/recipient.key"
  encrypt_archive() {
    docker exec -i "$db" sh -c 'export PGPASSWORD="$POSTGRES_PASSWORD"; exec pg_dump -Fc -U postgres "$1"' shell "$database" \
      | openssl cms -encrypt -binary -aes-256-gcm -outform DER -out "$1" "$tmp/recipient.crt" 2> "$tmp/openssl"
  }
  keeper=$(<"$tmp/keeper")
  docker exec -u 0 "$keeper" mkdir -m 700 /fixture-custody/archives
  if [[ "$mode" == publication ]]; then
    stage=algorithm_inventory
    PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. "${ASTRO_PY:?approved astronomy interpreter}" \
      tests/calendar_publication_inventory.py "$tmp/bundles" "${KERNEL:?verified public kernel}" "${WHEELS:?verified wheel directory}"
    tar -C "$tmp" -cf - bundles | docker exec -i -u 0 "$keeper" tar --no-same-owner -C /fixture-custody -xf -
  fi
  verify_and_stage_archive() {
    local file=$1 copy=$2 original_digest copy_digest
    stage="verify_${copy}_archive"
    local fingerprints="SELECT encode(sha256(convert_to(jsonb_build_array(
       (SELECT jsonb_agg(to_jsonb(t) ORDER BY id) FROM beta.proposal t),
       (SELECT jsonb_agg(to_jsonb(t) ORDER BY id) FROM beta.occurrence t),
       (SELECT jsonb_agg(to_jsonb(t) ORDER BY id) FROM beta.slot t),
       (SELECT jsonb_agg(to_jsonb(t) ORDER BY epoch) FROM beta.live_release t),
       (SELECT jsonb_agg(to_jsonb(t) ORDER BY id) FROM beta.ui_call t),
       (SELECT jsonb_agg(to_jsonb(t) ORDER BY token) FROM beta.attempt t)
      )::text,'UTF8')),'hex')"
    original_digest=$(sql -c "$fingerprints")
    encrypt_archive "$file"
    archive=$(sha256sum < "$file" | cut -d' ' -f1)
    sql -c "CREATE DATABASE $copy"
    database=$copy
    if decrypt_cutover "$file" \
      | docker exec -i "$db" pg_restore --exit-on-error --file=- \
      | sql -f - > "$tmp/result" 2> "$tmp/error"; then
      copy_digest=$(sql -c "$fingerprints")
      [[ "$original_digest" == "$copy_digest" ]]
      sql -c 'SELECT beta.fence_restore()'
    else
      sanitized_error
      return 1
    fi
    database=dincharya_personal_candidate
    docker exec -i -u 0 "$keeper" sh -c 'umask 077; cat > "$1"' sh "/fixture-custody/archives/$archive.cms" < "$file"
    printf 'PASS %s ciphertext round-trip and history fingerprints
' "$copy"
  }
  verify_and_stage_archive "$tmp/legacy.cms" cutover_legacy_copy
  for migration_file in database/personal/{000{8,9},00{10..30}}_*.sql; do migration "$migration_file"; done
  phase provision "$database"
  if [[ "$mode" == replacement || "$mode" == publication ]]; then
    phase cutover-park "$archive"
    verify_and_stage_archive "$tmp/pre-replacement.cms" cutover_replacement_copy
    migration database/personal/0031_pre_activation_key_replacement.sql
    phase key-replacement "$archive"
    if [[ "$mode" == publication ]]; then
      phase publication-seed
      migration database/personal/0032_lunar_shared_forecast_and_grant_abort.sql
      migration database/personal/0033_one_off_confirmation_reminders.sql
      phase publication-finish
      verify_and_stage_archive "$tmp/renewal.cms" publication_renewal_copy
      phase publication-renew "$archive"
      phase ops-provision
      stage=publication_maintenance_snapshot
      phase publication-maintenance '' detached > "$tmp/maintenance-id"
      maintenance=$(<"$tmp/maintenance-id")
      containers+=("$maintenance")
      pub=/fixture-custody/publication
      snapshot=''
      for _ in {1..45}; do
        snapshot=$(docker exec -u 0 "$keeper" cat "$pub/snapshot" 2>/dev/null) && break
        if [[ $(docker inspect -f '{{.State.Running}}' "$maintenance") != true ]]; then
          docker logs "$maintenance"
          exit 1
        fi
        sleep 1
      done
      [[ "$snapshot" =~ ^[0-9A-Fa-f-]{6,64}$ ]]
      backup_proof=$(python3 -B -c 'import hashlib,hmac,os; print(hmac.new(bytes.fromhex(os.environ["RECOVERY_FIXTURE_ROLE_SEED"]),b"personal_backup",hashlib.sha256).hexdigest())')
      PGPASSWORD="$backup_proof" timeout 60s docker exec -e PGPASSWORD "$db" pg_dump --no-password --format=custom \
        --schema=beta --lock-wait-timeout=5000 --snapshot="$snapshot" -h /var/run/postgresql -U personal_backup "$database" \
        2> "$tmp/export-error" | timeout 60s docker exec -i "$maintenance" sh -c 'cat > "$1/dump.pipe"' pipe "$pub"
      unset backup_proof
      docker exec "$maintenance" sh -c 'touch "$1/exported"' pipe "$pub"
      result=$(timeout 45s docker wait "$maintenance")
      docker logs "$maintenance"
      [[ "$result" == 0 ]]
      published_checkpoint=$(docker exec -u 0 "$keeper" cat "$pub/checkpoint")
      upgraded_name=$(python3 -B -c 'import json,re,sys; n=json.load(sys.stdin)["artifact"]; assert re.fullmatch(r"[0-9a-f]{64}\.cms",n); print(n)' <<< "$published_checkpoint")
      docker exec -u 0 "$keeper" cat "$pub/spool/$upgraded_name" > "$tmp/upgraded.cms"
      docker exec -u 0 "$keeper" cat "$pub/recipient.key" > "$tmp/checkpoint.key"
      docker exec -u 0 "$keeper" cat "$pub/recipient.pem" > "$tmp/checkpoint.pem"
      [[ $(sha256sum < "$tmp/upgraded.cms" | cut -d' ' -f1) == "${upgraded_name%.cms}" ]]
    fi
  else
    phase cutover "$archive"
    verify_and_stage_archive "$tmp/renewal.cms" cutover_renewal_copy
    phase cutover-renew "$archive"
  fi
  stage=cutover_upgraded_archive
  if [[ "$mode" != publication ]]; then encrypt_archive "$tmp/upgraded.cms"; fi
  upgraded_sha=$(sha256sum < "$tmp/upgraded.cms" | cut -d' ' -f1)
  cluster restoration
  [[ $(sql -c 'SELECT system_identifier FROM pg_control_system()') != "$origin_system" ]]
  for migration_file in database/personal/00{01..30}_*.sql; do migration "$migration_file"; done
  restore_checks=tests/native_planned_cutover_restore.sql
  if [[ "$mode" == replacement || "$mode" == publication ]]; then
    migration database/personal/0031_pre_activation_key_replacement.sql
    restore_checks=tests/native_journal_replacement_restore.sql
    if [[ "$mode" == publication ]]; then
      migration database/personal/0032_lunar_shared_forecast_and_grant_abort.sql
      migration database/personal/0033_one_off_confirmation_reminders.sql
      restore_checks=tests/native_calendar_publication_restore.sql
    fi
  fi
  sql -c 'CREATE DATABASE dincharya_recovery_fixture_receipt'
  database=dincharya_recovery_fixture_receipt
  stage=cutover_archive_restore
  [[ $(sha256sum < "$tmp/upgraded.cms" | cut -d' ' -f1) == "$upgraded_sha" ]]
  restore_cutover() {
    printf 'BEGIN;\n' &&
    if [[ "$mode" == publication ]]; then
      openssl cms -decrypt -binary -inform DER -in "$tmp/upgraded.cms" -recip "$tmp/checkpoint.pem" -inkey "$tmp/checkpoint.key"
    else
      decrypt_cutover "$tmp/upgraded.cms"
    fi | docker exec -i "$db" pg_restore --exit-on-error --file=- || return "$?"
    cat "$restore_checks" || return "$?"
    if [[ "$mode" == publication ]]; then
      cat <<'SQL' || return "$?"
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_proc p
    JOIN pg_namespace n ON n.oid = p.pronamespace
    WHERE n.nspname = 'beta' AND p.proname = 'ui_decision_reminders'
  ) THEN
    RAISE EXCEPTION 'REM-01 reminder function is missing from the restored archive';
  END IF;
END
$$;
SQL
    fi
    printf 'COMMIT;\n'
  }
  if restore_cutover 2> "$tmp/restore-source-error" | sql -f - > "$tmp/result" 2> "$tmp/error"; then
    echo 'PASS encrypted upgraded backup restored in distinct cluster with authority fenced'
    if [[ "$mode" == publication ]]; then phase publication-restored; fi
  else
    rc=$?
    sanitized_error
    exit "$rc"
  fi
  exit 0
fi
for migration_file in database/personal/00{01..18}_*.sql; do migration "$migration_file"; done
if [[ "$mode" == upgrade ]]; then
  stage=populated_baseline
  today=$(sql -c "SELECT (now() AT TIME ZONE 'Asia/Kolkata')::date")
  PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 python3 -B tests/lunar_qualification_fixture.py "$today" > "$tmp/qualification.sql"
  cat "$tmp/qualification.sql" tests/native_recovery_upgrade_seed.sql > "$tmp/populated-fixture.sql"
  migration "$tmp/populated-fixture.sql"
  sql -f - < tests/native_recovery_upgrade_digest.sql > "$tmp/before-upgrade"
fi
for migration_file in database/personal/00{19..29}_*.sql; do migration "$migration_file"; done
phase provision "$database"
if [[ "$mode" == functional || "$mode" == algorithm ]]; then
  stage=synthetic_empty_authority
  sql -c "INSERT INTO beta.authority(singleton,recipient,bot,enabled,lookback)
          VALUES(true,101,102,true,interval '5 minutes')"
  phase "$mode"
  exit 0
fi
if [[ "$mode" == upgrade ]]; then
  stage=compare_populated_history
  sql -f - < tests/native_recovery_upgrade_digest.sql > "$tmp/after-upgrade"
  cmp -s "$tmp/before-upgrade" "$tmp/after-upgrade"
  phase upgrade
  exit 0
fi

migration tests/native_recovery_receipt_seed.sql
if [[ "$mode" == relay ]]; then
  stage=disposable_relay_network
  relay_net=$(docker network create --internal --label "$label=$nonce" "dincharya-relay-$nonce")
  networks+=("$relay_net")
  [[ $(docker network inspect -f '{{.Internal}} {{.EnableIPv6}}' "$relay_net") == 'true false' ]]
  relay_data="dincharya-relay-$nonce"
  docker volume create --label "$label=$nonce" "$relay_data" >/dev/null
  volumes+=("$relay_data")
  stage=isolated_n8n_start
  relay=$(docker run -d --pull never --label "$label=$nonce" --network "$relay_net" --network-alias relay \
    --mount "type=volume,src=$relay_data,dst=/home/node/.n8n" \
    -e N8N_DIAGNOSTICS_ENABLED=false -e N8N_SECURE_COOKIE=false -e N8N_LISTEN_ADDRESS=0.0.0.0 \
    -e N8N_LOG_LEVEL=warn -e N8N_VERSION_NOTIFICATIONS_ENABLED=false -e N8N_TEMPLATES_ENABLED=false \
    --env-file "$PWD/ops/daily-relay-executions.env" "$n8n")
  containers+=("$relay")
  [[ $(docker exec "$relay" n8n --version 2>"$tmp/n8n-error" | tail -n 1) == 2.47.3 ]]
  docker inspect "$relay" | python3 -c 'import json,sys
row,=json.load(sys.stdin)
host=row["HostConfig"]
assert not host.get("PortBindings") and not host["PublishAllPorts"]
assert len(row["NetworkSettings"]["Networks"])==1 and row["Mounts"][0]["Destination"]=="/home/node/.n8n"
assert len(row["Mounts"])==1 and row["Mounts"][0]["Name"]==sys.argv[1]' "$relay_data"
  docker exec "$relay" node -e 'const fs=require("fs");const path="/proc/net/route";if (fs.readFileSync(path,"utf8").split("\n").filter(Boolean).slice(1).some(line=>line.trim().split(/\s+/)[1]==="00000000")) process.exit(1)'
  printf 'PASS n8n_version=2.47.3 internal_network=1 ipv6=off published_ports=0 data_mounts=1\n'
  phase relay-first
  stage=restart_same_n8n_container
  docker restart -t 15 "$relay" >/dev/null
  phase relay-restart
  stage=verify_n8n_persisted_logging
  docker exec "$relay" node --no-warnings -e 'const {DatabaseSync}=require("node:sqlite");
    const db=new DatabaseSync("/home/node/.n8n/database.sqlite",{readOnly:true});
    const n=t=>db.prepare(`select count(*) as total from ${t}`).get().total;
    const counts=()=>[n("execution_entity"),n("execution_data"),n("credentials_entity"),
      db.prepare("select count(*) as total from workflow_entity where active=1").get().total,
      db.prepare("select count(*) as total from execution_entity where deletedAt is null").get().total];
    const expected=[0,0,0,1,0];
    const valid=v=>v.every((value,index)=>value===expected[index]);
    const log=(label,v)=>console.log(`${label} stored_executions=${v[0]} stored_bodies=${v[1]} credentials=${v[2]} active=${v[3]} unmarked=${v[4]}`);
    (async()=>{
      let actual=counts(); log("LOGGING_INITIAL",actual);
      // Read-only observation of the pinned one-minute hard-prune cadence.
      for(let attempt=0;!valid(actual) && attempt<85;attempt++){
        if(actual[2]!==0 || actual[3]!==1) break;
        await new Promise(resolve=>setTimeout(resolve,1000)); actual=counts();
      }
      log("LOGGING_FINAL",actual);
      if(!valid(actual)){
        for(const row of db.prepare("select status,count(*) as total from execution_entity group by status").all())
          if(["success","error","new","running","crashed","waiting","canceled"].includes(row.status))
            console.log(`LOGGING_STATUS status=${row.status} count=${row.total}`);
        process.exit(1);
      }
    })().catch(()=>{console.log("FAIL n8n logging inspection");process.exit(1)})'
  echo 'PASS persisted_active_workflows=1 stored_executions=0 stored_execution_bodies=0 n8n_credentials=0'
  exit 0
fi
if [[ "$mode" == checkpoint ]]; then
  phase ops-provision
  stage=disposable_export_pipe
  phase ops-checkpoint '' detached > "$tmp/checkpoint-id"
  checkpoint_container=$(<"$tmp/checkpoint-id")
  containers+=("$checkpoint_container")
  relay=$(<"$tmp/keeper")
  fixture=/fixture-custody/recovery-receipt-fixture
  snapshot=''
  for _ in {1..45}; do
    snapshot=$(docker exec -u 0:0 "$relay" cat "$fixture/snapshot" 2>/dev/null) && break
    if [[ $(docker inspect -f '{{.State.Running}}' "$checkpoint_container") != true ]]; then
      docker logs "$checkpoint_container"
      exit 1
    fi
    sleep 1
  done
  [[ "$snapshot" =~ ^[0-9A-Fa-f-]{6,64}$ ]]
  backup_proof=$(python3 -B -c 'import hashlib,hmac,os; print(hmac.new(bytes.fromhex(os.environ["RECOVERY_FIXTURE_ROLE_SEED"]),b"personal_backup",hashlib.sha256).hexdigest())')
  stage=consistent_read_only_pg_dump
  PGPASSWORD="$backup_proof" timeout 60s docker exec -e PGPASSWORD "$db" pg_dump     --no-password --format=custom --schema=beta --lock-wait-timeout=5000 --snapshot="$snapshot"     -h /var/run/postgresql -U personal_backup "$database" 2> "$tmp/export-error"     | timeout 60s docker exec -i "$checkpoint_container" sh -c 'cat > "$1/dump.pipe"' pipe "$fixture"
  unset backup_proof
  docker exec "$checkpoint_container" sh -c 'touch "$1/stream-success"' pipe "$fixture"
  checkpoint_exit=$(timeout 30s docker wait "$checkpoint_container")
  docker logs "$checkpoint_container"
  [[ "$checkpoint_exit" == 0 ]]
  captured=$(docker exec -u 0:0 "$relay" cat "$fixture/captured")
  archive_name=$(python3 -B -c 'import json,re,sys; name=json.load(sys.stdin)["artifact"]; assert re.fullmatch(r"[0-9a-f]{64}\.cms",name); print(name)' <<< "$captured")
  docker exec -u 0:0 "$relay" cat "$fixture/spool/$archive_name" > "$tmp/checkpoint.cms"
  [[ $(sha256sum < "$tmp/checkpoint.cms" | cut -d' ' -f1) == "${archive_name%.cms}" ]]
  docker exec -u 0:0 "$relay" cat "$fixture/recipient.pem" > "$tmp/recipient.pem"
  docker exec -u 0:0 "$relay" cat "$fixture/recipient.key" > "$tmp/recipient.key"
  cluster restoration
  [[ $(sql -c 'SELECT system_identifier FROM pg_control_system()') != "$origin_system" ]]
  for migration_file in database/personal/00{01..29}_*.sql; do migration "$migration_file"; done
  sql -c 'CREATE DATABASE dincharya_recovery_fixture_receipt'
  database=dincharya_recovery_fixture_receipt
  sql -c 'REVOKE ALL ON DATABASE dincharya_recovery_fixture_receipt FROM PUBLIC'
  stage=checkpoint_encrypted_restore
  checkpoint_restore() {
    printf 'BEGIN;\n' || return "$?"
    openssl cms -decrypt -binary -inform DER -in "$tmp/checkpoint.cms" -recip "$tmp/recipient.pem" -inkey "$tmp/recipient.key"       | docker exec -i "$db" pg_restore --exit-on-error --file=- || return "$?"
    printf 'SELECT beta.fence_restore();\nCOMMIT;\n'
  }
  if checkpoint_restore 2> "$tmp/restore-source-error" | sql -f - > "$tmp/result" 2> "$tmp/error"; then
    phase ops-restored
  else
    rc=$?
    sanitized_error
    exit "$rc"
  fi
  exit 0
fi
phase seed-grant
stage=archive_encrypt
openssl req -x509 -newkey rsa:3072 -nodes -days 1 -subj '/CN=Dincharya synthetic fresh recovery' \
  -keyout "$tmp/recipient.key" -out "$tmp/recipient.crt" > "$tmp/openssl" 2>&1
docker exec -i "$db" sh -c 'export PGPASSWORD="$POSTGRES_PASSWORD"; exec pg_dump -Fc -U postgres "$1"' shell "$database" \
  | openssl cms -encrypt -binary -aes-256-gcm -outform DER -out "$tmp/recovery.cms" "$tmp/recipient.crt" 2> "$tmp/openssl"
archive=$(sha256sum < "$tmp/recovery.cms" | cut -d' ' -f1)
phase send "$archive"

cluster restoration
restore_system=$(sql -c 'SELECT system_identifier FROM pg_control_system()')
[[ -n "$origin_system" && -n "$restore_system" && "$origin_system" != "$restore_system" ]]
# Recreate installation roles with the reviewed migrations in the bootstrap
# database. The archive never includes global roles, login keys or memberships.
for migration_file in database/personal/00{01..29}_*.sql; do migration "$migration_file"; done
stage=restore_isolated_database
sql -c 'CREATE DATABASE dincharya_recovery_fixture_receipt'
database=dincharya_recovery_fixture_receipt
sql -c 'REVOKE ALL ON DATABASE dincharya_recovery_fixture_receipt FROM PUBLIC'
[[ $(sha256sum < "$tmp/recovery.cms" | cut -d' ' -f1) == "$archive" ]]
stage=encrypted_restore_and_epoch_barrier
restore_sql() {
  printf 'BEGIN;\n' || return "$?"
  openssl cms -decrypt -binary -inform DER -in "$tmp/recovery.cms" -recip "$tmp/recipient.crt" -inkey "$tmp/recipient.key" \
    | docker exec -i "$db" pg_restore --exit-on-error --file=- || return "$?"
  cat tests/native_fresh_recovery_fence.sql || return "$?"
  printf 'COMMIT;\n'
}
# Restore and disable old authority in one transaction, before creating any
# scoped login. Plaintext only travels through the checked pipe.
if restore_sql 2> "$tmp/restore-source-error" | sql -f - > "$tmp/result" 2> "$tmp/error"; then
  echo 'PASS encrypted archive restored on a distinct PG17 cluster and fenced during restore'
else
  rc=$?
  sanitized_error
  exit "$rc"
fi
phase provision "$database"
phase recover "$archive"
