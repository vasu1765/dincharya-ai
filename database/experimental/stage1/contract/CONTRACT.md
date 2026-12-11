# Database contract for the gateway and the archive harness (EXPERIMENTAL, NOT EXECUTED, NO PARSER HAS RUN)

All functions are in schema `beta` unless stated; `personal_gateway` is the only grantee of the gateway API (e0034_09). A gateway
session must own the session lock (`beta.acquire()`); otherwise 42501 `gateway fenced`.
Column names of table-returning functions are `out_*` where they would collide with PL/pgSQL variables.

## 1. Disclosure retrieval

```
beta.ui_conflicts_v1(actor bigint, bot_id bigint, proposal_arg uuid, revision_arg integer,
                     span_start timestamptz, span_end timestamptz)
RETURNS TABLE(proposed_start timestamptz, proposed_end timestamptz, existing_id text, existing_revision integer,
              existing_title text, existing_start timestamptz, existing_end timestamptz,
              existing_offsets integer[], proposed_offsets integer[])
```
Matches `SQL_CONFLICTS` in `dincharya/conflict_disclosure_receipt.py:203` (nine columns, same order). No LIMIT; full titles; the pair
set is recomputed live by the same derivation as the offer's frozen pairs (not read back from them); a later change shows here and
makes the approval `stale`. P2105 when the proposal is not offerable, not the owner's
or its revision differs, so an empty result always means "no conflict". Defined e0034_07:70.

The Python `SqlConflictFetcher.count_conflicts` calls the matching six-argument
`beta.ui_conflicts_count_v1`. For a stored offer, use
`beta.ui_override_disclosure(actor bigint, bot_id bigint, offer_arg uuid)` to
retrieve the complete frozen pair set. The Python adapter verifies the reported
count, ordinal order and database digest before rendering. The SQL offer digest
covers the request, plan and frozen pairs. The simulation also has a separate
presentation checksum for rendered pages.

## 2. Offer, consume, cancel, inspect

```
beta.offer_override(actor bigint, bot_id bigint, p uuid)
 RETURNS TABLE(out_offer uuid, out_pairs integer, out_digest text, out_expires timestamptz)         -- e0034_04:92
beta.reoffer_override(actor bigint, bot_id bigint, stale_offer uuid, new_req bigint)
 RETURNS TABLE(out_proposal uuid, out_ticket uuid, out_offer uuid, out_pairs integer, out_digest text) -- e0034_04:144
beta.journal_override_binding(actor bigint, bot_id bigint, offer_arg uuid, origin bigint) RETURNS jsonb  -- e0034_04:184
```
**Offer-consume function (the one the unchanged Python dispatch reaches):**
```
beta.journal_decide(op uuid, actor bigint, bot_id bigint, p uuid, origin bigint, accept boolean)
 RETURNS TABLE(status text, method text, ticket uuid, title text, day date, tod time, duration_minutes integer)  -- e0034_08:50
```
It derives the offer from the attested intent (receipt equality) and calls
`beta.journal_decide_override(op uuid, actor bigint, bot_id bigint, offer_arg uuid, origin bigint)` with the same return shape
(e0034_04:209). `status` is one of `active`, `stale`, `expired`, `duplicate`, `cancelled` (override) or the ordinary statuses
(`active`, `cancelled`, `conflict`, `expired`, ...). Replay of a committed override: `beta.journal_replay_override(actor, bot_id,
offer_arg, origin, accept)` (e0034_04:281), same shape, writes nothing, returns no row when there is no committed marker.
The journal event is `approval_consumption`, decision accept; the offer is bound only through
`receipt_sha256 = e0034_restore.override_receipt(call, chat, message, offer, digest)`. An override intent with `accept<>true` is refused (42501).

```
beta.cancel_offer(actor bigint, bot_id bigint, offer_arg uuid) RETURNS boolean                    -- e0034_07:125
```
true when the offer is cancelled (now or already); false when it is already terminal otherwise. P2105 unknown offer; P2109 an approval
intent is pending for it (close with `recover_override_intent` first). The proposal is not changed.

```
beta.record_inspection(actor bigint, bot_id bigint, offer_arg uuid, page_arg integer) RETURNS boolean  -- e0034_07:104
```
Idempotent insert into `beta.override_inspection(offer,page)`; page 1..50; P2105 unless the offer is open and unexpired. The database
stores the evidence only. Whether Approve requires every page inspected is a gateway rule and is NOT enforced in SQL.

```
beta.recover_override_intent(op uuid, actor bigint, bot_id bigint) RETURNS TABLE(out_status text, out_offer uuid, out_proposal uuid)  -- e0034_07:175
beta.override_intent_state (view: operation, epoch, proposal, offer, offer_state, marker, state)                                    -- e0034_07:149
```
See `JOURNAL_RECOVERY.md`. The view has no grantee (owner/superuser only).

## 3. Restore fence and activation (e0034_00, schema `e0034_restore`)

The restore driver checks the bytes it restores and supplies their SHA-256,
a fresh recovery UUID and the exact destination database name to
`record_validation(arch, stage, archive_digest, operation_id, destination)`.
The validation row records the destination name and PostgreSQL database OID,
current authority epoch, application layout, occurrence fingerprint and
violation results.

`fence_with_validation(arch, archive_digest, operation_id, destination)` holds
the writer lock and requires enabled pre-fence authority, matching immutable
validation, matching content and zero violations before inserting its
operation association. The historical fence trigger requires that association
in the current transaction. Post-fence validation binds the same operation and
archive to the new disabled authority epoch.

The independent `activation_guard(arch)` checks the pre-fence association,
post-fence evidence on the current layout and the live validator. The
activation-review INSERT trigger binds the signed review archive digest to
the same evidence. The experimental restore copy can perform the fence.
The operational restore helper retains its original reviewed bytes.

## 4. Ordinary versus override

* An ordinary approval intent (receipt = preview-v1) can never reach `journal_decide_override`; the occurrence guard refuses every
  overlap that no offer consumed in the current transaction covers, for any writer.
* Ordinary accept with an OPEN offer: withheld (marker `withheld`, status `expired`, offer `stale`, proposal expired, nothing
  written). Ordinary reject with an open offer: offer `cancelled`. Ordinary accept without an offer: unchanged `ui_decide_v2`; a
  conflict that appears after a clean preview ends in the existing outcome `conflict`.
* No digest is computed on the ordinary path (an ordinary preview freezes none); revalidation exists only where a digest is frozen.
* Fresh review after `stale`/`expired`: `reoffer_override` (new proposal, request id, offer). After `cancelled` on a pending proposal: a new `offer_override`.

## 5. Error codes introduced

P2105 offer/disclosure unavailable; P2109 intent pending (cancel refused); P2110 not an override intent; P2111 intent still decidable;
P2001 lunar profile lacks deployment authority (guard); P0001 `generic lunar occurrence requires a new review` (guard/fence);
42501 fenced/foreign/refused; 22023 invalid argument; 25000 not READ COMMITTED.

## 6. Stage boundaries

Recurring occurrence review, notice delivery and lunar conflict approval belong
to Stages 2 and 3. Inspection and Telegram page receipt persistence still need
a real gateway repository and a restarted simulated gateway run against the
installed Stage 1 schema.
