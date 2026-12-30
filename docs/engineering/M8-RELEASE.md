# M8 · Vittiya qualification

The [bills design](M8-VITTIYA.md) implements the owner's decisions on bills first and immediate recording with Undo.
The implementation uses the existing schedule and the occurrence before any move. Payments are entered manually in rupees,
stored as whole paise and counted by the payment date in India. The personal export includes moved dates and removed entries.
A payment never contacts a bank. Bills start off. A Done button leaves the amount open.

## Engineering evidence

On WSL, the first pinned draft passed all six Vittiya worker journeys on disposable PostgreSQL 17 and local Telegram.
L3-M8-UPGRADE passed in 318.8 seconds on a populated M7 database. It injected a failure after migration, restored the
original inventory, completed the retry and delivered the pending reminder once. Scoped containers, volumes and restore scratch directories were empty afterwards.

An independent Codex review reproduced one request getting another amount’s receipt and a retry after Undo incorrectly succeeding.
Both VI-EDITS and VI-HISTORY failed with those new assertions against the original code. Both passed after the correction.
Further cases cover older debts after re-linking, a moved date button and an ambiguous payment for a frequent rule.
The [records](M8-VITTIYA.md) explain schedule and payment semantics.

## Candidate checks

Use the source pins and the maintenance exclusions in [the handoff](CODEX-HANDOFF.md). The local PostgreSQL 17 image and synthetic worker are sufficient.
Run each heavy command through the idle runner.

```bash
python -B scripts/regenerate-release-manifest.py --check
python -B scripts/l2test.py --suite vittiya
python -B scripts/l3test.py rehearsal --case L3-M8-UPGRADE
```

## Installation sequence

After M7 acceptance, use a clean detached checkout of the qualified M8 revision. Follow the [single owner procedure](PERSONAL-UPGRADES.md#single-attended-procedure).
The expected source is e0042_00. Apply only e0043_00. The upgrade rehearses and verifies the backup on a spare database,
captures the original, checks the new schema and restores a fresh archive before cutover. Rollback belongs before cutover.
Use forward repair afterwards. Switch off with `/settings vittiya off` to hide the feature while keeping the history.

## Owner check after a separately authorized upgrade

1. Compare schedules and health. Check that /bills offers the switch. Send /settings vittiya on and confirm.
2. Track a bill against a known schedule. Verify the first date before Save. Check /bills.
3. Press Done on the reminder and check the bill stays open. Type the full amount once, verify the date and amount and try Undo.
4. Enter the correct payment. Check /bills and the year total. Verify the next morning's line if another bill is due.
5. Stop tracking the test bill and confirm the schedule stays. Switch off if desired. Earlier payments stay in the export.

No owner acceptance or live installation is recorded here.
