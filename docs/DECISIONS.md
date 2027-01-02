# Development decisions

<a id="d42"></a>
## D42 — The phone reaches the laptop through Tailscale (2 January 2027)

The owner chose Tailscale (free personal plan) with `tailscale serve` in front of the service on `127.0.0.1:8787`. It works at home and away, and opens no port.
Accepted: a free account at an outside company, which the owner opens; the laptop's neutral name in the public list of certificates. There is no other VPN on the phone.
Funnel, the public access of Tailscale, is never used. The way over ADB stays for development. Comparison: `docs/engineering/m12/CONNECT.md` on `development/m12-connect-01`.

<a id="d41"></a>
## D41 — M11 accepted; M12 makes Android the daily interface (2 January 2027)

The owner installed M11 `509531fd9a1d` (database step e0049, with R1) and accepts it: 9 of 9 checks. M1 to M11 are accepted.
One limit was seen in use: the app goes offline after a few minutes. The cause is measured: wireless debugging reconnects without the app's route. M12 replaces that route.

- Android becomes the main interface. Telegram stays as an optional second channel and is not needed to create schedules or change settings.
- Order: a private connection without ADB, changes from the app with preview and confirmation, reminders on the phone without doubles. Plan: `docs/engineering/m12/PLAN.md` on `development/m12-integration-01`.
- The owner decides on live installation, accounts and external services, network changes, money, and larger changes of scope. Everything else is decided in development, with invented data.
- ChatGPT reviews design and screenshots through GitHub.

<a id="d40"></a>
## D40 — M10 accepted; M11 Android foundation started (1 January 2027)

The owner installed M10 `12ed12ce06b9` and accepts it. M1 to M10 are accepted.
M11 is developed without single approvals; the owner decides on product questions, licences, the phone and the live installation.

- Android is built on Windows from the command line and tested on the owner's phone. No Android Studio and no emulator are required.
- Bottom bar: Today, Calendar, Assistant, Areas, Settings. Schedules belong to Calendar. The Assistant uses the existing deterministic reading of sentences; a language model stays deferred (D32).
- Bill amounts are visible, with a switch to hide them. Light and dark stay.
- M11 reads only. Its interface and screens must take confirmed changes later without being rebuilt.
- Draft #75 becomes its own small release R1.

<a id="d39"></a>
## D39 — M8 and M9 accepted (1 January 2027)

The owner installed the M8 corrective release `dbb797597c4b` and M9 `b106130f3860`. All personal checks of both passed. M1 to M9 are accepted.
The installed release is M9 at database step e0044. Its evidence is closed. M10 is next; M11 waits for the acceptance of M10.

<a id="d38"></a>
## D38 — Android first after M10 (1 January 2027)

The owner approves the [Android-first roadmap](engineering/ANDROID-FIRST-ROADMAP.md) and the wider scope of the five personal parts. Android becomes the main interface;
Telegram stays as the second channel and the fallback. This replaces the Telegram-only preference and the order of the later milestones in D34, not earlier evidence.
M8 to M10 are finished first, without more scope. M11 starts only after M10 is personally accepted. D26 (one user) and D32 (no language model) stay.

<a id="d37"></a>
## D37 — Claude is the only provider; M7 accepted, M8 held (1 January 2027)

Codex is not used until further notice. Claude agents do the parallel work and the independent review.
Routine development, tests, branches, draft pull requests and documents need no approval. The owner decides on product questions,
live installation, changes of personal data, outside accounts and paid services.

M7 is accepted: all seven personal checks passed. M8 is installed at `dfbf65a`; the migration kept 5,632 rows in 87 tables, and backup, restore and cutover passed.
Its acceptance is held by two defects, corrected by [M8 corrective release 1](engineering/CLAUDE-TAKEOVER.md). M9 is installed after M8 is accepted.
The local language model and the Google Drive connection stay deferred.

<a id="d36"></a>
## D36 — Acceptance through M6 and next personal release (31 December 2026)

The owner accepts M1 through M6. Preserve M3 and M4 under D35 and the earlier maintenance and restore evidence.
All seven M5 checks passed. The owner installed M6 at `95a539772795` after a populated migration rehearsal preserved the full inventory.
Backup, restore, migration and cutover passed. The later report closes all six M6 checks, including physical laptop sleep,
late reminders, commands while offline and internet outage recovery. Personal participation is complete through M6.

Use the [attended guide](engineering/PERSONAL-UPGRADES.md) starting at M7, followed by M8 and M9 in order.
Keep the three qualified candidates and native evidence pinned. Continue independent development in drafts.
Google Drive connection and transfers and local inference stay deferred.

<a id="d35"></a>
## D35 — Owner acceptance of M3 and M4 and release order

The owner reported PASS for the guided and one-message Sanskrit goals and for an ordinary request in their own words, and confirmed all prior maintenance, restore and functional checks. M3 and M4 are accepted. Reopen only for a new defect.

Proceed in order with [M5, M6 and M7](engineering/PERSONAL-UPGRADES.md). Keep each pinned migration, rehearsal, backup, restore, rollback and personal check.
The owner runs each personal upgrade. Engineering qualification of M8 and M9 can proceed independently. Local inference stays deferred.

## D34 — Personal roadmap answers (29 December 2026)

The owner accepted all seven [recommendations](PERSONAL_ROADMAP.md) in the Codex continuation request. They cover continued operation after an uncertain send,
a single missed list, encrypted off-device copies and paper recovery, M6 through M9 in order, bills first, Done and immediate records with Undo, and the
M5 daily companion including one maintenance failure notice under STOP. M8 and M9 engineering can proceed before personal acceptance of earlier releases.

Google Drive implementation is authorized. Connecting the account and transferring personal backups each require explicit authorization.
The owner retains personal installation, migration, restoration, live operation and merging to main. M3 and M4 personal results are recorded [together](engineering/PERSONAL-UPGRADES.md).

## D33 — A personal roadmap replaces the commercial one (28 December 2026)

- The owner asked for a roadmap for personal use instead of the outdated commercial sequence: [personal roadmap](PERSONAL_ROADMAP.md). Its order and its
  open questions are proposals until the owner answers them.
- Claude and Codex both work on it; significant changes are reviewed by the other provider.
- Milestone 3 is accepted in operation. It closes when the owner confirms the two original goal messages.

## D32 — No language model in M4; M3 corrective release approved; order of the next steps (27 December 2026)

- **Language-model inference is deferred** until the owner has a machine with more memory or a better graphics card, or decides to use cloud inference.
  None of the four local models was accurate enough ([evaluation](engineering/M4-MODEL-EVALUATION.md)). M4 is deterministic, and inference stays off.
- **Kept for that day:** the typed provider boundary (`scripts/ollama_provider.py` and the interpretation interface), `scripts/model-eval.py`,
  `scripts/model-accuracy.py`, `scripts/model-worker-delay.py`, the results, and the independent sets `tests/corpus/adhyayan-eval.json`,
  `adhyayan-eval-2.json` and `unseen.json`. The second set and the unseen sentences stay held out. No more work on small models now.
- **M3 corrective release `ad4bb3f`** is approved for installation by the owner.
- **M4 release `89e603b`** follows after M3 is accepted, with backup, trial migration, snapshot, rollback and restore check as rehearsed.
- The lost expiry warning in one rare moment is accepted for personal use (BL-33).
- No further comprehensive review or repeated full test run unless source changes or a new functional defect is found.
- Heavy tests do not run while the owner upgrades the personal system.

## D31 — Milestone 4 decisions; release 759800b approved (27 December 2026)

- The owner approves installing M3 release `759800b`, with its source re-adoption record.
- All seven M4 questions are approved as recommended ([specification, section 8](M4_INTELLIGENCE_SPEC.md)).
- **The hybrid design stays.** The deterministic parser comes first and is measured on the 400 sentences. Then a local model is evaluated for two uses:
  the sentences that are still not understood, and Adhyayan's explanations and assessments. No cloud or paid model.
- Approved features: a warning 14 days before a lunar schedule's dates run out, cancelling a paused schedule, and automatic continuation of a lunar
  schedule across adjacent qualified calendar periods.
- After M3 personal acceptance, the M2 approval locks on the parser are removed from `dincharya/recurring_intent.py`, `dincharya/beta_preview.py` and
  `tests/test_beta_cycle1.py`. Ordinary regression tests and review still apply to them.
- M4 may be prepared now. Its main packages start, without further approval, when M3 personal acceptance has passed. Merging and installing stay
  owner decisions. Claude and its subagents do the work until 3 January; Codex reviews only critical integration and database changes.

## D30 — 35-day approvals, weekly restore check, date corrections (27 December 2026)

- The owner approved approvals of 35 days. `e0038_02` lets the database accept exactly 7 or 35 days; releases and renewals now ask for 35.
- Checking backups no longer depends on renewing: the background operation backs up every night and proves once a week that a backup restores.
  A renewal still makes and checks its own backup, because the journaled cutover is bound to one.
- The owner approved the date corrections of PR #59. `docs/m2-release-readoption.json` binds the new `recurring_intent.py`; the other 71 reviewed
  files are unchanged. The record takes effect when the owner approves the release that contains it.

## D29 — Learning data stays outside the authority journal (26 December 2026)

Engineering decision, made on the owner's instruction to resolve this difference from the M3 specification without extra complexity.

- **Journaled, unchanged:** everything that can cause a reminder or change what the assistant may do. A study plan and every change to it is an ordinary
  calendar approval, and learning settings are an ordinary settings change. Both already go through the journal.
- **Not journaled:** goals, topics, references, reports, quiz answers and revision dates. They can never send anything.
- **Why nothing is lost:** the journal does not restore rows. It proves which approvals happened, so an old backup cannot repeat a send or revive an old
  approval. After a restore, learning data returns to the backup, as calendar rows do, and older previews no longer work.
- **What protects learning data instead:** a preview and one confirmation, a check that nothing changed since the preview, reports that cannot be edited
  or deleted, and the nightly encrypted backup. Release sessions compare every learning row between the database and its restored backup.

## D28 — Milestone 2 accepted; Milestone 3 assigned (26 December 2026)

- The owner formally accepts Milestone 2 at release `902282c` with the recommendations in [M2 exit](engineering/M2-EXIT.md). OD-22 is satisfied.
- Accepted limitations: maintenance has not run at 03:30 (OPS-03) and the signed approval's expiry has not been observed (OPS-06). Record both when
  regular operation shows them. The remaining seven-day observation is waived (OPS-07, OD-19).
- BL-10 keeps ordinary yearly rules for festival-named fixed dates. BL-11 keeps failed sends on hold for inspection, with no resend.
- M3 Adhyayan is assigned on a separate branch with synthetic data and the existing test tools. Defaults A-1 to A-6 are approved. For A-2 the revision
  intervals and score thresholds are settings, with the approved values as defaults.
- D26 continues to apply. Merging to `main`, installing a release and starting regular operation remain separate owner actions.

## D27 — PAN-07 evidence and lunar publication scope (26 December 2026)

- The owner accepts the QEMU TCG method and the passing result at `87f7a985089f81f8f8590f54114e41d0b99561b7` as the OD-23
  option B evidence for PAN-07. [Record](engineering/FINAL-05.md).
- Nested-KVM future-date testing is retired. Use `scripts/adhika-future-date.py` for future-date regression.
- Further real lunar calendar publication is deferred to a separately approved release step. It is not an M2 exit
  condition, provided accepted scheduling behaviour is not compromised.
  [Scope and check](engineering/FINAL-05.md#lunar-publication-deferral).

## D26 — Standing owner decision: personal-use engineering policy (19 December 2026)

Dincharya AI is a strictly personal, single-user application; the owner is and
will remain its sole user. This decision supersedes stricter requirements in
older sections wherever they conflict. Historical records stay as written.

- Prioritize functional correctness, reliability, simplicity, maintainability,
  development speed and subscription cost over enterprise-grade security. Do not
  apply SaaS, multi-tenant, zero-trust or adversarial standards without a
  specific practical requirement.
- Prefer the simplest working implementation. Avoid unnecessary security layers,
  cryptographic evidence chains, dependency inventories, executable/config
  hashing, custom process and storage attestation, repeated approval layers and
  repeated comprehensive reviews. Minor hardening concerns never block
  functional work.
- Trust ordinary Claude and Codex engineering. Use normal Git history, focused
  tests and independent review. Prefer practical Docker, VM and temporary
  database isolation for tests.
- Test credentials: dedicated, revocable test identities in ordinary secure
  storage; terminating and disposing of the credential-bearing environment plus
  reasonable cleanup is sufficient. No adversarial proof of removal.
- Retain normal TLS verification, ordinary credential protection, backup and
  restore, safeguards against accidental destructive operations and personal
  data loss, subscription-only inference with no unexpected paid usage.
- Production deployment, destructive personal-data operations, secret
  disclosure and paid API use still need explicit owner approval.

## D25 — Combined personal beta and future WhatsApp design (owner, 22 November 2026)

The owner explicitly approved combining former Stage A (attended usability)
and Stage B (operational reliability) into the **Integrated Personal Beta**
development milestone. Preparation and testing can be coordinated, but there
are **two independently approved acceptance gates**: an attended, finite
Telegram session followed by separately authorized unattended operation.
Monitoring, owner alerts, off-device encrypted backups, restore verification
and host fencing are mandatory for the unattended gate, not waived by
consolidation. This does not change D01's requirement to complete Milestone 2
before other orchestrators.

**Telegram remains the only active interface.** Prepare a future WhatsApp
adapter contract as non-executable design only, with one shared authorization,
schedule, notification and receipt model. Do not implement or activate
WhatsApp, register a business number, install dependencies or use unofficial
WhatsApp Web automation. Eligibility for general-purpose personal AI under
Meta's evolving Business Platform policies is unverified and must be reassessed
before any future adapter implementation; no claim of permission is recorded.

This decision is permission for ordinary development planning and documentation,
not for private/source promotion, Docker lifecycle changes, personal credentials,
live messages, paid APIs, automatic startup, production access, India VPS, or
merge to `main`. Reference: [Integrated Personal Beta plan](INTEGRATED_PERSONAL_BETA.md).


These decisions record reviewed source/evidence and constraints. They do not
provide fresh approval to access private inputs or operate services. See
[architecture](ARCHITECTURE.md), [roadmap](ROADMAP.md) and [policy](DEVELOPMENT_POLICY.md).

## D01 — Finish Milestone 2 before expanding domains

Owner reconfirmed 2026-11-13: complete ALL Milestone 2, including source adoption,
Gregorian recurrence, reminders, Hindu Panchang scheduling and operational
acceptance before Adhyayan, Arogya, Atma-Chintan, Vittiya or other orchestrators.
Production access and deployment still require separate approval. See
[MILESTONE2_PLAN.md](MILESTONE2_PLAN.md). Offline preparatory work can
continue autonomously; new feature scope and operational gates remain explicit.

## D02 — Separate private preparation from Git adoption

Accepted. Raw backups, SQL records, workflow bodies, identities, personal data,
credential mappings and source evidence remain outside Git. Preparation requires
explicit input paths and restrictive permissions, never recursive backup discovery
or automatic promotion. Scanners are heuristic; human review remains necessary.
Private files are not encrypted merely because their modes are 700/600. Temporary
reports are not durable backups. Integrity hashes are unsigned and not authentication.

## D03 — Preserve originals; compare JSON structurally

Accepted. SQL and Code bodies must be byte-preserved; do not regex-rewrite functions,
triggers or JS. For comparisons only, JSON object-key ordering is ignored because
jsonb snapshots can reorder keys. Arrays, scalar types, strings/Code and parameter
values remain significant. A serialization-order mismatch is not a workflow change.
The corrected comparison is covered by regression tests; originals remain separate.

## D04 — Keep current, publication reference and historical body distinct

Accepted. Resolve exact version references against authorized history records;
never select a latest-looking event or substitute editor content as a published
body. Preserve identifiers privately. Versionless events are retained without
inventing IDs. All four current node/connection bodies match same-version history.
The located published body differs by a node position, with matching parameters,
Code and connections. This does not prove runtime equivalence or executing version.
Historical settings/staticData are absent from the reviewed history layout and
are not filled from current configuration. Only the approved three tables were
extracted; credential/execution-table access is excluded.

## D05 — Scheduler fields are native, significant state

Accepted for the exact reviewed image: n8n 2.47.3, packaged n8n-nodes-base 2.47.2.
recurrenceRules stores last-run gating values; recurrenceRuleSignatures tracks
interval type/size changes for stale-state re-arming. Both are native class B,
not application-specific schedule records. Source hashes/line evidence are private.

Preserve every original value. Do not simulate the engine's reset/trim behavior
in preparation. Scheduled setup can re-arm state; manual triggers bypass filtering.
The emitted scheduled-time dedup key is separate from these arrays and from
application reminder idempotency. Import APIs, restart loading, persistence flushing
and historical compatibility still need integration evidence. Unknown owners,
keys, values/shapes or versions remain unapproved; generic snapshot inventory is C.
See [native-state review](native-scheduler-state.md) for source-scope details.

## D06 — Do not equate static review with executable safety

Accepted. Seven Code v2 bodies were inspected without execution. The computed-member
indicator resolved to returned array literals; it was not a credential/eval operation.
That finding does not clear all Code. Code acceptance/conversion remains a separate
review decision. Native-state recognition also does not grant a reset/import policy.
Two current structural candidates pass; the other two are retained losslessly
without bypassing these gates. None is certified n8n-importable or runtime-tested.

## D07 — Isolate integration by construction

Accepted configuration design; execution approval pending. Use only the standalone
2C Compose file, explicit test project, internal network and test databases. No
ports, production mounts, .env inheritance, Docker socket, real bot or Code workflow.
Images must be verified local IDs; no pulls or mutable-tag fallback. Generate new
test credentials in the process session. Bind only individual synthetic fixture
files read-only. Mocks make no outbound calls and retain no payloads.

Runtime data is tmpfs and will be lost on teardown or PostgreSQL restart. Test
n8n-only restarts with PostgreSQL alive to investigate persistence. Approval for
startup does not implicitly approve imports/activation; request a clear combined
scope or stop at a narrower granted boundary. Do not merge test and production
Compose. Runtime compatibility, bootstrap and health are not established offline.

## D08 — Keep application and n8n migrations separate

Accepted strategy, not an installed runner. Historical m2a SQL is not the live
baseline. Adopt an immutable reviewed application baseline for empty test/dev
DBs, then versioned/checksummed migrations with target checks and locking. Existing
production must not replay baseline/seeds. n8n manages its own metadata migrations.
No production ledger, migration, restore or schema adoption was performed here.

## D09 — Preserve working-tree work and task-specific holds

Accepted. Git HEAD 62e96e6 records 2A. Later source/config/docs may be uncommitted
or untracked; inspect status before work, do not clean/reset them. General policy
permits safe local development-branch commits under the current owner instruction.
Historical holds do not override later explicit scoped approvals; private source
promotion, production access, deployments and merges remain gated. Do not bypass sandbox read-only Git/Docker metadata
by escalation, permission changes or relocating .git. No remotes/push/deployment
without explicit approval. Keep this distinction visible in new-session handoff.

## D10 — Managed series require v2 mutations

Owner approved 2026-11-13. Reject legacy update/remove submissions and approvals
when the target recurrence rule has `managed_by=m2d`; require a fresh managed v2
proposal and explicit approval. Check current ownership at decision time under
the same transaction advisory lock as v2 decisions, including requests created
before conversion and stale event-only snapshots. Force does not bypass policy.
Neither version tags nor noncanonical approval strings authorize the legacy
decision entry point to mutate managed state.
Unauthorized decisions must retain the generic authorization response. Return
only the sanitized compatibility reason to an authorized pending requester.

Blocked approval leaves the request pending and all managed state untouched;
the owner can explicitly reject/discard it. Genuine legacy events retain their
existing update/remove behavior. New v2 proposals, approvals, snapshots and
occurrence/series edits retain their checks. Migration 0003 preserves original
legacy bodies verbatim inside guarded blocks, retaining their signatures,
ownership, ACLs, invoker security and configuration; no public bypass alias or
privilege elevation is introduced. A request trigger also guards direct legacy
envelope submission. No historical migration or baseline bytes are rewritten.

## D11 — Lease-checked receipts and read-only reconciliation groundwork

Implemented under the owner's receipt-persistence instruction, 2026-11-13.
Store nullable Telegram chat/message pairs with sent acknowledgement in one
lease-checked transaction. Preserve unknown historical IDs as NULL and the
original four-argument API for old workers. New transport receipts require the
configured destination and a usable positive message ID; acknowledgement failure
never causes a transport replay. Require migration 0004 before gateway ticks.

Inspection is a bounded read-only transaction returning metadata, receipt
presence and a UTC-normalized row-state digest; the digest is not authorization
or proof of non-delivery. [Audited resolution design](RECONCILIATION_DESIGN.md)
was proposed at D11. D12 supersedes only the isolated synthetic resolution hold.
Production resolution and any resend still require separate owner approval; a
resend must be a separate explicit authorization, not a status reset.


## D12 — Synthetic audited confirmed-delivered reconciliation

Owner approved implementation, enablement and testing only in isolated synthetic
PostgreSQL, with invented positive evidence and no Telegram I/O. Implement a
separate operator API using authenticated SESSION_USER name/OID, no request actor
ID, an independently pinned destination, immutable verified evidence and an
approved expiring permit bound to the exact action/observation/reason/operator.
Explicit request confirmation is also mandatory. Default-disable the synthetic
gate and hard-refuse non-test migration/API targets; do not provision production.

Use the common advisory transaction lock, configuration/row locks and fresh UTC
observation versions; recheck permit expiry after a blocking row lock. Persist
only the permitted sent/receipt transition and append-only audit atomically.
Exact action replay reports the prior fact without another write; modified replay
and conflicting receipt/action/delivery identities reject. Preserve attempt,
payload and lease/claim history. Separate NOLOGIN executor and caller roles so
ordinary workers cannot reconcile or edit evidence/audit/permits. Existing worker
leases/acknowledgement and migrations 0001–0004 remain unchanged.

The trusted fixture administrator attests evidence and provisions permits; tests
prove consistency and permissions, not real Telegram receipt authenticity or
protection from a privileged administrator. Real evidence authority/provisioning,
production authentication/roles/TLS and operational enablement need separate
review and authorization. No resend/reset implementation or production gateway
resolution command is authorized. See [design](RECONCILIATION_DESIGN.md) and
[evidence](M2_RECONCILIATION_RESULTS.md). All Milestone 2 including Panchang remains
required before other orchestrators.


## D13 — Panchang Phase 1 design only; implementation decisions pending

Owner authorized Milestone 2F public research, requirements and design on the
existing branch. [M2F_PANCHANG_DESIGN.md](M2F_PANCHANG_DESIGN.md) is a proposal,
not engine/schema adoption or permission to change n8n. Delhi/Asia-Kolkata and
preferred Purnimanta/configurable Amanta are stated requirements. Keep personal
lunar recurrence and festival-specific observance distinct; do not infer every
festival date from a tithi match.

Pending owner decisions: Skyfield/local DE440s recommendation versus licensed
Swiss alternative; exact sunrise/location/ayanamsa; skipped/repeated/Adhika/Kshaya
policies; ritual authority/tradition; stable Hindu identity and multiple advance
notification storage. The one-event/date ledger constraint requires explicit
additive compatibility review, not a hidden reinterpretation. No policy or
architecture proposal in this document is accepted by default.

Stop for approval before implementation. No package/engine, migration, n8n change,
private-file/manifest access, Telegram operation, production capture/adoption,
deployment or merge is authorized. 2B stays blocked; no replacement manifest.
All Milestone 2 including Panchang and operational acceptance precedes other
orchestrators. Production reconciliation and resend/reset remain disabled.


## D14 — Isolated astronomy feasibility; neutral religious profile

Owner authorizes only a standalone offline Skyfield + pinned local DE440s
prototype, not final adoption. Delhi/Asia-Kolkata, Purnimanta default and explicit
Amanta remain; sunrise model/exact Lahiri are hypotheses. Validate intervals,
sunrise classification, physical month boundaries and public reference times;
mark unvalidated month/exception rules unsupported and never guess annual dates.

The owner profile is religiously neutral, superseding D13's pending first-profile
choice. Future supported festivals display named Smarta and Vaishnava dates in
one consolidated reminder when different, with shared dates deduplicated. No
owner sampradaya is assigned. Research the specifically named ISKCON/Gaudiya GCal
11 reference alongside Smarta; do not implement festival rules at this checkpoint.

Preserve cautious exceptional-tithi handling, n8n/PostgreSQL authorization/stable
identity and delivery safeguards. Stop after feasibility; no migrations, persistent
scheduling/reminder integration, private backup/2B search, live Telegram, production,
deployment or merge. See [results](M2F_FEASIBILITY_RESULTS.md) for failed accuracy
gates and unsupported areas. Storage/ritual profiles still need later review.

## D15 — Evidence-bounded lunar-month and annual-preview research

Owner authorizes further isolated multi-year Amanta/Purnimanta research and
experimental anniversary previews only for validated cases, not engine adoption
or general annual scheduling. Keep research APIs separate. Selected Purnimanta
conversion including 2023 Adhika is implemented as a labelled candidate; direct
reference labels and calendar-context inference must remain distinguishable.
An explicit rule/year allowlist bounds previews; unknown or discrepant cases
reject, skipped dates stay withheld, ordinary/Adhika is explicit and no Kshaya
behavior is guessed. Chaitra Shukla anchor year is only a research token, not an
approved regional-era/identity/storage design. See results for evidence limits.
The 60-second accuracy gate is unchanged; old timing failures still block adoption.
Preserve D14 neutral profile, future consolidated named observance design and
all existing architecture/authorization safeguards. Stop at validation checkpoint;
no persistent integration, migration, n8n/Telegram/production/private access,
2B search, festival implementation, deployment or main merge follows.

## D16 — General offline personal lunar recurrence research

Owner authorizes arbitrary-rule annual/monthly research previews beyond D15's
attested example allowlist, not scheduling adoption. Add reusable versioned calendar
identities, canonical ordinary/Adhika backing anchors, explicit instant/sunrise
birth interpretation and repeated-date policy. Skipped/uncertain/Kshaya/unsupported
month cases withhold dates; no automatic fallback. Preserve pinned model and old
60-second timing diagnostics; separately document selected calendar-date acceptance
and its incomplete adoption status. A conservative 300-second date guard and bounded,
profile-scoped caches are research implementation choices, not approved physical
error bounds, persisted schema or final calendar policy. Neutral user profile and
future consolidated named Smarta/Vaishnava observances remain. See preview design.
Stop after offline checkpoint; no DB/n8n/Telegram/production/private access,
backup/2B search, festival implementation, deployment or main merge authorized.

## D17 — All-name reference coverage and provenance-independent research identity

Owner requests completion of selected12-month coverage, explicit direct/inferred
references, logical identity independent of calculation profile and a proposed
calendar-date gate. Research v2 implements separate fixed-cycle logical keys,
provenance and date policy. Profile changes do not create identities automatically;
changed dates are withheld, changed keys/duplicates/legacy mappings require review.
Fixed cycle-count constants are a proposed identity contract, not a phase model.
All12 names are research-enabled after selected evidence; Kshaya/ambiguous cases
remain unsupported. Actual preview300s guard corrected without changing pinned
model or60s diagnostics. Final direct-reference/exception/date/engine approval
and persisted v1 mapping/per-series identity adoption remain owner-gated. No DB
migration, stored reconciliation, production/private access, n8n/Telegram/festival
integration, deployment or merge. See M2F_MONTH_COVERAGE.md for exact limits.

## D18 — Bounded pre-integration assessment, no implicit integration approval

Owner accepts the all-month/v2 checkpoint as offline research and requests a
finite readiness/personal-policy assessment. Pure preview comparison is restricted
to research payloads; application approval/delivery state rejects, changed date or
interpretation/repetition policy requires review even when a calendar key matches.
A calendar key is not an event/series identity or delivery authorization. Existing
astronomy/date evidence is retained without an open-ended timing investigation.
See M2F_PREINTEGRATION_ASSESSMENT.md for classifications and limitations. The
recommended in-memory synthetic contract adapter requires explicit approval and
is NOT implemented. No DB/n8n/Telegram/production/private access, migration,
resend, festival, deployment or merge follows. AGENTS already covers boundaries.

## D19 — Isolated in-memory recurrence integration authorized

Owner authorizes a synthetic offline proposal/approval/ledger adapter for birthday
and wedding series, not real storage, delivery or deployment. Immutable series ID
scopes the existing lunar key; each occurrence/rule snapshot needs explicit owner
approval. Recalculations cannot replace materialized entries or sent/uncertain
history. Opaque in-process owner capability is test authority, not production auth.
The adapter reuses preview validation and DeliveryReceipt and does not implement
SQL conflicts/leases/retries. See M2F_MEMORY_CONTRACT.md for divergences and tests.
Stop after offline checkpoint. PostgreSQL design/execution/migration, n8n/Telegram,
production/private access, deployment and merging remain unapproved.

## D20 — Lunar PostgreSQL design authorized; adoption pending

Owner authorizes repository-only mapping/auth/transaction review and a finite
synthetic acceptance plan, not database execution or implementation. See
[M2F_POSTGRESQL_DESIGN](M2F_POSTGRESQL_DESIGN.md). Recommended one-off projections,
seven metadata tables, trusted session principals, atomic approval, conservative
never-attempted replacement and cancellation tombstones are proposals requiring
approval. The first-test one-at-event reminder limit requires explicit approval
and does not reduce full Milestone2 advance-reminder requirements. No engine
adoption, migrations, private source access, workflow/delivery or deployment.

## D21 — Synthetic lunar PostgreSQL implementation authorized, execution gated

The owner supersedes D20's implementation gate: implement persistence, trusted
owner authorization, atomic approvals, reviewed replacement/cancel, immutable
history and T00–T26 harness autonomously, completing offline checks first. Stop
before PostgreSQL connections or container execution. Branch is
`development/m2f-postgres-integration`; database/production access is not inferred.

Use native Gregorian once projections and the existing worker/ledger. Six tables
are sufficient: combine approved revisions and action audit into one append-only
snapshot log; pending requests remain in schedule_change_requests. Trust separate
login OID/name principals, not caller IDs; all APIs are synthetic-only and disabled
without fixture provisioned principals/profiles. Conservative never-attempted
replacement, immutable key/projection IDs, no restore/resend, and bounded atomic
series cancellation implement the reviewed design. Profile descriptors are
immutable SHA-256-bound JSONB. Existing migration bytes stay unchanged.

One at-event reminder is this isolated acceptance seam; advance/multiple slots
remain required for full Milestone2. Changes to projected identity interpretation
require a future explicit mapping policy and currently reject. No production ACL
rollout, engine adoption, workflow/Telegram activation, deployment or main merge.
See [results and exact pending execution](M2F_POSTGRESQL_RESULTS.md).

## D22 — Isolated lunar PostgreSQL acceptance authorized and completed

Owner explicitly authorizes only the documented disposable PostgreSQL/Docker
lunar acceptance and demonstrated defect fixes, retaining daemon/schema pins,
isolation, SCRAM and cleanup/service-invariance checks. This supersedes D21's
execution gate only for this synthetic cycle. All T00–T26 passed with additive
0007 (calculation command binding) and0008 (fixed search path on the reviewed
baseline recurrence-sync invoker trigger; body preserved). Earlier migration
bytes remain immutable. No authorization/history checks were weakened.

See M2F_POSTGRESQL_RESULTS.md for failure evidence, complete passing cycle and
remaining limits. No production access, live Telegram/n8n tests, astronomical
adoption, deployment, main merge or other orchestrator is authorized.

## D23 — Synthetic end-to-end journey using existing components

Owner requests a real isolated synthetic reminder journey, including n8n/worker
restart, simulated delivery, receipt/history/duplicate and failure checks, while
keeping astronomy/live delivery disabled. Use the existing standalone synthetic
stack/project and native webhook/HTTP nodes; reuse SyntheticLunarPostgres,
PostgresReminders, process_batch and the existing SQL state machine. No second
scheduler or delivery worker. Test-only bridge/cursor instrumentation is not a
production gateway, authentication boundary or database driver adoption.

A demonstrated Compose initdb loopback-trust failure requires explicit host SCRAM
and local-socket trust settings. Update the reviewed test configuration digest;
preserve no-host-port/internal-network/pinned-image isolation and all assertions.
E01–E05 now pass with actual process/n8n restarts and teardown/service invariance.
See M2F_SYNTHETIC_E2E_RESULTS.md. No live Telegram permission, production, merge,
engine adoption or other orchestrator is authorized by this checkpoint.

## D24 — Complete fixture-only Telegram application integration

Owner authorizes consolidated implementation and isolated testing using the real
gateway SDK, psycopg, n8n and existing approval/reminder worker; Telegram delivery
is simulated, not enabled live. Replace test cursor/body-ID trust with trusted
SDK owner checks, signed bounded commands, role-pinned database sessions and
server-signed immutable review bindings. Reuse existing SQL/worker/transport; no
second scheduler. Separate rule/occurrence approval remains mandatory.

Add owner-only status/identity reads in0009; preserve older migration bytes and
all delivery history. Test-only opaque socket relays may bridge the existing
no-port isolated stack, but application code contains no Docker/psql driver shim.
G01–G04 and73 offline checks pass. The independently gated one-reminder live
launcher/runbook does not itself grant approval; owner must explicitly authorize
the dedicated test bot/private chat, enter hidden local credentials and approve
both stages in Telegram. No production, astronomical scheduling, deployment,
merge or other orchestrator follows. See M2G_TELEGRAM_RESULTS.md.
