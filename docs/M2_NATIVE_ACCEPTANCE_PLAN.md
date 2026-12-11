# M2 native PostgreSQL 17 acceptance plan

**PLAN ONLY. NOT EXECUTED.** Base `a0faa48`, branch `development/m2-integration-01`. Disposable PostgreSQL 17 only.
Structure follows `PG-ACCEPTANCE-PLAN-M2-CONTEXT-SAFE-01.md` in the operator directory.

## 1. Preconditions

1. Acer is under STOP. Confirm in writing whether this host is in the STOP scope. `tests/daily_feedback_delta.sh`
   pins the Docker daemon ID `44c1ef83-c50e-4ecc-8f19-4b112bc40f29`, so this host is the pinned environment, not a
   neutral one. Record host identity (hostname, `docker info` ID) before any run.
2. Never stop, restart, reconfigure, inspect-mutate or network-attach: `dincharya-personal-db-1`,
   `dincharya-personal-relay-1`, `dincharya-ai-postgres-1`, `dincharya-ai-n8n-1`.
3. Manifest gate: the harness runs `sha256sum --quiet -c docs/daily-release.sha256` first. It must be reconciled by
   a separate approved release step. Do not edit the manifest or bypass the check.
4. `REV` equals `HEAD`, clean worktree, pinned PG and app image digests present locally, pinned kernel and wheel.
5. Do not use or touch the protected restore checkout.

## 2. Suites, by group

Primary runner: `tests/daily_feedback_delta.sh <mode>` (modes `feedback`, `duration`, `preferences`, `lunar`,
`lunar-members`, `lunar-qualification`, `journal`, `completion`, `release2b`, `cloud`, `intelligence`, `calendar`).
Migrations `0001..0033` are in `database/personal/`.

| Group | Runner and files | Pass condition | Unverified |
|---|---|---|---|
| Scheduling and duration | mode `duration`: `0011`, `tests/duration_upgrade_seed.sql`, `tests/duration_acceptance.sql`; concurrent `tests/duration_concurrent.sql`, `tests/duration_concurrent_verify.sql` | every step prints PASS; overlap yields `conflict`; replacement rolls back; exactly one concurrent winner | rolling projection beyond fixtures |
| Preferences | mode `preferences`: `0013`, `tests/preference_acceptance.sql`, `tests/preference_concurrent.sql` (req 810/811), `tests/preference_verify.sql` | PASS; exactly one concurrent change applies; verify exits 0 | language and display on real Telegram |
| Reminders | `tests/test_reminder_*.py` (offline); SQL of `0033` via `tests/native_fresh_recovery.sh` | offline tests pass; migration applies | live delivery |
| Conversation safety and abort | mode `feedback`: `tests/daily_feedback.sql`; offline `tests/test_m2_context_safe.py`, `tests/test_daily_review.py` | PASS; abort writes no schedule, approval or reminder row | live message ordering |
| Conflict handling | `tests/duration_acceptance.sql`, `tests/test_conflict_disclosure.py`; if approved, `tests/overlap_approval_*.sql` | plain Confirm still returns `conflict` and expires; approval tests (if any) refuse changed sets | approval tests do not exist yet and are out of scope unless authorized |
| Lunar and calendar | modes `lunar`, `lunar-members`, `lunar-qualification`: `tests/lunar_acceptance.sql`, `lunar_concurrent_*.sql`, `lunar_verify.sql`, `lunar_members_*.sql`, `lunar_qualification_acceptance.sql`; mode `calendar`; offline `tests/m2_*.py` | PASS; verify exits 0 | external astronomical references beyond pinned kernel |
| Authorization and roles | `tests/lunar_authorization_race*.sql`, `lunar_grant_lock_*.sql`, `lunar_hardening_race_verify.sql`, `lunar_publication_race.sql`; `0017`, `0018` | race outcomes match expected single winner; no role gains rights | production role membership |
| Replay and expiry | `tests/journal_delivery_pg.sql`, `0025`; expiry cases in the duration and preference suites | replay returns stored outcome with no extra row; expired stays expired | wall-clock expiry under load |
| Recovery and restore-related | `tests/native_fresh_recovery.sh`, `tests/native_recovery_receipt.sh`, `tests/journal_*.sql`, `tests/native_*_restore.sql` against synthetic data only | restore checks pass on a freshly built disposable database | any real backup, the protected restore checkout, production restore |

Run the offline gate first: `PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -v`.

## 3. Docker isolation

Unique Compose project and labels per run; no production Compose files, `.env` or existing named volumes; no
published ports; internal network created for the run; no Telegram or other network; tmpfs data; no bot polling.

## 4. Non-interference checks (before, during, after)

Record `docker ps -aq --no-trunc`, `docker network ls`, `docker volume ls`, image IDs. Record state, start time and
restart count of the four protected containers; all unchanged afterwards. Production database and relay are
unreachable from the test network. No gateway or relay process restarted.

## 5. Cleanup checks

Remove only resources bearing the run label (`docker rm -fv`, then the network). Post-run inventory equals pre-run
inventory. Remove temporary directories. Keep only sanitized pass/fail lines, exit codes and the inventory diff;
raw logs stay local.

## 6. Acceptance criteria

- Offline suite passes, and every runner step above reports PASS or exits 0.
- Protected containers show zero change; no residual test resources.
- Manifest gate passed through approved reconciliation.
- Any deviation is documented and reviewed. Candidate SHA recorded with the evidence.

## 7. Status

**Native acceptance has not been executed. It requires separate written PM/owner authorization**, including a
decision on the Acer STOP scope and the manifest reconciliation.
