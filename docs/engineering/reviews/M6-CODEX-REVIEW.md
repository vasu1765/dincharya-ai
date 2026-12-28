# Codex reviews of the Milestone 6 candidate, 28 December 2026

Two read-only reviews by Codex, as returned; file links are shortened. The owner asked for cross-provider reviews of significant changes.

**Result.** First review (`938786f`): eight findings; all were real and are fixed, except that finding 7 gave an ordinary error answer, not a crash. Second review (`1951a06`): no path to a
second send. Fixed after it: the wait after an outage (its defect 2) and the check of every interval (defect 4). Accepted as rare: a database error while reserving a send,
attempts used up by repeated crashes, the false pause (defect 3), and a refused answer after a gap (finding 6). They are listed in [the design](../M6-RELIABILITY.md).

## First review

I found **8 functional defects**, ordered by impact. This was a read-only review of the requested diff and its callers. I ran no tests, scripts, databases, Docker, or services.

1. **Certain — A database failure before sending can permanently lose a reminder.** `dincharya/journal_runtime.py:145`, `dincharya/journal_delivery.py:100`. If the reminder-body query times out before the Telegram call, the delivery coordinator converts the exception to `uncertain`. M6 then continues, and the reminder stays held even though the bot never tried to send it. **Minimal fix:** Catch Telegram delivery failures at the transport boundary. Propagate database, journal, and receipt-storage failures so the runtime stops for inspection.

2. **Certain — Startup can pass over a journal/database mismatch.** `dincharya/reliability.py:32`, `database/experimental/m6/e0041_00_reliability.sql:70`. If the open journal intent belongs to Yoga but the database has a different reminder in `sending`, startup closes Yoga’s intent and holds the other reminder. Both readiness checks can then pass. **Minimal fix:** Match the open intent to the database epoch, rule, occurrence, offset, lease, and attempt before settling either side. Stop on a mismatch.

3. **Certain — A restart clears the two-minute pause and can lose more reminders.** `dincharya/daily_live.py:146`, `dincharya/reliability.py:36`, `scripts/personal-operate.py:579`. Three sends time out, then polling fails. The supervisor can restart after 15 seconds. If reads recover while writes still time out, the new runtime immediately tries more reminders and holds them. **Minimal fix:** Persist the pause deadline across restarts and check it before claiming another reminder.

4. **Certain — A fresh button press can be discarded after less than a minute offline.** `database/experimental/m6/e0041_00_reliability.sql:127`, `dincharya/daily_live.py:1756`. The database saves the last poll only every 15 seconds. If the last successful poll was 14 seconds after the saved timestamp, a 48-second sleep looks like a 62-second gap. A fresh **Confirm** press is discarded. **Minimal fix:** Save the actual last successful poll time on every look, keeping the gap-answer flag separate.

5. **Certain — An owner stop notice can be lost while the laptop is offline.** `scripts/personal-operate.py:366`, `scripts/personal-operate.py:666`, `scripts/personal-operate.py:678`. If maintenance fails without internet, the supervisor halts autostart. A connection failure removes the notice record, then the supervisor exits. Nothing retries that stop when connectivity returns. **Minimal fix:** Persist a pending stop notice under a stable incident ID and retry it on connectivity recovery or the next host launch, including while halted. Keep unknown send outcomes consumed.

6. **Certain — A gap can end without its one answer even when Telegram definitely received nothing.** `database/experimental/m6/e0041_00_reliability.sql:139`, `dincharya/reliability.py:98`, `dincharya/daily_live.py:1932`. The first stale update marks the gap answered. If connecting to Telegram fails before sending, the bot marks the reply uncertain, acknowledges the update, and suppresses the answer for every remaining update. **Minimal fix:** On a definite pre-send failure, release the gap reservation and keep the update pending for retry. Preserve the reservation for unknown outcomes.

7. **Certain — A zero repeat interval can crash the bot repeatedly on the same sentence.** `dincharya/read_fields.py:523`, `dincharya/read_fields.py:585`. “Remind me every 0 weeks on Monday for 2 weeks at 8 AM” produces a zero interval and then evaluates a remainder with a zero divisor. The exception escapes before the update is acknowledged, so restarts can replay it until the failure limit. **Minimal fix:** Reject intervals below one with `Clarify` before doing span arithmetic.

8. **Certain — Yesterday’s study report can overwrite a newer revision schedule.** `dincharya/adhyayan/gateway.py:525`, `database/experimental/adhyayan/e0038_00_learning.sql:134`. Report Vectors today, then enter 100 reports for other topics in the same goal. Backfill Vectors for yesterday. The newest 100 goal records omit today’s Vectors report, so confirmation can move its revision date and step. **Minimal fix:** Check for a later report by topic ID and study date across the full history.

I found no additional defect in missed-reminder cancellation and list assembly, backup copying off by default, the e0040 → e0041 migration and rollback steps, renewal with settled holds, ordinary word counts and start days, sunrise and sunset answers, saved references, or morning-message settings.


## Second review

I found **no path to a second send of the same reminder after a successful or ambiguous send**, and no duplicate stop notice for the same problem key. I did find paths that can lose a definitely unsent reminder or delay it past five minutes.

| # | Verdict | Re-check |
|---|---|---|
| 1 | **Not fixed** | Preparation and gate failures now stop the runtime and record rejection. A database error reserving transport can still leave an unsent reminder `uncertain`. |
| 2 | **Fixed with a new problem** | Startup checks the epoch, rule, occurrence, offset, lease and attempt before closing an open entry. Recovery clears the retry time for a rejected attempt. |
| 3 | **Fixed with a new problem** | Three stored unconfirmed sends restore the pause. Restart can also create a pause after three claims that never reached Telegram. |
| 4 | **Fixed** | Every completed poll now updates the stored time, removing the stale timestamp window. |
| 5 | **Fixed** | The background run retries while halted. The lock and a fresh read under it prevent two retry workers from sending the same notice. A crash between recording the notice and sending it can still lose it, as documented. |
| 6 | **Not fixed** | Connection failures and pre-send refusals release the answer. A definite Telegram refusal such as HTTP 429 still consumes it and advances the queue. Release the ticket and retain the update for retry after Telegram’s requested delay. [reliability.py:133](../../../dincharya/reliability.py) · [daily_live.py:1944](../../../dincharya/daily_live.py) |
| 7 | **Not fixed** | A valid first interval hides an invalid second one. |
| 8 | **Fixed** | Within the accepted 100-report history limit, an earlier report preserves the newer revision date. |

### Four functional defects

1. **Certain — A reservation error can lose an unsent reminder.** If the attestor’s reservation fails while the worker connection still works, `run_once` quarantines the slot before calling Telegram. Startup closes the open intent as `uncertain`. The same loss occurs if a connection failure is journaled as `rejected` and database finalization then fails into quarantine. Record a definite rejection when reservation fails before transport, and preserve the lease for recovery when a durable rejection already exists. [journal_delivery.py:97](../../../dincharya/journal_delivery.py) · [journal_delivery.py:119](../../../dincharya/journal_delivery.py) · [0021_synthetic_journal_delivery.sql:111](../../../database/personal/0021_synthetic_journal_delivery.sql)

2. **Certain — Crash recovery bypasses retry delays.** A crash after journaling `rejected` and before database completion clears `retry_after` on restart. Repeated restarts can spend all five attempts in seconds. Apply the normal 30, 60, 120 and 240-second delays from the rejection time. With ordinary retries, attempts fall around 0, 30, 90, 210 and 450 seconds. The five-minute cutoff cancels the fifth, so a connection restored at minute four can still miss the reminder. Schedule the last eligible retry inside the cutoff. [e0041_00_reliability.sql:88](../../../database/experimental/m6/e0041_00_reliability.sql) · [0001_civil.sql:206](../../../database/personal/0001_civil.sql) · [e0041_00_reliability.sql:52](../../../database/experimental/m6/e0041_00_reliability.sql)

3. **Certain — Recovered claims can trigger a false two-minute pause.** Each crash after claim and before journal intent returns the slot to `pending`. The trigger logs each transition as an attempt, and restart counts every outcome except `sent` as a loss. Three such crashes can push a reminder already four minutes late past cancellation. Exclude undone claims from the count and persist the same failure classification the live transport uses. [e0041_00_reliability.sql:101](../../../database/experimental/m6/e0041_00_reliability.sql) · [0001_civil.sql:193](../../../database/personal/0001_civil.sql) · [daily_live.py:213](../../../dincharya/daily_live.py)

4. **Certain — Only the first interval is checked.** I reproduced `Schedule yoga every 2 days for 0 weeks at 6 AM` yielding an end date and `Schedule yoga every 2 days for 9999 years at 6 AM` raising `StopIteration`. Validate every matching interval before calculating dates. [read_fields.py:398](../../../dincharya/read_fields.py) · [read_fields.py:548](../../../dincharya/read_fields.py)

I traced the crash points from claim through finalization. A claim alone can be undone, an open intent is held, and a recorded `sent` or `uncertain` blocks replay. Only a definite rejection permits another transport attempt. This was a read-only source review with in-memory parser probes. The full offline harness could not load because `httpx` was unavailable.

