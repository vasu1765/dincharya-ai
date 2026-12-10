#!/usr/bin/env bash
# Focused feedback candidate. Only local immutable images, synthetic data and networkless fixtures.
set -euo pipefail
umask 077
mode=${1:-feedback}
[[ "$mode" == feedback || "$mode" == completion || "$mode" == release2b || "$mode" == cloud || "$mode" == intelligence || "$mode" == calendar || "$mode" == observance || "$mode" == duration || "$mode" == lunar || "$mode" == preferences || "$mode" == lunar-members || "$mode" == lunar-qualification || "$mode" == journal ]]
[[ $(git rev-parse HEAD) == "${REV:?exact feedback candidate revision}" && -z $(git status --porcelain) ]]
sha256sum --quiet -c docs/daily-release.sha256
expected=44c1ef83-c50e-4ecc-8f19-4b112bc40f29
pg=sha256:ff87138949ad9a46f32ff23bd6852b52ce024a13dffe9b4087be98292cdd3b4f
app=sha256:fff0b1b58321339ad0de04804548cb8ff14c9a929e6eead08ce3cd96535493ca
[[ $(docker info --format '{{.ID}}') == "$expected" ]]
images=("$pg")
if [[ "$mode" != duration && "$mode" != lunar && "$mode" != preferences && "$mode" != lunar-members && "$mode" != lunar-qualification && "$mode" != journal ]]; then images+=("$app"); fi
for image in "${images[@]}"; do [[ $(docker image inspect --format '{{.Id}}' "$image") == "$image" ]]; done
if [[ "$mode" != duration && "$mode" != lunar && "$mode" != preferences && "$mode" != lunar-members && "$mode" != lunar-qualification && "$mode" != journal ]]; then
kernel=${KERNEL:?pinned public DE440s}
wheel=${CERTIFI_WHEEL:?pinned public certifi wheel}
[[ "$kernel" == /* && "$wheel" == /* && -f "$kernel" && -f "$wheel" ]]
[[ $(sha256sum < "$kernel" | cut -d' ' -f1) == c1c7feeab882263fc493a9d5a5b2ddd71b54826cdf65d8d17a76126b260a49f2 ]]
[[ $(sha256sum < "$wheel" | cut -d' ' -f1) == 0f212c2744a9bb6de0c56639a6f68afe01ecd92d91f14ae897c4fe7bbeeef0de ]]
fi
tmp=$(mktemp -d)
mark=$(openssl rand -hex 12)
id=
stage=preflight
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
  if [[ -n "$id" ]]; then
    if [[ $(docker inspect -f '{{index .Config.Labels "org.dincharya.feedback-fixture"}}' "$id") == "$mark" ]]; then
      docker rm -fv "$id" >/dev/null || { [[ $rc != 0 ]] || rc=1; }
    else
      [[ $rc != 0 ]] || rc=1
    fi
  fi
  if inventory > "$tmp/after" && cmp -s "$tmp/before" "$tmp/after"; then
    echo 'PASS disposable cleanup and unchanged Docker inventory'
  else
    echo 'FAIL disposable cleanup or Docker inventory'; [[ $rc != 0 ]] || rc=1
  fi
  rm -rf -- "$tmp"
  exit "$rc"
}
trap cleanup EXIT
if [[ "$mode" != duration && "$mode" != lunar && "$mode" != preferences && "$mode" != lunar-members && "$mode" != lunar-qualification && "$mode" != journal ]]; then
stage=python_fixture
docker run --rm -i --network none --pull never --read-only --tmpfs /tmp:rw,nosuid,nodev,noexec,size=16m \
  --cpus 2 --memory 2g --pids-limit 256 --cap-drop ALL --security-opt no-new-privileges --user "$(id -u):$(id -g)" \
  -v "$PWD":/repo:ro -v "$kernel":/fixtures/de440s.bsp:ro \
  -v "$wheel":/fixtures/certifi-2025.10.5-py3-none-any.whl:ro -w /repo \
  -e OPENBLAS_NUM_THREADS=1 -e PYTHONPATH=/repo -e DINCHARYA_PUBLIC_DE440S=/fixtures/de440s.bsp --entrypoint python "$app" -B - "$mode" <<'PY'
import subprocess, sys, unittest
from pathlib import Path
from dincharya.personal_history import lookup, anniversary
if sys.argv[1]=="completion":
    result=unittest.TextTestRunner(verbosity=1).run(
        unittest.defaultTestLoader.discover("tests",pattern="test_intent_benchmark_cases.py"))
    if not result.wasSuccessful() or result.skipped:
        raise SystemExit(1)
    subprocess.run([sys.executable,"-I","-S","-B","tests/daily_completion_astronomy.py",
                    "/fixtures/certifi-2025.10.5-py3-none-any.whl","/fixtures/de440s.bsp"],check=True)
    raise SystemExit(0)
if sys.argv[1] in ("calendar","observance"):
    script={"calendar":"m2_generic_calendar.py","observance":"m2_festival_windows.py"}[sys.argv[1]]
    subprocess.run([sys.executable,"-I","-S","-B","tests/"+script,
                    "/fixtures/certifi-2025.10.5-py3-none-any.whl","/fixtures/de440s.bsp"],check=True)
    raise SystemExit(0)
if sys.argv[1]=="intelligence":
    suite=unittest.TestSuite(unittest.defaultTestLoader.discover("tests",pattern=pattern)
        for pattern in ("test_cloud_intent.py","test_intent_model.py","test_release_2b_dispatch.py"))
    result=unittest.TextTestRunner(verbosity=1).run(suite)
    if not result.wasSuccessful() or result.skipped:
        raise SystemExit(1)
    subprocess.run([sys.executable,"-I","-S","-B","tests/m2_calendar_window.py",
                    "/fixtures/certifi-2025.10.5-py3-none-any.whl","/fixtures/de440s.bsp"],check=True)
    raise SystemExit(0)
if sys.argv[1]=="cloud":
    suite=unittest.TestSuite(unittest.defaultTestLoader.discover("tests",pattern=pattern)
        for pattern in ("test_cloud_intent.py","test_intent_model.py","test_release_2b_dispatch.py"))
    result=unittest.TextTestRunner(verbosity=1).run(suite)
    if not result.wasSuccessful() or result.skipped:
        raise SystemExit(1)
    subprocess.run([sys.executable,"-I","-S","-B","tests/cloud_lunar_qualification.py",
                    "/fixtures/certifi-2025.10.5-py3-none-any.whl","/fixtures/de440s.bsp"],check=True)
    raise SystemExit(0)
if sys.argv[1]=="release2b":
    suite=unittest.TestSuite(unittest.defaultTestLoader.discover("tests",pattern=pattern)
        for pattern in ("test_release_2b_dispatch.py","test_daily_feedback.py","test_daily_review.py",
                        "test_daily_live_release.py","test_intent_model.py","test_intent_benchmark_cases.py"))
    result=unittest.TextTestRunner(verbosity=1).run(suite)
    if not result.wasSuccessful() or result.skipped:
        raise SystemExit(1)
    subprocess.run([sys.executable,"-I","-S","-B","tests/release_2b_astronomy.py",
                    "/fixtures/certifi-2025.10.5-py3-none-any.whl","/fixtures/de440s.bsp"],check=True)
    raise SystemExit(0)
suite=unittest.TestSuite(unittest.defaultTestLoader.discover("tests",pattern=pattern)
                         for pattern in ("test_daily_feedback.py","test_intent_model.py","test_daily_live_release.py","test_daily_review.py"))
result=unittest.TextTestRunner(verbosity=1).run(suite)
if not result.wasSuccessful() or result.skipped: raise SystemExit(1)
dir=Path("/fixtures")
kernel,wheel=dir/"de440s.bsp",dir/"certifi-2025.10.5-py3-none-any.whl"
day=lookup("6th December 2023 Delhi",False,kernel,wheel,structured=True)
assert "Margashirsha (Purnimanta)" in day["text"] and "Kartika (Amanta)" in day["text"]
assert day["context"]["basis"]["purnimanta"]["tithi"]==9
instant=lookup("7 December 2023 at 4 AM Delhi",False,kernel,wheel,structured=True)
assert instant["context"]["basis"]["amanta"]["birth_basis"]=="instant"
rule=instant["context"]["basis"]["amanta"] | {"repeated":"review"}
assert anniversary(rule,2027,kernel,wheel)["day"]=="2027-11-23"
assert anniversary(rule,2028,kernel,wheel) is None
print("PASS isolated actual sunrise/instant naming and evidence-bounded annual computation")
# Historical tests must use the same astronomy-only certifi overlay as live lookup.
subprocess.run([sys.executable,"-I","-S","-B","-c",r"""
import sys, sysconfig, unittest
sys.path[:0]=[sys.argv[1],"/repo"]
sys.path.extend([sysconfig.get_path("purelib"),sysconfig.get_path("platlib")])
tests=unittest.defaultTestLoader.discover("/repo/tests",pattern="test_historical_panchang.py")
result=unittest.TextTestRunner(verbosity=1).run(tests)
if not result.wasSuccessful() or result.skipped: raise SystemExit(1)
""",str(wheel)],check=True)

PY
if [[ "$mode" == calendar || "$mode" == observance ]]; then
  echo 'PASS isolated calendar verification'
  exit 0
fi
fi
stage=postgres_start
POSTGRES_PASSWORD=$(openssl rand -hex 32) docker run --network none --pull never -d --cpus 2 --memory 2g --pids-limit 256 \
  --label "org.dincharya.feedback-fixture=$mark" --tmpfs /var/lib/postgresql/data:rw,nosuid,nodev,size=1g \
  -e POSTGRES_PASSWORD -e POSTGRES_DB=dincharya_personal_candidate "$pg" > "$tmp/id"
id=$(<"$tmp/id")
sql() {
  docker exec -i "$id" psql -XqAt -v ON_ERROR_STOP=1 -v VERBOSITY=verbose -U postgres \
    -d dincharya_personal_candidate "$@"
}
ready=false
for _ in {1..45}; do
  if [[ $(docker exec "$id" cat /proc/1/comm 2>/dev/null) == postgres ]] && sql -c 'SELECT 1' >/dev/null 2>&1; then ready=true; break; fi
  sleep 1
done
[[ $ready == true ]]
steps=(database/personal/000[1-6]_*.sql)
if [[ "$mode" == completion ]]; then
  steps+=(database/personal/0007_delhi_lunar_coverage.sql tests/daily_completion.sql)
elif [[ "$mode" == release2b ]]; then
  steps+=(database/personal/0007_delhi_lunar_coverage.sql database/personal/0008_agenda_and_rules.sql tests/release_2b.sql)
elif [[ "$mode" == cloud ]]; then
  steps+=(database/personal/0007_delhi_lunar_coverage.sql database/personal/0008_agenda_and_rules.sql
          database/personal/0009_monthly_dashami.sql tests/cloud_monthly.sql)
elif [[ "$mode" == preferences ]]; then
  steps+=(database/personal/000[7-9]_*.sql database/personal/0010_model_usage.sql
          database/personal/0011_duration.sql database/personal/0012_generic_lunar.sql
          tests/duration_upgrade_seed.sql database/personal/0013_preferences.sql tests/preference_acceptance.sql)
elif [[ "$mode" == lunar || "$mode" == lunar-members || "$mode" == lunar-qualification || "$mode" == journal ]]; then
  steps+=(database/personal/000[7-9]_*.sql database/personal/0010_model_usage.sql
          database/personal/0011_duration.sql database/personal/0012_generic_lunar.sql)
  if [[ "$mode" == lunar || "$mode" == lunar-members || "$mode" == lunar-qualification || "$mode" == journal ]]; then
    steps+=(database/personal/0013_preferences.sql database/personal/0014_lunar_lookup.sql)
  fi
elif [[ "$mode" == duration ]]; then
  steps+=(database/personal/000[7-9]_*.sql database/personal/0010_model_usage.sql
          tests/duration_upgrade_seed.sql database/personal/0011_duration.sql tests/duration_acceptance.sql
          tests/duration_availability.sql)
elif [[ "$mode" == intelligence ]]; then
  steps+=(database/personal/0007_delhi_lunar_coverage.sql database/personal/0008_agenda_and_rules.sql
          database/personal/0009_monthly_dashami.sql database/personal/0010_model_usage.sql tests/model_usage.sql)
else
  steps+=(tests/daily_feedback.sql)
fi
for item in "${steps[@]}"; do
  stage=${item##*/}
  if sql -f - < "$item" > "$tmp/result" 2> "$tmp/error"; then
    printf 'PASS %s\n' "$stage"
  else
    rc=$?
    sed -nE 's/^psql:[^:]*:([0-9]+): ERROR:[[:space:]]+([0-9A-Z]{5}):.*/input_line=\1 SQLSTATE=\2/p' "$tmp/error" >&2
    sed -nE 's/^CONTEXT:.*(PL\/pgSQL function (beta\.)?[A-Za-z_]+|SQL function (beta\.)?[A-Za-z_]+).*/context=\1/p' "$tmp/error" >&2
    exit "$rc"
  fi
done
if [[ "$mode" == preferences ]]; then
  stage=preference_concurrent
  sql -v req=810 -f - < tests/preference_concurrent.sql > "$tmp/a" 2> "$tmp/error-a" &
  pid_a=$!
  sql -v req=811 -f - < tests/preference_concurrent.sql > "$tmp/b" 2> "$tmp/error-b" &
  pid_b=$!
  rc=0
  wait "$pid_a" || rc=$?
  if wait "$pid_b"; then :; else
    rc_b=$?
    if [[ $rc == 0 ]]; then rc=$rc_b; fi
  fi
  if [[ $rc != 0 ]]; then
    sed -nE 's/^psql:[^:]*:([0-9]+): ERROR:[[:space:]]+([0-9A-Z]{5}):.*/input_line=\1 SQLSTATE=\2/p' "$tmp/error-a" "$tmp/error-b" >&2
    exit "$rc"
  fi
  stage=preference_verify
  if sql -f - < tests/preference_verify.sql > "$tmp/result" 2> "$tmp/error"; then
    echo 'PASS preference authorization, replay, concurrency and schedule preservation'
  else
    rc=$?
    sed -nE 's/^psql:[^:]*:([0-9]+): ERROR:[[:space:]]+([0-9A-Z]{5}):.*/input_line=\1 SQLSTATE=\2/p' "$tmp/error" >&2
    exit "$rc"
  fi
  exit 0
fi
sql_diagnostics() {
  sed -nE 's/^psql:[^:]*:([0-9]+): ERROR:[[:space:]]+([0-9A-Z]{5}):.*/input_line=\1 SQLSTATE=\2/p' "$@" >&2
}
qualification_sql() {
  local item=$1 rc
  stage=${item##*/}
  if sql -f - < "$item" > "$tmp/result" 2> "$tmp/error"; then
    printf 'PASS %s\n' "$stage"
  else
    rc=$?
    sql_diagnostics "$tmp/error"
    return "$rc"
  fi
}
grant_fixture_membership() {
  if [[ "$1" == database/personal/0017_lunar_scope_hardening.sql ]]; then
    stage=lunar_fixture_membership
    sql -c "GRANT personal_lunar_test_authority TO personal_lunar_publisher,personal_gateway,personal_worker" > "$tmp/result" 2> "$tmp/error"
  fi
}
if [[ "$mode" == journal ]]; then
  for item in database/personal/00{15,16,17,18,19,20,21,22}_*.sql; do
    qualification_sql "$item"
  done
  stage=journal_fixture
  today=$(sql -c "SELECT (now() AT TIME ZONE 'Asia/Kolkata')::date")
  PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 python3 -B tests/lunar_qualification_fixture.py "$today" > "$tmp/journal-inputs.sql"
  cat "$tmp/journal-inputs.sql" tests/journal_operations.sql tests/journal_delivery_pg.sql tests/journal_restore_fence.sql > "$tmp/journal-case.sql"
  qualification_sql "$tmp/journal-case.sql"
  cat "$tmp/journal-inputs.sql" tests/journal_native_interrupt.sql > "$tmp/journal-interrupt.sql"
  for point in publication withdrawal activity-fence; do
    stage="journal_restore_before_$point"
    restored="dincharya_recovery_fixture_${point//-/_}"
    docker exec "$id" createdb -U postgres "$restored" > "$tmp/result" 2> "$tmp/error"
    docker exec "$id" psql -XqAt -v ON_ERROR_STOP=1 -U postgres -d "$restored" \
      -c "REVOKE ALL ON DATABASE $restored FROM PUBLIC" > "$tmp/result" 2> "$tmp/error"
    docker exec "$id" pg_restore --exit-on-error -U postgres -d "$restored" \
      "/tmp/recovery-before-$point.dump" > "$tmp/result" 2> "$tmp/error"
    if [[ "$point" == publication ]]; then
      stage=journal_interrupt_transaction
      docker exec -i "$id" psql -XqAt -v ON_ERROR_STOP=1 -v VERBOSITY=verbose -U postgres \
        -d "$restored" -f - < "$tmp/journal-interrupt.sql" > "$tmp/interrupt-out" 2> "$tmp/interrupt-error" &
      interrupt_pid=$!
      killed=f
      for _ in {1..100}; do
        killed=$(docker exec "$id" psql -XqAt -v ON_ERROR_STOP=1 -U postgres -d "$restored" -c \
          "SELECT coalesce(bool_and(pg_terminate_backend(pid,5000)),false) FROM pg_stat_activity
           WHERE datname=current_database() AND application_name='dincharya_journal_interrupt'
             AND wait_event='PgSleep' AND pid<>pg_backend_pid()")
        if [[ "$killed" == t ]]; then break; fi
        sleep .05
      done
      interrupt_rc=0
      wait "$interrupt_pid" || interrupt_rc=$?
      [[ "$killed" == t && "$interrupt_rc" != 0 ]]
      rg -q 'FATAL: +57P01:' "$tmp/interrupt-error"
      reverted=$(docker exec "$id" psql -XqAt -v ON_ERROR_STOP=1 -U postgres -d "$restored" -c \
        "SELECT count(*)=1 AND NOT EXISTS(SELECT FROM beta.journal_operation
         WHERE operation='00000000-0000-0000-0000-000000000021')
         AND (SELECT count(*) FROM beta.lunar_qualification_grant)=1
         FROM beta.journal_intent WHERE operation='00000000-0000-0000-0000-000000000021'")
      [[ "$reverted" == t ]]
      printf 'PASS interrupted native transaction (SQLSTATE=57P01 client_exit=%s; only intent survives)\n' "$interrupt_rc"
      stage="journal_restore_before_$point"
    fi
    if [[ "$point" == activity-fence ]]; then
      # POSIX process is fixture-scoped, with dedicated database and session label.
      docker exec "$id" psql -XqAt -v ON_ERROR_STOP=1 -U postgres -d "$restored" -c \
        "SET application_name='dincharya_test_worker_lock'; SET SESSION AUTHORIZATION personal_worker;
         SELECT beta.acquire(); SELECT pg_sleep(2)" > "$tmp/worker-hold" 2> "$tmp/error-worker" &
      holder_pid=$!
      lock_ready=f
      for _ in {1..40}; do
        lock_ready=$(docker exec "$id" psql -XqAt -v ON_ERROR_STOP=1 -U postgres -d "$restored" -c \
          "SELECT EXISTS(SELECT FROM pg_stat_activity WHERE datname=current_database()
           AND application_name='dincharya_test_worker_lock' AND wait_event='PgSleep')")
        if [[ "$lock_ready" == t ]]; then break; fi
        sleep .05
      done
      contender=$(docker exec "$id" psql -XqAt -v ON_ERROR_STOP=1 -U postgres -d "$restored" -c \
        "SET SESSION AUTHORIZATION personal_worker; SELECT beta.acquire()")
      wait "$holder_pid"
      [[ "$lock_ready" == t && "$contender" == f && $(head -n 1 "$tmp/worker-hold") == t ]]
      echo 'PASS concurrent worker exclusion'
      if docker exec -i "$id" psql -XqAt -v ON_ERROR_STOP=1 -v VERBOSITY=verbose -U postgres \
          -d "$restored" -f - < tests/journal_activity_restore.sql > "$tmp/result" 2> "$tmp/error"; then
        printf 'PASS %s\n' "$stage"
      else
        rc=$?
        sql_diagnostics "$tmp/error"
        exit "$rc"
      fi
      continue
    fi
    expected_publications=0
    if [[ "$point" == withdrawal ]]; then expected_publications=1; fi
    if docker exec -i "$id" psql -XqAt -v ON_ERROR_STOP=1 -v VERBOSITY=verbose \
         -v "expected_publications=$expected_publications" -U postgres -d "$restored" -f - \
         < tests/journal_archive_verify.sql > "$tmp/result" 2> "$tmp/error"; then
      printf 'PASS %s
' "$stage"
    else
      rc=$?
      sql_diagnostics "$tmp/error"
      exit "$rc"
    fi
  done
  exit 0
fi
if [[ "$mode" == lunar-qualification ]]; then
  stage=lunar_qualification_fixture
  today=$(sql -c "SELECT (now() AT TIME ZONE 'Asia/Kolkata')::date")
  PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 python3 -B tests/lunar_profile_fixture.py "$today" > "$tmp/lunar.sql"
  PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 python3 -B tests/lunar_qualification_fixture.py "$today" > "$tmp/qualification-inputs.sql"
  cat "$tmp/qualification-inputs.sql" tests/lunar_qualification_acceptance.sql > "$tmp/qualification-case.sql"
  for item in "$tmp/lunar.sql" tests/lunar_members_upgrade.sql database/personal/0015_lunar_members.sql \
      database/personal/0016_qualified_lunar.sql database/personal/0017_lunar_scope_hardening.sql \
      database/personal/0018_lunar_grant_versions.sql "$tmp/qualification-case.sql"; do
    qualification_sql "$item"
    grant_fixture_membership "$item"
  done
  stage=lunar_grant_lock_expiry
  hold_qualification_lock() {
    local waiters=$1
    sql -v "waiters=$waiters" -f - < tests/lunar_grant_lock_holder.sql > "$tmp/holder" 2> "$tmp/error-holder" &
    holder_pid=$!
    for _ in {1..50}; do
      if [[ $(sql -c "SELECT EXISTS(SELECT FROM pg_locks WHERE locktype='advisory' AND classid=0 AND objid=18890421 AND granted)") == t ]]; then
        return 0
      fi
      sleep 0.05
    done
    wait "$holder_pid" || sql_diagnostics "$tmp/error-holder"
    return 1
  }
  hold_qualification_lock 1
  rc=0
  cat "$tmp/qualification-inputs.sql" tests/lunar_grant_lock_expiry.sql > "$tmp/lock-expiry.sql"
  qualification_sql "$tmp/lock-expiry.sql" || rc=$?
  wait "$holder_pid" || { rc=$?; sql_diagnostics "$tmp/error-holder"; }
  [[ $rc == 0 ]]

  cat "$tmp/qualification-inputs.sql" tests/lunar_authorization_race_seed.sql > "$tmp/race-seed.sql"
  qualification_sql "$tmp/race-seed.sql"
  for race in authorization publication; do
    stage=lunar_${race}_race
    cat "$tmp/qualification-inputs.sql" "tests/lunar_${race}_race.sql" > "$tmp/race.sql"
    hold_qualification_lock 2
    sql -f - < "$tmp/race.sql" > "$tmp/race-a" 2> "$tmp/error-a" &
    pid_a=$!
    sql -f - < "$tmp/race.sql" > "$tmp/race-b" 2> "$tmp/error-b" &
    pid_b=$!
    rc=0
    wait "$pid_a" || rc=$?
    wait "$pid_b" || rc=$?
    wait "$holder_pid" || rc=$?
    if [[ $rc != 0 ]]; then sql_diagnostics "$tmp/error-a" "$tmp/error-b" "$tmp/error-holder"; exit "$rc"; fi
    case "$race" in
      authorization) first=AUTHORIZED; second=STALE; published=0 ;;
      publication) first=PUBLISHED; second=REPLAY; published=1 ;;
    esac
    actual=$(sed -nE 's/^.*NOTICE: +(00000: +)?LUNAR_(AUTHORIZATION|PUBLICATION)_RACE=([A-Z]+)$/\3/p' "$tmp/error-a" "$tmp/error-b" | sort)
    expected=$(printf '%s\n' "$first" "$second" | sort)
    if [[ "$actual" != "$expected" ]]; then
      printf 'FAIL %s outcomes actual=%q expected=%q\n' "$race" "$actual" "$expected" >&2
      exit 1
    fi
    {
      cat "$tmp/qualification-inputs.sql"
      printf "SELECT set_config('lun.race_published', '%s', false);\n" "$published"
      cat tests/lunar_hardening_race_verify.sql
    } > "$tmp/race-verify.sql"
    qualification_sql "$tmp/race-verify.sql"
    printf 'PASS %s race (%s=1 %s=1 profiles=%s)\n' "$race" "$first" "$second" "$published"
  done
  exit 0
fi
if [[ "$mode" == lunar || "$mode" == lunar-members ]]; then
  stage=lunar_synthetic_bundle
  today=$(sql -c "SELECT (now() AT TIME ZONE 'Asia/Kolkata')::date")
  PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 python3 -B tests/lunar_profile_fixture.py "$today" > "$tmp/lunar.sql"
  lunar_steps=(database/personal/0015_lunar_members.sql database/personal/0016_qualified_lunar.sql
               database/personal/0017_lunar_scope_hardening.sql database/personal/0018_lunar_grant_versions.sql
               "$tmp/lunar.sql" tests/lunar_acceptance.sql)
  gateway_case=tests/lunar_concurrent_gateway.sql
  final_case=tests/lunar_verify.sql
  if [[ "$mode" == lunar-members ]]; then
    stage=lunar_members_synthetic_bundle
    PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 python3 -B tests/lunar_members_fixture.py "$today" > "$tmp/lunar-members.sql"
    lunar_steps=("$tmp/lunar.sql" tests/lunar_members_upgrade.sql database/personal/0015_lunar_members.sql
                 database/personal/0016_qualified_lunar.sql database/personal/0017_lunar_scope_hardening.sql
                 database/personal/0018_lunar_grant_versions.sql "$tmp/lunar-members.sql"
                 tests/lunar_members_acceptance.sql)
    gateway_case=tests/lunar_members_concurrent.sql
    final_case=tests/lunar_members_verify.sql
  fi
  for item in "${lunar_steps[@]}"; do
    stage=${item##*/}
    if sql -f - < "$item" > "$tmp/result" 2> "$tmp/error"; then
      printf 'PASS %s\n' "$stage"
      grant_fixture_membership "$item"
    else
      rc=$?
      sed -nE 's/^psql:[^:]*:([0-9]+): ERROR:[[:space:]]+([0-9A-Z]{5}):.*/input_line=\1 SQLSTATE=\2/p' "$tmp/error" >&2
      exit "$rc"
    fi
  done
  stage=lunar_concurrent
  sql -f - < "$gateway_case" > "$tmp/gateway" 2> "$tmp/error-a" &
  gateway_pid=$!
  sql -f - < tests/lunar_concurrent_worker.sql > "$tmp/worker" 2> "$tmp/error-b" &
  worker_pid=$!
  rc=0
  wait "$gateway_pid" || rc=$?
  if wait "$worker_pid"; then :; else
    worker_rc=$?
    if [[ $rc == 0 ]]; then rc=$worker_rc; fi
  fi
  if [[ $rc != 0 ]]; then
    sed -nE 's/^psql:[^:]*:([0-9]+): ERROR:[[:space:]]+([0-9A-Z]{5}):.*/input_line=\1 SQLSTATE=\2/p' "$tmp/error-a" "$tmp/error-b" >&2
    exit "$rc"
  fi
  stage=lunar_final
  rc=0
  sql -v "fixture_day=$today" -f - < "$final_case" > "$tmp/result" 2> "$tmp/error" || rc=$?
  if [[ "$mode" == lunar-members ]]; then
    sed -nE 's/^.*(LUN002D ((fixture_day=[0-9-]+ effective_day=[0-9-]+ horizon_day=[0-9-]+ eligible_offsets=([0-9,]+|none))|([a-z_]+ actual=[0-9]+ expected=[0-9]+)|(failed=[a-z_]+)))$/\1/p' "$tmp/error"
  fi
  if [[ $rc == 0 ]]; then
    printf 'PASS %s persistence, concurrency and withdrawal\n' "$mode"
  else
    sed -nE 's/^psql:[^:]*:([0-9]+): ERROR:[[:space:]]+([0-9A-Z]{5}):.*/input_line=\1 SQLSTATE=\2/p' "$tmp/error" >&2
    exit "$rc"
  fi
  exit 0
fi
if [[ "$mode" == duration ]]; then
  stage=duration_concurrent
  sql -v request=207 -f - < tests/duration_concurrent.sql > "$tmp/concurrent-a" 2> "$tmp/error-a" &
  pid_a=$!
  sql -v request=208 -f - < tests/duration_concurrent.sql > "$tmp/concurrent-b" 2> "$tmp/error-b" &
  pid_b=$!
  rc=0
  wait "$pid_a" || rc=$?
  if wait "$pid_b"; then :; else
    rc_b=$?
    if [[ $rc == 0 ]]; then rc=$rc_b; fi
  fi
  if [[ $rc != 0 ]]; then
    sed -nE 's/^psql:[^:]*:([0-9]+): ERROR:[[:space:]]+([0-9A-Z]{5}):.*/input_line=\1 SQLSTATE=\2/p' "$tmp/error-a" "$tmp/error-b" >&2
    exit "$rc"
  fi
  stage=duration_concurrent_verify
  if sql -f - < tests/duration_concurrent_verify.sql > "$tmp/result" 2> "$tmp/error"; then
    echo "PASS concurrent overlap, one occurrence and one reminder slot"
  else
    rc=$?
    sed -nE 's/^psql:[^:]*:([0-9]+): ERROR:[[:space:]]+([0-9A-Z]{5}):.*/input_line=\1 SQLSTATE=\2/p' "$tmp/error" >&2
    exit "$rc"
  fi
  echo "PASS duration-aware disposable PG17 acceptance"
  exit 0
fi
if [[ "$mode" == completion ]]; then
  echo 'PASS additive Delhi evidence register and runtime write fences'
  exit 0
fi
if [[ "$mode" == release2b ]]; then
  echo 'PASS Release 2B authenticated dispatcher, changed calendar cases and scoped SQL'
  exit 0
fi
if [[ "$mode" == cloud ]]; then
  echo 'PASS cloud mock qualification and scoped monthly PostgreSQL acceptance'
  exit 0
fi
if [[ "$mode" == intelligence ]]; then
  echo 'PASS deterministic-first routing, default mock policy, aggregate budget receipts and calendar comparison'
  exit 0
fi
stage=cancelled_replay
sql -c "SET SESSION AUTHORIZATION personal_worker; SELECT beta.acquire(); SELECT beta.roll_forward();" >/dev/null
[[ $(sql -c "SELECT count(*) FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule WHERE p.request_id=201 AND o.enabled") == 0 ]]
echo 'PASS scoped annual projection, no duplicates, confirmed cancellation and past projection fencing'
stage=compatibility_rollback
before_counts=$(sql -c "SELECT (SELECT count(*) FROM beta.proposal),(SELECT count(*) FROM beta.occurrence),(SELECT count(*) FROM beta.slot),(SELECT count(*) FROM beta.ui_call),(SELECT count(*) FROM beta.lunar_schedule),(SELECT count(*) FROM beta.llm_spend)")
sql -f - < scripts/daily-feedback-compat.sql > "$tmp/compat" 2> "$tmp/compat-error"
[[ $(sql -c "SELECT (SELECT count(*) FROM beta.proposal),(SELECT count(*) FROM beta.occurrence),(SELECT count(*) FROM beta.slot),(SELECT count(*) FROM beta.ui_call),(SELECT count(*) FROM beta.lunar_schedule),(SELECT count(*) FROM beta.llm_spend)") == "$before_counts" ]]
[[ $(sql -c "SET SESSION AUTHORIZATION personal_gateway; SELECT beta.acquire(); SELECT count(*) FROM beta.ui_rules(901,902);" | tail -1) == 25 ]]
echo 'PASS compatibility rollback leaves ledgers intact and restores the legacy page cap'
