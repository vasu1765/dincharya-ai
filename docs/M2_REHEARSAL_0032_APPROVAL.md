# Owner approval packet: restored schema-0032 migration rehearsal

**Status:** prepared, not authorized. Nothing here restores, migrates, signs or starts anything. Acer remains under STOP.

## Purpose

Prove the promotion chain on a fenced, disposable restore of the real parked personal database before any personal
migration: 0033, then `e0034_00..09`, then `e0035_00..09`, exactly as pinned
([promotion route](M2_RELEASE_INTEGRATION.md#release-migration-promotion-route)). Native run 7 already proved row
preservation on a populated synthetic 0033 database; this rehearsal adds real data and the 0032→0033 step.

## Owner decisions requested

| # | Decision | Access it grants |
| --- | --- | --- |
| D1 | Develop the rehearsal extension below (offline tests, one focused Codex verification) | Source development only |
| D2 | Take a fresh encrypted archive of the parked database (attended checklist step 3) | Protected read and archive write, STOP kept |
| D3 | Approve the exact rehearsal plan (canonical JSON and its SHA-256) and one window of at most 120 minutes | One disposable restore and the migration run |

D2 is required because the live beta (pin `101a861`, schema 0032) ran until 11 December 2026 00:35 IST, after the last
pinned capture. Each decision is separate; none authorizes signing, personal migration, forecast publication, relay
promotion, startup, STOP removal or deployment.

## Tooling (D1)

`scripts/restore-rem01-rollback.py` restores a pinned schema-0032 archive into a networkless tmpfs PG17 scratch with
`NOLOGIN` roles, verifies it (`scripts/rem01_rollback_verify.py before`), applies `beta.fence_restore()`, verifies
again (`after`) and removes only its labelled container. Its plan scope is fixed to `pre-0033 rollback restore only`
and it applies no migration. The minimum extension:

- A second scope, `schema-0032 migration rehearsal`, with the same plan fields and checks.
- After the `after` verification on the fenced scratch: fingerprint every `beta` table over its 0032 columns
  (`fingerprint_sql` from `tests/integration/m2_completion_native.py`), apply `database/personal/0033_*.sql`, then the
  files returned by `release_chain()` (pins verified first), each with `psql -v ON_ERROR_STOP=1`, and fingerprint again.
- Probe router attachment with the pinned application image, networkless, against the scratch socket (as native run 6).
- Emit `rehearsal.json` (fingerprints, per-file migration digests and outcomes, router result). Never emit a signing
  payload; never read a signing key; keep the existing cleanup guarantees.

## Plan fields (D3)

`scope` = `schema-0032 migration rehearsal`, `revision` (exact clean checkout), `host`
`44c1ef83-c50e-4ecc-8f19-4b112bc40f29`, `opens` and `expires` (Unix seconds, at most 7200 apart), `operator_root` (STOP
directory), `capture` and `capture_sha256`, `archive_root` and `archive_sha256` (from D2), `recipient_pem` and
`recipient_sha256`, `recovery_key` (protected CMS key path), `output` (new private directory outside the checkout).
The recovery custodian supplies the CMS passphrase on protected standard input.

## Procedure

1. Preconditions: STOP present (mode 0600, directory 0700); service parked and drained; pinned daemon and images;
   protected-container metadata and Docker inventory snapshot recorded.
2. Run the extended runner with the plan and its owner-approved SHA-256 from the exact clean checkout.
3. After the run: protected metadata and inventory unchanged, no labelled residue, STOP present. Store the output
   privately (mode 0600); publish only a sanitized summary.

## Pass criteria

- `before` and `after` restore comparisons pass; the fence disables authority with a new epoch.
- 0033, all ten `e0034` and all ten `e0035` files apply without error, in pin order.
- Every pre-existing `beta` table fingerprint over its 0032 columns is identical before and after the migrations.
- Existing occurrences receive `generation = 1` and no `override_offer`; no `beta` constraint is left unvalidated.
- The conflict router attaches.

## Bounds and stop conditions

One attempt, plus one more only after an offline correction and a fresh D3 plan. Stop and clean up on any failed check,
window expiry, missing STOP or protected-environment discrepancy. The scratch is disposable, so there is nothing to roll
back; the personal database is never opened for writing.

## What follows a pass

Recovery custody and signing, relay and host readiness, then the attended activation (personal migration, 2027
forecast publication, STOP removal by the owner), live Telegram verification and seven-day observation, each with its
own authorization ([remaining route](M2_COMPLETION_READINESS.md#shortest-remaining-route)).
