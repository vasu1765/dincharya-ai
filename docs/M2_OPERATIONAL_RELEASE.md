# M2 operational release: consolidated route and approvals

**Status:** Phase A prepared, awaiting owner authorization. Nothing here has restored, migrated, published, signed or
started anything. Acer remains under STOP.

The accepted executable revision is `10278209f6119ef4c1c02c834e89dd1d41a639c3`. The release tooling revision named in
the approval adds only the rehearsal runner, its tests, manifest pins and this document. No runtime file differs from
`1027820` (`git diff --stat 1027820 <revision> -- dincharya database compose.yaml` is empty).

## Phase A: integrated rehearsal (one attended session, at most 120 minutes)

Preconditions, checked by the operator at the start: STOP present (0600 in a 0700 directory); no application
container; the personal database container `916beeb3…124d` running the pinned PG17 image `sha256:ff8713…3b4f`; daemon
`44c1ef83-c50e-4ecc-8f19-4b112bc40f29`; protected-container metadata and Docker inventory snapshots recorded.

| Step | Action | Access | Binding |
| --- | --- | --- | --- |
| A0 | Synthetic dry run: `M2R_DRY_RUN=1 python3 -B -m unittest tests/integration/release_rehearsal_native.py`. Builds a populated disposable schema-0032 database, records its inventory, seals it to a throwaway key and runs `rehearse` exactly as below. | Disposable Docker only | Revision |
| A1 | Capture: `python3 -B scripts/rehearse-release-migration.py capture <db container ID> <new private spool> <recipient certificate> <recipient SHA-256> <operator root>`. Reads every `beta` table and sequence as `personal_backup` in a read-only snapshot, runs the existing `daily-backup.sh --spool` (plaintext only in `/dev/shm`), reads again, requires equality and writes `<archive>.capture.json`. Prints the archive and capture digests. | Protected read; new ciphertext and capture only | Revision, container ID, recipient pin |
| A2 | Generate the canonical rehearsal plan: archive and capture digests from A1, recipient and recovery-key digests, a window of at most 120 minutes, a new private output directory. | None | Owner approves the exact plan SHA-256 in the same session |
| A3 | Rehearsal: `python3 -B scripts/rehearse-release-migration.py rehearse <plan> <plan SHA-256>`, with the recovery passphrase on standard input. | Decrypt into a networkless tmpfs scratch only | Plan SHA-256 |

The recovery custodian (the owner) supplies the CMS passphrase for the chosen recipient key pair once, through a pipe;
it never appears in argv, environment or logs. The plan pins the recovery key's digest; only the verified copy in
`/dev/shm` reaches OpenSSL and it is deleted after decryption. No signing key is created, read or used in Phase A.

**Pass criteria (A3):** the restored copy is PG17 schema 0032 with only NOLOGIN roles; its column inventory, row
fingerprints and sequence positions equal the A1 capture; 0033, `e0034_00..09` and `e0035_00..09` apply in pin order to
the unfenced restored state (as production will), each submitted from the exact pinned bytes; every pre-existing `beta`
table keeps its row count and row digest over its 0032 columns; `occurrence.generation = 1` and `override_offer` is
null; no `beta` constraint is unvalidated; as `personal_gateway` the five router functions exist and the four gateway
entry points are executable; the named scratch is confirmed removed.

**Stop conditions:** any failed check; missing STOP; a running application container; protected metadata or inventory
discrepancy; window expiry. A0 has at most two attempts. A3 has one attempt, and one more only after an offline
correction and a fresh A2 plan. Nothing needs rolling back: the personal database is only read.

## Phase B: attended production release (prepared; separate final authorization)

Ordered stages, each gated on the previous one and on STOP until the owner releases it:

1. **Source and host preflight:** `scripts/m2-personal-preflight.sh <revision> <operator root> <reviewed Python>`.
2. **Recovery evidence:** the Phase A archive, restore-verified against its live capture by the rehearsal, retained as
   the post-e0034 rollback point; the owner's single-owner attestation over the capture and rehearsal records
   (decision B2 below).
3. **Production migration:** 0033, `e0034_00..09`, `e0035_00..09` on the parked personal database, with before and
   after row fingerprints, exactly as rehearsed.
4. **Post-migration verification:** fingerprints unchanged, defaults, constraints, router interface.
5. **2027 forecast publication:** journaled reviewer and publisher operations for the qualified inventory
   (`docs/evidence/forecast-2027/inventory.json`, 544 selected rows; withheld rows stay withheld), as in steps 3–4 of
   the [publication continuation](M2_CALENDAR_PUBLICATION_FIX.md), with the replacement journal and tip.
6. **Relay promotion:** the reviewed inactive render `a8eaa133…00da`, scoped activation, and the relay container's
   actual retention environment (attended checklist step 6).
7. **Activation:** finite window in `approval.json`, canonical `launch.json` custody digest, owner removes STOP,
   `scripts/daily-host.sh <revision> <env file> daily <custody SHA-256>`.
8. **Live Telegram acceptance:** delivery, receipt and duplicate prevention (REM-08, OPS-01, OPS-02) and one owner
   journey per conflict-override path. Any fault: recreate STOP, inspect, never replay an uncertain attempt.

Phase C then starts the seven-day observation (OPS-03 to OPS-07) with defect-only fixes.

### Items that must close before the Phase B authorization request

| ID | Item | Needed |
| --- | --- | --- |
| B1 | The preflight's owner source disposition pins 3 December bytes. Four adopted runtime files changed in accepted M2 work: `dincharya/historical_panchang.py`, `lunar_development.py`, `recurring.py`, `recurring_intent.py`. The preflight therefore fails on every M2 revision, including `1027820`. | Owner re-adoption of these four files at their accepted bytes; the operator then refreshes the disposition record and pin. |
| B2 | The legacy pre-0033 signed rollback runner needs a retained capture with a journal head and cutover baseline; nothing in the repository produces that format. | Decision: accept the Phase A capture (live fingerprints and sequences bound to the archive) plus the rehearsal restore that matched it, attested by the owner over the exact capture, rehearsal and archive digests, as the restore verification (recommended); or commission the legacy capture producer. |
| B3 | No repository command applies release migrations to the personal database. | A production scope of the same runner (same pinned chain bytes, capture-style fingerprints before and after, against the parked database), with one focused review, after Phase A passes. |
| B4 | Publication and activation custody (replacement journal, tip, reviewer and publisher logins, receipt vault) exists locally but is unverified for the current epoch. | Read-only custody verification in the Phase B session, before stage 3. |

Automatic forecast refresh is not part of M2.
