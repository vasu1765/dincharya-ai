#!/usr/bin/env bash
# OPS-MAINTENANCE-01 entry point. Usage: daily-maintenance.sh --config FILE [--dry-run] [--force] [--clear-failure]
# Sequence: precheck, park (STOP), bounded wait for exit, checkpoint, encrypted backup, scrub, health, record, restart-if-allowed.
# Fails closed; STOP stays on any failure. Scheduling it requires owner authorization (docs/OPS_MAINTENANCE.md).
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
exec python3 -B "$here/ops-maintenance.py" maintenance "$@"
