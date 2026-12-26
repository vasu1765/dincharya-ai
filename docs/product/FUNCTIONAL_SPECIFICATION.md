# Functional specification

Purpose: the index to the functional specification of Dincharya AI as implemented at `b7bc8394036b60a03441ea30d2e8b8239851a824`. Each functional area has its own file with requirement IDs `FS-NN.M`. Every requirement states its purpose, inputs, preconditions, rules, flow, state transitions, approvals, outcomes, errors, edge cases, database impact, implementation paths, tests, manual acceptance examples, limitations and **evidence level**.

Sources: the code, migrations and tests at the base commit; [M2_COMPLETION_READINESS](../M2_COMPLETION_READINESS.md); [M2_FEEDBACK_REGISTER](../governance/M2_FEEDBACK_REGISTER.md); [M2_REMAINING_GATES](../M2_REMAINING_GATES.md).

**Reading the evidence levels.** E1 mocked · E2 deterministic offline · E3 synthetic native PostgreSQL/Docker · E4 actual-data rehearsal · E5 live acceptance ([definitions](../governance/SOURCE_PRECEDENCE.md#evidence-levels)). At the base commit, **no area of the release revision has E5 evidence**. Live acceptance is the last stage of the attended release. Passing tests never make a feature "operational".

## Areas

| ID | Area | Main register items | File |
| --- | --- | --- | --- |
| FS-01 | Telegram authentication and interface | UX-01–09, PREF-04, PREF-05 | [FS-01](functional/FS-01-telegram-interface.md) |
| FS-02 | Conversation context and clarification (`/abort`, stale-context fencing) | NLP-03, NLP-06, NLP-07, NLP-09, SCH-06, UX-10, SEC-04 | [FS-02](functional/FS-02-conversation-context.md) |
| FS-03 | Intent recognition (local parsing, typed fallback, languages) | NLP-01, 02, 04, 05, 08, 10, REM-03, PREF-02 | [FS-03](functional/FS-03-intent-recognition.md) |
| FS-04 | Schedule creation and management (one-off, durations, agenda) | SCH-02, 03, 04, 09 | [FS-04](functional/FS-04-schedule-management.md) |
| FS-05 | Civil recurrence | SCH-05 (create), REM-01 | [FS-05](functional/FS-05-civil-recurrence.md) |
| FS-06 | Lunar recurrence | PAN-03, 09, 11, 12, SCH-07 | [FS-06](functional/FS-06-lunar-recurrence.md) |
| FS-07 | Historical Panchang queries | PAN-01, 05, 06, 08 | [FS-07](functional/FS-07-historical-panchang.md) |
| FS-08 | Calendar conventions and astronomical qualification | PAN-02, PAN-11 | [FS-08](functional/FS-08-calendar-qualification.md) |
| FS-09 | Forecast generation and publication | PAN-04, 07, 10 | [FS-09](functional/FS-09-forecast-publication.md) |
| FS-10 | Schedule conflicts | SCH-01, SCH-08 | [FS-10](functional/FS-10-schedule-conflicts.md) |
| FS-11 | Conflict override | none (M2 scope extension) | [FS-11](functional/FS-11-conflict-override.md) |
| FS-12 | Held occurrences | none | [FS-12](functional/FS-12-held-occurrences.md) |
| FS-13 | Reminder preferences and delivery | REM-01–08, OPS-01 | [FS-13](functional/FS-13-reminders.md) |
| FS-14 | Duplicate prevention | OPS-02 | [FS-14](functional/FS-14-duplicate-prevention.md) |
| FS-15 | Pause, resume, modification and cancellation | SCH-05 | [FS-15](functional/FS-15-lifecycle-changes.md) |
| FS-16 | Owner approval | NLP-03, PREF-01, 03, 06, 07, SEC-03 | [FS-16](functional/FS-16-owner-approval.md) |
| FS-17 | Authority lifecycle | SEC-02, OPS-06 | [FS-17](functional/FS-17-authority-lifecycle.md) |
| FS-18 | Journal integrity | SEC-01 | [FS-18](functional/FS-18-journal-integrity.md) |
| FS-19 | Backup and recovery | OPS-04, OPS-05 | [FS-19](functional/FS-19-backup-recovery.md) |
| FS-20 | Runtime startup and shutdown | OPS-03, OPS-05, OPS-07 | [FS-20](functional/FS-20-runtime-lifecycle.md) |

The register mapping above is a summary. The authoritative per-item mapping is in [M2_FEEDBACK_REGISTER](../governance/M2_FEEDBACK_REGISTER.md) and [TRACEABILITY](../governance/TRACEABILITY.md).

## End-to-end journey

```mermaid
sequenceDiagram
  actor Owner
  participant TG as Telegram
  participant App as Daily runtime (dincharya/)
  participant Cal as Calendar engine
  participant DB as PostgreSQL 17
  participant Relay as Delivery relay
  Owner->>TG: message / command / button
  TG->>App: update (polled)
  App->>App: authenticate sender and chat (FS-01)
  App->>App: resolve context, command, local intent (FS-02, FS-03)
  App->>Cal: lunar or Panchang computation if needed (FS-06–FS-09)
  App->>DB: read rules, availability, conflicts (FS-10)
  App->>TG: preview with Confirm / Cancel (FS-16)
  Owner->>TG: Confirm
  TG->>App: callback bound to owner, origin, revision
  App->>DB: one authorized write, occurrences and reminder slots (FS-04–FS-06, FS-13)
  Relay->>DB: claim due slot (lease)
  Relay->>TG: reminder, with receipt and duplicate suppression (FS-13, FS-14)
```

## Related documents

- [User guide and command reference](USER_GUIDE.md): user-facing behaviour
- [Limitations](LIMITATIONS.md): what is not implemented or not accepted
- [Architecture](../engineering/ARCHITECTURE.md), [Database](../engineering/DATABASE.md), [Interfaces](../engineering/INTERFACES.md)
