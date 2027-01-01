# Android-first personal roadmap — owner-approved direction (1 January 2027)

## Decision and sequencing

The owner approves the revised functional scope of the five personal orchestrators and the Android-first direction discussed on 1 January 2027. Complete the current M8–M10 work and personal acceptance first. Android implementation is parked until that closeout; this document is planning only. Preserve the existing M10 identifier for the integration/reliability work underway. The future milestones below start at M11 to avoid a collision with that work. This is a planning numbering convention, not a claim that M10 has passed.

This decision supersedes the Telegram-only interface preference and the future sequencing portions of [the personal roadmap](../PERSONAL_ROADMAP.md), not historical decisions or evidence. Keep Android as the primary future interface and Telegram as a secondary conversational/reminder channel and fallback. Retain the single-user, personal, non-commercial scope (D26). No multi-user service, subscriptions, public distribution, passive surveillance, or paid services by default. Keep local/cloud language inference deferred (D32) until hardware and an explicit model decision warrant it.

Current release and acceptance authority stays with the owner. Reconcile the exact M8–M10 release pins, open work, and evidence with the current Claude handoff before starting M11. This planning amendment does not grant personal database access, live bot changes, device installation, cloud access, new spending, or production merges.

## Architecture

- Native Android with Kotlin, Jetpack Compose and a custom Material 3 theme; direct signed APK distribution for the owner, not a Play Store release.
- Reuse the existing Python application, PostgreSQL 17, calendar/Panchang calculation, recurrence engine, confirmation workflows, reminder ledger, migration and recovery tooling. Introduce a thin FastAPI service and extract channel-neutral application operations where necessary. Telegram and Android should invoke the same domain services; do not implement a second scheduler or duplicate business rules.
- One authoritative server database. Room/SQLite is an Android cache and staged offline-action store, not a second authoritative database. Initially read-only cached views; introduce offline writes and conflict handling in stages. Requests carry stable identity/idempotency keys; confirmations bind to the exact proposed change. Reconcile Android and Telegram delivery so they cannot create duplicate logical reminders or completion records.
- Initially retain the Windows/WSL2 backend; private connectivity (e.g. Tailscale, subject to owner setup) rather than public database/API ports. Later VPS migration is optional, not a requirement. Use simple single-owner authentication, secure device storage and an optional app lock/biometrics. Backups and data integrity remain necessary; avoid enterprise identity/infrastructure.
- Device notifications, widgets, offline reminders and health-data integration are staged. WorkManager is suitable for deferrable sync, not a guarantee of exact reminder timing. Design time-critical notifications with Android scheduling/permission constraints and a shared delivery policy; test Doze, reboot, no connectivity, timezone and duplicate suppression before claiming reliable native reminders. Preserve Telegram fallback until Android is proven.
- Private journal can be local to the phone, with an explicit owner decision on encrypted export/backup and cross-device synchronisation. Never send diary text to Telegram or to a model by default. No passive health tracking: any future Health Connect integration must be opt-in and owner-selected, with device/record compatibility verified.

## Revised milestone sequence

| Milestone | Scope and acceptance outcome |
| --- | --- |
| M8–M10 (existing) | Finish existing Vittiya, Atma-Chintan and integration/reliability assignments. Resolve observed Telegram non-response and cross-domain routing. Retain prior acceptance and release evidence; record remaining limits honestly. No Android implementation during this cycle. |
| M11 Android foundation | API contracts and shared services; Android project, theme, navigation, single-owner access, dashboard, simple read-only offline cache. A repeatable build, disposable backend and on-device APK smoke test. |
| M12 Dincharya Android | Day/week/month calendar, Panchang and lunar recurrence, schedule creation/edit/pause/cancel, conflict preview/confirm, reliable notifications with shared delivery state. |
| M13 Arogya 2.0 | Owner-defined workout/yoga routines and steps, sets/reps/weights, running distance/duration/pace, meal notes and optional nutrient estimates from known data, weight/measurements, water and sleep logs, weekly/monthly trends. No diagnosis or treatment; no arbitrary health advice. |
| M14 Adhyayan 2.0 | Multiple study sessions with atomic confirmation, owner-written learning cards, revision, interactive quizzes/assessments, topic/goal progress and study reports. |
| M15 Vittiya 2.0 | Independent bills and due dates, expected amounts, partial payments, notes, expense/income ledger, reports and optional budgets. Restore original invoice objective: one issuer, multiple recipients, GST and non-GST fields, recurring/one-off draft invoices, owner approval before finalisation or sending, PDFs and payment tracking. No bank, UPI, automatic payment, autonomous sending or investment advice. Tax/legal correctness needs appropriate validation before use. |
| M16 Atma-Chintan 2.0 | Owner-defined questions, private journal, sankalpas, weekly intentions and check-ins, goals and self-assessment. Cross-module review reuses explicitly recorded activities; absence of a record is not failure. Nonjudgmental, no scoring of feelings. |
| M17 Integrated personal companion | Consolidated morning/evening/weekly/monthly views, widgets, tested offline sync and notification policy. Optional consent-based Health Connect/watch integration only if compatible. |
| M18 Language intelligence | Evaluate local versus cloud model/voice assistance only after hardware and owner decision. Existing deterministic flows stay usable without a model. No paid calls by default. |

This sequence is approved direction; later detailed work packages and acceptance criteria should follow actual use. Do not start every future milestone in parallel or replace existing release pins. Prioritize shared reliability and data preservation over new functionality.

## Unfinished requirements and where they go

M10 finishes: question cards, routine steps, `/yesterday`, the list of checked festivals, help in Hindi and Hinglish, the report of backup space.
Everything else that was asked for and is not built is placed here. The order within a milestone follows real use. Package numbers are from [PERSONAL-PACKAGES](PERSONAL-PACKAGES.md).

| Open requirement | Milestone |
| --- | --- |
| The bot still hears the owner after a quiet week (draft #75, package 25) | Own small release after M10, before Android work on messages |
| Clean-up of old backups, only after the owner approves it (23) | Any time; the owner decides |
| 2028 lunar dates, to be published by 2 November 2027 (22) | Fixed date, separate from the milestones |
| One reminder on both channels never counts twice | M11 and M12 |
| Things without a date, with Done (G1) | M12 |
| "Pause until Monday" (G2) | M12 |
| Reminders a month ahead (G3) | M12 |
| Events at sunrise or sunset (G4) | M12 |
| Several times a day (G5) | M12 |
| Change the time or reminders of a lunar schedule (10); its end and exceptions (18) | M12 |
| Warning when a checked lunar date is missing (16) | M12 |
| More festivals with checked sources; Nakshatra and Pradosh times (17, 19) | M12 |
| History of any past day, not only yesterday (rest of 14) | M12 |
| More ordinary sentences; questions other than "Which day?" in Hindi and Hinglish (7, 24) | M12, without a language model |
| Meal notes, water and sleep as numbers | M13 |
| Several study times confirmed together (draft #74, package 15); reading and changing single dates of such a week | M14 |
| Change or delete a saved card; richer quizzes | M14 |
| Bills without a schedule, expected amounts, partial payments, notes; budgets and the invoice register | M15 |
| A weekly intention with a later check-in; private journal | M16 |
| Copy of the backup to Google Drive (4) | Waits for the owner's decision to connect the account |
| Local or cloud language model, lessons from uploaded material | M18 |

## Development environment recommendation

- Windows: native Android Studio, SDK/platform tools, Gradle, Jetpack Compose previews, Android Debug Bridge (ADB). Keep a Windows-side app working copy in the same Git repository (or an isolated worktree/clone); use Git commits to transfer changes between Windows and WSL, with one writer per checkout. Pin Gradle wrapper and dependencies. Do not have Windows Gradle and Linux Gradle concurrently use the same build/cache directory.
- WSL Ubuntu: retain Claude Code/backend workflow, Python, Docker PostgreSQL disposable qualification, FastAPI and existing regression tools. CLI-only Android builds may also be evaluated in WSL, but the primary Android toolchain and device/emulator connection are Windows-native. Keep emulator out of nested WSL/KVM virtualization.
- Prefer a physical Android phone over constant emulation. Android Studio can build/install a debug APK via USB debugging (ADB); wireless debugging is optional. Start with a disposable backend, synthetic accounts/data and separate debug app ID. Owner installs personal release only after qualification. Use a Windows-host-reachable dev API via a restricted loopback/private test bridge (or ADB reverse with verified routing); Android loopback alone does not point to WSL. Do not expose PostgreSQL or personal endpoints.
- Optional Android Virtual Device on Windows using Windows Hypervisor Platform (WHPX), one emulator at a time. Preflight virtualization and resources; avoid changes affecting WSL or nightly maintenance. With 16 GB system RAM, use physical device + lightweight CLI builds and serialize heavy tests. 32 GB is helpful for Studio, emulator, Docker and WSL together but is not a release prerequisite.
- References: [Android Studio requirements](https://developer.android.com/studio/install), [hardware device testing](https://developer.android.com/studio/run/device), [emulator acceleration](https://developer.android.com/studio/run/emulator-acceleration), [emulator command line](https://developer.android.com/studio/run/emulator-commandline).

## Test strategy and owner workflow

1. Deterministic domain tests and existing migration/recovery regressions; shared API contract tests with real disposable PostgreSQL, simulated Telegram and synthetic Android requests.
2. JVM unit tests and Compose UI tests; native device/emulator integration with the disposable backend. Include channel crossover (create in one, edit/approve in another), duplicate requests, expired confirmations, offline/reconnect, notification delivery, restart and backup/restore. Use few representative real-device journeys, supplement with targeted emulator cases only where useful.
3. Repeatable APK build and checksum, debug/production separation, narrowly scoped logs. One developer may use Claude as primary with a fresh Claude review when Codex quota is constrained; use Codex review selectively when available. Avoid unnecessary global requalification; test affected paths and preserve prior evidence.
4. Owner installs APK with matching backend release only after tests and approved cutover. No live installation or credentials in tests. Existing Telegram remains usable until Android parity and reliable notification behavior are established.

## Next handoff

Claude continues M8–M10 as already assigned. Once that cycle is finished, integrate this documentation into the final engineering line, reconcile milestone and decision references, and prepare M11's bounded design/implementation plan. No code, migrations, pins or live runtime changes are part of this documentation amendment.
