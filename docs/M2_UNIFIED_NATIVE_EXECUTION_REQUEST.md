# Unified M2 disposable native verification

Native execution requires separate bounded owner authorization. Use the exact
published revision, Git tree and checksums in the matching PR #39 execution
packet. That packet pins the runner, archive manifest, 43-entry migration pin
list, nine-entry unified migration manifest and attended launcher.

## Proposed execution

Allow at most three fresh full-suite attempts within 120 attended minutes,
plus bounded cleanup. Reserve a full attempt for the final candidate. Preserve
failed synthetic evidence. Before retrying, diagnose and correct the defect
offline, publish a clean checkpoint, and verify its exact pins under the
authorized boundary. Stop on a protected-resource discrepancy, missing
prerequisite or exhausted budget. The launcher invokes `run_stage1.sh
--unified` and the runner requires a complete offline pass before starting
disposable PostgreSQL.

- Load historical migrations 0001–0033, accepted e0034_00–09, then
  e0035_00–08. Verify file hashes and exact ordering.
- Use local linux/amd64 PostgreSQL 17.11 image
  `sha256:ff87138949ad9a46f32ff23bd6852b52ce024a13dffe9b4087be98292cdd3b4f`.
  One container at a time with two CPUs, 2 GiB RAM, 256 PIDs, 1 GiB PGDATA
  tmpfs, network mode none, no published ports, `--pull never`, a read-only
  archived source mount and isolated disposable sockets where required.
- Use the pinned Python 3.12 environment, DE440s, public OC-001 references,
  pypdf wheel and Node in the exact packet. Run offline tests through
  command-specific approval in the loopback-only user and network namespace.
  Expect 871 application, 86 Panchang and 142 unified tests with zero
  failures, errors and skips.
- Verify STOP, daemon and image identity, protected metadata and competing
  operations before and after. Keep evidence private in a fresh mode-0700
  directory. Save logs, archive SHA-256, source/restored fingerprints,
  role and contention evidence and cleanup audit. Remove attempt-owned
  resources and confirm no labelled or scratch residue.

## Acceptance inventory

Expect 899 inventoried assertions comprising 620 accepted Stage 1 labels,
240 unified SQL labels, 32 unified gateway and recovery journey labels and
all seven original REM-01 assertions. Require LU-10 with its exact SQLSTATE
and message, installed definitions, effective privileges, contention and
protection checks. The [coverage matrix](M2_UNIFIED_NATIVE_COVERAGE.md)
specifies exact inventories. Compare changed-path Stage 1 groups again on
the unified schema.

The unified journeys use simulated Telegram, owned PostgreSQL sessions and a
genuine exported snapshot dump and restore. They verify archive and target
identity, recovery fencing, synthetic activation and independent activation
refusal. Results remain scoped to isolated synthetic execution.
