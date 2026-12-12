# Native smoke plan (UAT-ISOLATED-02) — prepared, NOT executed

Candidate: one immutable 40-hex commit (the launch checks `git rev-parse HEAD` equals it and the tree is clean). Pins: PG17 image
sha256:ff871389...b4f, app image sha256:fff0b1b5...ca, docker daemon id 44c1ef83-c50e-4ecc-8f19-4b112bc40f29 (all from tests/native_fresh_recovery.sh).
Bounds: `--network none`, no ports, `--pull never`, `--cap-drop ALL`, no-new-privileges, read-only root, 512m / 1 cpu / 128 pids, harness 300 s,
whole run <= 900 s, nonce labels, owner-only temp root. The harness runs in the pinned app image with the repository mounted read-only.

Sequence: daemon/image/candidate checks -> empty labelled inventory -> start PG -> observe container id, network, ports, mounts, socket, labels ->
fresh-cluster identity (database, system_identifier, socket dir, no beta schema, no extra databases) -> exact bytes of base 0001..0032 and the
reviewed release chain piped from the single verified read -> router-function check -> harness (preview, confirm, /rules read, cancel; independent SQL
oracle) -> label-scoped cleanup with before/after inventories (failed inventory = failure).

Owner commands (approval digest bound to template + candidate):
  python3 -B -m tools.uat.isolated plan --candidate <sha>          # prints template_digest and approval_digest
  UAT_ISOLATED_ALLOW=disposable-only UAT_ISOLATED_PLAN_SHA256=<approval_digest> \
      python3 -B -m tools.uat.isolated native-smoke --candidate <sha>
Without the approved digest the second command exits 64 before touching docker. The rendered plan (nonce, root, repository, candidate substituted
per argument) has its own digest, printed in the evidence; the container id and system identifier are bound at run time from observation.

Known limits: runtime custody binding follows tests/native_recovery_receipt.py and may be refused by the release schema (reported as blocked);
reminder delivery has no injected clock (blocked); pause/resume need the conflict router (functional expansion).

## Functional expansion (DRAFT; `plan --plan-mode functional`; native-smoke refuses it)
Same harness and plan. Adds, in order: stale/wrong UUID, modify with exact confirmation, pause/resume (configure_conflict_router), reminder delivery
and dedup by slot (needs a clock seam), then catalogue cases over the harness in small batches, then the reviewed calendar publication route once the
owner provisions the calendar assets (CALENDAR-READINESS.md). The 289-case suite is not required before the first smoke.
