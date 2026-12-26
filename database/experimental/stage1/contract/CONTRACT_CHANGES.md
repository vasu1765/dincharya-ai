# Contract changes (EXPERIMENTAL, NOT EXECUTED)

Each line: what changed against the packet / architecture document before this assignment, where, and why.

| # | Change | Where | Reason |
|---|---|---|---|
| 1 | Migration file `e0034_06_privileges.sql` renamed `e0034_09_privileges.sql`; new files 06 (lock order), 07 (offer lifecycle), 08 (ordinary decision) inserted before it | `migration/` | Privileges must be last so one rule set covers every function of the sequence |
| 2 | `beta.decide`, `review_change`, `ui_change_draft`, `ui_change_draft_v2`, `ui_change_revision`, `ui_change_revision_v2` replaced with an advisory-first prologue | e0034_06 | Lock-order inversions against `override_guard` and `fence_restore` (`LOCK_ORDER.md`) |
| 3 | Precondition refusing the compat `roll_forward` (no advisory lock, `PERFORM beta.project(p)`) | e0034_06:42; check LC-DEF-32 | `scripts/daily-feedback-compat.sql` is not an authoritative target |
| 4 | Offer state `cancelled`; table `beta.override_inspection`; `journal_sync` on every new table and `e0034_restore.validation_run` | e0034_01 | Owner decline, inspection evidence, durable commit (0026:97-110) |
| 5 | `beta.override_offerable`, `beta.override_offer_for_intent`; `journal_replay_override` finds the intent by binding | e0034_04 | One predicate; recovery can close an offer without writing `offer.operation` |
| 6 | Guard: generic-lunar re-enable refusal and enabling-write qualification gate | e0034_05 | Minimum Stage 1 lunar mechanism (`STAGE1_VS_STAGE3.md`) |
| 7 | New API: `ui_conflicts_v1`, `ui_conflicts_count_v1`, `record_inspection`, `cancel_offer`, `override_intent_state`, `recover_override_intent` | e0034_07 | Gateway disclosure/lifecycle; crash recovery |
| 8 | `beta.journal_decide` replaced: routes override-bound intents, withholds ordinary accept when an offer is open, cancels the offer on ordinary reject | e0034_08 | An ordinary confirmation must not become an override |
| 9 | Architecture doc section I: implemented identities and keys (`civil_enumerate`, receipt-bound offer, no `occurrence_review`, `withheld`, ...) | `docs/M2_CONFLICT_OVERRIDE_ARCHITECTURE.md` | The doc named objects the SQL does not define |
| 10 | Grants: `personal_gateway` gains EXECUTE on the new API and the replaced `journal_decide`; backup SELECT on `override_inspection`; self-check lists the new signatures and the ACL of the six functions replaced in 06 | e0034_09 | Privileges |

## Self-review: unresolved defects (all OPEN; nothing here was executed)

| ID | Status | Where | Defect |
|---|---|---|---|
| D-01 | OPEN | every `e0034_*.sql`, every test file | No PostgreSQL parser or server has run on any of it. Typos, wrong column names and wrong psql variable handling are expected. No claim that the SQL parses or that deadlock freedom holds. |
| D-02 | OPEN | `LOCK_ORDER.md:44-60`; `e0034_07_offer_lifecycle.sql:70` | Lock order is reasoned from function text; direct owner/superuser DML and external sessions are outside it. `ui_conflicts_v1` recomputes the snapshot without the advisory lock (the snapshot comment at `e0034_03:103` says callers hold it). |
| D-03 | OPEN | `e0034_07_offer_lifecycle.sql:149-172` | The intent state is clock-dependent and derived; it can change between a view read and a call. The view runs `override_offer_for_intent` once per approval intent (no index support; fine at personal scale, unmeasured). |
| D-04 | OPEN | `tests/experimental_stage1/contract/journal/10_intent_state_machine.sql` (JR-32) | Boundary B11 (intent of an earlier epoch, state `fenced`) has no native test; it needs a restore fixture. |
| D-05 | OPEN | `STAGE1_VS_STAGE3.md` last section; `e0034_05:99` | Legacy lunar rules (`lunar_schedule`, no member row) are not covered by the new gate; behaviour is the unchanged 0017 behaviour and is not re-tested. |
| D-06 | OPEN | `tests/.../decisions/20_override_decisions.sql` (OV-18, OV-24), `journal/10_intent_state_machine.sql` (JR-21) | Fixtures assume `reoffer_override`, `ui_finish`, `cancel_offer` compose as written (ticket finish, request ids, past-dated expiry via `UPDATE proposal`). Unverified. |
| D-07 | OPEN | `tests/.../concurrency/run_two_session.sh`, `session_holder.sql` | Timing: the holder is kept 20 s, the observer polls 12 s; pid/ready file hand-off and psql `\o`/`\! echo` usage were not run. Evidence covers two interleavings only. |
| D-08 | OPEN | `e0034_08_ordinary_decision.sql:62-90` | Withhold returns `editMessageText` with a possibly NULL ticket when the `ui_call` row already exists; the gateway rendering of status `expired` for a withheld confirm (text "Preview expired") is an assumption about `dincharya/daily_review.py` STATUS. |
| D-09 | OPEN | `e0034_09_privileges.sql` self-check | Asserts the historical ACL of six functions is "no grantee" or gateway-only per 0001/0002/0008/0011; derived by reading grants, not by running them. |
| D-10 | OPEN | `CONTRACT.md` section 1 | The Python `count_conflicts` method and gateway adapter are not provided; the DB-vs-gateway digest equivalence (`override-v2` vs `dincharya.conflict-set.v1`) is untested. |
| D-11 | OPEN | architecture doc section I; packet | The Stage 1 packet (`accept_override` keys) was not rewritten; only the architecture doc has the addendum. |
| D-12 | OPEN | `LOCK_ORDER.md` section 5; architecture H6 | The pre-existing `claim()`/`fence_restore` inversion named in H6 was not independently re-derived; both take the advisory lock first in their text. |
