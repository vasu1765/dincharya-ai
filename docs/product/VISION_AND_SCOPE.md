# Product vision and scope

Purpose: what Dincharya AI is, who it is for, and what the current release does and does not do.

Sources: [COMMERCIAL_MVP_ROADMAP](../COMMERCIAL_MVP_ROADMAP.md) (owner direction, 30 Nov 2026), [M2_OWNER_EXIT_DECISIONS](../M2_OWNER_EXIT_DECISIONS.md), [M2_REMAINING_GATES](../M2_REMAINING_GATES.md), [DECISION_LOG](../governance/DECISION_LOG.md).

## Vision

Dincharya AI is a configurable, culturally rooted productivity and learning assistant. It helps a person plan their day ("dincharya" means daily routine), keep commitments, learn and reflect. It supports both the civil (Gregorian) calendar and optional Bharatiya lunar calendar conventions.

The **initial commercial audience** is adult students, exam aspirants, professionals and lifelong learners, including spiritual learners and the diaspora. Bharatiya calendar and spiritual features are optional, not mandatory. Demand, pricing and conversion are hypotheses that a small closed beta has to test.

There are two deployment tracks. They share domain engines but have **separate** acceptance and deployment authority:

- **Personal installation**: a single owner, laptop-first, operated through a private Telegram bot. This is what exists today.
- **Commercial MVP**: multi-user and tenant-isolated. This is future work (M5–M6), and multi-user operation must not be activated without approval.

## Product domains

| Domain | Meaning | Status |
| --- | --- | --- |
| **Dincharya** | Daily routine: scheduling, recurrence (civil and lunar), reminders, conflicts, preferences | Milestone 2, engineering complete; release in progress |
| **Adhyayan** | Study and learning: goals, topics, study plans, practice, revision | Milestone 3 (next) |
| **Arogya** | Health and wellness: yoga, routines, nutrition | Optional, M7 |
| **Atma-Chintan** | Self-reflection: explicit private reflection and accountability | Optional, M8 |
| **Vittiya** | Finance: owner-reviewed invoices, budgets, financial administration | Optional, M9 |

Details and exit gates are in the [roadmap](ROADMAP.md).

## Design principles

1. **Deterministic first.** Authenticate the sender, resolve exact commands, buttons and pending context, and use local parsing. Make at most one typed model fallback, and only when it is needed and authorized. Development and CI are mock-only.
2. **The owner approves every write.** Each change is shown as a preview and saved only after explicit confirmation, bound to the owner, the origin and the revision.
3. **Fail closed.** Uncertain calendar results near sunrise, unsupported calendar cases, stale context and mismatched authorizations are withheld or refused, never guessed.
4. **Evidence before claims.** A feature is called operational only after live acceptance ([evidence levels](../governance/SOURCE_PRECEDENCE.md#evidence-levels)).
5. **Privacy by design.** User data is kept separate from shared references, the context sent to external models is minimised, and there is no passive tracking. Telegram is not end-to-end encrypted, so sensitive content needs a separate review.
6. **Configurable, not prescriptive.** No hard-coded personal routines and no assumption that every user follows one tradition. Preferences are versioned.

## Current release scope (M2)

**In scope**, as implemented, with each item's evidence level in the [functional specification](FUNCTIONAL_SPECIFICATION.md):

- Private Telegram bot for one authenticated owner, with commands, buttons and bounded natural language (English, plus Hindi and Hinglish in settings and buttons).
- Civil scheduling: one-off, daily, weekly and annual rules, optional durations, agenda and civil-date reads.
- Generic ordinary lunar recurrence (monthly and annual Tithi, both Pakshas, Amanta and Purnimanta, supported Adhika) for the qualified Delhi profile, with forecast inventory and owner-approved publication.
- Historical Panchang queries for Delhi with a sunrise guard.
- Conflict detection and disclosure, and the unified conflict override (approve, skip, dismiss, pause, resume).
- Reminder preferences and offsets, silent rules, default reminder preference, held occurrences, delivery through a managed relay with receipts and duplicate suppression.
- Rule lifecycle: modify, replace, pause, resume, cancel.
- Authority journal, encrypted backup and restore verification, an attended release with STOP and fenced rollback.

**Out of scope for M2**, by owner decision or not yet implemented:

- Festival and religious observance automation, Mahadvadashi, Parana/Hari Vasara, unsupported Kshaya cases.
- Locations other than the qualified Delhi profile.
- Real model (LLM) processing in production. That requires separate qualification (M4) and approval.
- Fully unattended operation: automatic daily maintenance, scheduled backups and checkpoints, reboot recovery. See [LIMITATIONS](LIMITATIONS.md).
- Multiple users, tenants and commercial operation.
- Free-form conversational modification and broader natural-language understanding (deferred as DW-NLP-01).

See [LIMITATIONS](LIMITATIONS.md) for the full list of current limitations, defects and outstanding acceptance.
