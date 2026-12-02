# REC-OVERNIGHT-002 recovery acceptance

The recovery branch advances draft PR #27 from
`5c53faa0f223504e9256c3a109be943af486c62b`. The base remains the
accepted calendar revision `c0c1f5dcdd02a83b8845612623167688fe0167ec`.

## Verified checkpoints

| Stage | Implementation and evidence |
| --- | --- |
| Native delivery and receipt reconciliation | `b56ff63dce60f51d5c27a34fc097240fe8722555`. Migration 0023 and `ReviewedPostgresReceipt`. Actual pinned Python and PostgreSQL used a shared private Unix socket. The in-memory fake transport verified the fsynced SEND_INTENT bytes and exact committed lease reservation before recording its one invocation. The pre-send archive restored a pending slot with no receipt. The reviewed permit settled it once, with zero additional invocations. |
| Reviewed activation | `9b498cfea36151f0edf7926d831da5b9796da216`. Migration 0024 and `recovery_activation.py`. A synthetic owner HMAC approves the exact plan and expiry. An independently pinned tip, archive/checkpoint and renewed epoch are required. SQL requires prior negative receipt and withdrawal reconciliation. An earlier used owner request is burned in the new epoch. The trigger accepts the transition to enabled only in the transaction that records the activation marker. STOP followed by a direct re-enable fails. |
| Application compatibility | `334981c119bed0c3141c525cfb32c838923424aa`, with authenticated fixture input corrected at `10eb6e9407ca4a604c14266162f7be24b0b5967f`. The recorded test configuration injects `JournalGateway` into the daily confirmation and preference callbacks. The worker passes its existing restricted claim through the synthetic journal adapter. Reviewer and publisher operations require separate sessions in `JournalLunarAdministration`. Migration 0025 keeps replay on an authenticated acknowledgement path for completed decisions. |
| Populated upgrade and final native run | `8157c2ef528a0b5b4dadaee6d5d1c7b7a16d3f6b`. Both journey and populated upgrade exited 0. Each fixture passed exact checkout, checksum, daemon and image verification and cleanup with unchanged Docker inventory. |
| Focused review | 120 focused tests passed, including recovery history, calendar inventory, lunar qualification/persistence, duration, preferences, gateway dispatch, worker and receipt regressions. The accepted calendar engine and qualification data match the integrated base. |

## Native observations

- The fresh journey applied migrations 0001–0025. At the transport boundary
  the journal had one complete send intent and PostgreSQL had one reservation
  for its exact lease and attempt. The original slot settled sent once.
- The pre-send restore contained two pending slots. One was the intended
  receipt target and the other was restored future work. The receipt verifier
  rejected altered signed evidence. The operator API rejected altered binding,
  expired issued permit, wrong permit, operation, epoch, stable identity,
  offset, journal tip and receipt digest. Exact consumption recorded one
  resolution. Replay was denied. The restored receipt remained present with
  one uncertain slot and one cancelled future slot. Total fake transport
  invocations across both databases were **one**.
- The recorded gateway preserved a 75-minute appointment and its 15-minute
  reminder, a single preference revision, and one reviewed lunar proposal
  producing two occurrences. The lunar artifacts were invented tests.
  Duplicate callbacks added no operation record. The superseded binary path
  was denied.
- Activation rejected a signed but incomplete plan and a signed stale
  generation. The exact attestation was idempotent before consumption. Two
  actual Python SIGKILL tests established the commit boundary. Before commit,
  authority remained disabled with zero activation markers. After commit, one
  marker survived and replay failed. A withheld reminder stayed uncertain.
  Rolling projection in the new epoch left restored future work disabled.
  A post-checkpoint withdrawal was restored through the exact journal and a
  consumed approval request remained burned in the new epoch.
- The populated upgrade used an invented 0018 baseline, created with legacy
  application functions. The aggregate digest of historical proposals,
  previews, occurrences, slots, attempts, preferences, grants, profiles,
  forecasts and withdrawals matched before and after the additive migrations.
  Observed slot state was 114 pending, one sent, one uncertain. Both legacy
  grants remained without an epoch. Four bypass paths were denied. The
  journal-aware adapter consumed one previously pending review and preserved
  its silent offsets.
- Missing journal, divergent tip, checkpoint-only history and wrong archive
  or database checkpoint remain fail closed in focused activation tests.
  Earlier native worker exclusion and database-process interruption evidence
  carries forward from `ed8a1410b72e22d270b575386ba39f7c3fe98719`.

The first activation fixture asserted that even a historic, elapsed occurrence
would have its enabled bit cleared. The restore rule fences future occurrences
and preserves elapsed history. The corrected fixture includes an actual
future occurrence and checks both activation and subsequent rolling projection.
The early gateway fixture also bypassed the signed update boundary and then
shadowed a local helper. The tested fixture uses the existing signed recorded
dispatch path with full synthetic event identity.

## Reproduce

```bash
export REV=8157c2ef528a0b5b4dadaee6d5d1c7b7a16d3f6b
bash tests/native_recovery_receipt.sh journey
bash tests/native_recovery_receipt.sh upgrade
```

Run sequentially on the exact clean checkout through the reviewed Docker
approval mechanism. The runner pins PG17 and the accepted application image.
The isolated Unix socket and synthetic evidence directory use a uniquely
labelled temporary volume. The runner cleans the fixture and checks inventory
without exposing socket, receipt or payload contents. The script uses
synthetic plaintext archives inside disposable storage.

## Application and release gates

The two legacy daily decision procedures, legacy preference decision,
legacy receipt claim and finish, and unbound lunar reviewer/publisher
operations are removed from the relevant application role grants by the
recovery migrations. The recorded test configuration uses the same callback
and intent paths through explicit adapters. The unattended daily and
`personal_service` entry points retain their current deployment configuration.
They cannot perform those legacy mutations against the upgraded schema.
The test scope grants no production worker or activation membership.
No release key, live send integration, external checkpoint or production
activation is qualified here.

For a future separately approved change: stop and drain the daily poller and
worker, verify existing receipts and quarantine, take and independently check
an encrypted archive and journal/checkpoint lineage, and install the additive
migrations before exposing any restored database to application connections.
Provision isolated, reviewed attestor/operator custody and switch every old
caller to the journal-aware production contracts before startup. Complete
the real key and independent tip custody design and review the authority
required for fresh scheduled work. A missing historical receipt slot blocks
activation until its delivery identity can be independently reconciled.

Rollback remains offline. Preserve the upgraded database and append-only
journal. A pre-upgrade archive may be inspected in isolation. It cannot be
served with old active authority. Reapply the recovery fence, prove negative
and delivery continuity, and obtain fresh authority under the reviewed recovery
procedure. Removing triggers or restoring legacy execution grants would bypass
the journal contract and is not a rollback procedure. Loss of the independent
tip or key remains a manual recovery case with the service disabled.

The native tests exercise synthetic application and activation behavior.
Production runtime provisioning, independent custody and controlled observation
remain separate gates. Integration into `development/m2-integrated` requires
separate review.
