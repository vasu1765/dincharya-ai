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

Gateway `count_conflicts(owner, bot, proposal, revision, span_start, span_end)` hook (`conflict_disclosure_receipt.py:43,269`):
the SQL half IS provided: `beta.ui_conflicts_count_v1(actor bigint, bot_id bigint, proposal_arg uuid, revision_arg integer,
span_start timestamptz, span_end timestamptz) RETURNS integer` (e0034_07:94). The Python method on `SqlConflictFetcher` is NOT
provided (no Python was edited).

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

Fence entry point: `e0034_restore.fence_with_validation(arch name) RETURNS integer` (e0034_00:295). It runs
`record_validation(arch,'pre_fence')` and then the unchanged `<arch>.fence_restore()` in one transaction; returns the pre-fence violation
count (fencing is containment and stays possible when violations exist).
Evidence requirements: `e0034_restore.install_fence_precondition(arch)` (e0034_00:327) installs trigger `e0034_prefence_evidence` on
`<arch>.recovery_epoch_fence`; a bare `fence_restore()` is refused (42501) unless the latest `pre_fence` row in
`e0034_restore.validation_run` for the current authority epoch exists and its `occurrence_sha256` equals the current
`e0034_restore.occurrence_digest(arch)` ("archive changed since pre-fence validation"), and the fence's prior epoch equals the
authority epoch. `record_validation(arch, stage)` stages: `pre_fence` (refused once fenced, 55000), `post_fence`, `activation`
(refused unless fenced and disabled).
**Activation guard name: `e0034_restore.activation_guard(arch name DEFAULT 'beta') RETURNS void`** (e0034_00:340), called as the last
statement of the replaced `beta.check_activation_plan(uuid,jsonb)` (e0034_05:163), so `activate_recovered_epoch` (0026) and
`attest_recovery_activation` (0024) both pass through it; every refusal is 42501. Pre-fence violations are never cleared by later fencing.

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

## 6. Not provided

Python gateway/adapter changes, the `count_conflicts` Python method, `occurrence_review`, per-occurrence lunar override, a notice channel,
any DB-enforced "inspection required before approve", any native execution result.
