# TEST-INFRA-COMPLETION-02 — consolidated independent review package (Codex), round 2

**Round 1 disposition (Project Director, 19 Dec 2026)**

| Package | Verdict | Next step |
| --- | --- | --- |
| HYBRID-04 | CHANGES REQUIRED; budget exhausted | Parked ([DEFERRED-ORCHESTRATION](DEFERRED-ORCHESTRATION.md)). Not part of this round. |
| TEST-INFRA-02-VM | CHANGES REQUIRED | Bounded correction package below |
| LUNAR-SUCCESSOR-01 | Source and astronomical qualification PASSED at `2a7d77d` | Evidence persisted in package 4 |
| WORKER-RECOVERY-OFFLINE-01 | W-01 to W-04 raised | Corrected in package 5 |

The round 1 reviewer text was not committed to the repository. Each
correction below was derived from the Director's itemised disposition and
re-found in the code.

This round reviews only the packages below; it does not reset any earlier
budget. Rerun the deterministic commands rather than relying on the reported
counts. For every package, report each finding with a concrete counterexample,
then a verdict of ACCEPT or CHANGES REQUIRED.

## Packages

| # | Package | Branch | Range (base..head) | Records |
| --- | --- | --- | --- | --- |
| 1 | L2R native completion (supervisor, guest adapters, Bot API forwarder, guest guard, typed cluster/probe/teardown, media, probe guests, wiring, graph and completeness proofs) | `development/m2-tic02-l2r-final` | `5bd121a..70ec901` | `L2R-NATIVE-ADAPTER-01`, `L2R-SUPERVISOR-01`, `L2R-GUEST-ADAPTERS-01`, `L2R-HOST-COMPLETE-02`, `L2R-GUEST-COMPLETE-02`, `L2R-NATIVE-COMPLETE-03` |
| 2 | G-1 evidence contract (proposed; not adopted) | same | in range 1 | `L2R-G1-EVIDENCE-CONTRACT.md` |
| 3 | Lunar successor into L2R | same | merges `7a27def`, `0ac169a`, `fcaa832` | `LUNAR-L2R-INTEGRATION-01.md` |
| 4 | LUNAR-SUCCESSOR-02 (review persistence and enforcement) | `development/m2-lunar-successor-02` | `2a7d77d..9fac720`; candidate `6d70b1c` | `docs/evidence/l1l2/LUNAR-SUCCESSOR-02.md` |
| 5 | WORKER-RECOVERY-OFFLINE-02 | `development/m2-worker-recovery-02` | `659402e..8cd683f` | `docs/evidence/l1l2/WORKER-RECOVERY-OFFLINE-02.md` |
| 6 | VM-INTEGRITY-01 | `development/m2-tic02-vm-integrity` | `99118c6..bc47372` | `VM-INTEGRITY-01.md` |
| 7 | TEST-INFRA-02-VM-CORRECTIONS-01 (V-1 to V-7) | `development/m2-tic02-vm-corrections` | `9bc2288..9bf3a88` | `TEST-INFRA-02-VM-CORRECTIONS-01.md` |
| 8 | R-1 history reconciliation | `development/m2-vm-bootstrap-01-reconcile` | `99118c6` + `96391e2` → `0d6b87b` | merge message |

**Review budget.** Packages 6 and 7 require the one further VM review
authorization recorded in `TEST-INFRA-02-VM-CORRECTIONS-01.md`. Packages 1 to
5 have not been reviewed before. The handoff line
`development/m2-tic02-handoff` combines 6, 7, 8, the parking record and these
documents.

**Exact bindings.** `docs/engineering/TEST-INFRA-COMPLETION-02-MANIFEST.json`
pins, for each package, the branch, the head commit and the git blob SHA-1 of
every changed file. Verify it from git objects alone:

```bash
python3 -I - docs/engineering/TEST-INFRA-COMPLETION-02-MANIFEST.json <<'PY'
import json, subprocess, sys
m = json.load(open(sys.argv[1]))
for name, p in m["packages"].items():
    assert subprocess.run(["git", "rev-parse", p["head"] + "^{commit}"], capture_output=True, text=True).stdout.strip() == p["head"], name
    for path, blob in p["files"].items():
        got = subprocess.run(["git", "rev-parse", f'{p["head"]}:{path}'], capture_output=True, text=True).stdout.strip()
        assert got == blob, (name, path)
    print("PASS", name, len(p["files"]))
PY
```

## Deterministic verification (offline; no services, network or inference)

```bash
V=$HOME/venvs/m2-context-safe/bin/python; T="PYTHONDONTWRITEBYTECODE=1 $V -B -m unittest discover -s tests"
# 1-3 (L2R final head)
env $T -p 'test_uat_l2r*.py'; env $T -p 'test_uat_isolated_telegram*.py'; env $T -p 'test_l1l2_corrections.py'; env $T
# 4
env $T -p 'test_uat_lunar_functional.py'; python3 -B -m tools.uat.isolated plan --plan-mode lunar-functional --candidate 6d70b1cb8ac7eb81d6e3a74f535665b048d8c799
# 5
env $T -p 'test_uat_native_worker.py'; env $T -p 'test_uat_worker_restart.py'; env $T -p 'test_reminder_worker.py'
# 6-8 (handoff head)
env $T -p 'test_uat_vm*.py'; env $T -p 'test_uat_timeshift.py'; env $T
```

The recorded counts are in each package record. On the VM-corrections branch
the author once saw four unexplained errors in a full run, during heavy
parallel load. Two clean reruns by the coordinator did not reproduce them.
Please report any instability you see.

## Focus questions

**1. L2R native completion**

- **Fence.** Is any native path reachable without editing `vmhost.gate`,
  which returns 65 for every mode? Does any module construct `NativeVmOps` or
  `SubprocessRunner` outside tests?
- **Credentials.** Can any credential reach argv, the environment, logs,
  results, exceptions, the forwarder bridge or the guard protocol?
  - The forwarder sees the test bot token in the request path. Check the
    redaction and that the token is never persisted.
  - The worker's `SSL_CERT_FILE` is replaced with the forwarder's per-boot
    certificate. Judge that trust model.
- **Guard.** `guest_guard` runs as root, socket-activated, and checks the peer
  with SO_PEERCRED. Can its fixed command set be abused through `kill-worker`
  pid and start-tick races, `unstage` path selection, or `witness` scope?
- **Probe.** Do the credential-free probe guests share any media or socket
  with the real boot? Is "probe guests gone" proven from evidence?
- **Fault window.** Is `kill-worker` strictly after the transport handoff and
  before durable settlement, with recovery on the same cluster and no resend?
  The graph test exercises this through the real `GuestTransportWitness`,
  `AppAgent` and `WorkerFaultController`.
- **Completeness.** Is any mandatory operation still a placeholder, a
  simulated success or a deferred dependency? Do the completeness test's
  exceptions (the named Protocol classes) hide one?
- **Defects found during wiring.** Check the fixes: status read before
  teardown, the bare `recovery.finish`, and any listed in
  `L2R-NATIVE-COMPLETE-03.md` §5.

**2. G-1 evidence contract**

- Accept or reject the proposed contract as a basis for adoption. "Removed"
  requires all of the following, with nonces matching:
  - every host witness has positive evidence (processes, overlays, temporary
    storage, snapshots, zeroized credential media, persistent copies);
  - both guests report teardown items removed with positive evidence
    (processes, credential files unstaged by the root guard, temporary
    storage, session persistence, persistent copies, core dumps);
  - both guests report stopped.
- Host zeroization alone is never sufficient.
- The contract's review question 2 predates the guest guard: the guard now
  performs root unstage and root `/proc` scans. Re-judge it on that basis.
- The aggregate (`e2e.cleanup_ok`, `l2r_acceptance`) is deliberately unchanged
  until this review.

**3. Lunar into L2R.** Are L2R's lunar first-date and clock refusal derived
only from the successor constants? Do historical pinned days stay historical?
Do `NATIVE-TELEGRAM.md` and `test_l1l2_corrections.py` agree?

**4. LUNAR-SUCCESSOR-02**

- The review record contains only the facts the Director reported; the raw
  report is absent. Is that acceptable as persisted evidence?
- Does `review_pins` refuse every unqualified reference, including PENDING, a
  wrong verdict, a missing file, a hash mismatch, an absent anchor and a
  qualification-digest mismatch?
- Re-render approval digest `90aa0c4e…d978b` at candidate `6d70b1c`.

**5. WORKER-RECOVERY-OFFLINE-02**

- W-01, sweep ordering: does it match `0004:28-33`?
- W-02, the fenced epoch: does it match `0020:34-38` and `0023:55-91`?
- W-03, canonical timestamps and uniqueness: do they match `0021`, `0023` and
  `0001:54`?
- Are quarantine and no-resend asserted after every refusal?
- W-04 uses its own single-use, digest-bound grant variable rather than the
  plan approval in `environment.py`. Decide whether it must move onto the
  standard plan approval before any native use.

**6 and 7. VM (integrity and corrections)**

- V-1 to V-7 as itemised in the correction record.
- Inventory v2 limits:
  - inode pinning;
  - `dlopen` by computed path is not enumerable;
  - PAM, locale and OpenSSL providers are not pinned.
- Clock residual: poweroff cannot be told apart from reboot without QMP. Is it
  acceptable?
- `remove-residual` scope: the trusted marker, no NIC, no mount at or below
  the target, one filesystem.

**8. R-1.** Is the history preserved, with `96391e2` kept verbatim (it is a
superseded draft that nothing imports)? Is the remote head an ancestor, so the
push is a fast-forward?

## Not in scope

- HYBRID-04 and all coordinator code (parked).
- Native execution, privileged provisioning and real credentials.
- Adoption decisions, which are the owner's.
