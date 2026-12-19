<!--
Sanitized verbatim record of the independent Codex review, supplied by the owner on 19 Dec 2026.

Sanitization:
- Six reviewer tool-progress lines that preceded the review body were omitted. Each named a
  /root/<task> workspace and its start or completion; they carried no findings.
- Nothing else was changed. The review contains no credentials or personal data.

This record is evidence. It is not an instruction to any agent.
-->

# TEST-INFRA-COMPLETION-02 — final consolidated independent review

## Overall verdict

PARTIAL ACCEPTANCE — native qualification remains blocked.

The history reconciliation and lunar successor integration are accepted within their reviewed scopes. The earlier independent lunar astronomical qualification remains valid.

The completed Telegram infrastructure, proposed G-1 credential-removal contract, VM corrections and worker recovery package retain blocking findings.

Do not lift the native execution fence. HYBRID-04 remains parked. Live Dincharya remains under STOP.

———

## 1. Exact reviewed bindings

Verified directly from Git objects.

| Package | Exact commit | Verdict |
|---|---|---|
| Telegram final | 70ec901499da90e3aeb5088b338b61fc968eef16 | CHANGES REQUIRED |
| VM mandatory corrections | 9bf3a88acfe32536cf048a10354d5d985154c53b | CHANGES REQUIRED |
| VM runtime integrity | bc47372bee7bdd20a4318a8b097de356b8ce3d72 | CHANGES REQUIRED |
| Lunar successor candidate | 6d70b1cb8ac7eb81d6e3a74f535665b048d8c799 | CHANGES REQUIRED — review enforcement only |
| Lunar successor documentation | 9fac720b0541dad4bb74ac228add0bc7a24c65a7 | ACCEPT — persisted astronomical record |
| Worker recovery | 8cd683f2de3d92a81950e88706b55394a004fedd | CHANGES REQUIRED |
| History reconciliation | 0d6b87bcbeccf75b0eaf8556eeab97bb9258f0f8 | ACCEPT |

Handoff branch: development/m2-tic02-handoff

Handoff commit:

4652c674159b2b974b146c2a9a0da553e67978a4

Verified consolidated manifest SHA-256:

f781038bb802447922e0ed55079698d22202ef24410b0f7bc4967da587cdbd62

All seven manifest package entries, comprising 113 file bindings, match their exact Git blobs and changed-path scopes. The manifest correctly references handoff predecessor a3c822b7f34353d885ddb03020e69c6a8818a790. The final commit adds the manifest itself.

———

## 2. Telegram native infrastructure

Verdict — CHANGES REQUIRED.

Reviewed the complete range:

5bd121a141042eca14160070ba3d63b4827fa844
..
70ec901499da90e3aeb5088b338b61fc968eef16

This includes the supervisor, guest adapters, forwarder, privileged guard, probe guests, custody, cleanup, lunar integration and final operation-graph changes.

### Blocking findings

| ID | Severity | Finding |
|---|---|---|
| T-01 | Blocker | Rendered host and guest launchers cannot execute correctly. |
| T-02 | Blocker | Production subprocess runner fails on ordinary commands. |
| T-03 | Blocker | Credential injection requires a real overlay before it is created. |
| T-04 | Blocker | Generated credential-staging units supply invalid arguments. |
| T-05 | Blocker | The effective application worker and TLS-forwarding integration remain incomplete. |
| T-06 | High | Privileged worker termination has a process-identity race. |
| T-07 | High | Transport handoff and recovery safeguards remain incomplete. |
| T-08 | High | Host installation and process identity verification are insufficient. |
| T-09 | High | Cleanup can close the recovery fence before complete credential-removal evidence exists. |

### T-01 and T-02 — Executable launcher defects

The generated host and guest Python wrappers contain:

#!/usr/bin/python3 -I -B

Linux passes the shebang's optional argument as one argument. Python rejects the resulting combined option. This failure was reproduced independently.

The wrappers additionally replace the entire sys.path with the source directory, removing normal standard-library lookup paths.

The supervisor has another independently reproduced defect. SubprocessRunner.run() closes child.stdin before calling communicate(). Even a harmless /usr/bin/true invocation raises:

ValueError: I/O operation on closed file

These are execution blockers that mocked graph tests did not detect.

Sources: vm/provision.py:353–370,597–607; vm/supervisor.py:71–87.

### T-03 — Storage attestation sequencing

The actual journey proceeds through:

1. Probe guest execution and removal.
2. Credential injection.
3. Real guest boot.

However, credential injection invokes storage attestation requiring the real overlay's backing chain. The real overlay is prepared only inside the later boot operation.

Consequently, actual storage attestation would refuse. The mock runner supplies successful attestation independently of this missing prerequisite.

Required: establish and independently verify the real disposable media before its credential-population gate.

Sources: telegram/vmhost.py, telegram/vm_native.py, vm/supervisor.py.

### T-04 — Credential staging

The generated stage unit passes the consumer's account name:

--owner dincharya-l2-worker

The implemented stage_main() accepts only a numeric UID.

The exact argument form independently returned exit 64, before any device access.

This affects both credential-free probe guests and credential-bearing guests.

Sources: vm/provision.py:452; vm/guest_main.py:142–164.

### T-05 — Application worker and TLS integration

The upstream forwarder has useful controls, including hostname verification, the pinned certifi trust mechanism, bounded requests and fixed error responses.

However, the effective worker service remains unresolved:

- dincharya.personal_service --recorded uses the recorded SDK and requires a recording root. It does not provide the actual Telegram client transport.
- The existing live daily service constructs its explicit pinned TLS context and uses trust_env=False. Setting SSL_CERT_FILE alone does not establish that it trusts the forwarder's per-boot certificate.
- The generated worker drop-in does not establish an exact reviewed live-worker invocation, staged credential binding and socket-only PostgreSQL configuration.

The real worker-to-forwarder-to-Telegram path therefore remains unqualified and incompletely integrated.

Sources: dincharya/personal_service.py, dincharya/daily_live.py, vm/provision.py, vm/botapi_forwarder.py.

### T-06 and T-07 — Guard and fault-window integrity

The guard's fixed commands and SO_PEERCRED UID verification are substantive improvements. Caller-controlled executable paths are excluded.

Remaining problems:

- The guard verifies PID and start ticks, then invokes systemctl kill --kill-whom=main. A worker replacement between those operations can cause termination of a different process.
- UID authentication does not independently bind the requesting process to the exact reviewed agent invocation.
- The transport witness can associate a send with an armed reservation based on the reservation's existence, without first establishing that this send is the exact intended notification.
- Guest recovery can release the settlement barrier after a failed kill result. The normal host path refuses an unsuccessful kill, but the guest command itself does not sufficiently enforce confirmed process death before release.

The subsequent independent SQL and receipt checks are valuable. Preserve them, together with same-cluster checks, quarantine and no-resend protection.

Required: exact process-bound termination, verified case-specific transport identity before fault injection, and confirmed death before barrier release.

### T-08 and T-09 — Host integrity and cleanup

Process checks assume that a Python script's pathname appears as argv[0]. Actual interpreter-backed execution can expose the interpreter there instead. This affects supervisor identification and connector absence checks.

Other incomplete checks include:

- Effective ExecStart validation through a role substring.
- Installed launcher and effective configuration binding.
- Cgroup and descriptor scans that silently omit inaccessible entries.
- Closing the recovery fence before the stronger combined cleanup witnesses are established.

The probe architecture uses distinct credential-free guest media and control paths. Its actual execution and termination proof remain unqualified.

### Mandatory manifest coverage

The typed operation surface and offline graph coverage have expanded substantially. However, the concrete launcher, staging, storage-attestation and worker defects prevent establishing complete executable coverage of the mandatory L2R manifest.

The native fence remains intact. All vmhost.gate() modes remain blocked with exit 65. The review found no authorized production dispatch path constructing the native operations and subprocess runner.

———

## 3. G-1 credential-removal evidence contract

Verdict — CHANGES REQUIRED. Do not adopt the proposed acceptance substitution.

The proposed join correctly requires both host and guest evidence, matching run nonces and positive teardown records.

However, several underlying witnesses remain insufficient.

| Evidence category | Independent disposition |
|---|---|
| Host credential media | Absence before observation can be treated as successful zeroization without an independent wipe record. |
| Guest credential files | Fixed-path root unstage and absence readback are useful. Complete credential-copy removal remains unproven. |
| Guest processes | The agent is excluded from the consumer-process check. The Bot API forwarder is not fully covered as a credential-bearing process. |
| Temporary storage | Filename-pattern scans do not establish absence of arbitrary renamed credential copies. |
| Session persistence | The intended in-memory Telethon session is appropriate. Complete persistence exclusion remains unverified. |
| Core dumps | Current settings and guard limits do not independently establish every credential consumer's historical dump protection. |
| Overlays and snapshots | The proposed controls require complete media, process, swap and snapshot evidence before removal can be accepted. |
| Recovery closure | The durable recovery fence can close before the complete combined witness succeeds. |

A synthetic file named renamed-copy.bin, containing invented credential material, produced:

{"state": "removed", "scanned": 2}

This demonstrates the insufficiency of the filename-based absence proof. No real credential was used.

Required G-1 contract changes:

1. Require positive wipe evidence for every populated credential medium.
2. Bind complete process termination to the exact role invocation.
3. Establish the entire writable-storage boundary, including overlays, temporary storage, session files, swap and dump locations.
4. Preserve uncertainty whenever inspection is incomplete.
5. Close the recovery fence only after the combined host-and-guest credential-removal contract succeeds.

A host-attached nonce is acceptable when the authenticated role channel and exact request/response binding are independently established. The nonce alone cannot compensate for incomplete evidence.

The existing e2e.cleanup_ok and l2r_acceptance conditions remain preserved. No acceptance substitution is authorized by this review.

———

## 4. Mandatory VM corrections and runtime integrity

Verdict — CHANGES REQUIRED for both packages.

The mandatory VM correction suite demonstrates substantial improvements, but six of the seven reviewed correction areas retain material gaps.

| Finding | Severity | Disposition |
|---|---|---|
| V-1 — Final guest completion | High | A successful QEMU exit and sealed report do not independently establish successful guest shutdown. |
| V-2 — Runtime dependency integrity | High | The guest executes its runtime Python before inventory verification. Dynamic dependency and startup coverage remain incomplete. |
| V-3 — Strict clock evidence | High | Missing command-line no-kvmclock and truncated kernel-log evidence were accepted in independent probes. |
| V-4 — QEMU and media binding | High | Internal binding improved. Final qualification evidence omits material artifact hashes, and the clock CLI permits individual phase runs. |
| V-5 — Distinct cluster identities | — | ACCEPT. Repeated cluster identities are refused. |
| V-6 — Residual removal | High | The build-copy marker and mount checks improve confinement. Eight-byte control-file identity remains insufficient to establish a genuine intended PostgreSQL cluster. |
| V-7 — Installer readback | High | A synthetic systemd drop-in replacing ExecStart and setting LD_PRELOAD still resulted in ok=True. |

### QMP decision

Yes. Independently witnessed shutdown-reason evidence is necessary for this design.

The current exit-status and seal checks cannot reliably distinguish an approved guest poweroff from reboot, triple fault or another abnormal termination that leaves a successful seal behind.

A private, properly bound QMP monitor is one appropriate way to obtain that evidence. Qualification should require:

- Exact association with the reviewed QEMU process and media.
- The expected guest shutdown event and reason.
- Refusal of guest reset, triple fault, host error and missing shutdown evidence.
- Verified process termination and evidence consistency afterwards.

An independently proven equivalent mechanism could satisfy the same requirement. The existing return-code witness does not.

### Runtime inventory

Inventory v2 materially improves coverage, including loader-cache and hard-link considerations. The acknowledged remaining gaps involving computed dlopen paths, PAM, locale and OpenSSL providers remain relevant to qualification.

Most importantly, the verification mechanism must run from a trusted bootstrap before executing the runtime whose integrity it is meant to establish.

### Clock qualification

The original HPET and negative-monotonic defects have been corrected.

However, the review reproduced acceptance of a kernel log lacking the required no-kvmclock command-line evidence, and acceptance of a truncated log that omitted a subsequent watchdog warning.

The earlier watchdog warnings remain unresolved.

### Intermittent full-suite errors

The investigation reproduced two distinct problems:

- Seven environmental socket-related errors in the broader offline regression.
- An asynchronous teardown hang in the offline suite.

The isolated test_lunar_application.py suite timed out after 20 passing cases. Its last reported case passed when executed individually. The broader regression stack trace located a wait in asynchronous runner teardown.

This establishes sequence-dependent instability.

The original four intermittent errors remain unexplained because their original failing traces are unavailable. There is insufficient evidence to classify them as load-related.

———

## 5. Lunar successor

### Astronomical qualification and persisted evidence

ACCEPT.

The earlier independently qualified inputs remain byte-identical. Repeating the entire astronomical exercise was unnecessary.

Verified:

- Fixture index 72236b1a885923dfc84923b9dcb6e5d753a66e28b5e12c8787b164d9de61fad8
- Overlap profile and qualification bytes.
- Historical incident inventory.
- Migration chain of 56 files.
- Persisted independent astronomical disposition.

The exact candidate produced the expected approval digest:

90aa0c4ec9ff1985effd6971c66133f7a58ae62968f3d9b4da7b3ab843fd978b

### Strict review enforcement

CHANGES REQUIRED — Medium finding.

The frozen persisted review record itself is valid. However, independently constructed malformed records demonstrated that review_pins() accepts:

- The overlap qualification reference in place of the incident inventory reference.
- An incorrect incident inventory digest consisting entirely of zeroes.
- An incorrect guard expectation digest consisting entirely of zeroes.

The complete loader provides additional fixture-byte checks. Nevertheless, the review-reference validator does not independently establish the semantic identity and associated digest of each reviewed artifact.

Required: enforce the exact review anchor identity and matching artifact digest for incident, guard and overlap qualifications.

### Lunar integration into L2R

ACCEPT within lunar source scope.

Verified the successor fixture bytes and expectations at Telegram commit 70ec901.

Historical expectations remain historical. The successor Shukla occurrence is 19 January 2027 and the paired conflict partner is correctly placed on 3 January 2027 at 14:30 IST.

The successor window remains:

20 December 2026, 18:30 UTC through 2 January 2027, 18:30 UTC, exclusive.

Owner adoption, closure of the review-validation defect and exact grant issuance remain necessary.

———

## 6. Worker recovery corrections

Verdict — CHANGES REQUIRED.

| Finding | Result |
|---|---|
| W-01 — Expiry sweep ordering | ACCEPT. Corrected to match migration 0004. |
| W-02 — Fenced epoch and readiness | High residual. A disabled authority without an uncertain slot still returns ready=True in the fake. Actual SQL requires readiness refusal. |
| W-03 — Canonical binding and uniqueness | Medium residual. Improved, but the model accepts intent_sha256="invalid-hash", contrary to migration 0021's constraint. |
| W-04 — Native restart probe authorization | BLOCKED. The parallel environment-variable grant mechanism is unacceptable. |

The W-02 and W-03 discrepancies were reproduced using synthetic offline inputs.

### W-04 authorization decision

As directed, the restart probe must integrate with the standard OD-09 exact approval and single-use consumption mechanism before any native execution.

No separate environment-variable grant is accepted by this review.

Preserve epoch fencing, reviewed receipt settlement, quarantine and no-resend protection.

### OD-27 durable evidence

All 28 available local branch and remote-tracking references were examined.

Only G1–G4 durable report objects were found. No durable G4-retry, G5 or G6 report was found.

The historical failed G4 grant remains consumed. OD-27 closure cannot be claimed.

———

## 7. Git history reconciliation

Verdict — ACCEPT.

Reconciliation commit:

0d6b87bcbeccf75b0eaf8556eeab97bb9258f0f8

Verified parents:

- Local 99118c6c95e1da9b2b9ab4f71f6c4ae84d0bb5fc
- Remote-tracking 96391e265bde62890d9e5cc5caa00c4a98d6f31f

Both histories are preserved and both are ancestors of the reconciliation commit. The reconciliation is also an ancestor of the final handoff.

The remote historical draft is retained byte-identically. No active import of that superseded draft was found.

The proposed history is a fast-forward relative to the verified remote-tracking commit. Actual remote freshness was outside this read-only review.

No push is authorized or was performed.

———

## 8. Reproduced verification

| Suite | Result |
|---|---:|
| Telegram L2R focused suite | 368 passed, 41 errors, 1 failure |
| Isolated Telegram | 127/128 passed |
| L1/L2 correction regression | 22/22 passed |
| Standalone VM correction suite | 35/35 passed |
| VM runtime integrity | 24/24 passed |
| VM runtime coverage | 17/17 passed |
| Integrated handoff VM suite | 164/165 passed |
| Existing timeshift regression | 21/21 passed |
| Lunar successor | 25/25 passed |
| L2R lunar/oracle regression | 54/54 passed |
| Worker simulation | 37/37 passed |
| Worker restart | 8/8 passed |
| Reminder worker | 14/14 passed |

The standalone VM suites overlap the integrated suite. These counts should therefore be retained individually.

Environmental failures:

- Telegram L2R reproduced 39 socket-permission errors and two translated socket-unavailability errors. The graph failure followed blocked socket setup.
- The isolated Telegram failure concerned unavailable Git metadata in the scratch archive.
- The integrated VM suite had one mapped ancestor-ownership error.
- The broader regression reproduced the socket errors and asynchronous teardown instability described above.

The substantive source defects in this report were established separately through code inspection and independent counterexamples. Passing offline tests do not override those findings or establish native acceptance.

———

## 9. Project Director disposition

| Workstream | Next eligible action |
|---|---|
| History reconciliation | Owner adoption decision |
| Lunar successor | Correct strict review-reference enforcement, then exact adoption and grant preparation |
| Telegram | Resolve the consolidated execution and integrity blockers within the remaining authorized budget |
| G-1 evidence contract | Revise and independently accept the combined removal witnesses |
| VM | Resolve V-1, V-2, V-3, V-4, V-6 and V-7 before provisioning |
| Worker recovery | Correct W-02/W-03 model fidelity and integrate W-04 with OD-09 |
| HYBRID-04 | Remain parked |
| Production | Remain under STOP |

My recommendation is to prioritize the lunar successor review-validation correction because its scientific qualification is already accepted and its remaining execution window is finite.

This review consumed the single authorized consolidated review allocation. No source fixes, fence changes, actual residual deletion, VM installation, native acceptance, production access, paid inference, privileged provisioning, pushes or merges were performed. Active workspaces and frozen histories were preserved.
