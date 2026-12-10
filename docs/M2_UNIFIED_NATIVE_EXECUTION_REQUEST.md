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

Candidate source revision: `91f27f240384d228108133fcfa0774da8293dc32`, Git tree `cc32f9a5d68d85ede55369540fdf62525e86985e`. This packet commit is documentation-only and is not part of the candidate.

Offline gates on the earlier candidate 2c71dc1 (recorded 2026-12-10, zero skips, zero errors; the 871, 86 and 144 test counts are unchanged by this candidate, which adds no test method): authoritative `tests/run_offline_gates.py` reports `Ran 871` and `Ran 86` (Panchang), `GATES: OK`; `tests/experimental_unified` through the gate runner reports `Ran 144`, `OK`.

| Artifact | SHA-256 |
|---|---|
| tests/experimental_stage1/native/run_stage1.sh | 4c15703d65b20f6c7d7bcc485186926c4d66bc61d8c7342fae6bde60d825ca8a |
| tests/experimental_unified/run_native.sh | b62e8711d9d648e9ebb252e4ae2e74c22c4a18a15e0d4b5488f7bc17e5104808 |
| tests/experimental_unified/attended_launch.sh | 9130595c5162d4c6ce12cb5f517dd36dc81367d4e58df67dc1c86e9a6af1dc8a |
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

## Native cycle through attempt 2

The attended window opened at 11:01:20 UTC on 10 December 2026 and
closes at 13:01:20 UTC on the same date. Attempt 1 stopped in the
offline gate. The transfer confirmed unchanged protected metadata and
removed the verified orphan scratch. Attempt 2 completed all 1,101
offline tests and installed the exact 43-file Stage 1 schema. It stopped
before the installed-definition assertions because their accepted helper
had been pruned with historical scaffolding. The candidate above
restores the exact helper bytes and checks native SQL include targets
offline. Attempt 2 confirmed cleanup, unchanged protected metadata and
STOP.

The unified native groups remain pending. The remaining attempts use
the original evidence root, original clock and pinned launcher.

Attempt 3 passed the original 620 Stage 1 checks, LU-10, the installed
definition and contention gates, and their affected overlay regressions.
It stopped at UC-unqualified-withheld because the fixture queried
qualification as a superuser, which PostgreSQL recognizes as a member of the
synthetic calendar authority role. The corrected fixture verifies the same
withholding claim from the existing production-like no-authority role.

Use launcher `--diagnostic` for attempt 4. After normal Stage 1 regression,
it records failures across independent unified SQL groups and proceeds to
the separate gateway/archive and REM-01 databases. A diagnostic result is
incomplete acceptance evidence. Retain attempt 5 for the full fail-fast
`--run` mode. The original UTC deadline and protected baseline still apply.

Attempt 4 completed the Stage 1 evidence, all 252 unified SQL labels
(including seven paired contention and five production-path labels),
and all 32 unified gateway and genuine archive labels. The independent
REM-01 phase stopped at setup because the historical app-container
journal directory was unavailable to the host socket runner. The candidate
above selects attempt-owned scratch for that journal. The seven original
assertions and standalone container default are unchanged. STOP, protected
metadata and cleanup were verified.

Use the original evidence root and launcher `--run` for attempt 5, with
the candidate pins above. This is the last authorized attempt and the
complete integrated verification run.
