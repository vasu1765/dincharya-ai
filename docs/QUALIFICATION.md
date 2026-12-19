# Dincharya qualification: the owner procedure

This is the single procedure for the owner (personal-use policy D26). It replaces the step lists in
`docs/engineering/TEST-INFRA-COMPLETION-02-OWNER-PROCEDURE.md`, which stays as the historical record.
Live Dincharya stays under STOP. Nothing here touches the personal database, its containers or the production bot.

Run everything from the candidate branch `development/m2-personal-l2r`. The commands use:

```bash
PY="PYTHONDONTWRITEBYTECODE=1 $HOME/venvs/m2-context-safe/bin/python -B"
```

## 1. Offline suite and automated Telegram L2 (local, about 15 minutes; agents run this as well)

```bash
env $PY -m unittest discover -s tests            # expect OK; 10 skips
env $PY scripts/l2test.py --keep-on-failure      # expect 19/19 PASS
```

- `l2test` runs the real `dincharya.daily_live` worker against a disposable `dincharya-l2test-*` PostgreSQL 17
  container, a local HTTPS Bot API and a scripted synthetic user.
- It covers every functional case, real-time reminder delivery, crash and restart, duplicate prevention,
  unknown-outcome quarantine and cleanup.
- A failed run keeps its directory, with the worker logs, the Bot API traffic and a table snapshot. The location is
  printed.
- Case details: [L2_TELEGRAM_TESTING.md](L2_TELEGRAM_TESTING.md).

## 2. Live Telegram L2 with dedicated test identities (once, about 10 minutes)

1. Create a test bot in BotFather. Never use the production bot.
2. Create a separate test Telegram account.
3. Put both credentials in `~/.config/dincharya-l2/` (directory 0700, files 0600), as described in
   [L2_TELEGRAM_TESTING.md](L2_TELEGRAM_TESTING.md#live-mode-owner-run-one-qualification-procedure).
4. Run:

   ```bash
   env $PY scripts/l2test.py --mode live --credentials ~/.config/dincharya-l2
   ```

5. Afterwards, revoke the bot token (`/revoke`) and the test session, then delete the directory.

The fault cases already ran in step 1, so live mode skips them. Live mode has not been executed yet: report the
first run's output.

## 3. Automated L1 (disposable Docker PostgreSQL; each plan needs a grant of its own approval digest)

```bash
env $PY -m tools.uat.isolated --repo . --candidate <commit> --plan-mode <mode> plan        # prints approval_digest
UAT_ISOLATED_ALLOW=1 UAT_ISOLATED_PLAN_SHA256=<approval_digest> \
  env $PY -m tools.uat.isolated --repo . --candidate <commit> native-<mode>                # single use
```

- **Civil:** `civil-functional`.
- **Lunar:** `lunar-functional`.
  1. First sign the adoption record [LUNAR-SUCCESSOR-03-ACCEPTANCE](evidence/l1l2/LUNAR-SUCCESSOR-03-ACCEPTANCE.md).
  2. Use candidate `bcad59944d917bb855b020ae893835f67549866b` and digest `efe3a600…0fcee8`.
  3. Run it on an IST date between **21 December 2026 and 2 January 2027** inclusive.
- **Worker restart (W-04):** `civil-worker-restart`. It kills a real worker and restarts it on the same cluster, then
  checks quarantine and no resend.
  - Worker modes also take the reviewed synthetic dump: `--worker-archive-sha256 … --worker-history-sha256 …`.
  - Plan rendering takes the two digests only.
  - The native run also takes `--worker-archive <dump>`.
- **OD-27:** it stays open until the G4-retry, G5 and G6 reports exist. Never repeat a consumed grant.

## 4. VM setup and future-date clock verification (only for dates the real clock cannot reach)

1. **Build the disposable VM once**, following `tools/uat/isolated/vm_bootstrap_install/README.md`:
   1. inventory;
   2. `residual`, plus `remove-residual … --control-sha256 …` only if the scan reports a cluster;
   3. `install`;
   4. `readback`;
   5. seal.

   Inside this disposable VM, standard distribution packages are trusted as installed.
2. **Run the clock check** (both phases always run):

   ```bash
   env $PY -m tools.uat.isolated.clock_qualification run --qemu "$QEMU" --qemu-img "$QEMU_IMG" \
     --bios "$BIOS" --bios-sha256 "$BIOS_SHA" --image "$SEALED" --image-sha256 "$SEALED_SHA" \
     --input-image "$INPUT" --input-sha256 "$INPUT_SHA" --run-root "$EMPTY_PRIVATE_DIR"
   ```

   PASS means each of the following holds:
   - **Shutdown:** one guest-initiated QMP shutdown per phase.
   - **Clock:** the `tsc` clocksource, and SQL, Python, realtime and RTC agreeing within 2 s.
   - **Clusters:** a different PostgreSQL cluster per phase.
   - **Kernel log:** a complete log with `no-kvmclock` and no watchdog line.

   A guest whose QMP handshake fails is reaped before its media are removed, and that phase fails.

## 5. Cleanup and what to report

- `l2test` removes its own containers and temporary directories.
- Check that none remain:

  ```bash
  docker ps -a --filter name=dincharya-l2test
  ```

  The list should be empty.
- Report the command output, or the kept failure directory, to the engineering handoff.

Live rollout is a separate owner decision (the attended release procedure), not part of qualification.
