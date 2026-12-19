# Deferred workstream: unattended agent orchestration (HYBRID)

**Status: PARKED** by Project Director disposition on 19 Dec 2026, after the
consolidated independent (Codex) review.

**HYBRID-04 verdict: CHANGES REQUIRED.** The remediation budget for this
workstream is exhausted, and no further broad coordinator remediation cycle is
authorized.

Dincharya AI development does **not** depend on this workstream. Permitted
engineering continues in attended Claude and Codex sessions, using isolated git
worktrees, deterministic offline verification and independent review.

## Deferred orchestration vs mandatory testing infrastructure

| Deferred orchestration (parked; not required for M2) | Mandatory testing infrastructure (continues) |
| --- | --- |
| `tools/hybrid/dincharya_hybrid.py` unattended coordinator | VM boot, hardening, sealing and clock qualification (TEST-INFRA-02-VM and its correction package) |
| `tools/hybrid/launchers/*` (agent and test launchers, bubblewrap policy) | Telegram L2R infrastructure: supervisor, guest adapters, forwarder, guard, G-1 evidence, acceptance |
| `tools/hybrid/owner_qualification.py` live qualification (`qualify`) | Automated L1 regression, including the lunar successor |
| Subscription-backed unattended dispatch | Worker recovery offline model and native-gated restart verification |

## Binding restrictions while parked

1. **The automated launchers stay unqualified.** Do not run owner procedure
   steps A2 to A5:
   - no dedicated subscription login;
   - no root install;
   - no live qualification.
2. **The launchers stay disabled for real subscription credentials.** No real
   Codex or Claude credential may be placed in the hybrid `auth` directories,
   and no unattended or scheduled dispatch may run.
3. **Offline use only.** `owner_qualification.py verify` and the offline unit
   suites may still run. They use synthetic placeholders and no inference.
4. **Resumption requires owner and Director authorization.** Resuming needs a
   new, separately budgeted assignment that starts from the findings below. It
   is not an extension of HYBRID-04.

## Preserved state and remaining findings

**Source of record.** Frozen reviewed revision `99118c6`, on branch
`development/m2-vm-bootstrap-01`. The handoff manifest
`docs/engineering/HYBRID-04-HANDOFF.json` has SHA-256
`0c8f6a9fa5d2984e8000c3253b0254d78338936a268f2234515337b118892e0d`.

**Independent review findings.** The Codex findings text for HYBRID-04 has not
been committed to the repository. The Director's disposition reports the
verdict (CHANGES REQUIRED) without the per-finding list. When resuming, append
the reviewer's findings verbatim here as a dated record, in the reviewer's own
words.

**Residuals disclosed by the author** (see [HYBRID-04](HYBRID-04.md)). These
remain open:

- **H03-01, billing boundary.** Subscription-only inference cannot be fully
  enforced:
  - Claude subscription and paid API traffic share one host;
  - paid overage is an account setting the launchers cannot observe;
  - the owner attestation (step A0) is necessary but is not a technical
    control.
- **H03-05, report forging.** Candidate test code runs in the trusted
  runner's process. Code deliberately written to forge the nonce-bound report
  is not excluded technically; only review of the diff catches it.
- **Unverified live behaviour, pending live qualification:**
  - Codex's internal bubblewrap inside the implementer boundary;
  - `forced_login_method` and `forceLoginMethod` refusing an API-key login.
- **Coordinator pinning.**
  - The binding pins exact CLI bytes, so every CLI update needs a
    re-install, and qualification must be repeated.
  - Binding generation takes about 3.5 s over 6,034 files.
