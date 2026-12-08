# Stage 1 experimental: journal binding for conflict override (Blocker 1)

**STATUS: NOT EXECUTED. NON-AUTHORITATIVE. EXPERIMENTAL.** Nothing here was run against PostgreSQL, Docker, a network or Codex.
These files are not part of the personal migration lineage. Never copy them into `database/personal/`. No historical
migration, `dincharya/authority_journal.py` or `dincharya/journal_operations.py` is edited.

## Files

| File | Role |
|---|---|
| `e0034_journal_override_objects.sql` | Tables `override_offer`, `override_pair`, `override_retry`; stamp column and `zz_override_guard` on `beta.occurrence`; narrowed `beta_active_start` / `beta_active_duration`. Minimal subset of architecture rev 3 C1/C5 needed to test the binding end to end. |
| `e0034_journal_override_replay.sql` | `offer_override`, `reoffer_override`, `journal_override_binding`, `journal_decide_override`, `journal_replay_override`; replaces `journal_replay_decision`. |
| `../../../../tests/experimental_stage1/journal/` | Native SQL tests (`00_setup`, `10_`, `20_`, `30_`, `99_teardown`; `_*.sql` are includes). 107 labels. |

Apply order on a disposable PG17 database `dincharya_personal_candidate`: 0001..0033, objects, replay. Run tests in file order.

## Authoritative functions and objects superseded

- `database/personal/0001_civil.sql:48` index `beta_active_start`, `0011_duration.sql:14-16` constraint `beta_active_duration`: recreated under the same names, now `AND override_offer IS NULL`.
- `database/personal/0025_journal_callback_replay.sql:14-32` `beta.journal_replay_decision`: `CREATE OR REPLACE`, same signature and result shape; the only change is that the stored decision must equal the replayed decision.
- Deliberately NOT changed (compatibility baseline): `journal_decide` (0019:132), `journal_approval_binding` (0019:116), `ui_decide` (0012:248), `ui_decide_v2` (0011:233), `require_journal_intent` (0032:44), `attest_journal_intent`, `journal_operation_outcome`, `decide`, `project`, `materialize_candidate`.
- Overlap with the guard stream: if another stream ships the full guard (architecture C1/C5), reconcile table and column names before applying both.

## Design in one paragraph

An override approval is an ordinary `approval_consumption` intent, decision `accept`, with the exact historical object and evidence key sets, so the unchanged
reader and its dedupe keys `("approval",(proposal,revision))` and `("request",id)` accept it. Offer id and conflict digest enter only through `receipt_sha256 = sha256('override-v1:'||call:chat:message:offer:digest)`.
The decision re-plans the conflict set under the advisory lock and compares its digest with the frozen offer digest. Mismatch (grown, shrunk, or a partner replaced by another row at the same time) or expiry gives a committed
`stale` / `expired` marker, a terminal offer, an expired proposal and NO occurrence, slot or partner change. The retry is `reoffer_override`: a NEW proposal (new request id, new preview reservation) and a NEW offer over the current set,
so the burned dedupe keys are never reused. Replay (`journal_replay_override`) is `STABLE`, verifies operation, epoch, decision, receipt and origin against stored rows only, and returns the stored marker outcome.

## Scenario list (label per assertion; every label is unique and recorded in `t_e0034.labels`)

- S0-01 authority fixture recipient 101 bot 102 enabled
- S0-02 gateway can execute the five override entry points
- S0-03 gateway cannot execute the internal planner, digest or binding helpers
- S0-04 historical revoke of ui_decide and ui_decide_v2 from the gateway is intact
- S0-05 worker role cannot execute any override entry point
- S0-06 backup role reads the three new tables
- S0-07 native constraints are narrowed under their historical names
- S0-08 guard trigger sorts after snapshot_duration so ends is filled first
- S0-09 every new security-definer function pins its search_path
- ST-00 gateway ownership acquired
- ST-01 first offer discloses exactly the one overlapping partner
- ST-02 conflict set grew from one to two partners after the offer
- ST-03 stale approval returns status stale
- ST-04 stale approval changed no schedule row, slot or stamp
- ST-05 stale approval wrote no occurrence for the proposal
- ST-06 stale approval wrote no reminder slot for the proposal
- ST-07 both partners stay enabled, unstamped and untouched
- ST-08 offer is terminal for this offer only and bound to its operation
- ST-09 stale marker is committed in the journal operation table
- ST-10 stale proposal is expired, not pending
- ST-11 retry is a different proposal identity
- ST-12 retry carries a new request identity; the stale one is untouched
- ST-13 retry carries a new offer identity
- ST-14 retry offer discloses the grown set with a different digest
- ST-15 same request id replays the same proposal and offer without a ticket or a second offer
- ST-16 a different request id for an already re-previewed offer is refused with P2107
- ST-17 re-using the stale request identity is refused with P2104
- ST-18 a still-open offer cannot be re-previewed (P2108)
- ST-19 fresh binding differs from the stale binding in proposal, request id and receipt
- ST-20 fresh approval with the new identity succeeds
- ST-21 exactly one occurrence, stamped with the NEW offer
- ST-22 exactly one reminder slot for the new occurrence
- ST-23 partners are unchanged by the override
- ST-24 new offer is consumed and bound to its own operation
- ST-25 both disclosed pairs are realized against the single new occurrence
- ST-26 retry proposal active, stale proposal stays expired, old offer stays stale
- ST-30 approval after the conflict cleared is stale, never silently plain
- ST-31 cleared-set stale approval changed no schedule row
- ST-32 retry over a now-empty set offers no override
- ST-33 plain journal_decide retry succeeds with a new request identity
- ST-34 plain retry created one unstamped occurrence under native constraints
- ST-35 retry has a new proposal and request identity
- ST-40 a replacement partner at the identical time is stale (row identity is bound)
- ST-41 identity-reuse stale approval changed no schedule row
- ST-42 retry offer names the replacement partner row, not the disabled one
- ST-43 fresh approval against the replacement partner succeeds
- ST-50 expired approval returns status expired
- ST-51 expired approval changed no schedule row
- ST-52 expired offer is terminal with its operation and an expired marker
- ST-53 retry after expiry uses new offer and request identities and succeeds
- ST-54 no retry was burned: each of the four stale/expired offers has exactly one successor
- RP-00 gateway ownership acquired
- RP-01 override binding has exactly the historical key set
- RP-02 historical plain binding has the same key set (baseline for the comparison)
- RP-03 override binding value types match the reader: accept, integer revision, integer request id, 64-hex receipt, uuid
- RP-04 override binding fits the journal_intent CHECK (<=4096 bytes, JSON object with unique keys)
- RP-05 offer identity enters only through the receipt: it differs from the historical receipt of the same preview call
- RP-06 unchanged journal_decide approves a plain proposal
- RP-07 historical replay of the committed accept returns the stored state
- RP-08 historical replay now requires the same decision: reject does not replay an accept
- RP-09 the plain approval created one unstamped occurrence and one slot
- RP-10 override approval of the exact offer is active
- RP-11 historical replay never matches an override-bound intent (fails closed)
- RP-12 re-running the same operation is refused: marker exists (42501)
- RP-13 a consumed offer cannot be re-previewed (P2108)
- RP-14 an active proposal cannot receive a new offer (P2105)
- RP-15 duplicate approval of a consumed offer returns duplicate
- RP-16 duplicate approval changed no schedule row
- RP-17 exactly one occurrence and exactly one reminder slot exist for the override rule
- RP-18 duplicate is recorded as its own committed marker, not as an approval
- RP-19 the offer still names the FIRST operation
- RP-20 replay returns the stored active outcome in a transaction that never obtained an xid
- RP-21 replay wrote nothing (full write fingerprint unchanged)
- RP-22 replay function is declared STABLE
- RP-23 the rule is cancelled afterwards: state cancelled, revision bumped, occurrence disabled
- RP-24 replay AFTER cancellation still returns the stored active outcome, not cancelled, with no xid
- RP-25 replay after cancellation wrote nothing
- RP-26 replay of a different decision (reject) returns nothing
- RP-27 replay with a different origin message returns nothing
- RP-28 replay by a foreign actor returns nothing
- RP-29 replay for a foreign bot returns nothing
- RP-30 replay of an unknown offer returns nothing
- RP-31 an open offer without a committed marker is not replayable
- RP-32 a stale outcome replays as stale, never active
- RP-33 replay without the gateway lock is refused with 42501
- GD-00 gateway ownership acquired
- GD-01 ordinary identical-start insert still raises 23505 beta_active_start
- GD-02 ordinary overlapping-duration insert still raises 23P01 beta_active_duration
- GD-03 a caller-supplied stamp cannot admit a conflicting row without a consumed offer
- GD-04 a non-conflicting insert ignores a supplied stamp and stores NULL
- GD-05 an UPDATE cannot set a stamp
- GD-06 override approval over a range-only overlap is active
- GD-07 the new row is stamped with its offer and the partner is not
- GD-08 resuming into the still-occupied overlap fails closed (23P01)
- GD-09 after the refused resume the rule is still paused and its row disabled
- GD-10 a paused rule can still be cancelled
- GD-11 an offer digest cannot be rewritten (23000)
- GD-12 a consumed offer cannot return to offered (23000)
- GD-13 a terminal offer cannot move to another terminal state (23000)
- GD-14 offers cannot be deleted (P0001)
- GD-15 a disclosed pair cannot be rewritten (23000)
- GD-16 a pair cannot be re-linked to another occurrence outside the consuming transaction (23000)
- GD-17 a series without conflicts gets no override offer
- GD-18 fifty-one disclosed pairs exceed the reviewable cap: P2101 and no offer row
- GD-19 the override decision refuses a REPEATABLE READ transaction (25000)
- GD-20 the occurrence guard refuses to enable a row under REPEATABLE READ (25000)
- GD-21 the same insert succeeds under READ COMMITTED (isolation was the only difference)

Failures: a failing label RAISEs `FAIL <label>` (SQLSTATE `P9999`); psql runs with `ON_ERROR_STOP`, so the run exits non-zero. Expected rejections assert the SQLSTATE explicitly (and the CONSTRAINT_NAME for native-constraint checks).

## Self-review (adversarial). FIXED = covered by SQL plus a label; OPEN = not solved here.

Stranded retry
- FIXED stale approval burns the retry: stale is terminal per offer; proposal expires; `reoffer_override` makes a new proposal/request/offer (ST-10..ST-26, ST-30..ST-35, ST-40..ST-43, ST-50..ST-54).
- FIXED attested intent never resolved on stale/expired/duplicate: every non-raising path writes exactly one marker (ST-09, ST-52, RP-18).
- FIXED re-offering a proposal whose approval key is already journaled: refused (P2106), forcing the new-proposal route; cleared set gives a plain retry (ST-32..ST-35).
- FIXED retry idempotence and single successor per stale offer: `override_retry` PK/UNIQUE (ST-15..ST-18).
- OPEN a gateway crash between attestation and decision leaves an unresolved journal intent; the DB cannot resolve it (needs the Python reconcile/abort path). The offer expires, so a DB-side retry is possible, but the reader may refuse new operations while an intent is unresolved. Not verifiable without the reader run.
- OPEN a plain `journal_decide` on a conflicting pending proposal still burns it as `conflict` (historical behavior, unchanged); recovery is `reoffer_override` only after the offer is stale/expired, which the plain path does not set. The gateway must not offer plain Confirm when an offer exists.
- OPEN only the civil `series` kind is implemented. `replace`/`cancel` proposals (ui_change), per-occurrence reviews, lunar and paired lunar are refused (P2105) or absent.
- OPEN rolling projection of later occurrences of an approved series stays unauthorized by design (withheld as `projection_conflict`); no notice or review path exists here.

Duplicate reminders / occurrences
- FIXED duplicate approval of a consumed offer: `duplicate` marker only; counts asserted (RP-15..RP-19). Same operation re-run: 42501 (RP-12).
- FIXED per-slot uniqueness is native (`UNIQUE(occurrence,minutes)`, `ON CONFLICT(rule,starts) DO NOTHING`); no new insert path.
- FIXED stamp forgery and reuse: server-assigned stamp, exact partner-set coverage, `consumed_xid` equals the current transaction; resume into the overlap fails closed (GD-03..GD-10).
- OPEN concurrent-writer proof (worker `roll_forward` queued behind an override) is not in these scripts; it needs the two-session native harness. Isolation is enforced (25000, GD-19/20) but the server default was not verified.
- OPEN `fence_restore` / `pg_restore` ordering: the guard is absent while rows load; the architecture F invariant check (all enabled pairs backed by a consumed offer, intent digest and marker) is NOT implemented here.

Stale replay
- FIXED replay verifies epoch, attested operation, decision, receipt (call, chat, message, offer, digest), origin, and reads only stored rows; it survives later cancellation (RP-20..RP-33).
- FIXED historical `journal_replay_decision` ignored the decision; now it must match (RP-08). Override-bound intents never match it (RP-11).
- OPEN historical `journal_replay_decision` still writes an acknowledgement `ui_call` for historical operations (kept for byte-compatible gateway behavior); the override replay returns no ticket, so the gateway needs a read-only acknowledgement path.
- OPEN the DB digest `override-v1` is independent of the gateway module digest (`dincharya.conflict-set.v1`, `dincharya/conflict_disclosure_receipt.py`); equivalence of what is displayed versus what is digested is a gateway test.
- OPEN the clone proposal does not carry the preference binding; the gateway must call `ui_bind_preferences` for it before approval (the digest includes the bound revision).
- OPEN the reader cannot recompute `receipt_sha256` offline (it depends on DB rows), exactly as for historical approvals.

## Changes needed in files outside this directory (described, not made)

- `database/personal/*`: none required to apply on top of 0033. If promoted, a real `0034` must contain both parts and `docs/daily-release.sha256` and `native_fresh_recovery.sh` must list it.
- `database/personal/0026` journal_sync trigger list does not cover the new tables (not needed for correctness; add if override rows must force synchronous commit).
- `dincharya/journal_runtime.py` / gateway: call `journal_decide_override` / `journal_replay_override` / `reoffer_override` (new entry points); `dincharya/authority_journal.py` needs NO change.
- Recovery (`daily-restore.sh`, `check_activation_plan`): needs the architecture F invariant gate before any override offer is enabled in production.
