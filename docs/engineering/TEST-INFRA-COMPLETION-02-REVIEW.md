# TEST-INFRA-TARGETED-CORRECTIONS-03 — exact review candidates (for Project Director disposition)

**Status:** prepared candidates only. The round 2 consolidated review consumed the single authorized allocation; see
[REVIEW-BUDGETS](REVIEW-BUDGETS.md). This document requests no review. Each candidate below needs a new allocation
from the Project Director before it is reviewed.

**Round 2 record (verbatim):** [reviews/TEST-INFRA-COMPLETION-02-CODEX-REVIEW-ROUND2.md](reviews/TEST-INFRA-COMPLETION-02-CODEX-REVIEW-ROUND2.md)

**Exact bindings:** `docs/engineering/TEST-INFRA-COMPLETION-02-MANIFEST.json` (round 3) pins each candidate's branch,
base, head and the git blob of every changed file. Verify with the snippet in section 3.

## 1. Candidates

| # | Candidate | Branch | Range (reviewed base..head) | Findings addressed | Record |
| --- | --- | --- | --- | --- | --- |
| 1 | Lunar successor review enforcement (**priority: finite window**) | `development/m2-lunar-successor-03` | `9fac720..05920aa`; candidate `bcad599` | Lunar "Strict review enforcement" (Medium) | `docs/evidence/l1l2/LUNAR-SUCCESSOR-03.md` |
| 2 | Telegram L2R corrections | `development/m2-l2r-tc03` | `70ec901..1dfa8b7` | T-01 to T-09, plus hand-offs | `TC03-A1.md`, `TC03-A2.md`, `TC03-A3.md` |
| 3 | G-1 corrected evidence contract | same | in range 2 (`51c6b50`) | G-1 table and its 5 required changes; the `renamed-copy.bin` counterexample | `TC03-B.md`, `L2R-G1-EVIDENCE-CONTRACT.md` |
| 4 | VM corrections | `development/m2-vm-corr2` | `9bf3a88..2efbfc5` | V-1, V-2, V-3, V-4, V-6, V-7 (V-5 untouched); QMP decision; runtime-integrity bootstrap | `TC03-C-VM.md` |
| 5 | Worker recovery | `development/m2-worker-recovery-03` | `8cd683f..a6cfbce` | W-02, W-03 (W-01 untouched), W-04 on OD-09; asyncio hang investigation | `docs/evidence/l1l2/WORKER-RECOVERY-OFFLINE-03.md` |
| — | Handoff line (records, procedure, manifest) | `development/m2-tc03-handoff` | `4652c67..` | Review persistence, budgets, procedure | this document |

## 2. Status per candidate (author's statement, not a verdict)

| # | Source state | Open items |
| --- | --- | --- |
| 1 | Source corrected. Approval digest `efe3a600457ec6cbe5d886c2719ed59b906ae4aec9d840e7a07038e2900fcee8`; fixture index unchanged. | Disposition, owner adoption and an exact grant. The window closes 2027-01-02T18:30Z. |
| 2 | **NOT source-complete.** T-05 needs a product assignment (see below). | T-05 product blocker; the native-only boundaries in TC03-A1, A2 and A3 |
| 3 | Contract corrected; not adopted. `e2e.cleanup_ok` and `l2r_acceptance` are unchanged. The recovery fence stays open without complete combined evidence. | Independent acceptance, then the separate adoption change |
| 4 | Source corrected. | `pg_control` CRC offset and catalog range need confirming against a real PG 17.11 control file. The gate trusts the distribution Python by binary hash only. Native boot is not run. |
| 5 | Source corrected. | The `lunar_application` hang did **not reproduce** despite bounded attempts (module ×63, 4 orders, 116 pairs); it is not attributed to load. OD-27 stays open (no G4-retry, G5 or G6 evidence). |

**Design points for the reviewer (candidate 2):**

- **T-07a.** The product has no callable reminder formatter, because the text is built inline in
  `journal_runtime.RuntimeCustody.worker`'s transport closure. `vm/transport_intent.py` runs that real, unmodified
  closure against in-memory stand-ins and stops it with a `BaseException` at the send boundary. Nothing is sent,
  journaled or stored.
- **`arm-fault` chat member.** `arm-fault` gains an optional `chat` member, for kill-application only. The host sends
  the synthetic test-user id there, and the guest cross-checks it against the rule's `ui_call` rows. This keeps the
  existing rule that the app guest's config holds no client identity.
- **T-09 interrupted runs.** An interrupted run without complete evidence now ends `owner-confirmed-interrupted`:
  - the fence stays open and admission stays blocked;
  - no durable owner-confirmed record is written, because that would change the recovery schema.
- **T-06b agent binding.** It requires the peer to be the agent unit's MainPID, with the exact exe, argv and cgroup.
  Launcher owner and mode are checked at install time, not again at run time.

**T-05 product blocker.** Test infrastructure must not change product code, and two product facts block native L2R:

1. `dincharya/attended_runtime.telegram_tls()` trusts only certifi's RECORD-verified bundle, and `daily_live` uses it
   with `trust_env=False`. So the worker cannot trust the forwarder's per-boot certificate, and `SSL_CERT_FILE` has no
   effect.
2. `daily_live` connects to PostgreSQL at `host="db"` over TCP with a password file. There is no configurable unix
   socket.

Both require a separately reviewed product assignment, which is the owner's or Director's decision. The worker
invocation, token binding, socket-only adapters and forwarder TLS are otherwise implemented and tested with real local
handshakes. `daily_live` also needs approval, relay and personal keys, the ephemeris and the astronomy wheel staged
under its root.

## 3. Deterministic verification

```bash
V=$HOME/venvs/m2-context-safe/bin/python; T="PYTHONDONTWRITEBYTECODE=1 $V -B -m unittest discover -s tests"
# 1
env $T -p 'test_uat_lunar_functional.py'; python3 -B -m tools.uat.isolated --repo . --candidate bcad59944d917bb855b020ae893835f67549866b --plan-mode lunar-functional plan
# 2 and 3
env $T -p 'test_uat_l2r*.py'; env $T -p 'test_tc03_*.py'; env $T -p 'test_uat_isolated_telegram*.py'; env $T
# 4
env $T -p 'test_uat_vm*.py'; env $T -p 'test_uat_timeshift.py'
# 5
env $T -p 'test_uat_native_worker.py'; env $T -p 'test_uat_worker_restart.py'; env $T -p 'test_lunar_application.py'
```

To verify the manifest:

```bash
python3 -I - docs/engineering/TEST-INFRA-COMPLETION-02-MANIFEST.json <<'PY'
import json, subprocess, sys
m = json.load(open(sys.argv[1]))
for name, p in m["packages"].items():
    assert subprocess.run(["git", "rev-parse", p["head"] + "^{commit}"], capture_output=True, text=True).stdout.strip() == p["head"], name
    for path, blob in p["files"].items():
        assert subprocess.run(["git", "rev-parse", f'{p["head"]}:{path}'], capture_output=True, text=True).stdout.strip() == blob, (name, path)
    print("PASS", name, len(p["files"]))
PY
```

**Sockets.** Tests that need real sockets skip with a reason only when socket creation fails with EPERM or EACCES
(`tests/socket_support.py`). The reviewer's socket-less sandbox should now show skips rather than errors in the L2R
modules. Its 7 broader-regression socket errors could not be matched without the reviewer's log.

A separate fixed-port collision (`0.0.0.0:8080` in `test_attended_diagnostics`) reproduces only when suites run in
parallel. It is recorded, not attributed to the unexplained four errors.
