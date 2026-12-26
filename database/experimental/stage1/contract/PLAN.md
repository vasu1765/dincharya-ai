# Contract plan (primary integration engineer)

Status legend: [ ] pending, [x] saved.

1. [ ] LOCK ORDER: e0034_07_lock_order.sql (experimental CREATE OR REPLACE of mutating paths), contract/LOCK_ORDER.md, tests/experimental_stage1/contract/concurrency/*
2. [ ] INSTALLED-DEFINITION CHECK: tests/experimental_stage1/contract/00_installed_definitions.sql
3. [ ] GENERIC LUNAR re-enable minimum mechanism: e0034_08_lunar_enable_generation.sql, contract/STAGE1_VS_STAGE3.md, tests/.../lunar/*
4. [ ] JOURNAL CRASH BOUNDARIES: contract/JOURNAL_RECOVERY.md, e0034_09_journal_recovery.sql, tests/.../journal/*
5. [ ] ORDINARY CONFIRMATION/PREVIEW DRIFT: e0034_10_decide_drift.sql, tests/.../decisions/*
6. [ ] CONSISTENCY: architecture doc fixes, CONTRACT_CHANGES.md, OBJECT_INVENTORY, MIGRATION_DECISIONS, MANIFEST, check_overlaps, CONTRACT.md

Method: read existing sources first, then write each deliverable incrementally.
No SQL executed; all tests are native-only (NOT EXECUTED).

## Progress log (updated as files are saved)
- Read: migration/*, 0001/0011/0012/0015/0017/0019/0020/0025/0026/0033, authority_journal.py, journal_operations.py, gateway docstring.
- Design decisions:
  * New e0034 files: 06_lock_order, 07_offer_lifecycle (ui_conflicts_v1, record_inspection, cancel_offer, recovery), 08_ordinary_decision, 09_privileges (privileges moved from 06 so it stays last).
  * e0034 objects that change (override_offer states, override_guard lunar gate, journal_replay_override, offer_override helper) are edited IN PLACE in 01/04/05 (one definition per object).
  * Historical supersessions only via CREATE OR REPLACE, each named with file:line.
- [x] e0034_06_lock_order.sql, tests/.../00_installed_definitions.sql, concurrency/* saved.
- [x] e0034_01 (cancelled state, override_inspection, journal_sync coverage), e0034_04 (override_offerable, override_offer_for_intent, replay by binding), e0034_05 (lunar enabling gates), e0034_07_offer_lifecycle.sql saved.
- [ ] e0034_08_ordinary_decision.sql; e0034_09_privileges.sql (rename from 06); tests lunar/journal/decisions; docs LOCK_ORDER, JOURNAL_RECOVERY, STAGE1_VS_STAGE3, CONTRACT_CHANGES, CONTRACT; inventory/decisions/manifest.
- [x] e0034_08_ordinary_decision.sql, e0034_09_privileges.sql (renamed), tests decisions/{10,20,30}, lunar/{run_lunar_contract,10_generic_reenable_guard}.
- [ ] tests journal/ (crash boundaries), run_all.psql; docs LOCK_ORDER, JOURNAL_RECOVERY, STAGE1_VS_STAGE3, CONTRACT_CHANGES, CONTRACT; inventory/decisions/README/manifest; check_overlaps; handback.
