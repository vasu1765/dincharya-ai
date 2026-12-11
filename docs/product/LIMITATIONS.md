# Limitations, defects and outstanding requirements

Purpose: what the system does not do, what is known to be wrong, what still needs operational proof, and what is deferred or future. Read this before relying on any feature.

Sources: implementation at base `b7bc8394036b60a03441ea30d2e8b8239851a824`; [M2_COMPLETION_READINESS.md](../M2_COMPLETION_READINESS.md); [M2_OPERATIONAL_RELEASE.md](../M2_OPERATIONAL_RELEASE.md); [M2_ATTENDED_RELEASE.md](../M2_ATTENDED_RELEASE.md); [M2_OWNER_EXIT_DECISIONS.md](../M2_OWNER_EXIT_DECISIONS.md); [M2_CALENDAR_ALGORITHM_POLICY.md](../M2_CALENDAR_ALGORITHM_POLICY.md); [M2_PANCHANG_FORECAST_REFRESH.md](../M2_PANCHANG_FORECAST_REFRESH.md); [SUPERVISED_DAILY.md](../SUPERVISED_DAILY.md); [DAILY_RELEASE.md](../DAILY_RELEASE.md). Register: [M2_FEEDBACK_REGISTER.md](../governance/M2_FEEDBACK_REGISTER.md); debt: [TECHNICAL_DEBT.md](../governance/TECHNICAL_DEBT.md); terms: [GLOSSARY.md](GLOSSARY.md).

Current status: the release is live in mock mode with partial live evidence; first attended maintenance reported passed. Final acceptance pending. See [operational evidence](../governance/M2_OPERATIONAL_EVIDENCE.md). The tables preserve historical context where explicitly labeled.

## 1. Current limitations

| Area | Limitation | Verified against |
| --- | --- | --- |
| Automatic daily maintenance | Not operating. The 03:30 maintenance is unverified in live operation (OPS-03, class M); only a test-clock rehearsal exists, which the register says is not actual daily observation. Read-only monitoring distinguishes maintenance and stale scrub (`dincharya/checkpoint_pg.py`: status "maintenance" vs "available") but nothing schedules the maintenance itself in the repository. | Code read: `checkpoint_pg.py`; no scheduler (cron, systemd or Task Scheduler) found in `scripts/` |
| Backup and checkpoint scheduling | Backups are attended and manual. `scripts/daily-backup.sh`, `scripts/daily-restore.sh` and the planner exist; the attended checklist says the backup planner "performs no deletion" and that "all later automatic scheduling, deletion, off-device transfer and custody changes" must be qualified separately. Retention rule: seven daily and four weekly restore-verified points. A daily IST checkpoint time and stop/drain cadence still has to be agreed by the owner. | [M2_ATTENDED_RELEASE.md](../M2_ATTENDED_RELEASE.md) step 7; `dincharya/daily_checkpoint.py`; [OPS003_LOCAL_CHECKPOINTS.md](../OPS003_LOCAL_CHECKPOINTS.md) |
| Journal scrub | A host-side full journal integrity scrub exists (`scrub` subcommand of `scripts/rehearse-release-migration.py`, `a950e38`) and `custody` reports scrub age (`SCRUB_MAX_AGE_NS`). It is manual; the checklist requires scheduling it within 24 hours while parked. First attended real-data scrub reported passed; automatic scheduling remains unavailable. | `scripts/rehearse-release-migration.py`; [M2_ATTENDED_RELEASE.md](../M2_ATTENDED_RELEASE.md) |
| Persistent unattended operation | Not provisioned. Daily transport at the supervised baseline is recorded-only; "a persistent volume, off-device destination and live daily transport are not provisioned"; activation is a finite owner-attended window (`approval.json`, `launch.json`), launched by `scripts/daily-host.sh`. The owner removes STOP. Unattended operation is a separately approved gate (decision D25 in [DECISIONS.md](../DECISIONS.md)). | [SUPERVISED_DAILY.md](../SUPERVISED_DAILY.md); [DAILY_RELEASE.md](../DAILY_RELEASE.md); [M2_ATTENDED_RELEASE.md](../M2_ATTENDED_RELEASE.md) |
| Reboot recovery | Earlier closed-lid and reboot evidence is preserved from the laptop stages ([LAPTOP_STAGE2_RESULTS.md](../LAPTOP_STAGE2_RESULTS.md)); there is no autostart at host boot. Startup is interactive-login only after Docker Desktop and WSL readiness; the owner decides AC lid/no-sleep and reboot/login behaviour. After loss of power or health, inspect aggregate health and quarantine before a controlled restart. Ambiguous sends retain quarantine across restart. | [SUPERVISED_DAILY.md](../SUPERVISED_DAILY.md); [DAILY_RELEASE.md](../DAILY_RELEASE.md) |
| Mock versus real model | The application and CI run without a model network transport. `dincharya/model_mode.py: network_enabled()` is true only when `CI` is unset and `DINCHARYA_MODEL_MODE=live`; otherwise `require_network()` raises. Intent recognition is deterministic and local; real cloud model qualification is deferred (M4). Cloud intent code (`dincharya/intent_cloud.py`) is verified with mocks/benchmark cases only (E1). | Code: `model_mode.py`; [M2_REMAINING_GATES.md](../M2_REMAINING_GATES.md) ("zero paid or automatic model requests") |
| Natural-language recognition | Deterministic and bounded. English phrasing within tested patterns; Hindi and Hinglish only in settings and buttons (scheduling text is English); the bot's own printed syntax is regression-tested, but conversational phrasing, retaining answered fields and natural preference changes are deferred (DW-NLP-01: NLP-01, 02, 07, PREF-02). A heuristic parser candidate (PR #35) was parked and not integrated. Lunar answer guard rejects any `or` and declined words (`stop`, `off`, `skip`) in titles (debt). | `dincharya/local_intent.py`, `feedback_intent.py`, `lunar_natural.py`; [M2_COMPLETION_READINESS.md](../M2_COMPLETION_READINESS.md) |
| Panchang: Delhi-only profile | Admission accepts only location `delhi`, timezone `Asia/Kolkata`, profile `drik-delhi-pac-corroboration-v1`. Other locations are unsupported until expanded evidence. | `dincharya/preferences.py` (`DELHI_PROFILE`, `locations`, `timezones`) |
| Panchang: withheld dates | A date is scheduled only when its sunrise margin is at least 300 s (guard; 90 s display diagnostic). For 16 March to 31 December 2027: 592 rows, 544 selected, 48 withheld (28 skipped, 16 repeated, 4 guarded); smallest selected margin 500 s. Example: 15 August 2027 (Shukla Trayodashi) is `repeated` and withheld. An empty or unsupported forecast cannot schedule. | [M2_PANCHANG_FORECAST_REFRESH.md](../M2_PANCHANG_FORECAST_REFRESH.md); `docs/evidence/forecast-2027/` |
| Panchang: Kshaya | Unsupported Kshaya cases are deferred by the owner; ambiguous calculations are fenced and withheld, never substituted. | [M2_OWNER_EXIT_DECISIONS.md](../M2_OWNER_EXIT_DECISIONS.md); [M2_REMAINING_GATES.md](../M2_REMAINING_GATES.md) |
| Panchang: festival observance | No festival or religious-observance scheduling. `dincharya/daily_observance.py` provides a read-only comparison for Janmashtami for 2025 and 2026 only (`/observance janmashtami <year>`). Ordinary Smarta and ISKCON Ekadashi predicates are review-only. Owner-deferred: Mahadvadashi, Parana/Hari Vasara and other festival automation. No ordinary-Tithi substitution for a requested observance. | `dincharya/daily_observance.py`; [FEST003_OBSERVANCE_REVIEW.md](../FEST003_OBSERVANCE_REVIEW.md); [M2_OWNER_EXIT_DECISIONS.md](../M2_OWNER_EXIT_DECISIONS.md) |
| Forecast publication and renewal | The 2027 Delhi forecast (16 March to 31 December 2027) is prepared; final CP6 publication receipt not reconciled (PAN-10, class I). Real publication needs exact per-profile scientific and owner approval, a journal-backed grant, then publication of 60 rules via `scripts/publish-lunar-inventory.py`. Automatic forecast refresh/renewal is not in M2: coverage ends 31 December 2027 and each later window needs a new owner-approved cycle. | [M2_OPERATIONAL_RELEASE.md](../M2_OPERATIONAL_RELEASE.md) stage 6; readiness record |
| Publication recovery | No automated recovery for a pending publication without a database marker or an unpublished grant near or past expiry (would need authorization version 2). Publication stops fail-closed and needs owner-reviewed recovery. | [TECHNICAL_DEBT.md](../governance/TECHNICAL_DEBT.md) TD-08 |
| Reminder delivery and missed reminders | Delivery, receipt and duplicate prevention are proven only with fake transport (REM-08, OPS-01, OPS-02 are class M). Ambiguous delivery is quarantined and never retried. Missed reminders are not sent late. The database cancels pending slots whose due time is older than the activation's `lookback` window (`database/personal/0001_civil.sql`, also 0011 and 0017), and the planned-cutover and key-replacement migrations require `lookback = 5 minutes` (`0030_planned_cutover.sql`, `0031_pre_activation_key_replacement.sql`). After downtime longer than five minutes, missed reminders are cancelled rather than delivered, and no notice is sent. Max nine distinct offsets; explicit silent choice. Reminder modification is not conversational (REM-06, deferred). | [SUPERVISED_DAILY.md](../SUPERVISED_DAILY.md); [M2_RECEIPTS_ADVERSARIAL_RESULTS.md](../M2_RECEIPTS_ADVERSARIAL_RESULTS.md) |
| Conflict override | e0034/e0035 are installed by the 21-file release migration; router attachment reported successful. Live owner journey per path is not done. | [M2_UNIFIED_ACCEPTANCE.md](../M2_UNIFIED_ACCEPTANCE.md) |

## 2. Known defects

| Defect | State |
| --- | --- |
| Duplicate `/held` prompt after redelivery | Accepted as technical debt (TD-01) |
| One-off offset failures show a generic reason | Accepted (TD-02) |
| Civil replacement preview may list the rule being replaced as a clash | Accepted advisory (TD-05) |
| Lunar answer guard rejects `or` and declined words in titles | Accepted (TD-03, TD-04) |
| Replay of a used callback returns "Already confirmed" rather than a rejection; stale callbacks are denied silently | Fail-closed, acknowledged (TD-14) |

Fixed defects (history, not open): duplicate-offset message (`796d8b3`), trailing-period hint, lunar no-safe-occurrence approvable preview and replacement bypass, three-digit duration cap (`5488efe`), stale lunar clarification intercepting civil requests (`1956bc5`, `59448db`). Details: [M2_CURRENT_STATUS.md](../M2_CURRENT_STATUS.md). Later offline UAT identified misleading date, recurrence and duration previews; PR #45 is a narrowed, unaccepted correction. See operational evidence. The original register left Hindi/Hinglish and invalid time/duration concerns "to reproduce rather than assert"; see NLP-04, NLP-05 and SCH-03 in the register.

## 3. Outstanding operational acceptance requirements

Historical pre-release checklist below; current outcomes and remaining gates are reconciled in [operational evidence](../governance/M2_OPERATIONAL_EVIDENCE.md). Sequence from [M2_COMPLETION_READINESS.md](../M2_COMPLETION_READINESS.md) and [M2_OPERATIONAL_RELEASE.md](../M2_OPERATIONAL_RELEASE.md):

| Requirement | IDs | State |
| --- | --- | --- |
| Phase A: restored schema-0032 rehearsal (A0 dry run, A1 capture, A2 plans, A3 rehearsal, A4 legacy rollback verification) | n/a | Reported passed (E4) |
| Recovery custody and signing: single-owner restore verification, signed rollback payload, journal key, witnessed tip, receipt vault | n/a | Pending |
| Relay promotion (inactive render `a8eaa133...00da`) and host qualification (AC, lid/sleep, storage, backup client, roles, monitoring); `scripts/m2-personal-preflight.sh` on the exact revision | n/a | Pending |
| Personal migration 0033, `e0034_00..09`, `e0035_00..09` | n/a | Reported applied; router attaches |
| 2027 forecast publication | PAN-04, 07, 10, SCH-07, PAN-09 | Pending |
| Finite activation window and removal of STOP by the owner | OPS-06 | Activated; expiry observation pending |
| Live Telegram: delivery, receipt, duplicate prevention; one owner journey per conflict-override path | REM-08, OPS-01, OPS-02 | Pending |
| Seven-day observation: 03:30 maintenance, backup continuity, availability and recovery, expiry, record | OPS-03 to OPS-07 | Pending |

## 4. Deferred enhancements (class D, 18 items)

NLP-01, 02, 04, 05, 07; PAN-08; SCH-02, 09; REM-06; PREF-02, 04, 05; UX-03, 04, 06, 07, 08, 09. See register for each. Owner deferrals outside M2: religious observance automation, Mahadvadashi, Parana/Hari Vasara, Kshaya. SQL defence-in-depth eligibility re-check (TD-07) is deferred hardening.

## 5. Future milestone requirements

Controlling sequence: [COMMERCIAL_MVP_ROADMAP.md](../COMMERCIAL_MVP_ROADMAP.md); product view: [ROADMAP.md](ROADMAP.md) (written by the coordinator). Summary from the owner roadmap: M3 Adhyayan (learning); M4 intelligence (real model qualification, multilingual intent, paid-call approval); M5 trust and configurability (multi-tenant isolation, consent, retention); M6 closed-beta commercial MVP; M7-M10 optional domains and expansion. Multi-user rollout and public launch are not authorized. M3 needs a separate assignment after M2 exit.

## Open inconsistencies

1. Missed-reminder window: resolved by the coordinator. The five-minute lookback is enforced in SQL (see above), not in `dincharya/reminders.py`.
2. "Automatic daily maintenance": sources describe 03:30 maintenance as an attended/observed requirement (OPS-03), while the repository has no scheduler artefact; whether maintenance is meant to be automated by the host or run by the operator is not stated.
3. `docs/ROADMAP.md` sequencing (API-efficient milestones) conflicts with `COMMERCIAL_MVP_ROADMAP.md`; the latter governs per source precedence.
4. Two readings of "reboot recovery": historical laptop-stage evidence exists, but the current production host's reboot behaviour is an owner decision not yet recorded.
