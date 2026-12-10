# Unified M2 disposable native verification

Native execution requires separate bounded owner authorization. Use the exact
published revision, Git tree and checksums in the matching PR #39 execution
packet. That packet pins the runner, archive manifest, 43-entry migration pin
list, nine-entry unified migration manifest and attended launcher.

## Proposed execution

Allow at most five fresh full-suite attempts within 120 attended minutes,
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
  Expect 871 application, 86 Panchang and 144 unified tests with zero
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

## Pinned candidate for native execution (verified on the published head)

Candidate source revision: `e5166c8b6c2229027c6ced6c0b8cbaf30c38bae8`, Git tree `b43709fd85621237cd7c76b16e1fec3459bb4745`. This packet commit is documentation-only and is not part of the candidate.

Offline gates on the earlier candidate 2c71dc1 (recorded 2026-12-10, zero skips, zero errors; the 871, 86 and 144 test counts are unchanged by this candidate, which adds no test method): authoritative `tests/run_offline_gates.py` reports `Ran 871` and `Ran 86` (Panchang), `GATES: OK`; `tests/experimental_unified` through the gate runner reports `Ran 144`, `OK`.

| Artifact | SHA-256 |
|---|---|
| tests/experimental_stage1/native/run_stage1.sh | 75375ce085ac41b5cd11cbc3c1dc47941f056f723ace019e74a9d2257fdd1c4b |
| tests/experimental_unified/run_native.sh | 69e48fc4f58cafe6fa16ce75ca06747d3544469dcc474a8166d6a8fbefe19201 |
| tests/experimental_unified/attended_launch.sh | a25d63045944125022fe2c4b4df0182268a3d7860935dd6201c3bcb02ad7e64e |
| database/experimental/stage1/archive_lifecycle/run_lifecycle.sh | 34ded4ee07c6b8e8f8973d1b2ee89b359492a68ed9ea294fdc70f41619da4311 |
| database/experimental/stage1/archive_lifecycle/MIGRATION_PINS.txt (43 pins) | 75145a3b48f17a8f62237963cc4fee9f82375d75e96eb77b87baf6ba9e0676b2 |

Accepted Stage 1 migrations e0034_00 to e0034_09 (unchanged from `50107669`; manifest verified):

| File | SHA-256 |
|---|---|
| e0034_00_restore_validator.sql | 0df96f1ac8c4ecaef41577382b70a654cdee293e981addb0d66977781411116e |
| e0034_01_objects.sql | a8bbfbbe027c16057fd9e196b87eee60efded32c2b6277c640785dbf0f2eb5d1 |
| e0034_02_enumerator.sql | 5dac0d4be1ec3c320c45292c88597c89d0744a3a2ac95715b9d18f1271a8b00c |
| e0034_03_materializer_and_planner.sql | 4700f432175bf2065a1b857d845dcde4cbfd9d5bec80d33d556328f277d300fd |
| e0034_04_journal.sql | 9e0f69116c1515fb129a8c5e2a9613ac500c2753b60edaf609f611e18b23d937 |
| e0034_05_guard_and_activation.sql | 59b15889582b0eb1a1b2fa8b83f9ae3ff88722f78b1bb1896f909484d1278b8a |
| e0034_06_lock_order.sql | 58b9d68e3e10a06f4fdbe1b324f9090ad13e99467e5d69fc5424e33fb70223c3 |
| e0034_07_offer_lifecycle.sql | bdff8c8a42e51b862d38456e26852a2ef902bd3df6aaf37d13a2538fed5503fd |
| e0034_08_ordinary_decision.sql | f9103165e6d780b1cdd821da52881151c470fa438b8548467b4de8a483706014 |
| e0034_09_privileges.sql | 29513dbe53c7f20ffc4de3cf2cb9a7fc7023529968ce4bb2e3fa2b3c22110b4a |

Unified migrations e0035_00 to e0035_08 (manifest verified, nine entries):

| File | SHA-256 |
|---|---|
| e0035_00_candidate_enumeration.sql | 22c681df649d8a25689639c6a0589659a6a5f0bf2439730075713ab5fc0a54ae |
| e0035_01_occurrence_review_inbox.sql | 4d74c63e200dc60e6fd1484d034e3391342a629521c7dbed49a2571d5e82a3a4 |
| e0035_02_review_notice.sql | cfe5812288897de197354a21ce7b65718a9fbfc46e151cd77ea53565deb39182 |
| e0035_03_occurrence_decision.sql | 56604a72be5c03290ae430e6fc4d22a4e1b5f22624f2fb105fc79d0e846dd1b2 |
| e0035_04_skip_recovery_archive.sql | c6109f5de696309bc28e230e34207f3ca8a26686fb827b4bda7dfdd2510468ff |
| e0035_05_lunar_approval.sql | 804c18c5c8c5790b152a74261807a05baf38bac5b58aa9f0c224a9201bcee32c |
| e0035_06_pause_resume_modify.sql | 85226ee2ee4ceb4b2537ab04ff86d08b7bdba59cc4c45ad02979df121698a0a2 |
| e0035_07_gateway_actions.sql | 52339d787262944c0184a88d11cd51b7146b6abaeebc9f8733bfdadef0b7839b |
| e0035_08_initial_lunar_approval.sql | 34084ff33774a6d1a34574d1719fe93b328a6ff8f7386035b7f78951d2d3b984 |

Expected native inventory: 620 accepted Stage 1 labels (106 contract, 287 planner, 122 lunar regression, 17 lunar guard, 11 gateway, 77 archive), 252 unified SQL labels (240 earlier labels, 5 production-path labels, 7 two-session paired race labels), 32 unified journey labels, and the seven REM-01 assertions, for 911 in total (plus LU-10). Stage 1 label files are unchanged from the accepted revision.

## Outstanding blockers before native execution may be authorized

- Native execution has not been authorized and has not occurred. Docker and PostgreSQL remain unexecuted.
- No PostgreSQL parser has checked the unified or accepted SQL. The first native step must parse every migration on a disposable cluster before any label runs.
- The two-session paired mid-batch race (`run_paired_race.sh`) and the production-path group are added, unexecuted. Fixture-only writes that cannot reach a production path are listed with reasons in the coverage matrix.
- The attended launcher `tests/experimental_unified/attended_launch.sh` is pinned above; its `--preflight` mode verifies the packet without starting PostgreSQL.
- `tests/experimental_unified/` has no `__init__.py`, so direct `unittest discover` fails. The repository gate runner passes, so this is a consistency defect to repair, not a test failure.
- The `P2110` attribution in the coverage notes is incomplete: the code is raised on more than one path.
