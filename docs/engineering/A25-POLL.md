# A25 · A lower first update after a quiet week

## Observed on a synthetic adapter

Run `scripts/l2test.py --suite reliability --case RL-IDLE-CURSOR` with the maintenance lock.
The first revision of #75 demonstrated a lost request against the M9 baseline. The same case now asserts recovery.

The PG17 worker saved a preview and passed its update. The fixture stopped the disposable worker, aged its last look and the
confirmation by eight days, and moved the simulated adapter's next update below the saved number.
It queued the old button and a fresh /today. On restart the first requested offset was above both.
The local adapter removed both before returning its batch. The worker answered a control at a higher number.
Pressing the expired button again with a new update number created no occurrence. Another clean restart answered /today.

The scoped diagnostic passed in 7.2 seconds after adding the stale-button control. **The baseline lost the lower-numbered request.**
The worker asked the adapter to discard it. This case exercises one synthetic ordering. The older observed fourteen-day trial
in [BL-18](M2-FUNCTIONAL-BACKLOG.md) received the expected next number. There is no evidence of a lost personal message.

## Recovery in draft #75

[Telegram update numbering](https://core.telegram.org/bots/api#update) allows a new arbitrary sequence after a week without updates.
[The poll confirmation rule](https://core.telegram.org/bots/api#getupdates) applies even when the worker has not seen the lower update.
Start with offset zero after every restart, suspended reply or empty queue. After a durable commit the next request can confirm
the observed queue number plus one. After sixty seconds, or a backwards clock jump, probe from zero again.
Look ahead at up to 100 updates. Only one new owner action can run at a time. If the visible tail contains a lower or equal number,
probe again from zero. A repeated head can sit immediately in front of a fresh message which happens to reuse that number.
The normal daily adapter still gates the owner, bot, chat, release, version and expiry. Bounded sessions retain their original reader.

The PG17 development migration creates a small receipt per input. Identity comes from the chat and message, or the callback press id.
Only a digest of that identity, positions and completion flags go into the receipt. Distinct presses of one button still pass through the
existing per-action rules. Transport numbers may fall, request numbers stay above the existing durable floor.
Opened requests reuse their application key during journal recovery. Closed requests bypass dispatch.
Receipt completion and the gate advance in the same transaction. Failed acknowledgement keeps the Telegram request available.
A lower sequence places undated button presses behind the existing off-session guard. Confirm again with a current button if prompted.
An empty poll ends the catch-up. The bot uses the same reply and payment journals throughout.

## Evidence and limits

- Six focused offline cases cover stable message and press identities, collision, delayed confirmation, bad ids, failed release checks
  and empty polls. The existing transport compatibility check passed. The raw number gets a confirming offset only after completion.
- RL-IDLE-CURSOR passed with a lower fresh request, stale Confirm, uninterrupted high control, second restart and no scheduled action from replay.
- RL-IDLE-REPLAY initially exposed a second loss when a committed retry preceded a real request with the same number.
  The corrected worker ignored only the duplicate and replied once to the new command.
- RL-IDLE-IN-FLIGHT killed the worker after the local Telegram adapter took a reply. The same request finished after restart without a second reply.
- The PG17 case L3-POLL-UPGRADE passed in 316.1 seconds. It populated M9 with bills, learning, routine and reflection rows,
  injected failure, rolled back and compared the original schema and inventory, migrated again, verified restore, delivered the pending
  reminder once and recovered a lower request. No containers, volumes or restore scratch folders from the case remained.

This independent rehearsal starts from M9. The development suffix e0048 belongs to this draft only.
Integrate earlier optional suffixes explicitly before a shared candidate. Preserve the already qualified M7 through M9 releases.
The upgrade starts recording identities only at installation. It cannot recover updates already confirmed away or expired at the provider.
Data presented before the new ledger remains subject to existing freshness and downtime controls.
The transport tests use a local adapter and synthetic identities throughout. Live delivery needs owner-operated rollout.
