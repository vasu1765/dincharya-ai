# REC-001B owner decisions

Owner approval recorded 2 December 2026, following REC-001A at `0cbaf3b780adcd3867a01a7094107a1cc4fb095e`.

Approved only for isolated implementation and acceptance:

- Manual, fail-closed recovery.
- Accidental rollback and corruption threat coverage.
- Authenticated append-only local authority journal.
- Google Drive off-device destination only after separate qualification.
- Daily checkpoints; retention seven daily and four weekly.
- Uncertain reminders quarantined, never automatically resent.
- Complete host-loss recovery requires fresh owner authorization.

No live deployment or external storage access authorized. No paid infrastructure, production credentials, personal database mutation or live messaging implied.

REC-001B is limited to a standalone journal library and synthetic filesystem crash/integrity tests. Actual key custody, independent head custody, production paths, retention deletion, runtime/SQL integration, delivery reconciliation and off-device qualification remain separate gates. Use ephemeral invented keys and identifiers only. A locally authenticated chain cannot detect rollback to a valid prefix without a trusted independent head; missing or divergent history must fail closed. No positive authority is reconstructed from journal records alone.
