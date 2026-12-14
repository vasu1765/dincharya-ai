# M2-L1-L2-COMPLETION-01 — consolidated readiness report

Status on 14 Dec 2026. Nothing in this report has run natively or on Telegram. **Level 1 and Level 2 are not passed.** Every result below is offline engineering evidence. The [package ledger](M2_L1_L2_COMPLETION_LEDGER.md) holds the full history. The [authorization assessment](M2_L1_L2_AUTHORIZATION.md) explains why exact OD-09 grants remain.

## Candidate

| Item | Value |
| --- | --- |
| Level 1 candidate (frozen) | `ed534b5e9bf195b4b9b6c5ad29a94a437f390a0d` on `development/m2-l1-l2-completion-01`, draft PR #52 → `development/m2-panchang-closure-01` |
| Source digest (plan export) | `737813ec5f95f89ede0fb5c791c616e9448c0f1ed4bcc3b4e26063c918c7649f` |
| Migration chain | One ordered 56-file chain for every Level 1 profile (55-file Gregorian prefix + `e0037`), `migration_chain_sha256` `5044109f…`; all migration bytes unchanged |
| Offline gate | `~/venvs/m2-context-safe/bin/python -B -m unittest discover -s tests`: **1,303 tests, OK, 10 skipped** (baseline at `004fd0a`: 1,244, OK, 10 skipped; same skip set) |
| Level 2 track | `development/m2-l1l2-d-telegram` (separate; remediation cycle 2 in progress, not merged) |

## Workstreams and requirement coverage

| Package | Delivered (offline) | Independent review | Remaining genuine blocker |
| --- | --- | --- | --- |
| A — worker authority, delivery, duplicates, recovery | Reviewed synthetic `worker-source` archive step. Restore with a real parked `PlannedCutover` and both runtime sessions closed, then runtime binding. Real-clock `civil-worker` profile with seven cases: bind, missed, due, duplicate/single worker, cancelled/stale, harness-performed live-lease finish after interruption, and a 30 s schedule. Separate `civil-worker-pre-send` and `civil-worker-unknown` fault profiles that drive the real `RuntimeCustody.worker`. | Claude: cycle 0 CHANGES-REQUIRED → cycles 1 and 2 → final READY-FOR-GRANT-REQUEST | The archive must be produced natively (G1), reviewed and pinned in a new commit before the restore grants |
| B — positive in-horizon Adhika | A disposable QEMU/KVM guest with its own RTC (`clock=vm`) and no network device. Exact canonical argv, per-phase overlays and evidence drives, and independent clock samples with proof. Out-of-horizon (15 Jul 2030), ordinary mismatch and positive (3 Aug 2031 → 25 Aug 2031 09:00, 08:45 reminder) cases on the pinned qualified 2031 Adhika profile. Horizon (400 days) and 300 s guard unchanged. | Codex: CHANGES-REQUIRED → cycle 1 (Codex-implemented) → Claude: closed, provisioning PARTIAL by design | QEMU, `/dev/kvm` access and a pinned guest image are absent on Acer |
| C — corrections and Level 1 regression | Calendar keywords in civil titles; PR #45 weekday and relative-date semantics ported selectively; safe clarification for interval words, article durations and trailing residue; observance-tradition fence; civil manifest v2 (20 accepted cases plus `CIV-GREGORIAN-SKIP-INVALID`, `CIV-GREGORIAN-ORDINAL-WEEKDAY`); lunar lifecycle limits documented; [requirements matrix](M2_L1_L2_REQUIREMENTS_MATRIX.md) | Claude: CHANGES-REQUIRED → cycles 1 and 2 → closed | Native regression (G2, G3). Owner re-adoption of the pinned delta before any release. |
| I-1 — one final schema | All Level 1 profiles and the time-shift plan bind the same 56-file chain. Worker exclusions re-derived. | Claude: closed | — |
| D — dedicated Telegram Level 2 | Runtime credential boundary, bot preflight/postflight, test-user driver adapter, receipt-bound serial correlation, 24-case manifest, `telegram-e2e` plan, fenced live path (exit 65) | Codex: cycle 0 CHANGES-REQUIRED → cycle 1 → re-review CHANGES-REQUIRED (2 Blocker) → cycle 2 in progress | Dedicated Telegram **test-user identity**, firewall helper, token rotation, relay/authority wiring |
| E — authorization | Broker assessed and not enforceable on Acer; one consolidated request with exact grants | Coordinator-authored assessment; not separately reviewed (it changes no execution path) | OD-09 stays in force |

Feedback register (67 items, canonical `539712a`): 36 resolved, 18 deferred, 5 publication-gated (lunar native via G3/G7), and 8 mandatory operational. Of those, REM-08/OPS-01/02 map to A and D; OPS-03–07 are Level 3 under the OD-19 waiver. PAN-13 is deferred and PAN-14/15 are covered by G3. C-4 (festival-named literal-date yearly civil rules) is an owner decision; current behaviour is pinned.

## Remediation ledger

| Package | Cycles used (max 3) | Reviewer verdicts |
| --- | --- | --- |
| A | 2 | Claude cycle 0: offline PASS-WITH-FINDINGS, native CHANGES-REQUIRED. Cycle 1: PASS-WITH-FINDINGS. Final: closed (T1-3 native-only) |
| B | 1 | Codex cycle 0: CHANGES-REQUIRED (3 Blocker). Claude after cycle 1: closed, provisioning partial by design |
| C | 2 | Claude cycle 0: CHANGES-REQUIRED (C-1 High). Cycle 1: closed with Lows. Cycle 2 Lows: coordinator-reviewed |
| D | 2 (cycle 2 running) | Codex cycle 0: 4 Blocker / 8 High. Cycle 1: 1 closed, 11 partial, 2 new Blocker / 4 High |

Records: `docs/evidence/l1l2/` (A-review-claude-cycle0, AC-review-claude-cycle1, B-review-codex-cycle0, D-review-codex-cycle0/1, L1-review-claude-cycle-final).

## Consolidated owner request

All grants are exact OD-09 grants: each one is consumed by one invocation, runs serially on Acer, is not retried after an uncertain outcome or a failed cleanup, and does not extend to any other profile. Networkless native and networked Telegram grants are separate. Run each grant from a clean export of the named candidate, following the profile runbook.

### Grants requestable now (candidate `ed534b5`)

| # | Profile | Approval digest | Notes |
| --- | --- | --- | --- |
| G1 | `worker-source` (networkless) | `67bfe10959df14ea88708358dfb74c6bf52a08a377d35b8bb03e09b6df4f53af` | Produces the synthetic archive, TOC, baseline and rendered SQL into a 0700 directory outside Git for independent review. [Runbook](../tools/uat/isolated/NATIVE-WORKER.md) |
| G2 | `civil-functional` (networkless, 22 cases) | `fd4fdec3cf872392dfdc03ea564369535a3ffd62777bd6db51f09e01f823c109` | 20 accepted cases plus 2 new Gregorian cases on the final schema. [Runbook](../tools/uat/isolated/NATIVE-FUNCTIONAL.md) |
| G3 | `lunar-functional` (networkless, 13 cases) | `7215eb71b9fa95530a30b9196c1db610cb5ba2dc2d0bbed3e3d6e3d99f27a01c` | **Must start before 20 Dec 2026 00:00 IST (19 Dec 18:30 UTC).** After that, the fixture clock window needs a refreshed and independently reviewed fixture pack. [Runbook](../tools/uat/isolated/NATIVE-LUNAR.md) |

Order: G3 (deadline), then G2, then G1. G1 is independent of G2 and G3.

### Follow-on grants (second short request)

| # | Profile | Prerequisite |
| --- | --- | --- |
| G4 | `civil-worker` | G1 archive reviewed; pins adopted in a new candidate commit; digest rendered then |
| G5 | `civil-worker-pre-send` | As G4 (separate run: one fencing case per run) |
| G6 | `civil-worker-unknown` | As G4 |
| G7 | `adhika-timeshift` | Owner provisioning below; plan renders `ready` only after real probes |
| G8 | Telegram network preflight (getMe, webhook, consumer probes) | D cycle 2 accepted; owner provisioning below |
| G9–G11 | `telegram-e2e` mandatory runs (functional, presend fault, unknown-outcome fault) | G8 passed; separate digests and windows |

### Owner provisioning (no secret values)

1. **Telegram Level 2 (the precise blocker).** A dedicated Telegram user account on a non-personal phone number. Use its own my.telegram.org `api_id`/`api_hash` and a one-time owner login. The resulting session file is mode 0600 in `$HOME/.local/state/dincharya-acceptance/`, beside `bot.token`. Supply that account's numeric user ID and the bot's numeric ID, each verified independently of the token. Write a deny-pins file listing the personal bot and user IDs (`$HOME/.config/dincharya-acceptance/deny-pins.json`, mode 0600). Rotate the token again after it was shared in conversation, and record the rotation date. Install the reviewed fixed-policy firewall helper and the documented sudoers line once D is accepted. No personal session, chat or bot is ever used.
2. **Time-shift VM (G7).** Install `qemu-system-x86` and `qemu-utils`. Create a dedicated unprivileged account with scoped `/dev/kvm` access. Build the guest image once, attended, with the pinned recipe in the [time-shift runbook](../tools/uat/isolated/NATIVE-TIMESHIFT.md), and record the image and input SHA-256 values.
3. **Lunar fixture refresh (only if G3 cannot start before 20 Dec 00:00 IST).** The existing 0700 public astronomy asset directory (DE440s plus six wheels) must be available for regeneration and independent review of a successor window.

### Decisions for the owner

- Accept the SQL-seeded synthetic source (G1) as the "reviewed synthetic archive" for worker restore.
- **Pre-send versus unknown delivery:** the released runtime cannot authenticate a pre-send rejection, so both outcomes quarantine as uncertain. This is recorded as a product limitation, not a pass. A retryable pre-send state would be a separate reviewed source change.
- C-4: whether festival-named literal-date yearly civil rules should clarify. Today they create a civil rule.
- Re-adoption of the pinned candidate delta before any release. That delta covers `beta_preview.py` and `recurring_intent.py` among the 72 owner-reviewed artifacts. `feedback_intent.py`, `lunar_natural.py`, `daily_live.py` and `daily_review.py` are bound only through the 327-entry `docs/daily-release.sha256` list.

## Exclusions honoured

No production access, personal bot or session, Level 3 execution, production or host clock change, paid model API, Docker/PostgreSQL/QEMU execution, Telegram contact, merge, tag, promotion or deployment. The bot token file was stat-checked for mode only and never read.
