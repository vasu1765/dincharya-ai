# Architecture

Purpose: how the Dincharya release is built, what runs where, and which code is release runtime versus prototype.
Sources: `dincharya/daily_live.py`, `dincharya/daily_launcher.py`, `docs/daily-release.sha256`, `scripts/regenerate-release-manifest.py`, `ops/*.yaml`, `scripts/daily-host.sh`, `database/personal/`, `docs/M2_RELEASE_INTEGRATION.md`. Evidence labels follow the E0 to E5 scale in [TESTING.md](TESTING.md#evidence-levels).

Highest evidence reached for the release stack as a whole: **E3 Synthetic native** (unified native run 972/972 at `ae68c7f`, completion packet attempt 3 at `8cdd161`; see [docs/M2_UNIFIED_ACCEPTANCE.md](../M2_UNIFIED_ACCEPTANCE.md) and [docs/M2_COMPLETION_NATIVE_PACKET.md](../M2_COMPLETION_NATIVE_PACKET.md)). E4 (restored-copy rehearsal, "Phase A") is documented as prepared and awaiting owner authorization in [docs/M2_OPERATIONAL_RELEASE.md](../M2_OPERATIONAL_RELEASE.md); no record of it having run exists at the base commit. E5 (live acceptance) is unverified: the host is parked under STOP.

## 1. System context

Dincharya is a single-owner Telegram assistant. One authorized human talks to one dedicated bot in a private chat. The bot schedules appointments and recurring items (civil and lunar/Panchang), sends reminders, and asks the owner to confirm every change.

```mermaid
flowchart LR
  Owner[Owner in Telegram private chat] <-->|Bot API over HTTPS| TG[Telegram]
  subgraph Laptop[Owner laptop: Windows host, WSL2 Ubuntu, Docker Desktop]
    OP[operator container: dincharya.daily_live]
    RELAY[relay container: n8n, signed echo only]
    DB[(db container: PostgreSQL 17, schema beta)]
    OP -->|psycopg, roles personal_gateway and personal_worker| DB
    OP -->|signed envelope POST, echoed back| RELAY
  end
  OP <-->|getUpdates, sendMessage| TG
  OP -.->|optional, mock by default| MODEL[Model provider]
  OP --> J[(Authority journal and receipt vault: private directories)]
```

Facts: the deployment is a laptop under WSL2 with Docker Desktop and PostgreSQL 17 (pinned image digest in `ops/daily-compose.yaml`). The compose project is `dincharya-personal`; services `db`, `relay`, `operator`; networks `private` (internal) and `uplink` (operator only). No host ports are published for `db` or `relay`.

## 2. Release runtime versus everything else

The **release runtime** is the static import closure of the two entry points `dincharya/daily_live.py` and `dincharya/daily_launcher.py`, as computed by `scripts/regenerate-release-manifest.py` (function `closure`, which walks every `import` in the AST, including function-local imports). The result is pinned in `docs/daily-release.sha256` (320 entries at the base commit). `scripts/daily-host.sh` runs `sha256sum --quiet -c docs/daily-release.sha256` and compares the mounted source against `git archive` of the approved commit before any container starts.

| Class | Paths | Status |
| --- | --- | --- |
| Release runtime (Python) | `dincharya/daily_live.py`, `daily_launcher.py`, `daily_review.py`, `personal_recorded.py`, `personal_service.py`, `lunar_service.py`, `attended_gateway.py`, `attended_operator.py`, `attended_runtime.py`, `beta_preview.py`, `recurring.py`, `recurring_intent.py`, `local_intent.py`, `feedback_intent.py`, `historical_intent.py`, `historical_panchang.py`, `lunar_*`, `preferences.py`, `preference_review.py`, `intent_model.py`, `intent_cloud.py`, `model_mode.py`, `authority_journal.py`, `segmented_journal.py`, `journal_*.py`, `operational_custody.py`, `conflict_*.py` (8 modules), `prototypes/panchang/{astronomy,guarded,recurrence,projection,reference_policy,investigation,postgres_contract}.py` | Pinned. E1 to E3 depending on component. |
| Release SQL | `database/personal/0001..0033`, `database/experimental/stage1/migration/e0034_00..09`, `database/experimental/unified/e0035_00..09` (the last two are called "experimental" by path but are pinned release migrations; promotion is owner-gated) | See [DATABASE.md](DATABASE.md). |
| Release host tooling | `ops/daily-compose.yaml`, `ops/daily-bounded.yaml`, `ops/daily-custody.yaml`, `scripts/daily-*.sh/py/ps1`, `scripts/rehearse-release-migration.py`, `scripts/regenerate-release-manifest.py` and others listed in the manifest | Pinned. |
| Prototype / legacy | `telegram-gateway/` (python-telegram-bot polling gateway that forwards chat to n8n and Ollama), `m2a/`, `database/migrations/` (synthetic `dincharya_app_test` chain, `database/migrate.py`), `database/personal_beta/`, `database/daily_review/`, `database/attended/`, `staging/laptop/`, `workflows/`, root `compose.yaml` (postgres:17 plus mutable-tag n8n), `prototypes/conflict_override_stage1/` | Not the release. Some are imported by tests only. |
| Research / evidence | `prototypes/panchang/*` modules not in the closure (month research, validation, feasibility), `tests/integration/*`, `tests/experimental_*` | Verification tooling. |

Some modules in `dincharya/` (for example `beta_dispatch.py`, `beta_storage.py`, `reconciliation.py`, `private_acceptance.py`, `lunar_runtime.py`, `lunar_http.py`, `attended_review.py`) are older acceptance or attended-candidate code. Whether each is in the closure follows from the import graph only; use `scripts/regenerate-release-manifest.py --check` rather than this table when it matters.

## 3. Components

| Component | Responsibility | Code |
| --- | --- | --- |
| Launcher and supervision | Host script verifies commit, checksums, approval, mount ownership and modes, then starts only pre-provisioned containers; `daily_launcher.provision` verifies custody (journal, independent tip, receipt vault) before the runtime starts. Supervision is per-session and manual: `restart: "no"`, no service registration, STOP file. | `scripts/daily-host.sh`, `scripts/daily-login.ps1`, `dincharya/daily_launcher.py`, `ops/` |
| Runtime loop | `run()` opens two DB sessions (gateway, worker), takes ownership locks, checks the release gate, then loops: gate check, roll-forward (hourly), deliver due reminders, send conflict notices, poll one Telegram update, dispatch, acknowledge cursor. | `dincharya/daily_live.py: run` |
| Telegram transport | Direct `httpx` client to the Bot API (no SDK in the release). Allowed methods only: `getMe`, `getUpdates`, `sendMessage`, `editMessageText`, `answerCallbackQuery`. Every outbound call passes the database release gate first. | `daily_live.py: DailyTelegram`, `attended_operator.py: telegram_transport` |
| Dispatcher and authentication | Update shape, sender, private chat, age and profile filters, then HMAC-signed envelope round trip through the relay and verification inside `Review.handle`. | `daily_live.py: dispatch`, `daily_review.py: Review.handle` |
| Parsers | Deterministic only: exact commands, bounded phrases, local intent, lunar natural language, historical and Panchang questions. Parsing never authorizes writes. | `local_intent.py`, `feedback_intent.py`, `lunar_natural.py`, `recurring_intent.py`, `historical_intent.py`, `daily_queries.py` |
| Model fallback | At most one typed inference per unresolved message, only if `DINCHARYA_MODEL_MODE=live` and not `CI`; otherwise no provider is built. Output is a closed `Intent` that is converted to an ordinary request. | `intent_model.py`, `intent_cloud.py`, `model_mode.py`, `daily_live.py: Interpretation` |
| Calendar and Panchang engine | Delhi-only astronomy (DE440s kernel, pinned wheel overlay in a child interpreter), sunrise guard, qualified forecast windows, annual anniversary lookup. | `prototypes/panchang/`, `historical_panchang.py`, `personal_history.py`, `attended_astronomy.py`, `lunar_algorithm.py`, `lunar_qualification.py` |
| Scheduling and recurrence | Previews call SQL drafts (`beta.ui_draft_v2`, lunar drafts); occurrences and reminder slots are projected in PostgreSQL (`beta.project`, `beta.roll_forward`). | `daily_review.py`, `recurring.py`, `lunar_development.py`, `database/personal/0001, 0011, 0012, 0015` |
| Conflict override | Civil preview discloses clashes; a conflicting series gets an owner-approved override offer with paged disclosure; withheld lunar occurrences get approve/skip/dismiss; pause/resume bound to rule revision. Attached only if the full unified SQL interface exists. | `daily_live.py: configure_conflict_router`, `conflict_*.py`, `e0034`, `e0035` |
| Reminder delivery | Worker session claims one slot, sends through the same gated transport, records the result. Journal-bound variant reserves the send in the journal first and stores receipt evidence in a separate vault. | `personal_service.py: deliver_due`, `journal_runtime.py: RuntimeCustody.worker`, `journal_delivery*.py` |
| Preferences | Immutable versioned snapshot (language, convention, intercalation, repeat policy, default duration, reminder offsets); changes are proposals the owner approves. | `preferences.py`, `preference_review.py`, `0013_preferences.sql` |
| Authority journal | Append-only authenticated local history with independent trusted head, segmented storage and replay index; the database refuses scoped authority mutations without a matching attested intent. | `authority_journal.py`, `segmented_journal.py`, `journal_operations.py`, `0019` onward |
| PostgreSQL | One database `dincharya_personal_candidate`, schema `beta`, SECURITY DEFINER functions as the only application interface, separate login roles. | [DATABASE.md](DATABASE.md) |
| Relay | n8n container that echoes the signed envelope to `http://dincharya-lunar:8080/lunar` on the operator. It adds no decisions. | `ops/daily-compose.yaml`, `attended_operator.py: signed_route` |

## 4. Runtime topology on the laptop

| Layer | Detail |
| --- | --- |
| Host | Windows laptop; WSL2 Ubuntu; Docker Desktop with a pinned Linux daemon ID checked by scripts. Time zone semantics are `Asia/Kolkata`. |
| Start | `scripts/daily-login.ps1` waits for Docker, then runs `scripts/daily-host.sh <commit> <env-file>` inside WSL. Registration of that task is a separate owner action (`ops/personal-release-proposal.json` has `login_start.registered: false`). |
| Containers | `db` (PostgreSQL 17, volume `dincharya_personal_pg17`), `relay` (n8n, volume `dincharya_personal_n8n` or `_m2` with custody), `operator` (read-only root, all capabilities dropped, `no-new-privileges`, source mounted read-only). `bounded` mode swaps the database volume for tmpfs. |
| Mounts for operator | `/run/daily` (approval and keys, read-only, mode 0700 owner), and with custody `/run/daily-custody`, `/run/daily-journal`, `/run/daily-tip`, `/run/daily-receipts`, all separate directories. |
| Networks | `private` is internal (db, relay, operator); `uplink` carries Telegram traffic and is attached to the operator only. |
| Single-laptop constraint | One host serves development, native acceptance and the release; native test runs are serialized and require exact owner authorization (see [TESTING.md](TESTING.md#4-isolated-native-testing)). |

## 5. Process flows

### 5.1 Release startup

```mermaid
sequenceDiagram
  participant H as daily-host.sh
  participant D as Docker
  participant O as operator (daily_live.main)
  participant L as daily_launcher.provision
  participant P as PostgreSQL
  H->>H: verify commit, clean tree, checksums, env file mode, approval revision, host id
  H->>D: start db and relay only (pre-provisioned images, no ports)
  H->>D: run operator --authorized-root --custody-root --custody-sha256
  O->>L: provision(custody)
  L->>L: check launch.json digest, approval digest, expiry, no STOP, separate roots, distinct keys, no PG* env
  L->>L: open segmented journal against independent tip
  O->>O: Approval.read (revision, host, profile, window), verify pinned deps, wheel, kernel
  O->>P: connect personal_gateway and personal_worker, beta.acquire()
  O->>P: journal_live_gate(start), recording_ready()
  O->>O: getMe must match approved bot; build review, attach conflict router if complete
  loop until STOP, window end or gate returns -1
    O->>P: gate check, roll_forward hourly, deliver due, notices
    O->>O: poll one update, dispatch, gate ack
  end
```

### 5.2 Message to confirmed schedule to reminder

```mermaid
sequenceDiagram
  participant U as Owner
  participant T as Telegram
  participant O as operator
  participant R as relay (n8n)
  participant P as PostgreSQL
  participant J as journal and receipts
  U->>T: "Schedule X on DATE at TIME"
  O->>T: getUpdates (limit 1)
  O->>O: dispatch: shape, sender, private chat, age <= 60 s, profile filter
  O->>R: signed envelope; relay echoes it back
  O->>O: Review.handle verifies HMAC, nonce == update_id, recipient, bot
  O->>O: parse (local intent, optional single model call)
  O->>P: ui_agenda_v2 (clash lookup), ui_draft_v2 (preview, ticket)
  O->>T: sendMessage preview with Confirm / Cancel (gate first)
  U->>T: tap Confirm
  O->>O: callback checked: sender, chat, message from bot, data confirm/UUID
  O->>J: journal intent (approval_consumption) via attestor
  O->>P: journal_decide, projects occurrences and slots, ui_finish
  O->>T: editMessageText result and reminders summary (ui_decision_reminders)
  Note over O,P: later, worker session
  O->>P: recording_claim() or journal delivery reserve
  O->>T: sendMessage reminder (gate op "reminder")
  O->>P: finish(slot, token, sent | uncertain, chat, message)
```

An "uncertain" outcome is never retried automatically; it needs inspection (`beta.inspect_uncertain`, `beta.reconcile`, operator only).

### 5.3 Lunar proposal to approval

```mermaid
sequenceDiagram
  participant U as Owner
  participant O as LiveReview
  participant A as Astronomy child process
  participant P as PostgreSQL
  U->>O: "Schedule yoga every Krishna Dashami at 7 AM"
  O->>O: lunar_natural.parse; ask for missing fields (pending state, 15 min)
  O->>P: ui_matching_lunar_profiles (exactly one qualified profile or refuse)
  O->>P: ui_draft_generic_lunar / ui_draft_lunar_pair
  P-->>O: proposal, ticket, first date, coverage end, withheld count
  O->>U: preview with calendar basis (ui_lunar_preview_source), Confirm / Cancel
  U->>O: Confirm
  O->>P: journal_decide (approval_consumption) then projection of eligible occurrences
  Note over O,P: clashes: e0034 offer_override / e0035 occurrence offers, owner approves, skips or dismisses
```

Lunar dates come from a published, journal-authorized profile (`beta.lunar_profile`, grants in `0016/0018/0028`); outside a published window the request is withheld, not guessed. Unqualified or non-Delhi requests fail closed.

## 6. Reconciliation with the old `docs/ARCHITECTURE.md`

The old file is a chronological log from the n8n era. Stale items at the base commit:

| Old statement | Current fact |
| --- | --- |
| Python gateway polls Telegram and forwards text to n8n; n8n does chat orchestration, LLM calls, reminders | Release polls Telegram itself (`DailyTelegram`); n8n only echoes a signed envelope. `telegram-gateway/` is a prototype. |
| Application database `dincharya_app`; tables `schedule_events`, `recurrence_rules`, ... | Release database is `dincharya_personal_candidate`, schema `beta`. The four legacy tables are the private pre-M2 capture. |
| Compose defines only postgres and n8n; n8n is a mutable `latest` tag | Release compose is `ops/daily-compose.yaml` with digest-pinned images, `pull_policy: never`. Root `compose.yaml` is legacy. |
| Ollama / Qwen2.5 3B is the live LLM | Release default is no model; `intent_model.py` supports a pinned local Ollama profile or budgeted cloud, both only when `DINCHARYA_MODEL_MODE=live`. |
| No Panchang engine adopted | Delhi astronomy engine, guarded calendar and qualified forecast windows are implemented (see [docs/M2_CALENDAR_ALGORITHM_POLICY.md](../M2_CALENDAR_ALGORITHM_POLICY.md)). |
| Migrations 0001 to 0009 in `database/migrations` | Those are the synthetic chain; release SQL is `database/personal` 0001..0033 plus e0034 and e0035. |
| "Outstanding risks": least-privilege roles, supervision, reminder reliability | Roles, journal, receipts and a gate exist (E3); supervision is manual by design; live reliability unverified (E5 not reached). |

## Open inconsistencies

1. `docs/daily-release.sha256` header entries still list `database/personal/0001..0010` plus later entries; the file is a cumulative pin list, not a single scope. `docs/M2_CURRENT_STATUS.md` says it was "not regenerated"; later commits (`b7bc839` and earlier) regenerated it. Treat M2_CURRENT_STATUS as stale on this point.
2. `database/experimental/stage1/migration/README.md` still says "NOT EXECUTED" while native attempt 3 executed e0034 and e0035 (E3).
3. Which `dincharya/*.py` modules are in the closure was derived by reading imports, not by running the manifest tool.
4. DPAPI: the coordinator's brief names it, but no tracked source references it; see [SECURITY_AND_AUTHORITY.md](SECURITY_AND_AUTHORITY.md).
5. `docs/AGENT_CONTEXT.md`, `docs/HANDOFF.md` and the old architecture still describe the n8n-centred design.
