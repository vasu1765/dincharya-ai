# A25 · A lower first update after a quiet week

## Observed on a synthetic adapter

Run `scripts/l2test.py --suite reliability --case RL-IDLE-CURSOR` with the maintenance lock.
This diagnostic checks for the loss on the M9 baseline. When the reader changes, change the
expectation to require one fresh read after restart and verify the old button separately.

The PG17 worker saved a preview and passed its update. The fixture stopped the disposable worker, aged its last look and the
confirmation by eight days, and moved the simulated adapter's next update below the saved number.
It queued the old button and a fresh /today. On restart the first requested offset was above both.
The local adapter removed both before returning its batch. The worker answered a control at a higher number.
Pressing the expired button again with a new update number created no occurrence. Another clean restart answered /today.

The scoped diagnostic passed in 7.2 seconds after adding the stale-button control. **The lower-numbered request was lost.**
The worker asked the adapter to discard it. This case exercises one synthetic ordering. The older observed fourteen-day trial
in [BL-18](M2-FUNCTIONAL-BACKLOG.md) received the expected next number. There is no evidence of a lost personal message.

## Requirements for a production change

The current transport supplies the durable next number as the lower bound on every poll. The simulated server filters first,
so a lower number already in the queue can disappear before the worker even sees it.
A lower number that arrives while the poll is waiting can reach the worker and hit its out-of-order guard instead.
The M6 last-look timestamp measures polling and can advance even when the owner sends nothing.

A reader needs durable time of the last consumed update and an independent identity for each new numbering epoch.
Test a crash before recording the first post-idle request, after durable recording but before acknowledging it, and after acknowledging.
Repeated owner updates must resolve once. Buttons must use the original message, epoch, version and expiry checks.
Existing proposal request ids, receipts, calendar history and payment records are immutable evidence.
A fresh transport number can collide with a real old request id. Preserve the existing monotonic record when adding a transport mapping.
Do not infer a reset from one out-of-order item. Keep this evidence separate from owner upgrade steps.
