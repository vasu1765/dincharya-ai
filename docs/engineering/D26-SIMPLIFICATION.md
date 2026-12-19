# D26 owner-policy revision of active test-infrastructure requirements

Owner decision D26 (personal-use engineering policy, 19 December 2026), recorded in `docs/DECISIONS.md`. Historical
records and the code they describe stay in the repository unchanged. This document changes only which requirements
are **active**.

| Area | Previous active requirement | Revised active requirement |
| --- | --- | --- |
| Telegram L2 path | VM supervisor, guest agents, Bot API forwarder, guard, host and guest witnesses, all fenced (`vmhost.gate` = 65) | `scripts/l2test.py`: the real worker plus a disposable Docker PG17, with a local Bot API offline or the real API with test identities. The VM L2R stack stays **parked**; its fence is unchanged. |
| G-1 credential cleanup | Wipe records for each medium, proof of the writable-storage boundary, six host and six guest witnesses per role, fence closure only on combined evidence | The worker process is terminated and its container removed (`docker rm -f` by exact name), and the temporary run directory with every staged key is deleted. Test bot tokens and sessions are dedicated and revocable, and are revoked after live runs. No proof of removal is required. |
| VM dependency verification | Schema-v2 inventory of every loadable library, NSS and gconv, and inode pins; runtime gate by binary hash | Inside the disposable VM, distribution packages are trusted as installed. The existing inventory still works but is not a qualification blocker. QMP shutdown verification and per-phase cluster isolation are kept. |
| Executable and config hashing | Launcher bytes, effective units, interpreter and media digests on the L2R path | Not required for the active path. Git history plus focused tests are enough. |
| Evidence schemas | Separate host-witness, guest-witness, cleanup-record and credential-removal joins | The `l2test` result: per-case PASS or FAIL, an independent SQL read, recorded Bot API traffic, and a diagnostics directory on failure. |
| Approval layers | Grant files, digest-bound plans, consumed markers and separate per-package grants | Local `l2test` needs no grant. Native L1 plans keep the one existing OD-09 approval digest, which is single use. No new layers. |
| Process and storage attestation | pidfd-bound kills, MainPID, exe, argv and cgroup peer binding, mountinfo proofs | Ordinary subprocess management. The TC-03 code stays, unused by the active path. |
| Reviews | Repeated comprehensive independent reviews per package | One focused review per change when risk warrants it. Accepted packages are recorded, not re-reviewed. |

**What is still verified:**
- the disposable environment is the one created: an exact container name, the local `postgres:17` image, a tmpfs data
  directory and 127.0.0.1 only;
- tests genuinely execute the real worker and real SQL;
- resources are cleaned up: no `dincharya-l2test-*` container and no run directory remain;
- personal data is not touched: no existing container, volume or credential directory is used.

Normal TLS verification stays on, with a test CA offline and the system trust for the real API.
