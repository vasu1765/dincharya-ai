# M6 reliability: design

Prepared 28 December 2026 for the recommended answers to decisions 1 to 3 of the [personal roadmap](../PERSONAL_ROADMAP.md). The owner has not answered them yet.

## The path today: one unknown answer stops everything

1. `daily_live.py:165` waits 4 seconds for Telegram. Any error counts as "unknown" (`journal_delivery.py:104`). The journal and the row in
   `beta.slot` say `uncertain`, and `journal_runtime.py:146` ends the runtime.
2. `beta.recording_ready()` (`0004:20`) is false while any `uncertain` delivery or unsettled reply exists, so every new start ends too (`daily_live.py:1796`, `:1854`).
3. An unconfirmed reply does the same: `daily_review.py:179` marks it, and the error ends the runtime.
4. A crash during a send leaves an open journal entry. `planned_cutover.py:138` then refuses every start.
5. `personal-operate.py:376` (`park`) refuses while either count is not zero. So `enable`, `renew` and maintenance refuse. `upgrade-session.py:350` refuses too.

**Existing recovery code is not needed.** `recovery_*.py`, `0023` and `reconciliation.py` prove that a message *was* sent, or restart after a restored
backup. Here nothing has to be proved: a held message stays held.

## The change

`e0041_00` adds two small tables and replaces two functions. Nothing stored changes.

| Event | New behaviour |
| --- | --- |
| Reminder with an unknown result | Held: the journal refuses a second attempt for it. The rest goes on |
| Reply with an unknown result | Marked, the update is finished, the rest goes on |
| Three unknown results in a row | No reminder is tried for 2 minutes, then again. A runtime that ends because Telegram cannot be reached is started again without limit |
| Crash during a send or reply | The next start closes that one open entry as `uncertain`, before anything else |
| Something held | One message, as soon as another message got through, otherwise after a minute: "This may not have arrived: Yoga, 6:00 AM". `/status` lists the last 7 days |
| Reminders over 5 minutes late | `beta.claim()` cancels them as before and now also notes them. One list, after everything that is due was sent |
| Message or button press from a gap | Never acted upon. One answer per gap: "I was off when you wrote. Please send it again." |
| A stop that needs the owner | One Telegram message, by the method of [M5](M5-HEALTH.md) |
| Encrypted backup | Copied after the maintenance, if switched on (below) |

**A gap** is more than 60 seconds without looking at Telegram. The database keeps the time of the last look. The gap ends when the queue is empty or a
message younger than 60 seconds is read, so a crash in between does not start a second gap.

**After waking,** the bot first asks Telegram for a sign of life, then sends reminders. Without internet no reminder is tried and held for nothing.

**Order for every message of this kind:** first the database records that it is told, then it is sent. A crash between the two loses that one message; it is
never sent twice. If Telegram certainly got nothing, the record is taken back. `/status` shows the facts in every case.

## What still stops the bot

- The journal or its tip does not verify, or an open entry other than a reminder's exists (a crash while a Confirm is being stored).
- The database refuses its checks, or the runtime ends five times in a row for a reason other than Telegram.
- STOP, `disable`, the end of the approval, failed maintenance.
- A reminder that Telegram refuses (an answer 4xx) is held like an unknown one; the bot does not try it again (D28).

An upgrade or renewal refuses while something is still open after a crash. With this release installed, `enable` for two minutes closes it. Milestone 5
cannot close it: such a crash before the upgrade to Milestone 6 still needs inspection.

## The copy of the backup outside the laptop

It is off. `daily-drive-upload.py` is ready and unchanged: it takes one encrypted archive, uploads it with rclone, reads it back and compares it. Its tests
use a stand-in for rclone. It has never run against Google Drive.

`personal-operate.py` calls it after the bot has started, once for each nightly backup, beside the running bot. It does so only if the private file
`~/.local/state/dincharya-personal/backup-copy.json` exists. A failure is told once in Telegram until a copy has passed again; the next nightly backup is
the next try. `status` and `/status` show the last copy.

What the owner provides once:

1. rclone (not installed today) and a login to Google Drive that may only see its own files (`drive.file`), in a separate configuration file of mode 0600 with
   the one section `[dincharya-drive]` and the folder in `root_folder_id`. The folder must be created with this login, by rclone; with `drive.file` it cannot see one made by hand.
2. `backup-copy.json`, mode 0600: `{"folder": "<folder id>", "config": "<absolute path>", "rclone": "<absolute path>"}`.
3. The recovery passphrase and the recovery key file somewhere other than this laptop. Without both, the copy cannot be opened.

To check at the setup: Google can end the login of a private app in "testing" after 7 days; the failure message would show that. Old copies in Drive are never deleted by
the bot.

## Evidence

Failing first: `test_reliability.py` did not import (no module), then 10 of the 64 tests of `test_personal_operate.py` failed. Then the code was written.

Full run on 28 December 2026:

| Run | Result |
| --- | --- |
| Offline, 2,871 tests in six parallel parts | 3 failures: `test_attended_operator`, `test_uat_l2r_native_graph`, `test_uat_l2r_supervisor`. A shared port and shared files; each of the three files passes alone |
| Worker suites | `m2 --m4` 24/24, `reliability` 9/9, `study` 29/29, `lunar` 20/20, `language` 35/35, `companion` 14/14 |
| `ux` | 22/24, then 24/24. After a crash during a reply the owner is now told; the test expected silence, and the next case failed because of it |
| L3 upgrades and renewal | 4/5, then the fifth alone: `L3-M6-UPGRADE` could not start its container once (Docker exit 125, cause not found) |

`L3-M6-UPGRADE` starts from a Milestone 5 database that stopped after an unknown result. `L3-RENEWAL` renews twice with a reminder that a crash left open.

Not run: any real installation, real sleep of the laptop (a stopped process stood in for it), and Google Drive.
