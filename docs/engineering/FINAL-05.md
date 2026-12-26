# M2-FINAL-05 · PAN-07 without KVM

26 December 2026. This supersedes the VM parts of [FINAL-04](FINAL-04.md). **Nested KVM on this laptop is retired.
Production stays under STOP and M3 stays held.**

## Result

All four future-date Adhika cases pass at `87f7a98` in a software-emulated guest, together with the clock checks at the current
time, July 2030 and August 2031. It takes about four minutes and needs no KVM, sudo or grant.
[Receipt](../evidence/l1l2/native/PAN07-emulated-87f7a98.json) (SHA-256 `4ecc5d5fe0b56e348a9e2626da30734e37be284af1983f7df0097c3743238f57`).

| Boot | Host time | Cases |
| --- | --- | --- |
| Current time | 58 s | Clocks only |
| 15 July 2030 | 107 s | ADH-TS-BIND, ADH-TS-OUT-OF-HORIZON |
| 3 August 2031 | 93 s | ADH-TS-BIND, ADH-TS-ORDINARY-MISMATCH, ADH-TS-POSITIVE: 25 August 2031 09:00 IST, one reminder at 08:45 |

The packaged runner passed in three of three complete runs: `4cea936`, `edf911c` and `87f7a98`. Repeat it from a clean checkout:

```bash
~/venvs/m2-context-safe/bin/python -B scripts/adhika-future-date.py --out ~/adhika-check
```

**Accepted by the owner on 26 December** as the OD-23 option B evidence for PAN-07 ([D27](../DECISIONS.md)).

## Why KVM failed

- **Timestamps.** Linux stamps early log lines from a coarse counter until it has calibrated the TSC. If fast calibration
  does not succeed, the log clock restarts near zero at that handoff. In the 30 calibration boots, all 17 reversals were at
  that one line and in boots without a successful fast calibration. None of the 13 successful boots reversed. The failed
  qualification shows the same line. It is a single start-up reset, not a clock running backwards.
- **Cause.** Nested virtualization delays the timer reads that fast calibration needs. One CPU does not prevent it.
- **The sealed guest could not have passed anyway.** Its out-of-horizon case expected no profile window on 15 July 2030.
  The 400-day horizon reaches 19 August 2031, so the window opening on 1 August is correctly listed, without a selectable
  day. Real PostgreSQL showed this for the first time. The product was right and refused the request. The test
  expectation is corrected. Mocked tests had hidden it.

## What changed

- `scripts/adhika-future-date.py` boots the retained Debian kernel under QEMU TCG with instruction counting. The guest
  filesystem is built in memory from the local PostgreSQL 17.11 and Python 3.12 images and a clean export of HEAD.
- The sealed guest is not reused: it contains the wrong expectation, and correcting it means a new attended installation.
- The Python, PostgreSQL, realtime, RTC, log order, watchdog, host drift, migration, scheduling and shutdown checks are the
  existing code. Guest deadlines are unchanged: the slowest guest journey used about 40 of its 280 seconds.
- **One check differs.** TCG cannot advertise the hardware `nonstop_tsc` flag, so the runner requires it to be absent. With
  instruction counting, the TSC, RTC and timers come from one virtual clock. Plain TCG failed the clock watchdog.
- **Lighter than the sealed route.** There is no sealed image, systemd journey, QMP witness or single-use grant. D26 allows this.

Codex reviewed locally: ACCEPT after one cleanup correction. Offline suite: 2,570 tests, no failures, 10 skipped.

## Failed execution

The `execute` run claimed clock grant `c6df69a3…` and then stopped, so that grant is **spent**. Adhika grant `b3ecfb48…` was
never started and cannot be used, because its clock receipt cannot exist. Do not renew either one. No QEMU process or
transient unit remains. The run directory and ledger are readable only with sudo. To confirm them:

```bash
S=/var/lib/dincharya-vm-build/final02-20261225T061627Z-fd7e7ac9
sudo ls -A $S/run-3        # expected: nothing
sudo ls $S/consumed        # expected: four .consumed files, none starting with b3ecfb48
```

## Does PAN-07 block the upgrade or Level 3?

No, and no deferral is needed. OD-22 makes all three levels conditions of **M2 exit**, not of each other. The
[Level 3 plan](FINAL-01.md#level-3-attended-plan) and the [rollout decision](../M2_ATTENDED_RELEASE.md#sole-owner-live-rollout-decision)
require a reviewed revision, a rehearsed migration, a verified restore and exact owner authority. None names PAN-07. The
approved upgrade plan stays bound to `4193236`; these changes touch tests and test tools only, so it is not re-rendered.

## Lunar publication deferral

The owner deferred real lunar publication (BL-12, BL-13) to a separately approved release step.

- **Already published.** The local receipt of 11 December records 60 of 60 rules published at `b7bc8394`, from inventory
  `7d05fac7…`, in the authority epoch that is still current. That is the reviewed 2027 Delhi window, 16 March 2027 to
  1 January 2028. The backlog had listed it as open. A read-only count on
  26 December found 120 published profiles in the personal database, so more than this window is present.
- **Deferred.** Any other window, including Adhika profiles, a refresh after 1 January 2028, and the confirmation of
  PAN-04, PAN-09, PAN-10, PAN-15 and SCH-07 on real rules.
- **Scheduling is not compromised.** Admission depends on the published profile, not on an approval date or epoch, and the
  cutover keeps the epoch. The upgrade refuses if any existing row changes. Lunar requests outside a published window are
  refused without a schedule (`LUN-NO-PUBLICATION`, `LUN-COVERAGE-GAP`). Civil scheduling does not use these profiles.

## Remaining for M2

1. Owner: run the approved [upgrade session](M2-UPGRADE-SESSION.md), then Level 3 A0 to A8.
2. Owner: BL-10, BL-11, OPS-03, OPS-06 and the OD-19 waiver record, then the M2 exit decision.
