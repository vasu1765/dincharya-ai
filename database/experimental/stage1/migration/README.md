# Stage 1 experimental migration sequence e0034 (consolidated)

**NOT EXECUTED. NON-AUTHORITATIVE. EXPERIMENTAL.** No PostgreSQL parser or server, psql, Docker, network, Codex or Telegram was
used. Nothing here has been syntax-checked by PostgreSQL; expect typos. This is not a migration, is not in `database/personal/`,
and no historical migration (`0001..0033`) or application file was edited. Synthetic data only. Never copy into `database/personal/`.

It consolidates four earlier experimental streams (`../planner`, `../journal`, `../restore`, `../locks`) into one sequence applied
AFTER authoritative `0033`, with one definition per object. Decisions: `MIGRATION_DECISIONS.md`. Objects: `OBJECT_INVENTORY.md`.
Checksums: `MANIFEST.txt`. Static overlap check: `python3 -I check_overlaps.py` (text only, never touches a database).

## Deterministic order (apply exactly in this order, as one maintenance operation)

Target: fresh disposable PG17 `dincharya_personal_candidate`, `0001..0033` applied, run by a superuser. Each file is its own
transaction and begins with `pg_advisory_xact_lock(18890421)`; each refuses to run unless its predecessors are present.

| # | File | What it does |
|---|---|---|
| 00 | `e0034_00_restore_validator.sql` | Schema `e0034_restore`: canonical pair text, offer digest and receipt formulas, validator `violations(arch)`, immutable `validation_run`, `record_validation`, `fence_with_validation`, fence precondition trigger function, THE activation guard, backup helpers. Depends on nothing in `beta`; idempotent; may be installed alone on a restored target before the fence |
| 01 | `e0034_01_objects.sql` | Composite types, `override_offer`, `override_pair`, `override_retry`, immutability triggers, `occurrence.generation` and `occurrence.override_offer`, un-narrowed lookup indexes. No constraint is narrowed here |
| 02 | `e0034_02_enumerator.sql` | The one read-only civil enumerator `civil_enumerate` and the one planner digest `civil_plan_digest[_of]` |
| 03 | `e0034_03_materializer_and_planner.sql` | The one materializer `civil_materialize`; replaces `project_candidates` (0011:150-166) with a delegation; pairs and offer digest snapshot (`override_snapshot`) built on the enumerator |
| 04 | `e0034_04_journal.sql` | Offer, retry (`reoffer_override`), binding, decision with consume-time revalidation, replay; replaces `journal_replay_decision` (0025:14-32) |
| 05 | `e0034_05_guard_and_activation.sql` | The one guard `override_guard` and trigger `zz_override_guard`; narrows `beta_active_start` / `beta_active_duration` atomically with it; replaces `check_activation_plan` (0024:66-92) to call the activation guard; installs the fence precondition |
| 06 | `e0034_06_lock_order.sql` | Replaces `decide`, `review_change`, `ui_change_draft[_v2]`, `ui_change_revision[_v2]` with an advisory-first prologue; refuses a database whose `roll_forward` is the compat definition (see `../contract/LOCK_ORDER.md`) |
| 07 | `e0034_07_offer_lifecycle.sql` | `ui_conflicts_v1`, `ui_conflicts_count_v1`, `record_inspection`, `cancel_offer`, view `override_intent_state`, `recover_override_intent` |
| 08 | `e0034_08_ordinary_decision.sql` | Replaces `journal_decide` (0019:132): routes override-bound intents, withholds an ordinary accept when an offer is open, cancels the offer on ordinary reject |
| 09 | `e0034_09_privileges.sql` | The one set of privileges (gateway: the override entry points, the offer-lifecycle API, `journal_replay_decision`, `journal_decide`; nobody for everything else; backup SELECT) and a self-check that fails the migration on any PUBLIC or unpinned `SECURITY DEFINER` function |

Not part of the sequence: `README.md`, `MIGRATION_DECISIONS.md`, `OBJECT_INVENTORY.md`, `check_overlaps.py`, `MANIFEST.txt`.

## Model in one paragraph

An owner conflict override is an ordinary `approval_consumption` journal intent with decision `accept` (the reader in
`dincharya/authority_journal.py` is unchanged); the offer and its digest enter only through `receipt_sha256`. The offer freezes one
snapshot of the shared enumerator (candidates, bound reminders, live conflicts) plus the exact partner rows and generations. At
decision time, under advisory lock 18890421 and READ COMMITTED, the snapshot is recomputed; a different digest gives a committed
`stale` marker and no schedule change, and the retry is a new proposal and offer. The guard trigger on `beta.occurrence` is the
only way to create an enabled overlap: every partner must be covered by a pair of an offer consumed in the current transaction,
and each pair is bound to the real occurrence id and generation. The restore validator re-checks every enabled pair, elapsed or
future, before the fence and again at activation.

## Lock order (all mutating functions)

Advisory `18890421` first (only `beta.owned()` and the isolation check may precede it), then proposal `FOR UPDATE`, then the offer row,
then occurrence rows. Each function header carries a `LOCK ORDER:` line; read-only functions say they take none.

## Open items (not closed by this directory)

1. **No PostgreSQL parser or server has run on any file.** Nothing is claimed to parse or behave.
2. **Preview/decision drift** is closed by consume-time revalidation only for override approvals (`journal_decide_override`). An ordinary accept has no frozen digest; with an OPEN offer it is withheld (e0034_08), without one it is unchanged; the plan digest also changes when future-only reminder due times elapse (offers fail closed to stale).
3. **The real guard test is separate work** (BEFORE INSERT identity, deferred FK, ON CONFLICT, trigger order, rolling handlers, non-RC refusal, concurrency).
4. Existing tests under `tests/experimental_stage1/` and the lock inventory target the old objects and must be rebased; the occurrence trigger set is now three.
5. `scripts/daily-restore.sh` and `personal-archive.sh` call a bare `fence_restore()`, which the installed precondition refuses; update them to `fence_with_validation`.
6. Direct owner DML locks the row before the advisory lock (not enforceable by a trigger); `beta.decide` called directly has the same inversion.
7. Disclosure paging (10 per page), replace/cancel, lunar and paired offers, later-occurrence review, resume path, notice channel are absent.
8. Architecture rev 3 C7 and the Stage 1 packet still describe `accept_override` journal keys; the implemented model is the receipt-bound one.
9. `journal_force_sync` is attached to the new tables in text (e0034_01), untested natively; the pg_restore dump-order assumption is unproven; the gateway digest and the DB digest equivalence is untested.

Contract, lock order, journal recovery, lunar scope and native tests: `../contract/` (`CONTRACT.md`, `LOCK_ORDER.md`, `JOURNAL_RECOVERY.md`, `STAGE1_VS_STAGE3.md`, `CONTRACT_CHANGES.md`) and `tests/experimental_stage1/contract/`.
