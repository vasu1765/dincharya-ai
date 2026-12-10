#!/bin/bash
# Run the unified development groups on a freshly migrated disposable candidate.
set -euo pipefail
umask 077
[[ ${STAGE1_NATIVE_ALLOW:-} == disposable-only &&
   ${PGDATABASE:-} == dincharya_personal_candidate &&
   ${PGUSER:-} == postgres && ${PGPORT:-} == 5432 &&
   ${PGHOST:-} == /var/run/postgresql &&
   -S $PGHOST/.s.PGSQL.$PGPORT ]] || {
  printf 'A separately authorized disposable Stage 1 runner socket is required.\n' >&2
  exit 64
}
unset PGSERVICE PGSERVICEFILE PGOPTIONS PGHOSTADDR
[[ $# == 0 || ( $# == 1 && $1 == --diagnostic ) ]]
result=0
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
log=$(mktemp)
trap 'rm -f -- "$log"' EXIT
for group in run_candidate_equivalence.sql run_review_inbox.sql run_occurrence_decisions.sql run_occurrence_recovery.sql \
  run_legacy_paths.sql run_rule_transitions.sql run_modification_journey.sql run_gateway_boundaries.sql \
  run_initial_lunar_approval.sql run_production_paths.sql run_remediation.sql; do
  if ! psql -Xq -v ON_ERROR_STOP=1 -v VERBOSITY=verbose -f "$here/$group" >> "$log" 2>&1; then
    if [[ $# == 0 ]]; then cat "$log" >&2; exit 1; fi
    printf 'DIAGNOSTIC FAILED %s\n' "$group" >> "$log"
    result=1
  fi
done
# The committing two-session paired race runs last: every group above ends in ROLLBACK and leaves the database empty.
if ! bash "$here/run_paired_race.sh" >> "$log" 2>&1; then
  if [[ $# == 0 ]]; then cat "$log" >&2; exit 1; fi
  printf 'DIAGNOSTIC FAILED paired race\n' >> "$log"
  result=1
fi
cat "$log"
(( result == 0 )) || exit "$result"
sed -nE 's/^.*NOTICE: +([0-9A-Z]{5}: )?PASS (U[CRDVTG]-[^ ]+)$/\2/p' "$log" |
  LC_ALL=C sort | diff - <(LC_ALL=C sort "$here/EXPECTED_LABELS.txt")
