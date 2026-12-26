#!/usr/bin/env bash
# Owner-operated read-only checks. This command starts no Docker services.
set -euo pipefail
export GIT_OPTIONAL_LOCKS=0
revision=${1:?exact release revision}
root=${2:?owner-only operator state directory}
reviewed_python=${3:?absolute path to the reviewed release Python}
[[ "$revision" =~ ^[0-9a-f]{40}$ && $(git rev-parse HEAD) == "$revision" && -z $(git status --porcelain) ]]
[[ "$root" == /* && ! -L "$root" && -d "$root" && -O "$root" && $(stat -c %a "$root") == 700 ]]
[[ ! -L "$root/STOP" && -f "$root/STOP" && -O "$root/STOP" && $(stat -c %a "$root/STOP") == 600 ]]
[[ "$reviewed_python" == /* && -x "$reviewed_python" ]]
sha256sum --quiet -c docs/daily-release.sha256
"$reviewed_python" -B scripts/review-source-adoption.py --verify-m2-closeout
export PYTHONPATH=.
expected=a8eaa133fcfdafd2bea1c5e567f39fa230a822e5eabc7f6081539972f71600da
rendered=$("$reviewed_python" -B scripts/daily-release-config.py workflow | sha256sum | cut -d' ' -f1)
[[ "$rendered" == "$expected" ]]
daemon=44c1ef83-c50e-4ecc-8f19-4b112bc40f29
[[ $(docker info --format '{{.ID}} {{.OSType}}') == "$daemon linux" ]]
read -r pg app n8n < <("$reviewed_python" -B -c 'from dincharya.attended_runtime import PG,APP,N8N; print(PG,APP,N8N)')
for image in "$pg" "$app" "$n8n"; do
  [[ "$image" =~ ^sha256:[0-9a-f]{64}$ && $(docker image inspect --format '{{.Id}}' "$image") == "$image" ]]
done
printf 'PASS exact source, signed relay render, Acer daemon, local images and protected STOP\n'
printf 'PENDING attended host power, released ownership, history, custody, backup, and activation checks\n'
