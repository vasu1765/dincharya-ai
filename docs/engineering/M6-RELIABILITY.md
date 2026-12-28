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
| Three unknown results in a row | No reminder is tried for 2 minutes, then again; a restart does not shorten this, it is counted from the stored outcomes. A runtime that ends because Telegram cannot be reached is started again without limit |
| Crash during a send or reply | The next start settles that one reminder before anything else, see the crash points below |
| Something held | One message, as soon as another message got through, otherwise after a minute: "This may not have arrived: Yoga, 6:00 AM". `/status` lists the last 7 days |
| Reminders over 5 minutes late | `beta.claim()` cancels them as before and now also notes them. One list, after everything that is due was sent |
| Message or button press from a gap | Never acted upon. One answer per gap: "I was off when you wrote. Please send it again." |
| A stop that needs the owner | One Telegram message, by the method of [M5](M5-HEALTH.md). If it certainly was not sent, it is tried again every minute, and at every start, also while halted. An unknown outcome is not repeated |
| Encrypted backup | Copied after the maintenance, if switched on (below) |

**A gap** is more than 60 seconds without looking at Telegram. The database keeps the time of the last look. The gap ends when the queue is empty or a
message younger than 60 seconds is read, so a crash in between does not start a second gap. Every look is stored (without waiting for the disk), so a
fresh message is not taken for an old one. If the answer certainly was not sent, it is released, and the message stays in Telegram's queue and asks again.
One rest: if the database itself is lost at that moment, the release cannot be stored; the answer then counts as unconfirmed.

**After waking,** the bot first asks Telegram for a sign of life, then sends reminders. Without internet no reminder is tried and held for nothing.

**Order for every message of this kind:** first the database records that it is told, then it is sent. A crash between the two loses that one message; it is
never sent twice. If Telegram certainly got nothing, the record is taken back. `/status` shows the facts in every case.

## Never sent, or unknown

Only what Telegram did is held and passed over: no answer, a refusal, or an answer that does not match.

| Failure | The reminder | The bot |
| --- | --- | --- |
| No connection to Telegram, or STOP, before the request | Recorded as `rejected`, pending again after 30 seconds or more, five attempts at most | goes on, or ends because of STOP |
| The database or the journal refuses before the request | The same | ends, as before |
| Telegram did not confirm | Held | goes on |
| The receipt cannot be stored after the send | Held | ends, as before |

`rejected` is the only outcome after which the journal accepts another attempt, and it is written only if no request was made. After the fifth such attempt
the reminder is told and listed like a held one. If the journal itself cannot be written, `rejected` cannot be recorded either: the open entry is
closed as `uncertain` at the next start, and the reminder is held although it was never sent. That is the safe side, and the owner is told.

## Crash points of one reminder

At the start the journal and the row must name the same epoch, rule, occurrence, offset, lease and attempt. Otherwise nothing is closed and the bot stops for
inspection. The same holds for an open entry without a row and for two rows in `sending`.

| Crash after | Journal | Row | The next start |
| --- | --- | --- | --- |
| claim | no entry | `sending` | Never sent: pending again, the attempt is not counted |
| journal intent | open | `sending` | Unknown: both closed as `uncertain`, held. Whether it was sent cannot be told apart from the next three |
| reservation in the database | open | `sending` | The same |
| the send | open | `sending` | The same |
| receipt file | open | `sending` | The same |
| journal outcome `sent` or `uncertain` | closed | `sending` | Held. After `sent` it did arrive, and the owner may be told that it may not have |
| journal outcome `rejected` | closed | `sending` | Never sent: pending again, or given up after five attempts |
| outcome stored in the database | closed | `sending` | As the two lines above |
| finish | closed | final | Nothing to do |
| quarantine, before the journal outcome | open | `uncertain` | The entry is closed; the row is found by its lease |
| this settlement, between journal and database | closed as `uncertain` | `sending` | Held |

## The internet is away when a reminder is due

The runtime ends at the first look at Telegram that fails, and tries no reminder before Telegram has answered again. At most the reminder that was just due is
tried once without a connection. The host script looks for the connection every 5 seconds and then starts the runtime at once; its longer waits (15, 30 and
60 seconds) are only for a Telegram that does not answer although the internet is there. Every start clears the waiting time of the next attempt.

## Accepted limits

- A database error while the send is being reserved: the unsent reminder is held and the owner is told.
- Repeated crashes within seconds can use up the five attempts.
- Three crashes between claim and journal can cause a two-minute pause; so can three attempts in a row without a connection.
- A refusal by Telegram, such as 429, uses up the one answer of a gap.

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

After the cross-review (findings 1 to 6), failing first: 14 of the 38 tests of `test_reliability.py` and 4 of the 69 of `test_personal_operate.py`; then the
code was written. A fifth, `test_a_recovered_maintenance_is_not_told_after_a_later_stop`, already failed in the merge of M5 and M6: it expected no message at all, while
M6 tells the stop itself. Its expectation now names that one message. Both files pass, and so do the related offline files. New worker cases: `RL-CRASH-POINTS`, `RL-REFUSED`, `RL-OFF-RELEASED`; `RL-THREE` now
restarts during the pause. The new worker cases were written after the code. Single worker cases after the change: all twelve
of the reliability suite but `RL-MISSED` and `RL-PRESS-LOST` were run and pass. `RL-CRASH-AFTER-SEND` failed first and took two later cases with it: the restored count
delayed the message about trouble by a minute; it now does so only during a pause. The full run above is older than these changes.

After the second re-check (a lost connection), failing first: the host test, where the third short outage delayed the start by 110 seconds after the return, and
`RL-REFUSED`, which waited for the next attempt after a restart. `RL-OUTAGE` (230 seconds away) already passed before the change: one long outage lost nothing.
Then the whole reliability suite passed 13/13, and `L3-RENEWAL` passed. The start of the real container after an outage was not timed.

Not run: any real installation, real sleep of the laptop (a stopped process stood in for it), and Google Drive.
