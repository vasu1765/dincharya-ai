# Bounded live Telegram test plan (NOT EXECUTED; no token, session, network or bot message under UAT-ISOLATED-01)

## Database identity rule
The disposable cluster's database is `dincharya_personal_candidate` (required unmodified by the pinned migrations). Isolation is proven by cluster identity:
nonce label + container ID + PG `system_identifier` captured at creation + socket under the test-owned root, rechecked by `target.verify_observed` at connect time.

## Preconditions (all owner-supplied; any missing item = refuse)
- Bot username dincharya_acceptance_test_bot only; the personal bot is refused by config.validate even for read-only smoke.
- Numeric bot id and user id pins verified independently by the owner (not derived from the token); recorded in AdapterConfig.
- Untracked deny-pins file {"user_ids":[...],"bot_ids":[...]} (production ids), mode 0600, outside the repository. Absent => live mode refuses.
- Token file path only (0600, outside git, never read by this code; stat-only mode check). Dedicated test account preferred; using the owner's personal
  Telegram user session => STOP for a separate scope review.
- Test-only authority journal and keys generated fresh under the isolated target root; owner-approved exact revision, manifest digest and time window.
- STOP file under the test root is checked before every send. `telegram-e2e` exits 2 until a live driver is separately approved and built.

## Per-turn protocol (implemented as pure logic in telegram/logic.py, offline-tested)
Fresh correlation (one open turn; reply must be from the pinned bot, in the pinned chat, threaded to that turn's message, newer, within the window);
unknown replies are recorded and never resolve a turn; reply class from the reviewed patterns; exact date/time check; callback must equal `verb/<uuid>`
of the proposal under test; edit/deletion ledger invalidates verdicts; retrieval plan (rows, polls, deadline, limit+1 overflow probe) declared before any
fetch; a send is never retried after an uncertain outcome; no automatic /abort of context not proven to belong to the current turn.

## PR44 findings (codex-review-3: 4 NOT RESOLVED + 3 new high) and read-only flaws -> design and test
| Finding | Design | Test (tests/test_uat_isolated_telegram.py) |
|---|---|---|
| 1 Preview attribution: run-wide marker shared by all turns; unthreaded earlier preview qualifies | Correlator: per-turn threading + id ordering + window + single open turn | test_fresh_per_turn_correlation_and_no_unknown_reply_resolution |
| 2 Idle audit accepts every id of unknown batches | unresolved updates never become known/expected; Ledger.observe only for resolved or audited ids | same test (unresolved list), test_ledger_tracks_edits_and_deletions |
| 3 Exact cancellation receipts (lunar / Keep rule time) | check_exact_datetime requires the expected date AND time from the turn's own preview, no format-only fallback | test_exact_dates_and_times |
| 4 Late-proposal flag cleared by an `unknown` late reply | an unknown/unclassified reply leaves the turn awaiting/uncertain; only a threaded resolved reply closes it | correlation test (unresolved stays awaiting) |
| High A Buried deletion of a known message not detected | Ledger.reconcile: every requested id must be returned; missing => deleted, verdict invalid | test_ledger_tracks_edits_and_deletions |
| High B Lunar receipt time absent from preview accepted | as finding 3 | test_exact_dates_and_times |
| High C Full rescan exceeds history bound before check | RetrievalPlan declared before fetch; request_limit = max+1; overflow refuses | test_bounded_retrieval_declared_before_fetch |
| Read-only: abort on unthreaded clarification | abort_decision halts unless the turn proves it owns the pending context | test_no_automatic_abort_of_unrelated_context |
| Read-only: buttoned previews exempted by label | classify_text: any confirm button => preview class (never a read); callback_matches validates payload | test_reply_classes, test_callback_uuid_exact_match |
| Read-only: alternate catalogue introduces write text | runner only loads reviewed catalogue paths; catalogue digests are in every report | report provenance; CATALOGUES map |
| Read-only: re-fetch zip truncation | Ledger.reconcile compares id sets | ledger test |
| Read-only: rescan limit after unlimited fetch | RetrievalPlan.request_limit | retrieval test |
Status: pure logic is tested; the live driver that uses it is not built or authorized. No claim of live coverage.

## Gate B finding 7 (UAT-ISOLATED-02)
Preview correlation requires an exact fresh Confirm/Cancel pair: exactly two callbacks, `confirm/<uuid>` and `cancel/<uuid>` with the SAME canonical
uuid, plus the turn's own exact date and time; any other control set is `malformed-controls` and never resolves a turn. A reply dated after its
receipt is rejected. Tests: tests/test_uat_isolated_02.py::Finding7TelegramPair. telegram-e2e and deploy-verify remain unavailable.

## Level 2 successor (M2-L1-L2-COMPLETION-01 package D)
The dedicated Level 2 path is `telegram-e2e` in tools/uat/isolated/NATIVE-TELEGRAM.md (credential boundary, bot preflight, test-user
driver, serial database-anchored correlation, L2 manifest, plan digest). Audit of this plan's findings: docs/evidence/l1l2/D-gateb-audit.md.
Not executed; no live coverage is claimed.
