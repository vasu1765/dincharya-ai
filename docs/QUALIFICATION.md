# Dincharya qualification: the owner procedure

This is the single owner procedure (personal-use policy D26). It replaces the step lists in
`docs/engineering/TEST-INFRA-COMPLETION-02-OWNER-PROCEDURE.md`, which stays as the historical record.

- Live Dincharya stays under STOP.
- Nothing here touches the personal database, its containers or the production bot.
- Every command was checked against its argument parser at the commit named in the handoff.

See [the current evidence and Level 3 plan](engineering/FINAL-01.md) and [the spent grants](engineering/FINAL-01-GRANTS.md).
Plan rendering is offline. An old grant in the ledger cannot authorize another run.

Run from the branch `development/m2-personal-l2r`:

```bash
cd /path/to/checkout && V=$HOME/venvs/m2-context-safe/bin/python && export PYTHONDONTWRITEBYTECODE=1
FINAL="c1dc089dfda69fa9d248b2bbe5935b20f79e1b8a"                                 # integrated test revision for the original grant
LUNAR="bcad59944d917bb855b020ae893835f67549866b"              # accepted lunar successor
LUNAR_DIGEST="efe3a600457ec6cbe5d886c2719ed59b906ae4aec9d840e7a07038e2900fcee8"
CIVIL_DIGEST="295c41e98c5beeb3443ebec1cd7abbce1f63d8eb31aa4e3f27b26647b3e247d7"
```

## 1. Automated local qualification (no credentials; about 20 minutes)

Reuse [the December Telegram results and targeted review](engineering/reviews/FINAL-01-TELEGRAM.md)
for unchanged journeys. The commands below are for future authorized runs. For harness edits
start with the offline checks, which use synthetic credentials and mocked network calls.

```bash
$V -B -m unittest discover -s tests -p 'test_l2_live*.py'
```

For a changed callback path, select the relevant journeys in a disposable environment.
Omit the case filters for full qualification. Record the revision, mode, selected cases,
exit status, counts and container cleanup. Keep failed-run diagnostics private.

```bash
$V -B scripts/l2test.py --case L2-DUPLICATE-CALLBACK --case L2-STALE-CALLBACK --case L2-CONFLICT-OVERRIDE --case L2-SLOW-DUPLICATES
```

```bash
$V -B scripts/run-tests.py --timeout 3000 -q                  # exit 0 = all passed; 1 = failures; 2 = timeout
$V -B scripts/l2test.py --keep-on-failure                     # exit 0 = 24/24; 1 = a FAIL or CLEANUP-FAILED; 3 = a NOT-RUN case
docker ps -a --filter name=dincharya-l2test --format '{{.Names}}'   # must print nothing
```

For future-date Adhika changes, run the emulated guest from a clean checkout (about four minutes, no sudo):

```bash
$V -B scripts/adhika-future-date.py --out ~/adhika-check      # exit 0 = 4/4 cases and three clock checks
```

**`run-tests.py`:**
- It runs the whole offline suite with an overall timeout.
- The lunar SDK tests run only inside a bounded subprocess.
- A timeout is always reported as a FAIL, never as a pass.

**`l2test`:**
- It runs the real `dincharya.daily_live` worker against a disposable PostgreSQL 17 container, a local HTTPS Bot API
  and a scripted test user. The cases are listed in [L2_TELEGRAM_TESTING.md](L2_TELEGRAM_TESTING.md).
- **What it covers:**
  - civil and lunar scheduling, conflicts and override;
  - pause, modify and cancel;
  - stale, duplicate and slow callbacks, and a foreign user;
  - real-time reminder delivery;
  - crash and restart;
  - kill after send and an unknown outcome (each stops for inspection with no resend);
  - a disconnected transport.
- A failed run keeps its directory, with the worker logs, Bot API traffic and a table snapshot. Cleanup failure is a
  FAIL.

## 2. Live Telegram with dedicated test identities (once; about 15 minutes)

Owner-run after local qualification and exact live authorization. Never use the production bot or a personal account.
With a valid dedicated session and bot, go directly to step 3. The script drives both
the Telegram test user and the worker. The three replay journeys can encounter a
removed button, which Telegram refuses before it reaches the worker. The local
endpoint exercises worker handling of delivered duplicates and stale callbacks.

1. **Create the test identities.**
   1. In BotFather, `/newbot` creates a test bot. Note its token and username.
   2. Create a separate test Telegram account.
   3. On my.telegram.org, under API development tools, create an `api_id` and `api_hash` for that test account.
   4. From the test account, open the test bot and press Start once.
2. **Store the credentials.** This logs the test account in once (Telegram sends it a code), then writes
   `~/.config/dincharya-l2/{bot.key,telethon.json}`. The files are 0600 in a 0700 directory, and nothing is printed.

   ```bash
   $HOME/venvs/m2-context-safe/bin/pip install telethon
   $V -B scripts/l2-live-setup.py --dir ~/.config/dincharya-l2
   ```

3. **Run the automated live journey.** The real worker reaches `api.telegram.org` with normal certificate
   verification, and the database is still a disposable container.
   - **Live (18 cases):** L2-BIND, L2-LOOKUP-CIVIL, L2-LOOKUP-PANCHANG, L2-CIVIL-DAILY-APPROVE, L2-CIVIL-WEEKLY-REJECT,
     L2-CIVIL-YEARLY-APPROVE, L2-CIVIL-MONTHLY-APPROVE, L2-PREFERENCE-OFFSETS, L2-CLARIFY, L2-PAUSE-RESUME,
     L2-MODIFY-CANCEL, L2-DUPLICATE-CALLBACK, L2-STALE-CALLBACK, L2-CONFLICT-OVERRIDE, L2-LUNAR-WITHHELD,
     L2-REMINDER-DELIVERY, L2-CRASH-BEFORE-SEND-RESTART and L2-LUNAR-SCHEDULE.
   - **Local-only (6 cases, step 1):** L2-FOREIGN-ACTOR, L2-FAULT-KILL-AFTER-SEND, L2-FAULT-UNKNOWN-OUTCOME,
     L2-SLOW-DUPLICATES, L2-DISCONNECT-RESTORE and [L2-LUNAR-PAN15](engineering/LUNAR-PUBLICATION.md). Asking for one live is refused.
   - L2-LUNAR-SCHEDULE runs in its own disposable database, with the accepted lunar fixture published. Once the
     reviewed forecast has too few dates left (after 17 February 2027) it reports NOT-RUN and the run exits 3,
     never 0.
   - Exit codes are the same as step 1. A cleanup failure exits 1.

   ```bash
   $V -B scripts/l2test.py --mode live --credentials ~/.config/dincharya-l2 --keep-on-failure
   docker ps -a --filter name=dincharya-l2test --format '{{.Names}}'
   ```

   For a targeted check, append repeatable `--case` arguments to the Python command.
   The callback correction needs only `--case L2-DUPLICATE-CALLBACK --case L2-STALE-CALLBACK --case L2-CONFLICT-OVERRIDE`
   for the live replay paths. Require 3/3, exit 0 and an empty container list.

4. **Revoke.**
   1. In BotFather, `/revoke` the test bot token.
   2. In the test account, open Settings, then Devices, and end the session.
   3. Delete the credentials: `rm -r ~/.config/dincharya-l2`.

## 3. Native L1 (disposable Docker PostgreSQL; one grant per approval digest, single use)

The gate requires both `UAT_ISOLATED_ALLOW=disposable-only` and `UAT_ISOLATED_PLAN_SHA256` set to the plan's
`approval_digest`. Always render the plan first and compare its digest.

### 3a. Frozen functional successor

[FINAL-01 grants and consumption](engineering/FINAL-01-GRANTS.md) identify each revision.
Run `$V -B scripts/qualify-l1.py` offline to check the frozen export, fixture bytes, case expectations,
historical results and exact digests. The owner adopted successor 03 on 24 December 2026.
After a fresh matching grant only, use the corresponding command once. The wrapper invokes the
frozen launcher from the export and records single use. Save the returned JSON privately.
Lunar starts only on IST dates 21 December 2026 through 2 January 2027 inclusive.

```bash
UAT_ISOLATED_ALLOW=disposable-only UAT_ISOLATED_PLAN_SHA256="$LUNAR_DIGEST" \
  $V -B scripts/qualify-l1.py --run lunar-functional
UAT_ISOLATED_ALLOW=disposable-only UAT_ISOLATED_PLAN_SHA256="$CIVIL_DIGEST" \
  $V -B scripts/qualify-l1.py --run civil-functional
```

The [successor results](evidence/l1l2/native/FINAL-01-results.json) satisfy these two invocations.
Both grants are spent. When the clock expires, keep those results as historical evidence.

### 3b. Worker recovery on the same cluster

Use the [worker commands](engineering/FINAL-01-WORKER.md) on the exact granted checkout.
They read the independently qualified archive and history pins from the recovered OD-27 record.
G4 retry, G5 and G6 have already passed. Restart and natural lease expiry are distinct profiles.

## 4. Future-date VM qualification

Run the two owner commands in [FINAL-02-VM](engineering/FINAL-02-VM.md) (`scripts/vm-final02.py prepare`, then
`execute` with the two printed digests); they automate the [prepared runtime procedure](engineering/FINAL-01-VM.md) on a copy. One staged job
installs and reads back the guest services. Once sealed, `vm plans` renders the two grants
together. `vm clock` requires normal and two shifted boots. `vm run` requires successful
clock results on those media and an exact acceptance grant. Verify each phase's SQL,
application and RTC agreement, distinct clusters, guest shutdown and scratch cleanup.

## 5. What to report

Send the output of each step to the engineering handoff, or the kept failure directory if a step failed. Live rollout
is a separate owner decision under the attended release procedure, not part of qualification.
