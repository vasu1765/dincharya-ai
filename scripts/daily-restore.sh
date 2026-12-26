#!/usr/bin/env bash
# Restore rehearsal only. Refuse every connected or persistent target.
set -euo pipefail
umask 077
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
sql() { docker exec -i "$id" psql -XqAt -U postgres -v ON_ERROR_STOP=1 -d dincharya_personal_candidate "$@"; }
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
openssl cms -decrypt -binary -inform DER -in "$tmp/ciphertext" -recip "$cert" -inkey "$key" -out "$tmp/dump"
docker exec -i "$id" pg_restore -l < "$tmp/dump" >/dev/null
# Every NOLOGIN role a current archive references, from the reviewed release restore (restore-rem01-rollback.py ROLES),
# read as a literal without executing that module. One list for both restore paths.
roles=$(python3 -I -S -B - "$(dirname -- "$(readlink -f -- "$0")")/restore-rem01-rollback.py" <<'PY'
import ast, re, sys
tree = ast.parse(open(sys.argv[1], encoding="utf-8").read())
found = [ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
         and [getattr(t, "id", None) for t in n.targets] == ["ROLES"]]
roles, = found
assert type(roles) is tuple and roles and len(set(roles)) == len(roles)
assert all(re.fullmatch(r"personal_[a-z_]{1,40}", r) for r in roles)
print(" ".join(roles))
PY
)
create="BEGIN;"; for role in $roles; do create+=" CREATE ROLE $role NOLOGIN;"; done
sql -c "$create COMMIT"
docker exec -i "$id" pg_restore -e -1 -U postgres -d dincharya_personal_candidate < "$tmp/dump"
# An archive with the e0034 restore validator refuses a bare fence: validate (no violations) against this archive digest
# and a fresh recovery operation, fence through the validated wrapper, then validate again. Older archives keep the
# historical fence.
validator=$(sql -c "SELECT to_regprocedure('e0034_restore.fence_with_validation(name,text,uuid,name)') IS NOT NULL")
[[ $validator == t || $validator == f ]]
if [[ $validator == t ]]; then
  operation=$(sql -c 'SELECT gen_random_uuid()')
  [[ $operation =~ ^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$ ]]
  [[ $(sql -c "SELECT e0034_restore.record_validation('beta','pre_fence','$digest','$operation',current_database())") == 0 ]]
  sql -c "BEGIN; REVOKE ALL ON DATABASE dincharya_personal_candidate FROM PUBLIC; SELECT e0034_restore.fence_with_validation('beta','$digest','$operation',current_database()); COMMIT"
  [[ $(sql -c "SELECT e0034_restore.record_validation('beta','post_fence','$digest','$operation',current_database())") == 0 ]]
else
  sql -c 'BEGIN; REVOKE ALL ON DATABASE dincharya_personal_candidate FROM PUBLIC; SELECT beta.fence_restore(); COMMIT'
fi
[[ $(sql -c 'SELECT count(*) FROM beta.authority WHERE enabled') == 0 ]]
