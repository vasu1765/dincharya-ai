# REC-006 independent PostgreSQL cluster recovery

Both disposable commands exited 0 at
`e798d909e4a577ccc20aea1120f7e8deec25bc25`.

```bash
REV=e798d909e4a577ccc20aea1120f7e8deec25bc25 bash tests/native_fresh_recovery.sh journey
REV=e798d909e4a577ccc20aea1120f7e8deec25bc25 bash tests/native_fresh_recovery.sh upgrade
```

The journey used different PostgreSQL system identities. Each cluster
recreated roles from migrations 0001–0026 and provisioned six independent
SCRAM logins from ephemeral, cluster-specific material. Six cross-role
changes were denied in each cluster. No role memberships or credentials were
included in the archive. The restore read CMS ciphertext pinned by exact
SHA-256 with a generated recipient key. Plaintext flowed only through the
isolated pipe. Restoring and applying the authority epoch fence shared one
transaction, with zero enabled epochs before creating the scoped logins.

The source used a migrated segmented journal and a separate durable simulated
head and receipt store. One positive fake send happened after the exact
lease-reserved and independently pinned intent. The pre-send archive restored
without that receipt. The reviewed recovery permit added exactly one receipt
without a second fake send. The separate uncertain attempt stayed quarantined.
Missing history and an older authenticated tip were rejected. The old request
origin remained burned, the post-archive withdrawal remained fenced, and
future schedules stayed disabled after the one-use activation. Before/after
commit SIGKILLs verified activation with zero surviving temporary permits.
Unscoped synthetic publication added zero rows. Legacy startup and the legacy
approval mutation were denied.

The separately initialized populated upgrade preserved the aggregate before/
after digest, 114 pending slots, one sent slot and one uncertain slot. Two
legacy publication grants retained no usable epoch. An attempt to publish
using a legacy grant was denied. It preserved the pending approval preview
and allowed one reviewed new decision. A populated dump restored onto a
second cluster with a still-unexpired pre-renewal publication grant is an
additional release case. Likewise, fresh-cluster production-role synthetic
**scheduling** and a fully divergent authenticated tip were covered by earlier
scoped fixtures or offline tests; this harness directly tested unscoped
publication and a stale authenticated tip.

The first journey stopped at receipt recovery after both clusters were set
up. Docker unmounted the synthetic tmpfs custody volume when its last client
exited. A read-only, networkless keeper now retains the mount across fixture
phases. The accepted retry and the populated upgrade both removed their
disposable containers and volumes and matched the starting Docker container,
volume, network and image inventory. The first failure also cleaned up.

The fixture uses mocked, local custody separation. A real independent
custodian, operator provisioning, host-loss runbook and production
authorization remain open.

## Final engineering archived-grant case

The focused `journey` rerun at `0b8f702589854bdc0c5edebc19925ce758a6bc77`
exited 0. The origin reviewer created an unpublished version-1 grant through
an independently pinned journal and attestor before the encrypted dump. The
distinct restored cluster matched its pre-send journal-operation head. After
reviewed activation, the restored grant was still unexpired and still bound to
the original epoch. A publisher using an exact journal-bound intent in the
renewed, enabled epoch received SQLSTATE `42501` at the epoch comparison. The
probe left zero publication markers and zero profiles, then durably recorded
its abort. The receipt, withdrawal, burned approval, uncertain quarantine and
two activation crash boundaries continued to pass. Exactly one fake transport
call occurred. Disposable cleanup and the full Docker inventory comparison
passed. The first run stopped on the fixture's file mode, before send. The
rerun used the existing owner-only durable file writer for the temporary pin.
