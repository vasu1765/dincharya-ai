# Dincharya qualification: the owner procedure

This is the single owner procedure (personal-use policy D26). It replaces the step lists in
`docs/engineering/TEST-INFRA-COMPLETION-02-OWNER-PROCEDURE.md`, which stays as the historical record.

- Live Dincharya stays under STOP.
- Nothing here touches the personal database, its containers or the production bot.
- Every command was checked against its argument parser at the commit named in the handoff.

Run from the branch `development/m2-personal-l2r`:

```bash
cd /path/to/checkout && V=$HOME/venvs/m2-context-safe/bin/python && export PYTHONDONTWRITEBYTECODE=1
FINAL="$(git rev-parse HEAD)"                                 # the commit you are qualifying
LUNAR="bcad59944d917bb855b020ae893835f67549866b"              # accepted lunar successor
LUNAR_DIGEST="efe3a600457ec6cbe5d886c2719ed59b906ae4aec9d840e7a07038e2900fcee8"
CIVIL_DIGEST="295c41e98c5beeb3443ebec1cd7abbce1f63d8eb31aa4e3f27b26647b3e247d7"
```

## 1. Automated local qualification (no credentials; about 20 minutes)

```bash
$V -B scripts/run-tests.py --timeout 3000 -q                  # exit 0 = all passed; 1 = failures; 2 = timeout
$V -B scripts/l2test.py --keep-on-failure                     # exit 0 = 23/23; 1 = a FAIL or CLEANUP-FAILED; 3 = a NOT-RUN case
docker ps -a --filter name=dincharya-l2test --format '{{.Names}}'   # must print nothing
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

Do this only after step 1 passes. Never use the production bot or a personal account.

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
   - **Local-only (5 cases, step 1):** L2-FOREIGN-ACTOR, L2-FAULT-KILL-AFTER-SEND, L2-FAULT-UNKNOWN-OUTCOME,
     L2-SLOW-DUPLICATES and L2-DISCONNECT-RESTORE. They need the local endpoint; asking for one live is refused.
   - L2-LUNAR-SCHEDULE runs in its own disposable database, with the accepted lunar fixture published. Once the
     reviewed forecast has too few dates left (after 17 February 2027) it reports NOT-RUN and the run exits 3,
     never 0.
   - Exit codes are the same as step 1. A cleanup failure exits 1.

   ```bash
   $V -B scripts/l2test.py --mode live --credentials ~/.config/dincharya-l2 --keep-on-failure
   ```

4. **Revoke.**
   1. In BotFather, `/revoke` the test bot token.
   2. In the test account, open Settings, then Devices, and end the session.
   3. Delete the credentials: `rm -r ~/.config/dincharya-l2`.

## 3. Native L1 (disposable Docker PostgreSQL; one grant per approval digest, single use)

The gate requires both `UAT_ISOLATED_ALLOW=disposable-only` and `UAT_ISOLATED_PLAN_SHA256` set to the plan's
`approval_digest`. Always render the plan first and compare its digest.

### 3a. Lunar successor: adoption and execution (IST dates 21 December 2026 to 2 January 2027 only)

1. Sign `docs/evidence/l1l2/LUNAR-SUCCESSOR-03-ACCEPTANCE.md`. That is the adoption.
2. Render the plan and run it:

   ```bash
   $V -B -m tools.uat.isolated --repo . --candidate "$LUNAR" --plan-mode lunar-functional plan
   # approval_digest must equal $LUNAR_DIGEST
   UAT_ISOLATED_ALLOW=disposable-only UAT_ISOLATED_PLAN_SHA256="$LUNAR_DIGEST" \
     $V -B -m tools.uat.isolated --repo . --candidate "$LUNAR" native-lunar-functional
   ```

### 3b. Civil

```bash
$V -B -m tools.uat.isolated --repo . --candidate "$LUNAR" --plan-mode civil-functional plan
# approval_digest must equal $CIVIL_DIGEST
UAT_ISOLATED_ALLOW=disposable-only UAT_ISOLATED_PLAN_SHA256="$CIVIL_DIGEST" \
  $V -B -m tools.uat.isolated --repo . --candidate "$LUNAR" native-civil-functional
```

### 3c. Worker recovery (restart on the same cluster)

The restart profile exists only from this branch, so its candidate is `$FINAL`. It needs your reviewed synthetic
worker dump and its two digests. A plan rendered without them reports `BLOCKED`.

```bash
DUMP="/path/to/reviewed-synthetic-worker.dump"; DUMP_SHA="<64 hex>"; HISTORY_SHA="<64 hex>"   # yours
$V -B -m tools.uat.isolated --repo . --candidate "$FINAL" --plan-mode civil-worker-restart \
  --worker-archive-sha256 "$DUMP_SHA" --worker-history-sha256 "$HISTORY_SHA" plan | tee restart-plan.json
RESTART_DIGEST="$($V -c 'import json,sys; print(json.load(sys.stdin)["approval_digest"])' < restart-plan.json)"
echo "$RESTART_DIGEST"                                         # review the plan, then grant exactly this digest
UAT_ISOLATED_ALLOW=disposable-only UAT_ISOLATED_PLAN_SHA256="$RESTART_DIGEST" \
  $V -B -m tools.uat.isolated --repo . --candidate "$FINAL" native-civil-worker-restart \
  --worker-archive "$DUMP" --worker-archive-sha256 "$DUMP_SHA" --worker-history-sha256 "$HISTORY_SHA"
```

- The same pattern runs `civil-worker`, `civil-worker-pre-send` and `civil-worker-unknown`.
- Each digest runs once; the launcher records it as consumed.
- OD-27 stays open until the G4-retry, G5 and G6 reports exist.

## 4. Future-date VM qualification (only for dates the real clock cannot reach)

The exact arguments are in `tools/uat/isolated/vm_bootstrap_install/README.md`. Inside the disposable VM,
distribution packages are trusted.

1. **Build the VM**, in its root console:

   First set the variables, which come from your build record: `reviewed_source`, `prepared_venv`, `inventory`,
   `copy_id`, `source_manifest`, `source_manifest_sha256`, `input_manifest`, `input_manifest_sha256` and
   `prepared_venv_python`.

   ```bash
   I="$reviewed_source/tools/uat/isolated/vm_bootstrap_install/install.py"
   python3 -B "$I" inventory --root /opt/python312 --root "$prepared_venv" --root /opt/pg17 > "$inventory"
   inventory_sha256="$(sha256sum "$inventory" | cut -d' ' -f1)"
   python3 -B "$I" residual > residual.json            # "clean": true required
   # only if residual.json lists a cluster (CLUSTER, SYSTEM_ID and CONTROL_SHA from its clusters[] entry):
   python3 -B "$I" remove-residual --cluster "$CLUSTER" --system-id "$SYSTEM_ID" --copy-id "$copy_id" --control-sha256 "$CONTROL_SHA"
   python3 -B "$I" install --copy-id "$copy_id" --source "$reviewed_source" \
     --source-manifest "$source_manifest" --source-manifest-sha256 "$source_manifest_sha256" \
     --input-manifest "$input_manifest" --input-manifest-sha256 "$input_manifest_sha256" \
     --runtime-inventory "$inventory" --runtime-inventory-sha256 "$inventory_sha256" --python "$prepared_venv_python"
   python3 -B "$I" readback > readback.json            # exit 0 required
   ```

2. **Seal it** per README §5: power off, confirm qcow2 with no backing file, record the SHA-256.
3. **Run the clock check on the host.** Both phases always run.

   ```bash
   # QEMU, QEMU_IMG, BIOS, SEALED, INPUT: absolute paths; *_SHA: their SHA-256; EMPTY_PRIVATE_DIR: a new 0700 directory
   $V -B -m tools.uat.isolated.clock_qualification run --qemu "$QEMU" --qemu-img "$QEMU_IMG" \
     --bios "$BIOS" --bios-sha256 "$BIOS_SHA" --image "$SEALED" --image-sha256 "$SEALED_SHA" \
     --input-image "$INPUT" --input-sha256 "$INPUT_SHA" --run-root "$EMPTY_PRIVATE_DIR"
   ```

PASS requires:
- **Shutdown:** exactly one guest-initiated QMP shutdown per phase.
- **Clock:** the `tsc` clocksource, and SQL, Python, realtime and RTC agreeing within 2 s.
- **Clusters:** a different PostgreSQL cluster per phase.
- **Kernel log:** complete, carrying `no-kvmclock`, with no watchdog line.

A guest whose QMP handshake fails is reaped before its media are removed, and that phase fails.

## 5. What to report

Send the output of each step to the engineering handoff, or the kept failure directory if a step failed. Live rollout
is a separate owner decision under the attended release procedure, not part of qualification.
