# FINAL-01 targeted Telegram review

**CHANGES-REQUIRED on the reviewed live adapter.** [Claude accepted the corrected adapter](FINAL-01-CLAUDE.md).
The [qualification report](../PERSONAL-L2R-LIVE-QUALIFICATION.md) identifies
the original source revision and the subsequent documentation-only checkpoint.
Claude reported 18/18 real and 23/23 local, disposable cleanup and a successful
2,417-test discovery with ten skips. Those results cover the original revision.

1. **Loop and shutdown — accept.** Client construction, authorization, event
   handlers, send, RPC and disconnect run on the background loop. Unauthorized
   startup raises on the driver and closes the session. Disconnect and thread
   join have bounded waits. The correction also constructs the raw request
   inside the press coroutine.
2. **Delayed callback errors — corrected.** In `LiveApi.user_press` the done
   callback discarded the future after 2.5 seconds even when its eventual
   result was an unexpected error. A delayed rejection of a visible control
   could therefore produce an empty replay transcript and a passing database
   check. Immediate RPC timeouts could also be mistaken for the driver's wait
   expiring. The driver now owns all pending futures and observes their results
   before reporting PASS. Only known invalid-message or invalid-data errors
   for an observed message whose latest controls lack that data become
   `callbackRefused`. Explicit Telegram callback timeouts stay diagnostic.
   The case still waits for visible edits independently of the callback.
   Duplicate, stale and override replay require no positive answer. Their
   occurrence, rule and journal checks survive a platform refusal. Local
   delivery exercises worker-side replay and slow interleavings.
3. **Reminder — accept.** The test account receives exactly one uniquely
   tagged reminder. Its rule has one sent slot in that chat. Exactly one
   sent journal outcome matches the chat and positive bot-side message ID.
   The local endpoint additionally compares the observed ID directly.
4. **Telethon regressions — accept.** Tests exercise the actual client,
   handlers and synchronous disconnect behavior with network calls mocked.
   Module teardown removes the Telethon imports it introduced. The new
   regressions delay the same RPC error for visible and removed controls
   and verify dispatcher failure propagation.

All 23 offline `test_l2_live*.py` tests passed with Telethon installed. This
sandbox blocks socket creation. A standalone background asyncio loop also
timed out waiting for a trivial cross-thread coroutine. The test driver used
a periodic 5 ms loop wakeup in memory for this run.

## Focused native acceptance

The follow-up host checks at the integrated candidate passed all four local
callback cases and all three approved Telegram cases. The local-only delay
case drove repeated presses against the worker. The three shared cases exercised
duplicate, stale and conflict replay with the dedicated account. The credential
reader was the existing harness. No personal session was used. Both dispatchers
returned zero, no case was omitted and the independent inventory showed zero
remaining test containers. [Exact case IDs](../../evidence/l1l2/native/FINAL-01-results.json).

**Disposition · ACCEPT** for the corrected delay path with the prior journey
evidence retained at its original scope. The December targeted invocations
are consumed. Session revocation remains an owner action.
