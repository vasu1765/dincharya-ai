# OD-25 native execution evidence (G3, G2, G1)

Authority: OD-25 (governance commit `75bb8864ee7e80627481f7ce40ce70979a25a6ef`). Each grant was consumed by exactly one networkless invocation, serially, from an exact `git archive` export of the frozen candidate `ed534b5e9bf195b4b9b6c5ad29a94a437f390a0d`. All three were launched with `UAT_ISOLATED_ALLOW=disposable-only` and the approved plan digest. No retry. Before execution, each plan was re-rendered from the export and its approval digest matched the grant exactly.

| Grant | Profile | UTC window | Exit | Result | Cleanup | Report SHA-256 |
| --- | --- | --- | --- | --- | --- | --- |
| G3 | `lunar-functional` (`7215eb71…a01c`) | 05:49:04–05:49:21, 14 Dec 2026 (11:19 IST, inside the 12–19 Dec fixture window) | 0 | 13/13 pass | Launcher clean (2 owned containers removed, empty scoped inventory, host root removed) | `9fb9e2b0dd320e574b92eca7f9a754b79effa36b8ad0232d0d6a0aa40d6ed1c5` |
| G2 | `civil-functional` (`fd4fdec3…c109`) | 05:49:39–05:49:56 | 0 | 22/22 met: 21 pass, plus `CIV-CLARIFY` expected clarification as declared | Launcher clean | `01ea3b52da5a24ee9adc8a10e02783d1f758fe7de4cc951238ebd911defff340` |
| G1 | `worker-source` (`67bfe109…3af`) | 05:50:10–05:50:23 | 0 | Archive, baseline, TOC and review SQL published, pending independent review | Launcher clean (1 owned container removed) | `0c8a3cdcd6e7ed2d8ef150332865258131366bf0188518ec701bae36745b248c` |

Independent host check: the full Docker container, network and volume inventory taken before G3 was byte-identical after G3, after G2 and after G1. No pre-existing container (including the personal containers) was touched.

G1 outputs are held outside Git in an owner-only mode-0700 directory. The raw archive is never committed.

| File | SHA-256 |
| --- | --- |
| `civil-worker.pgcustom` | `f1ea975527902754173addf712c5dd128cf741b0f663bd9c3c7c5cf5fbab7f4b` |
| `cutover-baseline.json` | `dc5c071719e5730f5f807405230f948b7fcef60b3f2e96f080a7347957f21c9b` |
| `archive-toc.txt` | `b2b36514405ab7537fb5889152f3b3ad557ff1955522feb3a4a412cdcb612f41` |
| `archive-review.sql` | `c194e14124b6256ac5fe7fea2027ecf13148836690a5645ca2ba92a92d71b556` |
| source history | `1df79f0c4e55d12b82023a17eae50b8a8ef66d2a37aee57b12f6e0bb93c94c7f` |

## OD-26 worker batch

Governance `696403d06e36521a6e999d7d4f7e500ee727900a` allowed one invocation
each, in G4–G6 order. The command-scoped Docker execution re-rendered all
three approved JSON plans from the existing, independently Git-blob-verified
export of `ed534b5e9bf195b4b9b6c5ad29a94a437f390a0d`. The source tree SHA-256
was `737813ec5f95f89ede0fb5c791c616e9448c0f1ed4bcc3b4e26063c918c7649f`,
and the planned 56-migration chain SHA-256 was
`5044109f812c3f26e1cdf5837ddf5c1feb6b45fd3fb25fb420bf81770d16efa9`.
The raw bytes, TOC, baseline and review SQL hashes matched the adopted pins,
and the baseline history field matched the approved history pin.

| Grant | Invocation and cases | Exit and cleanup |
| --- | --- | --- |
| G4 | Consumed exactly once. All six cases unrun. PostgreSQL startup returned command status 124. The launcher did not reach migration apply, archive restoration, cutover or the worker child. | Exit 1 after 122.191 seconds. Both image pins and the daemon ID passed. The only created container was removed by exact ID, scoped Docker inventory was empty, and independent host container/volume/network inventories matched before and after. Scratch root removal failed. |
| G5 | Unused. All three cases unrun. | Stopped by the G4 failure. |
| G6 | Unused. All three cases unrun. | Stopped by the G4 failure. |

[Sanitized G4 launcher report](G4-report.json). The launcher retained a
sticky PostgreSQL socket directory with a socket and lock owned by the
container-mapped identity. This verifies residue ownership and explains
why ordinary host deletion is unsafe to assume. The evidence does not
identify the underlying cause of the Docker startup timeout. The retained
root was left fenced for attended, path-specific cleanup. No worker SQL,
journal, receipt, recovery or no-resend result was produced. The expected G4
interruption case would demonstrate a restart with no resend followed by
explicit harness-assisted finish of a still-live lease. G5 and G6 remain
conservative uncertain-delivery quarantine cases.

## OD-27 controlled continuation

Governance `042af0b71218d54200dc865a82c6436324578557` authorized G4 invocation
#2 and the sequential use of the two unused OD-26 fault grants. Attended
preflight found the original G4 scratch path and container absent. The
command-scoped run verified the pinned daemon and images, the qualified
archive and history, and the Git blobs in a fresh read-only export of
`ed534b5e9bf195b4b9b6c5ad29a94a437f390a0d`. All three rendered plans matched
their recorded approval digests. The original OD-26 G4 failure remains a
separate historical result. Its startup timeout remained unexplained and
did not recur in the OD-27 batch.

| Grant | Started (UTC, 14 Dec 2026) | Elapsed | Exit | Mandatory outcomes and consumption |
| --- | --- | ---: | ---: | --- |
| [G4 invocation #2](OD27-G4-2-report.json) | 13:34:08.911 | 172.160 s | 0 | 6/6 passed. Fresh OD-27 invocation consumed. |
| [G5](OD27-G5-report.json) | 13:37:01.336 | 119.665 s | 0 | 3/3 passed. Existing OD-26 grant consumed. |
| [G6](OD27-G6-report.json) | 13:39:01.300 | 119.712 s | 0 | 3/3 passed. Existing OD-26 grant consumed. |

All 56 migrations, verified CMS encryption and decryption, TOC verification,
and archive restore passed on each fresh PostgreSQL cluster. In every run,
`WORKER-BIND` verified the qualified archive and restored history, the
parked planned cutover with both runtime sessions closed at commit, and
then the runtime binding. The harness checked the cutover journal and
independently observed the SQL release, epoch and progress rows.
`WORKER-MISSED` passed in each run. The archived slot was cancelled beyond
the 300-second lookback without a transport call.

| Additional case | Verified evidence |
| --- | --- |
| G4 `WORKER-DUE` | Early no-send, due claim and reservation, one synthetic send at attempt 1, authenticated journal outcome and matching positive receipt and SQL finish. The future slot stayed pending. |
| G4 `WORKER-DUPLICATE` | Repeat tick made zero transport calls. The competing worker was denied its lease. |
| G4 `WORKER-CANCELLED-STALE` | Both cancelled and superseded due slots stayed cancelled with zero transport calls. |
| G4 `WORKER-INTERRUPTED` | Interruption after durable sent evidence and before SQL finish. A reopened worker sent nothing. The harness authenticated the receipt and explicitly finished the exact still-live lease. |
| G5 `WORKER-PRE-SEND` | Fault before any request. The SQL and journal reservation stayed quarantined as uncertain at attempt 1, with readiness false, no positive receipt, and zero transport calls before or after reopening. |
| G6 `WORKER-UNKNOWN` | Fault after one synthetic request. The SQL and journal reservation stayed quarantined as uncertain at attempt 1, with readiness false, no positive receipt, and zero further calls after reopening. |

For each profile, child sessions closed, both invocation-owned container IDs
were removed, scoped container/volume/network listings were empty, and the
launcher removed the run root. Independent host Docker inventories and
scratch-root inventories matched their baselines between every invocation
and after G6. [Readback, full pins, and report digests](OD27-readback.json).

The evidence covers actual PostgreSQL, planned cutover and released worker
behavior with synthetic transport. G4's final finish was harness-assisted.
The fault profiles tested conservative quarantine and fencing, leaving
positive reconciliation unavailable without an authenticated sent receipt.
Recovery after lease expiry and live Telegram delivery remain outside this
batch. This result applies to the frozen candidate.

For the two outstanding profiles see [FINAL-01 worker](../../../engineering/FINAL-01-WORKER.md).
