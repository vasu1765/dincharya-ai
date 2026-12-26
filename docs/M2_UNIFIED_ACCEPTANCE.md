# Unified conflict override acceptance

The PM accepted the unified conflict-override engineering candidate on
10 December 2026. Conflict-override development is closed. A new review or native
rerun needs a demonstrated material integration regression.

## Accepted executable revision

| Item | Value |
| --- | --- |
| Accepted executable revision | `ae68c7f12a45adb8ab131d7134556c89eabd4ad4` |
| Git tree | `6fa60e175dd84cfea468fa53359169f016447738` |
| Native execution packet | `packet-ae68c7f.md`, SHA-256 `e8587a95b9a380f910537d3117012ad75bbb4a1e3463e29f19335fb86a590e38` |
| Private evidence manifest | `SHA256SUMS` (175 files), SHA-256 `d87c077e837f628e86439b595675e0cd5566950c9db72720587a46578b9676bd` |

Native evidence binds to that exact tree. Later commits that change only
documentation are checkpoints. They are not tested executable revisions.

## Evidence summary

- **Offline:** 1,129 tests (871 `tests`, 86 `tests/panchang`, 172
  `tests/experimental_unified`), with zero failures, errors or skips.
- **Native:** 972 of 972 inventoried assertions passed on disposable PostgreSQL 17.11.
  Attempt 3 ran from 14:38:11 to 14:47:02 UTC.
  - 620 Stage 1;
  - 313 unified SQL, including 7 paired-race and 5 production-path assertions;
  - 32 simulated gateway and synthetic archive assertions;
  - 7 REM-01 assertions.
- **Other gates:** 42 installed-definition gates, LU-10, the Stage 1 overlay
  groups and the contention gates passed.
- **Protected environment:** container metadata was identical before and after
  each attempt, and identical to the accepted 278bd57 cycle. STOP was preserved
  and cleanup completed with no residue.
- **Attempts:** the owner authorization allowed three attempts and all three were used.
  - Attempt 1 (diagnostic, `cd4eaa3`) stopped on one wrong test expectation.
  - Attempt 2 (complete run, `3b73349`) stopped on another wrong test expectation.
  - Attempt 3 (complete run) passed.

  Both corrections changed test expectations only. Neither weakened an assertion.

## Review dispositions

| Cycle | Reviewer | Result and disposition |
| --- | --- | --- |
| 1 (`278bd57`) | Codex `gpt-6.2-sol`, medium | CHANGES REQUIRED. B1 to B4 were corrected in cycle 2 ([record](M2_UNIFIED_REMEDIATION_CYCLE2.md)). |
| 2 (`ed10921`) | Codex `gpt-6.2-sol`, medium | B1, B3 and B4 were accepted at source level. Two B2 defects were corrected in `1458cd8`. |
| 3, exceptional (`1458cd8`) | Codex `gpt-6.2-sol`, medium | B2.1 was accepted on the intended path. The duplicate `/held` prompt was accepted by the PM as technical debt. The archive marker bypass was corrected in `cd4eaa3` by Codex and independently reviewed by Claude (ACCEPT). |
| Native correction 1 (`3b73349`) | Codex `gpt-6.2-sol`, medium | VERIFIED: the test-only scenario D status expectation. |
| Native correction 2 (`ae68c7f`) | Owner waiver | Cross-provider verification of the test-only scenario G expectation was waived explicitly. The Codex allowance was exhausted. |

## Remaining limitations

- **Duplicate `/held` prompt.** Redelivery of `/held` can send a duplicate prompt
  ([record](M2_UNIFIED_REMEDIATION_CYCLE2.md)). This is accepted technical debt.
  Authentication, dismissal idempotency and the journal protections are unchanged.
- **Unpromoted migrations.** The e0034 and e0035 migration sequences remain
  experimental bytes. Promotion into the personal production sequence needs
  explicit owner approval and an attended release.
- **Feature detection.** The application attaches conflict review only when the
  complete unified SQL interface is installed (`LiveReview.configure_conflict_router`).
- **Not authorized.** This record does not authorize operational recovery,
  activation on Acer, production migration, live Telegram traffic or deployment.
  Acer remains under STOP.
