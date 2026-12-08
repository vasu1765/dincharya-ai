# M2 conflict override: authorization packet

**No migration is executed and no implementation is authorized until the owner approves this packet.**
Base `5bc6e9d`. Design: `M2_CONFLICT_OVERRIDE_ARCHITECTURE.md` (independent review verdict REDESIGN; revised).

## Proposed migration contract

`database/personal/0034_conflict_override.sql` (next number; 0001..0033 contiguous).

- Tables: `beta.override_offer` (epoch, proposal and revision, target and revision, preview ticket, digest version and
  sha256, pair count, expiry, state, operation, consumed xid); `beta.override_pair` (canonical pairs). Immutable except one
  `offered`-to-terminal transition.
- Column `occurrence.override_offer` (server-assigned, immutable). `beta_active_start` and `beta_active_duration` are
  recreated with the same names plus `AND override_offer IS NULL`.
- Functions: read-only VOLATILE planner; offer creation; journaled override decision; replay; binding; pair guard trigger.
- Guard: for every enabled row, rejects non-READ COMMITTED, locks, and requires exact pair evidence from an offer consumed
  in the same transaction. Disabling is always allowed; re-enabling a conflict needs a fresh offer.
- Restore check: `override_invariant_violations()` over all enabled pairs (elapsed included), enforced by a trigger on
  authority activation and called by restore and bulk-load scripts while fenced.
- Grants: gateway gets offer and journal functions; backup gets SELECT; nobody gets table writes or the internal decision.
- Replaces `journal_replay_decision` (adds decision-kind match). Also: release hash list, fresh-recovery script, journal
  reader extension (`accept_override`), preview and callback routing (`override/<offer uuid>`, 45 bytes).

## Not changed

`ui_decide`, `ui_decide_v2`, `materialize_candidate`, `apply_change`, `roll_forward`, `fence_restore`, constraint names,
epoch and ownership model, plain-confirm behaviour, existing activities, slots and reminder policies. Pre-existing rows keep
a NULL stamp.

## Compatibility

Plain confirmation has no stamp path, so old callers and tests hold. The journal reader must ship before any offer is
issued. Preview moves to the database planner.

## Rollback

Preferred: disable offers and keep the schema. Physical downgrade needs a fenced integrity check, zero enabled stamped rows
(elapsed included) and a journal-preserving recovery plan. Cannot be rolled back: committed overlapping occurrences, sent
reminders, `accept_override` journal records, burned request and proposal identities.

## Required tests

Native: `conflict_override_acceptance.sql`, `_modify.sql`, `_recurrence.sql`, `_concurrent.sql` (queued worker versus override;
REPEATABLE READ refused), `_journal.sql`, `_restore.sql`, `_upgrade.sql`, `_verify.sql`; `_lunar.sql` only if D1 admits lunar.
Offline red/green: `test_conflict_override.py` (digest golden vectors, callback <= 64 bytes, full-recurrence preview),
`test_authority_journal.py`, `test_journal_operations.py`, `test_daily_review.py`, `test_conflict_disclosure.py`. Red before,
green after: one-off duration override, stale then fresh preview, forged stamp, resume without fresh offer, restore with an
elapsed pair.

## Findings status

Of nine review findings: six resolved by design, two partly (3 lunar enumeration, 8 interior-point policy), one not
resolved (7 recurrence and lunar paths). "By design" is not "proven"; native tests gate acceptance.

## Open PM decisions

- D1 Are lunar and modification in scope? Recommend civil once, daily, weekly, yearly plus civil replace only.
- D2 Confirm the short-ticket callback (the 114-byte token exceeds the 64-byte Telegram limit).
- D3 Interior points: keep SQL (not a conflict) or tighten and validate history.
- D4 Later-rolled conflicts stay withheld with no review flow, or fund one.
- D5 Permission to extract a shared enumerator from `project_candidates` and replace `journal_replay_decision`.
- D6 Resume that would recreate a conflict fails closed.

**Owner approval required before any migration, SQL, Python or test work begins.**
