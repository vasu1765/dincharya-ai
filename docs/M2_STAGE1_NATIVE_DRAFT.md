# Stage 1 real-schema native execution draft

This is a rehearsal design. It does not request or grant execution.
Use the exact revision and digests supplied in the owner authorization request.
The managed sandbox blocks existing loopback/TLS tests, so the runner
requires the full offline gate to pass inside a private loopback namespace
before it calls Docker. On Acer the supported path is a command-specific
approval to run as the ordinary WSL user. The initial sandbox can create
user and network namespaces but rejects the route-netlink socket even
when the new namespace grants its local network administration capability.
The approved command retains a fresh namespace with only loopback and
no routes. It requires no sudo or host network changes.

## Source and environment

Use the exact point on the experimental branch published by draft PR #38.
The execution packet must give its full commit ID, Git tree ID and SHA-256
of `tests/experimental_stage1/native/run_stage1.sh`. The runner validates
all three inputs and stages a read-only Git archive of the commit. The
runner contract currently uses the local, Linux/amd64 PG17 image
`sha256:ff87138949ad9a46f32ff23bd6852b52ce024a13dffe9b4087be98292cdd3b4f`,
with pull disabled and exact PostgreSQL server and dump tooling version
17.11.

The ordered migration list is the 43-entry `MIGRATION_PINS.txt`: historical
`database/personal/0001` through `0033` and experimental `e0034_00`
through `e0034_09`. Byte hashes are verified before sending each migration
to PostgreSQL. The runner uses successive disposable containers, private
Unix sockets, network mode none, read-only source, tmpfs for PGDATA and
no shared production mounts, published ports or retained volumes. The
archive source migrations run under the same exact name and bytes before
the synthetic source database is renamed. A standalone compatibility run
with identifier substitution is a separate diagnostic.

## Proposed run

Proposed second bounded cycle: up to three fresh disposable attempts in a
120-minute attended window plus bounded cleanup. Begin with the complete
runner so its early groups re-establish the carried-forward evidence and
the run can reach contention, the simulated gateway and genuine archive
recovery. A targeted run is optional after diagnosis if it isolates a
specific failure. Pin and explicitly include the targeted wrapper and
group in the authorization before use. Count it toward the same limit
and reserve an attempt for the complete runner. After the owner supplies
authorization, use the verified pins from the execution packet.

```bash
STAGE1_NATIVE_ALLOW=disposable-only \
STAGE1_NATIVE_REV=<approved-full-commit> \
STAGE1_NATIVE_TREE=<approved-git-tree> \
STAGE1_NATIVE_RUNNER_SHA256=<approved-runner-sha256> \
STAGE1_NATIVE_PYTHON=/absolute/path/to/pinned-python \
STAGE1_NATIVE_KERNEL=/absolute/path/to/pinned-de440s.bsp \
STAGE1_OFFLINE_PUBLIC_DIR=/absolute/path/to/pinned-oc001-publications \
STAGE1_OFFLINE_PDF_WHEEL=/absolute/path/to/pypdf-6.1.1-py3-none-any.whl \
STAGE1_OFFLINE_NODE=/absolute/path/to/node \
STAGE1_NATIVE_EVIDENCE=/tmp/<new-owner-approved-evidence-directory> \
bash tests/experimental_stage1/native/run_stage1.sh
```

Use `--offline-only` with the same source and input pins and a fresh evidence
directory to verify the full offline gate without authorizing native
execution. This mode exits before any Docker client invocation. The runner
checks the two published OC-001 files, the PDF reader wheel and the Node
binary before running 871 application tests and 86 Panchang tests. The
standalone REM-01 PostgreSQL suite is categorized under native integration
and retains its seven original assertions and prior acceptance.

Budget one active container at a time, 2 logical CPUs, 2 GiB RAM, up to
1 GiB tmpfs PGDATA and enough private scratch for archive and sanitized
logs. Reserve 45–75 minutes for the first complete attended run, including
review of each group. A failure stops execution and triggers cleanup.
State-changing retries require a fresh disposable run under the final
packet's retry terms. Verify STOP and protected container metadata before
and after each attempt. Stop on a protection discrepancy, time or attempt
limit, tooling or capacity blocker, or a complete pass. Preserve failed
synthetic evidence and clean only resources from the current attempt.
Correct failures and publish or pin a clean new revision before repeating
affected checks. Any final run starts with the full offline gate.

## Evidence and gates

- Contract SQL checks 106 fixed scenario labels plus installed-definition
  checks, including the exact historical worker body. The scenarios cover
  decisions, replacement, journal crash recovery, canonical vectors and privileges.
- The archive lifecycle driver checks its exact 77-label inventory and
  verifies the clean path, archive digest, defective archives, restored
  earlier-epoch intent and role/database cleanup.
- The civil planner checks its 287-label inventory. Lunar regression checks the exact 122-label inventory, plus 17 generic
  re-enable guard labels. Separately, LU-10 is a mandatory gate for SQLSTATE
  `P2001` and the deployment-authority refusal message. The output must
  contain the 17 registered guard labels and exactly one LU-10. The final
  report accounts for 620 registered labels plus LU-10, installed
  definitions, decision/projection contention, exact archive lineage and
  protected-environment and cleanup checks. The fixtures cover legacy
  and paired behavior in PostgreSQL. The offline Panchang run uses the pinned public DE440s kernel. The gateway test requires Python 3.12 and psycopg 3.2.13.
- Concurrency checks the ordinary replacement and override decision against
  worker projection. Archive recovery tests a worker claim against the strict
  fence on the restored source. Both retain lock-wait evidence.
- The gateway group uses a fresh private Unix socket and simulated Telegram.
  Its 11 assertions verify two cross-midnight conflicts, page acknowledgements, restart,
  incorrect callback rejection, exact approval and one journal commit.
  The exact output multiset includes two distinct session acquisitions
  under the same label, one before and one after restart. This journey
  uses simulated transport. The 400-overlap planner component fixture
  uses rollback-scoped simulated authorization above the real 50-pair
  limit. The real guard refusal is asserted before that simulation and
  the guard's restoration is checked afterward. The contract exercises
  journal-backed approval through installed PostgreSQL entry points.
- Retain the candidate, tree, runner and image identifiers and synthetic
  group logs. Archive contents and scratch files are discarded. Confirm
  absence of the disposable container before proceeding to the next group.

Stage 1 release integration requires current native evidence, independent
review, retention of historical evidence and separate owner approval of
source adoption. Acer stays under STOP during this rehearsal. Stage 2 and
Stage 3 are required follow-ons. Stage 1 does not authorize production
migration, deployment, Telegram traffic, recovery signing or M3.
