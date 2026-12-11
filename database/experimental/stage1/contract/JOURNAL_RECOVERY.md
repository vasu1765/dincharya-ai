# Journal crash boundaries and override-intent recovery (EXPERIMENTAL, NOT EXECUTED)

Flow of `dincharya/journal_operations.py:42-60` (unchanged): `journal.begin` (file) -> `attest_journal_intent` (autocommit, attestor,
0019:31) -> database transaction (`journal_decide` ..., marker insert) -> `journal_operation_outcome` read (attestor) ->
`journal.finish(commit)` (file). `reconcile_committed` (:62-72) finalizes the file from a database marker. `journal_intent` and
`journal_operation` are immutable (0019:12-24); a marker outcome is 1..32 characters.

## 1. Intent state machine (database side, derived; no state column)

View `beta.override_intent_state` (e0034_07:149). It covers only `approval_consumption` intents whose receipt names an override offer
(`beta.override_offer_for_intent`, e0034_04:78). Ordinary intents have no override state.

| State | Definition | Next |
|---|---|---|
| `attested` | intent, no marker; offer `offered` and unexpired; proposal pending, same revision, unexpired, start in the future | explicit same-operation resume -> `applied`/`stale`/`expired`/`duplicate`/`cancelled` |
| `orphaned` | intent, no marker; the above no longer holds (time passed, offer cancelled or retired, consumed by another operation) | `recover_override_intent` -> `recovered` or `duplicate` |
| `fenced` | intent of an earlier authority epoch, no marker | inert; never closed here (the unchanged reader refuses non-current-epoch operations) |
| `applied` / `stale` / `expired` / `duplicate` / `cancelled` | marker written by `journal_decide_override` | final |
| `recovered` | marker `orphaned` written by `recover_override_intent` | final |

The `attested` predicate is the same text as the "still decidable" test inside `recover_override_intent` (e0034_07:193-196), so a
view state and a recovery verdict cannot disagree except by a clock moving between the two reads.

## 2. Recovery function

`beta.recover_override_intent(op uuid, actor bigint, bot_id bigint) RETURNS TABLE(out_status text, out_offer uuid, out_proposal uuid)`
(e0034_07:175). Gateway-only, advisory lock first. It never applies a decision (no occurrence, slot, stamp, pair is written; no
`ui_decide`, `project` or `materialize` call). Rules:

* marker exists: return the stored outcome (idempotent, writes nothing);
* still decidable: P2111. The original intent can be resumed explicitly;
* offer `offered` but not decidable: offer -> `stale` (or `expired` if its own lifetime ended) with `operation=op`; proposal -> `expired`
  if pending; marker `orphaned`;
* offer terminal, never bound to an operation: marker `orphaned`, offer untouched;
* offer consumed or bound to ANOTHER operation: marker `duplicate`, nothing else changes;
* not an override intent P2110; foreign epoch or unknown operation 42501.

**Stale/expired is terminal only for that offer.** The only rows recovery updates are that offer and its own proposal. An unrelated
offer, proposal or occurrence is not read for update. The fresh-review path after a terminal offer is `reoffer_override`
(new proposal, new request identity, new offer over the current conflict set) or a new `offer_override` after `cancel_offer`.

## 3. Eleven crash boundaries

| # | Boundary | Durable state at the crash | Outcome / how it is closed | Test |
|---|---|---|---|---|
| B1 | before `journal.begin` | nothing | restart from the beginning | JR-01 (NOT-DB) |
| B2 | after file `begin`, before attestation | file intent only | no DB intent: no mutating function runs (`require_journal_intent`, 0019:57). The file side must abort or re-attest (external, out of scope) | JR-01 (NOT-DB) |
| B3 | after attestation, before the DB transaction | DB intent, no marker | state `attested`; an explicit same-operation resume can apply it | JR-02, JR-08 |
| B4 | inside the DB transaction | rolled back: as B3 | counts identical to before | JR-04, JR-05 |
| B5 | after DB commit, before the outcome read | marker | `journal_operation_outcome` returns it; `reconcile_committed` finalizes the file | JR-09, JR-10 |
| B6 | after the outcome read, before `finish` | marker, file at intent | same as B5 | JR-10 |
| B7 | after `finish(commit)` | marker and file commit | complete; recover returns the stored outcome | JR-11, JR-12 |
| B8 | attested, then proposal/offer lifetime ends while down | DB intent, no marker, not decidable | `orphaned` -> `recover_override_intent` -> marker `orphaned`, offer `expired`/`stale`, proposal expired | JR-13..JR-21 |
| B9 | attested, offer taken by another operation | two intents, one marker | second is `orphaned` -> marker `duplicate`; winner untouched | JR-22..JR-26 |
| B10 | after the recovery marker, before `finish` | recovery marker | `journal_operation_outcome` returns `orphaned`; `reconcile_committed` finalizes | JR-20 |
| B11 | restore (authority epoch changes) while an intent is open | intent of the old epoch | state `fenced`; the reader refuses it (`original["authority_epoch"] != head`); never closed by this function | LC-85/86 (prepared) |

`cancel_offer` never discards a pending attested intent: with an intent in `attested` state it raises P2109 (JR-27, JR-28); close the
intent first.

## 4. `journal_force_sync` coverage

0026:97-110 attaches the statement trigger `journal_sync` (sets `synchronous_commit=on` for the transaction) to 15 `beta` tables. Added in
e0034_01: `override_offer`, `override_pair`, `override_retry`, `override_inspection` and `e0034_restore.validation_run` and `e0034_restore.fence_validation`. Not covered, by
design: `beta.proposal`, `beta.occurrence` (as in 0026): their durability is the decision transaction, whose marker row in
`journal_operation` IS covered. A database that only has e0034_00 (installable on a pre-0026 archive) has no trigger on
`validation_run`. Checks: `tests/experimental_stage1/contract/journal/20_force_sync_coverage.sql` (JS-01..JS-05).

## 5. Limits

The state machine is derived from rows read at one instant; a clock-dependent state can change between a view read and a call.
The native archive fixture carries an earlier-epoch authenticated intent
and asserts that the renewed epoch fences it. The Python recovery test covers
a rolled-back write and a committed marker with an unresolved file intent.
`JournalOperations.recover_approval` coordinates exact reattestation, marker
lookup and file completion. Only an explicit resume invokes the decision
entry point. PostgreSQL execution remains pending.
