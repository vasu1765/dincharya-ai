# REM-01 one-off civil reminder confirmation

Orkestra run `run_61eecb7b`, candidate branch
`ork/run_61eecb7b/task_d8bbd57a`, original candidate commit
`b7685c3563af9f99dd363838c3c155a3ff4c764e`. The baseline is
`101a861f22ff2a9623afc153b929567779efd3ee`. The required changes come from
the stored Codex review in the run's SQLite record.

The normal callback goes through `LiveReview.callback_update`, the journal
gateway, and the PostgreSQL decision. The optional reminder read occurs after
the decision commits and before the reserved confirmation edit. On schema
0032 or a failed lookup, the owner sees the standard confirmation and the edit
settles through the normal receipt path. The callback continues to acknowledge
a replay without adding a journal decision or editing the confirmation again.

Migration 0033 reads committed slots for civil one-offs and excludes proposals
backed by legacy lunar, monthly Dashami, or generic lunar rules. An elapsed
offset on a materialized occurrence appears under “Already passed, not sent.”
A point appointment outside the 400-day projection horizon confirms with
“Reminders not scheduled yet (outside the projection horizon).” The fixture
checks for zero occurrences and slots in that case. The release checksum
manifest remains tied to its previously reviewed source.

## Reproduce the regressions

From the repository root, export the exact baseline source into a fresh
temporary directory. Run the three invocations from the candidate worktree.
Each starts a fresh network-disabled cluster from the pinned PG17 image and
uses a pinned application image with an in-memory Telegram recorder. The
crossing scenario uses PostgreSQL's actual clock and a relative minute
boundary, so the wait and timestamps vary by run.

```bash
git archive --format=tar --output=/tmp/dincharya-rem01-baseline-101a861.tar 101a861f22ff2a9623afc153b929567779efd3ee
mkdir -p /tmp/dincharya-rem01-baseline-101a861
tar -xf /tmp/dincharya-rem01-baseline-101a861.tar -C /tmp/dincharya-rem01-baseline-101a861
cd .orkestra/worktrees/run_61eecb7b-task_d8bbd57a-0f40c6

REM01_BASELINE_SOURCE=/tmp/dincharya-rem01-baseline-101a861 REM01_SCHEMA=32 REM01_SHOW=1 PYTHONPATH=.:tests python3 -B -m unittest -v test_rem01_confirmation.ConfirmationAgainstPostgresTest
REM01_SCHEMA=32 REM01_SHOW=1 python3 -B -m unittest discover -s tests -p test_rem01_confirmation.py -v
REM01_SCHEMA=33 REM01_SHOW=1 python3 -B -m unittest discover -s tests -p test_rem01_confirmation.py -v

docker ps -a --filter label=org.dincharya.rem01-fixture --format '{{.ID}}'
docker volume ls --filter label=org.dincharya.rem01-fixture --format '{{.Name}}'
```

The sandboxed invocation
`python3 -B -m unittest discover -s tests -p test_rem01_confirmation.py -v`
passed three offline rendering tests and marked the native class **unverified**
because the Docker daemon connection returned permission denied. The first
authorized candidate invocation reached PostgreSQL, then failed in the fixture
because the synthetic lunar draft lacked its preference snapshot. Its database
assertions were **unverified**. The fixture now loads the snapshot through the
normal read path.

## Current test entry points

The commands above record the historical acceptance source. The offline
renderer remains discoverable under `tests/test_rem01_confirmation.py`.
The seven database assertions live in
`tests/integration/rem01_confirmation_native.py` and require a separate
authorized native run. Run that file explicitly with Python from the
repository root for future scoped REM-01 native work. The Stage 1 offline
gate runs the renderer and the other offline tests.

## Disposable PostgreSQL results

All three final commands exited 0 on PostgreSQL 17.11
(`17.11-1.pgdg13+2`). The labeled container and volume checks each exited 0
with empty output.

| Source and schema | Result | Elapsed |
| --- | --- | --- |
| Baseline `101a861`, 0032 | 7 database tests passed | 37.921 s |
| Candidate, 0032 | 7 database and 3 rendering tests passed | 58.776 s |
| Candidate, 0033 | 7 database and 3 rendering tests passed | 58.411 s |

| Scenario | Slot offsets in all three runs | Candidate 0033 confirmation detail |
| --- | --- | --- |
| Approval before both reminders are due | 60 and 0 | Both reminders listed |
| Approval after the 60-minute reminder is due | 0 | At-start reminder listed and 60-minute reminder marked elapsed |
| Preview before the 60-minute reminder is due, approval after | 0 | Same as late approval |
| Civil point appointment outside the projection horizon | None | Reminder scheduling deferred because the appointment is outside the projection horizon |
| Monthly lunar rule stored as `once` | 60 and 0 on each of two occurrences | Standard confirmation |
| Reminder lookup unavailable | 60 and 0 | Standard confirmation |

The baseline and candidate on 0032 produced the standard date/time confirmation
for every case. The undefined-function probe returned SQLSTATE `42883`.
On 0033 the fixture revoked only the lookup grant and got `42501`.
Each approval settled an edit receipt against the original preview message.
Replay after both ordinary and fallback confirmations acknowledged the callback,
preserved the confirmation, and added zero journal records, slots, or reminder
attempts. The foreign sender was denied. All requested cases have a final
database-backed result.

## Adjacent regressions

Run from the candidate worktree.

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -v -p 'test_daily_review.py'
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -v -p 'test_personal_recorded.py'
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -v -p 'test_journal_runtime.py'
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -v -p 'test_migrations.py'
/tmp/tmp.mAiiog2zIi/venv/bin/python -B -m unittest discover -s tests -p 'test_daily_live_release.py' -v
/tmp/tmp.mAiiog2zIi/venv/bin/python -B -m unittest discover -s tests -p 'test_release_2b_dispatch.py' -v
python3 -B scripts/check-safe-source.py database/personal/0033_one_off_confirmation_reminders.sql dincharya/daily_review.py dincharya/personal_recorded.py tests/test_rem01_confirmation.py docs/REM01_CONFIRMATION.md
git diff --check 101a861f22ff2a9623afc153b929567779efd3ee
```

The six suites passed with 9, 9, 5, 4, 14, and 26 tests respectively. The
system interpreter lacks `httpx`. The last two suites used the existing
test virtual environment. The explicit source scan and diff check passed.
