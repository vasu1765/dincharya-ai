# Independent Dincharya and Adhyayan work packages

The numbers come from [requirements A](PERSONAL-REQUIREMENTS-A.md), a December 28 assessment of M5.
[Milestone 6](M6-RELIABILITY.md#evidence) covers 1–6, 8, 9, 11, 12, 20 and 21 in code. Item 7 gained sixteen more everyday sentences in `6726ef3`. Installation and real sleep evidence are tracked in the
[owner checklist](PERSONAL-UPGRADES.md). The rest can be picked independently by frequency of use, except where a dependency is shown.

**Item 8, repeating confirmations.** Commit `fd3a45d` keeps the reminder offsets from each preview and shows them again when the rule is confirmed
or replaced. [ConfirmedRepeatTests](../../tests/test_m6_language.py) covers two offsets, none, defaults, several languages, cancellation and replacement.
[REM-01](../../tests/test_rem01_confirmation.py) covers the committed single-date rows and a confirmation without a cached preview.
The repeat detail is in memory for the latest 64 previews. After a restart, check the saved schedule in `/rules`.

## Daily operation and Telegram

| Work and files | Smallest acceptance case | Evidence |
| --- | --- | --- |
| 4, 23 · Backup copy and retention. Keep `personal-operate.py`, `daily-drive-upload.py` and `daily-retention.py` together | Simulate failed upload and mismatched read-back, one warning, then success on the next archive. Show how much space old archives use, keep the newest known good restore and report candidates. Deletion requires owner approval. | Reuse `test_daily_drive_upload.py` and `test_personal_operate.py`. Exercise retention with synthetic files only. |
| 25 · Idle Telegram restart. Inspect `daily_live.py` and cursor persistence | Simulate a week idle and a lower update number. Distinguish a new sequence from duplicate updates and old buttons. A stale Confirm cannot act. | Reliability suite, restart before and after recording the first update. Require a reproducible case before changing ordering. |
| 7, 24 · More everyday language and reply language | Add a sanitized replay per observed miss. Start with ambiguity prompts and `/help` in Hindi. Keep the existing pending question when a reply is unclear. | `tools/l2test/language.py` and the affected development corpus. Check bilingual buttons and mixed scripts. Keep unseen sets sealed. |
| 14 · History after M6 | “What did I have yesterday?” lists the correct local date. Label scheduled, delivered, held and missed separately. Preserve tomorrow's query. | Seed midnight, missed, moved, cancelled and uncertain rows. Verify on a synthetic database with read-only SQL and reliability fixtures. |
| 22 · Yearly publication | Follow [calendar refresh](CALENDAR-REFRESH.md) from the release manifest and rehearsal. 2028 data prepared. Publication due by 2 November 2027. | Owner approves actual publication. Validate coverage and continuation. |

The [M6 backup setup](M6-RELIABILITY.md#the-copy-of-the-backup-outside-the-laptop) already automates copying the newest encrypted archive after maintenance.
An authorized setup would check a disposable synthetic transfer first, then obtain upload permission before enabling nightly personal transfers.
The owner keeps the recovery key and passphrase off the laptop. Check `/status` for held messages and renewal dates and the host status for copy results.
Use the existing expiry warning and the weekly restore result for routine checks. Keep heavy jobs behind `idle-run.sh`.

## Candidate implementation tracks

All are development drafts. The five [attended releases](PERSONAL-UPGRADES.md) end at M9. Keep later schemas on the development stack.

| Package | Draft and base | Worker or test evidence | Next gap |
| --- | --- | --- | --- |
| A17 and part of A19 | #69 after M9 | Three worker journeys on existing Delhi dates. Deterministic upcoming lists and an Ekadashi explanation. | Additional festival publication, Nakshatra and Pradosh time need dated evidence. |
| A23 | #70 after M9 | Five retention checks and a synthetic three-night copy test passed. An upload failure and corrupt read-back produced one warning, then a verified copy cleared the failure. `--protect` retains a verified archive and `--summary-only` gives counts and logical bytes. | The owner controls deletion. No live backup directory was inspected. |
| A13 | #71 after M9 | e0045_00 plus e0045_01, two worker cases, reveal, duplicate rating after restart, export, populated rollback and retry. Lost answer receipts stay unrevealed in export. `/recall` is separate from `/quiz`. | Local cards only. Keep generated learning and external material deferred. |
| A24 | #72 on #69 | Saved Hindi or Hinglish for help and missing-day buttons. A one-reply English override preserved the setting. A dated tomorrow button reached a preview. | Other follow-up questions and remaining bilingual controls. |
| A14 | #73 on #71 | e0046, local midnight and retained reminder outcomes. Upgrade failure, rollback, retry, restore and single pending delivery passed with an existing study card. | Past weekdays and long history. |
| A15 | #74 after M9 | Six allocator checks. The disposable calendar created and replaced a pair atomically. A bad second receipt restored both old members and pending reminders. The earlier study report survived. The worker previewed two clocks and rejected an overlap without changing an active schedule or an earlier report. | Worker buttons skipped one Monday and moved one Saturday. A stale replacement preserved dates, reminders and the earlier report. Bind one chat confirmation to the displayed group. |
| A25 | #75 after M9 | Simulated eight-day interruption reproduced a lost /today. Lower commands, restart, number collision and uncertain sends passed. After Undo, a lower replay left the old payment removed and recorded one new payment. Both e0048 files passed rollback, retry and restore together. | A quick restart mid-drain, M9 handover at an unacknowledged receipt and withholding a stale press now have native regression cases. Keep idle state out of the M7–M9 installation pins. |
| Arogya routine steps | #76 after M9 | Read back an owner-written bilingual checklist after a restart. Export, stale edit and opt-out passed. Populated rollback, retry and restore preserved activity, payment and reflection, delivered one reminder once and accepted new steps. | Incorporate the separate e0047 migration and matching exporter in a future candidate. |

The reviewed date list, archive calculations and study preview reuse the M9 schema. A13 → A14 use one ordered chain. #75 and #76 are independent M9 development rehearsals. Integration has to compose and recheck each draft step before any later owner installation.

The local model stays deferred. See [the domain comparison](FIVE-DOMAINS.md) for scope beyond these drafts.

## Calendar and reminders

| Work and files | Acceptance and dependencies |
| --- | --- |
| 10 · Change one lunar schedule through `daily_choices.py` | Preview old and new time or offsets, require confirmation, preserve delivered history and reject stale buttons. Include paused schedules, collision and held dates. |
| 18 · Lunar end and exceptions after 10 | Bound the last date and skip one date. Distinguish moving the event from adding an advance reminder. Verify continuity across the year boundary. |
| 16 · Withheld date warning | Explain a skipped or repeated date once before it matters. Test both withheld Ekadashis in [2028](CALENDAR-REFRESH.md), restart and zero invented reminders. |
| 17 · Festival list in `daily_observance.py` | List upcoming reviewed dates in order. Add specific festivals when requested and supported by sources. Show uncertainty on disagreements. |
| 19 · Panchang replies | Add a short glossary entry for Ekadashi. Verify Nakshatra and Pradosh time against dated Delhi fixtures before displaying times. Test day boundaries. |
| G1 · Undated list | Explicit add, list, Done and Undo. Opt into one morning line. Duplicate callbacks and a restart preserve the same list. |
| G2 · Resume on date | Preview the exact local day for “pause until Monday”. Resume once after sleep. A later manual pause or cancel wins. Reuse the existing scheduler. |
| G3 · Longer notice | Preview the actual reminder date one calendar month earlier. Test the 29th–31st, leap years, ordinary and lunar schedules and past offsets. |
| G4 · Solar time | Reuse the Delhi calendar for an event at sunrise or sunset. Preview two different days. Refuse missing dates and test projection after renewal. |
| G5 · Within-day repeats | Show the bounded list for “every 2 hours from 9 AM to 7 PM” in one preview. Test overlapping dates, skip, end and cancellation. |

## Adhyayan

| Work | Acceptance and dependencies |
| --- | --- |
| 13 · Owner cards in `dincharya/adhyayan` | Add an explicit question and answer to one topic. Show the answer only after a button. One rating counts once after restart. Cover export and disabled learning. Use local cards only. |
| 15 · Two study times | Preview Monday 7 PM and Saturday 10 AM together. Confirm once. Test moving one session, duplicate times, skipped weeks and preserving previous reports on a filled database. |

Use one branch per independent change. Start with a failing example. Use the focused offline file, then the affected L2 journey.
For each database change allocate the next free migration after integration, pin it, verify export, rehearse on filled data and test rollback before cutover.
Keep synthetic fixtures and a short note of the revision, test, limits and reviewer. Serialize heavy jobs and protect nightly maintenance.
