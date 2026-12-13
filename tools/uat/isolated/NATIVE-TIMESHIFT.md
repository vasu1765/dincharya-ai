# Positive in-horizon Adhika acceptance behind a disposable VM clock (Package B)

OD-23 option B. Status: **offline engineering complete, native execution blocked on
infrastructure provisioning and exact OD-09 authorization.** No native success is claimed.

## Why a VM

The only independently qualified Adhika artifact is the pinned
`annual/adhika` profile (Amanta Bhadrapada Adhika Shukla Saptami, selected
25 Aug 2031, coverage [2031-08-01, 2031-10-15), 300 s guard). It enters the
400-day horizon only at a database clock on or after 21 Jul 2030. PostgreSQL
`clock_timestamp()` and Python both read `CLOCK_REALTIME`, which Linux time
namespaces do not virtualize. Changing the host, WSL or Docker Desktop clock,
running privileged containers, rewriting due rows, relaxing the horizon or
adding a production clock override are all prohibited. libfaketime would be
an unreviewed in-process interposer on PostgreSQL and is not a genuinely
isolated clock.

A disposable QEMU/KVM guest has its own emulated RTC. Booted with
`-rtc base=<future UTC>,clock=vm,driftfix=none`, every process in the guest
(PostgreSQL 17, the signed dispatcher, the signer and the fixture oracle)
reads one consistent future clock while the host clock is untouched and
unprivileged.

## Boundary ([timeshift.py](timeshift.py))

| Control | Enforcement |
| --- | --- |
| No network | `-nic none`, `-nodefaults`; `-netdev`, `-net`, `-device`, `-virtfs`, `-fsdev`, `-chardev`, `-monitor`, `-qmp`, `-gdb` refused. No Telegram path can exist. |
| No host clock | `clock=vm`; any `clock=host`/`clock=rt` refused. Host realtime/monotonic pairs before and after must agree within 2 s. |
| Inputs | Guest root image (pinned SHA-256, `-snapshot` discards writes) and one read-only raw input image with the exact candidate tree, migrations, fixture pack and pinned wheels (pinned SHA-256). |
| Evidence | One small writable raw image read by the host only after guest power-off. |
| Clock agreement | Guest realtime, PostgreSQL, application and signer samples agree within 2 s, fall inside the phase window and are at least 300 days from the host sample. |
| Limits | 900 s overall, 300 s child, 60 s cleanup reserve, two phases, zero retries. A blocked plan cannot be approved by its digest. |

## Phases and cases ([manifest](timeshift-adhika-manifest.json))

| Phase | Guest RTC (IST) | Window (IST, half-open) | Cases |
| --- | --- | --- | --- |
| out-of-horizon | 15 Jul 2030 09:00 | 1–20 Jul 2030 | `ADH-TS-BIND`, `ADH-TS-OUT-OF-HORIZON` |
| in-horizon | 3 Aug 2031 09:00 | 2–20 Aug 2031 | `ADH-TS-BIND`, `ADH-TS-ORDINARY-MISMATCH`, `ADH-TS-POSITIVE` |

`ADH-TS-POSITIVE` publishes through the exact reviewer/publisher roles,
sends the actual dispatcher preview, requires the qualified calculation
notice, confirms explicitly, and verifies the proposal, generic rule,
member, occurrence, reminder slots, `lunar_generic_occurrence` identity
(`bhadrapada`, `adhika`), journal binding and receipts through the existing
independent SQL/journal/receipt oracle. `ADH-TS-ORDINARY-MISMATCH` and
`ADH-TS-OUT-OF-HORIZON` require the exact existing refusal with no proposal
or occurrence. The existing present-day `LUN-ADHIKA-BOUND` case is unchanged.

## Owner provisioning (one-time, attended, separate from execution)

1. `sudo apt-get install --no-install-recommends qemu-system-x86 qemu-utils` and record `qemu-system-x86_64 --version`.
2. Grant the test account `/dev/kvm` (`sudo usermod -aG kvm vasu1765`, then a new login session).
3. Build the guest root image once, attended and networked, from a pinned Ubuntu 24.04 cloud image: PostgreSQL 17 from the PGDG repository at the version used by the pinned PG17 container, Python 3.12, the pinned `psycopg==3.2.13` wheel, NTP/`systemd-timesyncd` masked, no network configuration, no SSH keys, a first-boot unit that mounts the input image read-only, runs the guest child, writes the report to the evidence image and powers off. Record its SHA-256.
4. Supply the absolute image path and digest. Credentials, personal data and production paths are never placed in either image.

## Status

Plan renders `blocked` with the exact reasons: QEMU absent, `/dev/kvm` not
accessible to the test account, no guest image or digests. Guest child
wiring into the launcher (`plan --plan-mode adhika-timeshift`) follows
integration of Package A's launcher changes. Separate exact OD-09 grant
required; it is networkless and distinct from any Telegram grant.
