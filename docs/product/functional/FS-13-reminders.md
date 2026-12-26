# FS-13 Reminders and reminder preferences

Purpose: specify how reminder offsets are chosen, saved and defaulted, how a due reminder is claimed, sent through Telegram and acknowledged, and what happens when a reminder is missed or its outcome is uncertain.

Sources: `database/personal/0001_civil.sql` (slots, `claim`, `finish`), `0004_recording_budget.sql`, `0013_preferences.sql`, `0021_synthetic_journal_delivery.sql`, `0033_one_off_confirmation_reminders.sql`; `docs/M2_PREFERENCES_CONTRACT.md`, `docs/M2_PREFERENCES_ACCEPTANCE.md`, `docs/M2_COMPLETION_READINESS.md`, `docs/M2_REMAINING_GATES.md`, `docs/M2_CURRENT_STATUS.md`, `docs/REM01_CONFIRMATION.md`, `docs/SUPERVISED_DAILY.md`; code `dincharya/reminders.py`, `reminder_adapters.py`, `preferences.py`, `preference_review.py`, `recurring_intent.py`, `personal_service.py`, `journal_delivery.py`, `daily_live.py`.

Highest evidence level: **E3 Synthetic native** for offsets, defaults, silent rules, confirmation reporting and fake-transport delivery (native attempt 3 `8cdd161` for REM-01, REM-04, REM-05, REM-07 and PREF-01/03/06/07, `docs/M2_COMPLETION_READINESS.md`; fake-transport delivery and restart recovery in `docs/M2_REMAINING_GATES.md` P1/2E). **Actual delivery to the owner's real Telegram chat is NOT accepted at the base commit**: REM-08 and OPS-01 are class M (operational) and `docs/M2_CURRENT_STATUS.md` says "NOT verified; needs operational evidence". Highest level for real delivery: E2/E3 with simulated or recorded transport only.

Related: scheduling rules are [FS-04](FS-04-schedule-management.md); duplicates are [FS-14](FS-14-duplicate-prevention.md); the runtime loop is [FS-20](FS-20-runtime-lifecycle.md); preview/confirm is [FS-16](FS-16-owner-approval.md).

Register mapping: REM-01 to REM-07 (R; REM-06 D), REM-08 (M, operational), PREF-01, PREF-03, PREF-06, PREF-07 (R), PREF-02, PREF-04, PREF-05 (D), OPS-01 (M), OPS-02 (M, see FS-14), NLP-05 (D for Hindi/Hinglish scheduling text).

## FS-13.1 Offsets, silent rules and defaults

| Field | Content |
| --- | --- |
| Requirement identifier | FS-13.1 |
| Purpose | Let the owner choose when reminders fire relative to an activity, including none, and have saved defaults applied predictably. |
| Supported commands and natural-language inputs | In a scheduling request: `; at start`, `; 15 minutes before`, `; 1 hour before; at start`, `; none` / `no reminder` (silent). Wording accepted: at the start, on time, when it starts, in advance, ahead, early; Hindi and Hinglish unit words (`m`, `h`, `d`, `g`). `/settings` shows preferences; `/settings set reminder_offsets <list>`; `unset` removes an override; `none` is an explicit empty list. `after` and unbounded wording are rejected. |
| Preconditions | Authenticated owner. For defaults, an approved preference revision bound to the proposal. |
| Business rules | Offsets are minutes before the start, 0 to 10080 (7 days); `at start` is 0; at most nine distinct values; duplicates rejected ("Each reminder time can be given only once"); canonical order ascending (`dincharya/recurring_intent.py: notification`). Precedence: explicit request, then approved preference, then safe default (none), else clarify. An absent setting is unset; an explicit `none` overrides a saved default and means no reminders. Settings changes never rewrite existing rules. Preferences are immutable revisions with a head per authority epoch (`beta.preference_revision`, `beta.preference_head`); a change is previewed and approved by the owner. Only Delhi and Asia/Kolkata are admitted locations. |
| Step-by-step process flow | 1. Parse offsets (`notification`). 2. `apply_civil_preferences` merges snapshot defaults (`dincharya/daily_live.py`). 3. Preview reserved with the bound preference revision (`bind_preferences`). 4. On approval, SQL writes one `beta.slot` per occurrence per offset (`UNIQUE(occurrence, minutes)`, due = start minus offset). 5. For a confirmed one-off, `beta.ui_decision_reminders` reports each offset as `saved`, `elapsed` or `beyond_horizon` (migration 0033, REM-01). |
| Relevant state transitions | Slot: `pending`, `sending`, `sent`, `uncertain`, `cancelled`, `dead`. Preference: revision n to n+1. |
| Approval requirements | Rule creation and preference change are owner-confirmed ([FS-16](FS-16-owner-approval.md)). |
| Expected outcomes | Each clear occurrence carries the requested set (native: daily 401 x [0, 15]; weekly 57 x [60]); silent rule persists with empty slot sets; saved default of 30 minutes applied and explicit `none` wins (native attempt 3). |
| Error handling | Out-of-range, unbounded or duplicate offsets raise `Clarify` with a specific message (REM-02 fixed). One-off offset failures collapse to a generic reason (accepted debt). |
| Edge cases | Offsets that fall in the past at confirmation are reported `elapsed`; occurrences beyond the 400-day horizon report `beyond_horizon`. Lunar rules: offsets default from approved preferences within existing coverage. |
| Database impact | `beta.slot`, `beta.proposal.offsets`, `beta.preference_*`, `beta.proposal_preference` (0013), `ui_decision_reminders` (0033). `lunar_private.valid_offsets` in the legacy synthetic route (0..10080, at most 9). |
| Implementation paths | `dincharya/recurring_intent.py`, `dincharya/preferences.py` (`resolve`, `PreferenceSnapshot`, `FIELDS`, `ENUMS`, `DEFAULTS`), `dincharya/preference_review.py`, `dincharya/daily_live.py`. |
| Associated automated tests | `tests/test_preferences.py` (10), `tests/test_preferences_settings_surface.py`, `tests/test_rem01_confirmation.py`, `tests/test_m2_feedback_regressions.py`, `tests/test_help_surface.py`, `tests/test_recurring.py`; native `tests/preference_acceptance.sql`, `preference_concurrent.sql`, `preference_verify.sql`. |
| Manual acceptance examples | "Schedule <title> on <date> at <time>; 15 minutes before; at start" then confirm: expect two offsets listed. Repeat with `; none`: expect "silent". Set default `30` then omit offsets: expect 30. |
| Known limitations | Natural preference language (PREF-02), guided onboarding (PREF-04), explanations (PREF-05) and conversational reminder modification (REM-06) are deferred. Hinglish keeps Settings, Confirm and Reject labels in English. |
| Evidence level | E3. |

## FS-13.2 Delivery, relay and acknowledgement

| Field | Content |
| --- | --- |
| Requirement identifier | FS-13.2 |
| Purpose | Send each due reminder once to the owner's private chat and record a verified receipt. |
| Supported commands and natural-language inputs | None; the runtime delivers. `/status` shows "Reminders due", "Delivery uncertain", "Replies need review". `/today`, `/tomorrow`, `/upcoming` list activities. |
| Preconditions | Authorized daily runtime ([FS-20](FS-20-runtime-lifecycle.md)), worker role owns the release, bot identity verified (`getMe`), STOP absent, release window open. |
| Business rules | One slot is claimed at a time (`beta.recording_claim` for the daily runtime; `beta.claim` generic) with a 2-minute lease. If any slot is `sending`, no new claim. A definite rejection (`not_accepted`) returns the slot to `pending` with exponential backoff 30 s x 2^(attempts-1), and after 5 attempts becomes `dead`. A send without a verified `message_id` in the owner's private chat becomes `uncertain` and fences the worker ("Delivery fenced for inspection"); it is never retried automatically. Text sent is `<title> · <date, time> IST`. The outbound transport allows only `sendMessage`/`editMessageText` to the owner chat. In the journaled runtime the claim is journal-first: a `reminder` intent, transport reservation, send, `reminder_outcome` (`dincharya/journal_delivery.py: JournalDelivery.run_once`). |
| Step-by-step process flow | Loop in `dincharya/daily_live.py: run`: gate `check`, `roll_forward` (at most hourly), `deliver()`, notice, poll. `deliver` is `recovery.worker(...)` (journal-bound) or `deliver_due` (`dincharya/personal_service.py`). The relay named in the runtime is the signed route used to forward each review message to the n8n review workflow (`signed_route`); it does not carry reminders. Reminders go from the worker directly to Telegram. |
| Relevant state transitions | `pending` to `sending` to `sent`, `uncertain` or back to `pending`/`dead`; lease expiry turns `sending` into `uncertain`. |
| Approval requirements | None per delivery; authority is the finite owner-approved daily window and exact release digest. |
| Expected outcomes | One Telegram message per slot and a stored `(chat, message)` pair. |
| Error handling | `reminders.process_batch` raises `DeliveryUncertain` rather than resend; database failure after a send is surfaced as reconciliation-required. Operator reconciliation is a separate reviewed path (`dincharya/reconciliation.py`, `docs/M2_RECONCILIATION_RESULTS.md`). |
| Edge cases | Missed reminders: pending slots more than the authority lookback (5 minutes in the cutover release; the schema allows up to 6 hours) overdue are set `cancelled` at the next claim and are not sent late. After an outage, the owner is not told retroactively. Slots disabled by pause or cancel are `cancelled`. |
| Database impact | `beta.slot`, `beta.attempt` (immutable log), `beta.receipt_evidence`, `beta.reconcile_permit`, `beta.resolution` (0001); `beta.journal_delivery*` (0021). Legacy `public.reminder_deliveries` for the managed legacy route. |
| Implementation paths | `dincharya/reminders.py` (`process_batch`), `dincharya/reminder_adapters.py` (`PostgresReminders`, `TelegramReminders`), `dincharya/personal_service.py` (`deliver_due`), `dincharya/journal_delivery.py`, `dincharya/journal_delivery_pg.py`, `dincharya/daily_live.py` (`DailyTelegram.reminder`). |
| Associated automated tests | `tests/test_reminder_worker.py` (12), `test_reminder_adapters.py` (12), `test_reminder_gateway_preflight.py`, `test_receipt_safety.py`, `test_journal_delivery.py`, `test_reconciliation.py`, `test_daily_live_release.py`, `test_synthetic_e2e.py`; native `tests/native_daily_relay.py`, `tests/journal_delivery_pg.sql`, `tests/run_supervised_daily.sh`. |
| Manual acceptance examples | Attended only (not yet done): in a finite window, schedule a one-off 10 minutes ahead with `at start`; expect exactly one message at the due time; confirm one `sent` slot with a message id. Fault: stop the network mid-send and expect `uncertain` with no resend. |
| Known limitations | No automatic retry of uncertain outcomes; no late send of missed reminders; one claim per loop tick; delivery stops when STOP, window expiry or any gate refusal occurs. |
| Evidence level | E3 with fake or recorded transport (`docs/SUPERVISED_DAILY.md`, `docs/DAILY_RELEASE.md`: a missed reminder outside the five-minute fixture window, six durable attempts, quarantine). E5 not reached. |

## Verification classes

| Class | What exists |
| --- | --- |
| Mocked | `tests/test_reminder_worker.py`, `test_reminder_adapters.py` with fake repository and transport. |
| Deterministic | Preferences resolver, offset grammar, journal delivery state machine. |
| Synthetic native | Native preference acceptance, REM-01 confirmation (run 4 7/7), restart/outage and receipt suites on disposable PG17 with fake transport. |
| Actual-data rehearsal | None for delivery. |
| Live acceptance | None. REM-08 and OPS-01 remain operational gates (`docs/M2_OPERATIONAL_RELEASE.md` step 9). |

## Open inconsistencies

1. Lookback: schema allows 0 to 6 hours (`0001_civil.sql`), but migrations 0030 and 0031 require exactly 5 minutes for the cutover release; the readiness docs describe a "five-minute fixture window". The effective value on the personal database was not inspected.
2. `docs/M2_REMAINING_GATES.md` marks P1/2E duplicate suppression "accepted in isolated acceptance" while readiness and status mark REM-08 and OPS-01/02 as outstanding operational items; these are different scopes (isolated versus live), not a conflict, but readers often conflate them.
3. WSL2 reminder acceptance (`docs/WSL2_REMINDER_ACCEPTANCE_RESULTS.md`, 13 Nov 2026) is BLOCKED and historical; it must not be read as evidence.
