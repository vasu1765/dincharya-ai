#!/usr/bin/env bash
# EXPERIMENTAL / NOT EXECUTED / NON-AUTHORITATIVE copy of scripts/daily-restore.sh (base 8e12b24).
# Disposable-target restore rehearsal only. Not applied to Acer or the protected environment.
# Original safety steps keep their original relative order; every change is listed in DIFF_FROM_ORIGINAL.md.
# Validator functions relied on (database/experimental/stage1/restore/e0034_restore_validator.sql):
#   e0034_restore.install_fence_precondition(arch), e0034_restore.record_validation(arch,stage),
#   e0034_restore.occurrence_digest(arch), e0034_restore.activation_guard(arch)
# Consolidated migration (database/experimental/stage1/migration/, supplied by path) is expected to provide, in schema beta:
#   a replaced beta.check_activation_plan that calls e0034_restore.activation_guard('beta'); the 0034 layout.
set -euo pipefail
umask 077
# EXP-1: explicit opt-in for experimental disposable runs only.
[[ ${RESTORE_EXPERIMENTAL_ALLOW:-} == disposable-only ]] || { echo "Experimental restore refused: RESTORE_EXPERIMENTAL_ALLOW=disposable-only not set" >&2; exit 1; }
# EXP-2: the target database name is never defaulted. It must be an rh_disposable_* name and must not look like a real database.
tdb=${EXP_TARGET_DB:?disposable target database name (rh_disposable_*)}
[[ $tdb =~ ^rh_disposable_[a-z0-9_]{1,40}$ ]] || { echo "Restore target name refused" >&2; exit 1; }
if [[ ${tdb,,} =~ (personal|dincharya|candidate|prod|live|template) ]]; then echo "Restore target name refused" >&2; exit 1; fi
# EXP-3: the reviewed validator and consolidated migration are pinned by independently supplied SHA-256 values.
validator=${EXP_VALIDATOR_SQL:?path to e0034_restore_validator.sql}
validator_sha=${EXP_VALIDATOR_SHA256:?independently retained validator SHA256}
migration=${EXP_MIGRATION_SQL:?path to the consolidated experimental migration}
migration_sha=${EXP_MIGRATION_SHA256:?independently retained migration SHA256}
[[ $validator_sha =~ ^[0-9a-f]{64}$ && $migration_sha =~ ^[0-9a-f]{64}$ ]]
[[ -f "$validator" && ! -L "$validator" && -f "$migration" && ! -L "$migration" ]]
id=${1:?full container ID}
archive=${2:?approved ciphertext}
digest=${3:?independently retained SHA256}
cert=${4:?recipient PEM}
key=${5:?recovery key}
[[ $id =~ ^[0-9a-f]{64}$ && $digest =~ ^[0-9a-f]{64}$ ]]
docker inspect "$id" | python3 -c '
import json,sys
c,=json.load(sys.stdin)
h=c["HostConfig"]
ok=(c["Image"]=="sha256:ff87138949ad9a46f32ff23bd6852b52ce024a13dffe9b4087be98292cdd3b4f"
 and c["Config"]["Labels"].get("org.dincharya.restore")=="daily-isolated"
 and h["NetworkMode"]=="none" and set(h.get("Tmpfs") or {})=={"/var/lib/postgresql/data"}
 and all(m["Type"]=="tmpfs" and m["Destination"]=="/var/lib/postgresql/data" for m in c["Mounts"]))
if not ok: sys.exit("Restore target refused")'
sql() { docker exec -i "$id" psql -XqAt -U postgres -v ON_ERROR_STOP=1 -d "$tdb" "$@"; }
# EXP-4: confirm the connected database really is the validated name.
[[ $(sql -c 'SELECT current_database()') == "$tdb" ]]
[[ $(sql -c "SELECT count(*) FROM pg_namespace WHERE nspname NOT IN ('public','information_schema') AND nspname !~ '^pg_'") == 0 ]]
[[ $(sql -c "SELECT count(*) FROM pg_class WHERE relnamespace='public'::regnamespace") == 0 ]]
# Fail closed rather than placing a plaintext database dump in the default /tmp.
[[ $(findmnt -n -M /dev/shm -o FSTYPE) == tmpfs ]]
tmp=$(mktemp -d /dev/shm/dincharya-daily.XXXXXXXX)
trap 'rm -rf -- "$tmp"' EXIT
# Authenticate the exact private copy passed to OpenSSL.
[[ -f "$archive" && ! -L "$archive" ]]
cp -- "$archive" "$tmp/ciphertext"
[[ $(sha256sum < "$tmp/ciphertext" | cut -d' ' -f1) == "$digest" ]]
# EXP-5: authenticate private copies of the validator and migration before any of their SQL is sent to the target.
cp -- "$validator" "$tmp/validator.sql"
cp -- "$migration" "$tmp/migration.sql"
[[ $(sha256sum < "$tmp/validator.sql" | cut -d' ' -f1) == "$validator_sha" ]]
[[ $(sha256sum < "$tmp/migration.sql" | cut -d' ' -f1) == "$migration_sha" ]]
openssl cms -decrypt -binary -inform DER -in "$tmp/ciphertext" -recip "$cert" -inkey "$key" -out "$tmp/dump"
docker exec -i "$id" pg_restore -l < "$tmp/dump" >/dev/null
sql -c 'BEGIN; CREATE ROLE personal_executor NOLOGIN; CREATE ROLE personal_gateway NOLOGIN; CREATE ROLE personal_worker NOLOGIN; CREATE ROLE personal_operator NOLOGIN; CREATE ROLE personal_observer NOLOGIN; CREATE ROLE personal_backup NOLOGIN; CREATE ROLE personal_lunar_publisher NOLOGIN; CREATE ROLE personal_lunar_reviewer NOLOGIN; COMMIT'
docker exec -i "$id" pg_restore -e -1 -U postgres -d "$tdb" < "$tmp/dump"
# EXP-6: PRE-FENCE VALIDATION. Install the validator (schema e0034_restore; fails if it already exists), bind evidence to the
# archive digest, validate the restored archive while future enabled occurrences still exist, and refuse on any violation.
sql < "$tmp/validator.sql"
sql -c "CREATE TABLE e0034_restore.archive_binding(validation_run_id bigint PRIMARY KEY REFERENCES e0034_restore.validation_run(id), archive_sha256 text NOT NULL CHECK(archive_sha256 ~ '^[0-9a-f]{64}\$'))"
sql -c "SELECT e0034_restore.install_fence_precondition('beta')"
prefence=$(sql -c "SELECT e0034_restore.record_validation('beta','pre_fence')")
[[ $prefence =~ ^[0-9]+$ ]]
sql -c "INSERT INTO e0034_restore.archive_binding SELECT id,'$digest' FROM e0034_restore.validation_run WHERE archive='beta' AND stage='pre_fence' ORDER BY id DESC LIMIT 1"
[[ $prefence == 0 ]] || { echo "Pre-fence validation recorded $prefence violation(s); refusing to fence. Discard this target." >&2; exit 1; }
# EXP-7: VALIDATED FENCE (replaces the bare fence call). Refuses unless unviolated pre-fence evidence bound to THIS archive digest
# and to the current occurrence digest exists; the installed fence trigger enforces the same evidence a second time.
sql -c "BEGIN; REVOKE ALL ON DATABASE \"$tdb\" FROM PUBLIC; DO \$chk\$ BEGIN IF NOT EXISTS (SELECT 1 FROM e0034_restore.archive_binding b JOIN e0034_restore.validation_run r ON r.id=b.validation_run_id WHERE b.archive_sha256='$digest' AND r.stage='pre_fence' AND r.violation_count=0 AND r.occurrence_sha256=e0034_restore.occurrence_digest('beta')) THEN RAISE EXCEPTION 'pre-fence evidence for this archive digest missing' USING ERRCODE='42501'; END IF; END \$chk\$; SELECT beta.fence_restore(); COMMIT"
[[ $(sql -c 'SELECT count(*) FROM beta.authority WHERE enabled') == 0 ]]
# EXP-8: apply the consolidated experimental migration under the fence, then record post-fence evidence (must be clean).
sql < "$tmp/migration.sql"
postfence=$(sql -c "SELECT e0034_restore.record_validation('beta','post_fence')")
[[ $postfence == 0 ]] || { echo "Post-fence validation recorded violation(s); refusing activation." >&2; exit 1; }
# EXP-9: ACTIVATION GUARD. Must pass before authority may be enabled; this script never enables authority itself.
sql -c "SELECT e0034_restore.activation_guard('beta')" || { echo "Activation guard refused" >&2; exit 1; }
[[ $(sql -c 'SELECT count(*) FROM beta.authority WHERE enabled') == 0 ]]
