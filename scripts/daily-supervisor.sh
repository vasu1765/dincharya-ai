#!/usr/bin/env bash
# Persistent runtime supervisor around scripts/daily-host.sh. Usage: daily-supervisor.sh --config FILE
# Honours STOP, restarts only inside the approval window with bounded attempts, never runs two workers.
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
exec python3 -B "$here/ops-maintenance.py" supervise "$@"
