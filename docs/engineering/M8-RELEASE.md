# M8 · Vittiya qualification

The [bills design](M8-VITTIYA.md) implements the owner's decisions on bills first and immediate recording with Undo.
The implementation uses the existing schedule and the occurrence before any move. Payments are entered manually in rupees,
stored as whole paise and counted by the payment date in India. The personal export includes moved dates and removed entries.
A payment never contacts a bank. Bills start off. A Done button leaves the amount open.

## Candidate checks

The candidate follows the M7 schema. e0043_00 adds bills, schedule links and payments and extends the settings validator.
Keep the old pins. Qualify the new chain on disposable PostgreSQL 17 before creating an installation folder.
Follow the idle runner and the maintenance window in [the handoff](CODEX-HANDOFF.md). Use the same Python as M7.

```bash
python -B scripts/regenerate-release-manifest.py --check
python -B scripts/l2test.py --suite vittiya
python -B scripts/l3test.py rehearsal --case L3-M8-UPGRADE
```

The combined candidate passed its first 223 focused tests with a fixed synthetic port replacing socket allocation in three offline harness cases.
The idle runner stopped at the local PostgreSQL 17 image check before creating a database. Docker access and native L2 and L3 remain pending.

Also run the affected M7 routine, morning, UX and preference paths. Check that the export journey counts the live payment once,
the upgrade starts from e0042 with an existing routine, rollback restores it, and a second attempt delivers the pending reminder exactly once.
SQL and disposable Telegram journeys need real execution. The owner gates follow [the sequential procedure](PERSONAL-UPGRADES.md).
Before cutover use the snapshot to roll back both schema and code. After cutover use forward recovery.

## Owner check after a separately authorized upgrade

1. Compare schedules and health. Check that /bills offers the switch. Send /settings vittiya on and confirm.
2. Track a bill against a known schedule. Verify the first date before Save. Check /bills.
3. Press Done on the reminder and check the bill stays open. Type the full amount once, verify the date and amount and try Undo.
4. Enter the correct payment. Check /bills and the year total. Verify the next morning's line if another bill is due.
5. Stop tracking the test bill and confirm the schedule stays. Switch off if desired. Earlier payments stay in the export.

No owner acceptance or live installation is recorded here.
