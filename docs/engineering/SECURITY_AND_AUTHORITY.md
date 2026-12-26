# Security and authority

Purpose: who may do what, how that is enforced, and what always needs the owner.
Sources: `dincharya/daily_live.py` (`Approval`, `dispatch`, `run`), `daily_review.py`, `attended_gateway.py`, `daily_launcher.py`, `authority_journal.py`, `journal_runtime.py`, `operational_custody.py`, `intent_model.py`, `model_mode.py`, `database/personal/*.sql`, `scripts/daily-host.sh`, `docs/M2_ATTENDED_RELEASE.md`, `docs/DEVELOPMENT_POLICY.md`, `AGENTS.md`.
Evidence: enforcement paths are E2 offline and E3 synthetic native; none is E5 (live acceptance unverified; host under STOP).

## 1. Threat model summary

| Threat | Control | Where |
| --- | --- | --- |
| Someone else messages the bot | Sender must equal the approved owner ID, `is_bot` false, private chat only | `dispatch`, `identity`, `private` |
| Forged or replayed update | Only update shapes `message`/`callback_query`; message age 0..60 s and not before approval start; HMAC envelope with nonce = update_id, 60 s skew; database cursor only moves forward | `dispatch`, `Review.handle`, `live_gate` |
| Callback from another message or chat | Callback must come from a message sent by the bot in the owner's private chat; data must be `confirm/<uuid>` or `cancel/<uuid>` | `Review.callback` |
| Stale or substituted approval | Proposal bound to owner epoch, expiry, revision; replay of a used callback only acknowledges | `beta.decide`, `ui_decide_v2`, `journal_replay_decision` |
| Compromised model or prompt injection | Provider receives text and bounded context only; no tools, SQL, tokens, IDs; output is a closed schema converted to an ordinary request that still needs owner Confirm | `intent_model.py` |
| Spend or data egress | Mock/no provider by default; live only with `DINCHARYA_MODEL_MODE=live` and not CI; cloud needs budget, consent file bound to release and profile digests, fixed origins | `model_mode.py`, `intent_model.configured` |
| Duplicate or lost reminder | Slot state machine with lease, journal-first reservation, `uncertain` never auto-resent, operator reconciliation | `0001`, `journal_delivery.py` |
| Restore of old database re-enabling authority | Epoch fence, tombstones, burned request IDs, one-use reviewed activation | `0020..0026` |
| Tampered code on host | Clean tree, `git archive` diff against mounted source, `sha256sum -c docs/daily-release.sha256` | `daily-host.sh` |
| Rolled-back journal | Independently retained trusted head ("tip") compared on open | `AuthorityJournal`, `FileHeadCustody` |
| Host or Windows administrator | Not defended against; file modes are not encryption | `docs/DEVELOPMENT_POLICY.md` |

## 2. Authenticating Telegram senders

Sequence in `dispatch`: shape check, `update_id` positive; `from.id == owner` and not a bot; chat is private with `chat.id == owner`; for callbacks the originating message must be from the bot; for messages `date` is an int within 60 seconds and at or after the approval start; in `bounded` profile the text must be one of the three approved commands and unused. Then the signed envelope goes through the relay and back, and `Review.handle` re-verifies the HMAC, field sets, bot ID and recipient. Owner and bot IDs are never placed in repository files; they live in `approval.json` inside the owner-only root.

## 3. Owner, origin and revision binding

- **Owner**: every `ui_*`/journal SQL function takes `(actor, bot)` and `beta.ui_owner` rejects anything but the single row in `beta.authority`; proposals carry `epoch`.
- **Origin**: approvals take the Telegram `message_id` of the preview (`origin`); journal intents and override offers store origins (for example `chat:<owner>`), and mismatches are refused (`occurrence_notice_origin`, `P2110`).
- **Revision**: rule actions carry a database-checked revision (`ui_change_revision_v2(expected)`, `series_override_revision`); stale revisions fail. Override offers freeze a plan digest, pair-set digest and partner generations and revalidate at decision time (a different digest records `stale` and changes nothing).

## 4. Database role separation

Roles and grants: [DATABASE.md section 6](DATABASE.md#6-roles-and-what-each-may-do). Key separation: gateway decides, worker delivers, operator reconciles, attestor records journal intents, reviewer authorizes grants, publisher publishes profiles, cutover reviewer and executor are distinct, backup reads only. `daily_launcher` and `RuntimeCustody.bind` require four distinct sessions on the same PostgreSQL instance and verify each is the expected `session_user` in the enabled epoch. Negative tests: `42501` for wrong role, missing journal intent, fenced gateway; `P0002` when no binding exists (handled as "replay path"); privilege inventory in `tests/experimental_stage1/contract/privileges/`.

## 5. Authority journal and custody

The journal is an append-only, HMAC-authenticated, hash-chained local history (`authority_journal.py`, segmented by `segmented_journal.py`). The database only performs scoped authority mutations (approvals, preference changes, lunar grant/publish/withdraw, cutover, occurrence review/dismissal) when a matching intent was attested first (`beta.require_journal_intent`). Three independent custody locations must be separate directories and keys must differ:

| Custody | Holds |
| --- | --- |
| Journal root | segmented records (key `journal.key`) |
| Tip root | independent trusted head, compare-and-swap (`FileHeadCustody`) |
| Receipt root | delivery receipt bodies (key `receipt.key`, `FileReceiptCustody`) |

Epoch renewal, recovery activation and reconciliation are the only ways to change authority after a restore. A restored database stays parked until reviewed activation.

## 6. Credential handling

- Secrets are files in the owner-only authorized root (`*.key`, `approval.json`, `llm.json`), mode 0600 in 0700 directories, verified before use; never in environment variables, Git or logs. Diagnostics print only operation, elapsed time and exception class (`operation_diagnostic`, `safe_exception_class`).
- Windows credential protection: **DPAPI is not used.** No reference exists in `dincharya/`, `scripts/` or `ops/` (searched at the base commit). Protection is Linux file permissions inside WSL plus separate custody directories. This conflicts with the coordinator's expectation and is recorded below.
- The Docker secret `bootstrap` file bootstraps PostgreSQL only.

## 7. Mock-only model policy and network authorization

Development and CI run mock or no provider (`AGENTS.md`, `docs/M2_API_EFFICIENT.md`). The model path needs a separate exact owner authorization for any network use; provider keys never enter development environments. Providers are strictly typed, get no database or tool access, and cannot confirm. At most one inference runs at a time, in a background thread, and cloud calls reserve budget in PostgreSQL before sending (`reserve_model_call`) and settle on measured usage.

## 8. STOP semantics

| Mechanism | Effect |
| --- | --- |
| File `STOP` in the authorized root | `stopped()` is true: loop ends, outbound transport raises, launcher refuses to start; host script refuses if present |
| SIGINT/SIGTERM | sets the stopping flag; loop exits at the next check |
| Approval window end | `stopped()` true after `end` |
| Database gate | `journal_live_gate`/`live_gate` raise outside the window; returns -1 in bounded mode when the attempt budget (6) is spent |
| Per-operation check | `gate()` checks STOP before every outbound operation |

Creating STOP never needs fresh authorization; removing it, or starting anything, does. The current deployment is parked under STOP.

## 9. Protected operations and what needs exact owner authorization

Never done by an agent or developer without one exact, finite, written owner authorization naming commit, digest and window:

- starting the release, Telegram traffic with the real bot, removing STOP;
- reading or creating credentials, keys, approvals, custody or journal contents;
- real backups, restores, key replacement, planned cutover, journal replacement;
- any migration against the personal database (0033, e0034, e0035), lunar profile publication or grant authorization;
- any Docker or native PostgreSQL run on the shared laptop (including disposable runs), model network access, paid APIs;
- merging to `main`, deployment, external storage.

Sole-owner rule: the owner alone signs off live rollout; independent engineering review, technical role separation and custody remain prerequisites; AI reviews are engineering evidence only (`docs/M2_ATTENDED_RELEASE.md`, "Sole-owner live rollout decision").

## Open inconsistencies

1. DPAPI expected by the brief, absent in code and in `docs/operations/DEPLOYMENT_AND_RUNTIME.md` (which also states it is not used).
2. `docs/M2_CURRENT_STATUS.md` flagged "no test found for a callback from a different message being rejected"; `Review.callback` enforces it in code but a dedicated test was not located here.
3. Static audit statements in M2_CURRENT_STATUS were made at an older HEAD (`796d8b3`).
4. Origin binding wording differs between the unified docs (receipt-bound) and Stage 1 architecture (accept_override keys); `database/experimental/stage1/migration/README.md` open item 8 records this.
