# Integration item I-1 handoff

Codex implemented this offline working-tree change on
`development/m2-l1l2-i1-schema` at integrated base
`5c77a4b72a5452d61821fc43f045a0148221d3e7`. Claude changed-path review
is pending.

## Changes

- The six isolated Level 1 templates use the same ordered migration steps
  and byte pins. The chain consists of the accepted 55-file Gregorian
  prefix followed by `e0037_00_lunar_profile_windows.sql`. Each template
  binds `migration_chain_sha256` to canonical JSON for the 56 ordered
  `{"path": ..., "sha256": ...}` pairs. The time-shifted Adhika plan uses the
  same migration builder and retains its existing template digest. The
  historical smoke template still binds its original 53 migrations.
- The 22-case civil profile runs the pinned before-fixture after e0035,
  applies both e0036 migrations, and immediately runs the pinned
  after-fixture. That fixture verifies the representative legacy rows and
  removes them before e0037. The two fixture inputs carry their original
  byte pins and are outside the migration-chain digest.
- The worker-source derivation scans all 56 migration inputs, including
  executable `DO` blocks and conditional backfills. The e0036 and e0037
  migrations add zero migration-time insert targets. The five exclusions
  remain `beta.lunar_profile_scope`, `beta.lunar_reference`,
  `beta.lunar_rule_member`, `beta.monthly_dashami_calendar` and
  `beta.pre_activation_key_fence`. The source checks for unexpected
  migration rows across the dump scope before it runs the seed.
- Each worker restore applies all 56 migrations first. It inspects the TOC
  from the verified decrypted archive bytes before transactional restore.
  The source and restore TOC checks require the new
  `beta.gregorian_occurrence_edit` entry, and the worker's independent SQL
  snapshot checks that the restored table is empty. The worker independently
  recomputes the history digest before cutover.

## Offline template digests

Shared migration-chain SHA-256
`5044109f812c3f26e1cdf5837ddf5c1feb6b45fd3fb25fb420bf81770d16efa9`.

| Profile | Historical `5c77a4b` template SHA-256 | I-1 working-tree template SHA-256 |
| --- | --- | --- |
| `civil-functional` | `f4571c3e911f73b7c252865ffc3ca513e47779fbcf5946825d02f50bfff1096a` | `3e4f9de89e8d41e316c06d0ee4d26591fc046903b6e27acb7a69db4f7e69ffe8` |
| `lunar-functional` | `051501c48877879f94c74eb62b8d27874315f0622deee4decaa77f317a14bac0` | `4212b776bd554b1ad45ed43c8cf73361f3259adc3276e15b6718e9bab7f5421c` |
| `civil-worker` | `8946d025ad3ad5ee481fd20bf92d806880d5cc3a4100e8b849456a367dd68b73` | `0867d432c71880be99b7b793e5526a068df46630c0ffc38d8868fe75bc91c8a3` |
| `civil-worker-pre-send` | `a32781f00d7100ba134a1c4c7502e0d83c5c7a21e45d7c3d49a531865ee550f8` | `e9df356cd1b726e46fe24c1882fa49dab2ad95fd59af0fdf5b71f80ac32a8f47` |
| `civil-worker-unknown` | `d3e201357bb5cb9cfc3397f172bf80f4efa2925c636741ab748aa53323791b07` | `7cee3cde4c02aaf6a200b34b3d2451725dbbe82532c110c38928f65ddff116fa` |
| `worker-source` | `45692cae499c94faf97cc7a7d5b1a2da1bafc01f894e504d241b5de98d21ea66` | `4ad78c231fcfb3976726296ba5f4d6297bf3ff0683de5901f27449f6f6371c31` |

The three worker restore entries are templates in the blocked state without
archive and history pins. Re-render after independent review and adoption
of that pair, then bind approvals to the immutable integrated candidate.
Historical plan pins remain in the [Package A handoff](A-handoff.md),
[Package C handoff](C-handoff.md) and
[integration ledger](../../M2_L1_L2_COMPLETION_LEDGER.md). The accepted
20-case civil receipt at `2d971b6` on 55 migrations and 13-case lunar receipt
at `545f8e5` on 56 migrations retain their individual scopes.
[Civil receipt](../../M2_PANCHANG_CLOSURE_ENGINEERING.md#od-23-and-final-od-20-remediation)
· [Lunar receipt](../../M2_L1_L2_COMPLETION_01.md)

## Offline validation

- `~/venvs/m2-context-safe/bin/python -B -m unittest discover -s tests`
  stalled in existing asyncio test teardown. A diagnostic run used the
  same interpreter and full discovery with a 100 ms cap on the event
  loop's selector wait. It completed in 17.451 seconds with 1,303 tests,
  1,286 passes, 10 skips and seven errors. The seven existing local TCP/TLS
  tests failed during sandboxed socket creation or bind. No test assertions
  failed. The full suite still needs a clean run in a loopback-capable
  environment.
- The focused UAT suite passed all 212 tests. It checks ordered byte pins
  and the shared digest, the exact civil fixture placement, the 56-file
  exclusion derivation, and stale worker archive refusal before restore.
- Offline rendering compared all six template digests. The smoke digest
  remained `7d05aaade7dade4c0c09039731e65341ffb716a24236c6bf1902f012ed3f017e`.
  The blocked time-shift template rendered against `5c77a4b` remained
  `fd55b5a63ebd6f2428cb4bd8353201eff127d89e5b519289c9c8b3ae43da3846`.
- Git comparison against the base confirmed identical database and
  fixture bytes. Explicit safe-source and whitespace checks passed. The
  candidate remains uncommitted.

## Open risks and gates

- Claude review and exact candidate-bound authorization remain pending.
  Integrated native execution still needs to demonstrate that the upgraded
  civil path, lunar cases and worker checks pass on the final schema.
- A separately granted worker-source run must produce a final-schema
  archive. Independent review must verify its TOC, row and sequence contents,
  cleanup and source baseline before adopting the archive and history pins
  for all three restores. The baseline digest includes the new table and
  the altered proposal row shape. Native restore, cutover and deadline
  behavior on this chain remain unverified.
- The lunar fixture window ends at 00:00 IST on 20 December 2026.
  A later run needs refreshed and reviewed fixtures. The independent
  time-shifted Adhika and dedicated Telegram acceptance gates remain open.
