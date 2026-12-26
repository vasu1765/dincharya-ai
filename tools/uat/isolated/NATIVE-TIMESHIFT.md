# Positive in-horizon Adhika acceptance behind a disposable VM clock

Package B implements OD-23 option B for PAN-07. Native provisioning, independent
changed-path review and a separate exact OD-09 execution grant are pending.
The blocked plan is available offline through `timeshift.render_plan(commit)`.

## Boundary and clock evidence

The qualified Delhi Amanta Bhadrapada Adhika Shukla Saptami forecast selects
25 Aug 2031 within [2031-08-01, 2031-10-15). Its own 300-second sunrise guard and
the application's 400-day projection horizon govern both phases. Linux time
namespaces leave realtime shared with the host. The disposable guest therefore
boots with its own emulated UTC RTC and `clock=vm`. Each boot uses KVM only.

| Phase | RTC base in IST | Half-open IST window | Required cases |
| --- | --- | --- | --- |
| out-of-horizon | 15 Jul 2030 09:00 | [1 Jul, 20 Jul 2030) | Bind and horizon refusal |
| in-horizon | 3 Aug 2031 09:00 | [2 Aug, 20 Aug 2031) | Bind, ordinary refusal and Adhika approval |

During the signed `/date` exchange, the guest child samples Linux
`CLOCK_REALTIME`, PostgreSQL `clock_timestamp()`, Python
`datetime.now(timezone.utc)` in the dispatcher process, and
`/sys/class/rtc/rtc0/since_epoch`. The SQL timestamp supplies the native
dispatcher's `at`, which also supplies the signer's envelope time. The
separately read Python clock witnesses the process clock. The fixture oracle
uses the PostgreSQL IST day and the pinned forecast. Bind requires an exact
`/date` reply and independent SQL receipt, phase-window and same-IST-day
agreement within two seconds, and absolute separation of at least 300 days
from the launcher epoch. The host recomputes the proof from raw samples and
checks its own realtime and monotonic pairs across both boots.

The horizon case verifies the published forecast and the production SQL
window/day predicates at an explicit 1 Aug 2031 00:00 IST cutoff, then at the
2030 phase clock. The ordinary case runs both exact selectors at the same
PostgreSQL timestamp sampled for its refusal. The positive case exercises the
existing signed dispatcher and approval path. It checks the displayed
`25 Aug 2031 · 09:00 AM IST`, calculation notice and 15-minute reminder,
then verifies the materialized occurrence and exactly one pending reminder
due at 08:45 IST, with SQL, journal and receipt evidence. See the [case manifest](timeshift-adhika-manifest.json).

## Pinned build and provisioning

Use a separate attended build host and an owner-controlled artifact directory.
Provisioning and execution require their separately recorded OD-09 scope.
The following build inputs are proposed pins for independent review. Verify
availability and publisher checksums during provisioning, then record the
actual SHA-256 of each artifact and the complete package inventory in the
owner's build record. Blank hash fields keep the build unqualified.

| Input | Exact version or location | SHA-256 at provisioning |
| --- | --- | --- |
| x86-64 base installation media | Debian 12.9.0 Bookworm DVD 1 | `<record verified SHA-256>` |
| PostgreSQL source | 17.11, installed under `/opt/pg17` | `<record verified SHA-256>` |
| CPython source | 3.12.3, installed under `/opt/python312` | `<record verified SHA-256>` |
| Host QEMU | `qemu-system-x86_64` and `qemu-img` 8.2.2, exact package build and executable paths in provisioning record | `<record package and executable SHA-256>` |
| Guest wheels | Wheel-only subset below from the existing runtime version lock | `<record each wheel SHA-256>` |
| Final standalone guest qcow2 and read-only input raw image | Exact assembled artifact bytes, independently reviewed | `<record both SHA-256 values>` |

- Base installation media URL. [Debian 12.9.0 DVD 1](https://cdimage.debian.org/mirror/cdimage/archive/12.9.0/amd64/iso-dvd/debian-12.9.0-amd64-DVD-1.iso)
- Source release URLs. [PostgreSQL 17.11](https://ftp.postgresql.org/pub/source/v17.11/postgresql-17.11.tar.bz2), [CPython 3.12.3](https://www.python.org/ftp/python/3.12.3/Python-3.12.3.tar.xz)

1. Install a minimal x86-64 guest from the DVD with APT mirrors disabled.
   Use its fixed package set for the kernel, systemd, compiler and build
   libraries, retaining the full `dpkg-query -W` inventory. Build PostgreSQL
   with `--without-icu --without-readline --prefix=/opt/pg17` and build
   CPython with `--prefix=/opt/python312`. Verify PostgreSQL
   `server_version_num=170011` and Python 3.12.3. Build the guest venv from
   hash-pinned local wheels with pip `--no-index --require-hashes`. Pin
   `psycopg==3.2.13`, `psycopg-binary==3.2.13`, `httpx==0.28.1`,
   `httpcore==1.0.9`, `anyio==4.16.0`, `certifi==2026.10.23`,
   `h11==0.16.0`, `idna==3.20` and `typing_extensions==4.16.0`, as
   recorded in the [runtime lock](../../../telegram-gateway/requirements-m2g.txt).
2. Mask `systemd-timesyncd.service`, networking managers and time-setting
   agents. Remove installer network configuration, cloud-init, SSH services
   and keys. Keep guest interfaces loopback-only and PostgreSQL
   `listen_addresses=''`. Keep the RTC in UTC, disable KVM paravirtual
   wallclock using the guest kernel's `no-kvmclock` parameter, and verify
   `rtc0` is the emulated RTC. The runtime clock evidence controls acceptance.
   Store no personal configuration, database, or credentials in the images.
3. Pin a standalone qcow2 base with no backing file or external data file.
   Assemble the input as an unpartitioned ext4 raw image from the complete
   reviewed commit export and required public fixture files. Verify the
   export against that commit outside the candidate, hash the assembled input
   image and make both pinned files and their parent directories root-owned
   and read-only to the run account. Under the same ownership protect the
   executables, trusted bootstrap, and launch/approval record.
4. Map the generic `dincharya-uat-vm` role to the existing dedicated host
   identity `dincharya-vm-time`. Independently verify the actual account has no
   login, no writable home and no persistent `kvm` group membership. Use one
   owner-controlled transient system service with `User=dincharya-vm-time`,
   `SupplementaryGroups=kvm`, `DevicePolicy=closed`,
   `DeviceAllow=/dev/kvm rw`, `PrivateNetwork=yes`,
   `RestrictAddressFamilies=AF_UNIX`, `NoNewPrivileges=yes`,
   `CapabilityBoundingSet=`, `ProtectClock=yes`, `IPAddressDeny=any`,
   `ProtectHome=yes`, `ProtectSystem=strict`,
   `KillMode=control-group` and an exception only for its mode-0700
   `ReadWritePaths=` scratch directory. Clear inherited environment and
   disable the service's external socket access. Verify the service property
   readback and loopback-only namespace before probing. Pair
   `RuntimeMaxSec=900` with `TimeoutStopSec=5s` and `SendSIGKILL=yes`.
   The dedicated account has no access to personal storage or Docker.
5. Under the approved provisioning scope, run `timeshift.probe` in that same
   service boundary. It checks executable paths, the pinned version of both
   tools, live KVM access and API version, actual media SHA-256 values and
   the standalone base chain. Render with the probe result. Supply the
   reviewed plan digest, immutable candidate and finite window to the
   external OD-09 authority. Only the external launcher consumes the grant.
   `timeshift.approve` repeats the probe and hash calculation with the
   verified 56-file migration chain and fixture index. The checked-in
   source and offline blocked digest convey no execution authority.

## Boot, evidence and teardown under the exact grant

Run phases serially and without retries through `timeshift.run_guests`.
Each phase in the approved canonical argv has exactly three virtio drives
in this order. Monitor, serial, parallel, display and NIC are disabled. The only host channel is a private
`-qmp unix:<phase dir>/qmp.sock,server=on,wait=off` (TC03-C V-1): the host binds it to the QEMU pid (`SO_PEERCRED`)
and to the three media (`query-block`), and accepts a phase only if exactly one
`SHUTDOWN {"guest": true, "reason": "guest-shutdown"}` event was seen and no reset, panic, host-initiated or other
event. The firmware is explicit (`-bios`, pinned `bios_sha256`); the binding covers QEMU, qemu-img, firmware,
image, input, overlay and the blank evidence medium, and the final result lists every hash.

| Guest drive | Host backing | Use |
| --- | --- | --- |
| `/dev/vda` | Fresh qcow2 overlay with exact absolute backing path and format, verified against the standalone pinned base | Guest root writes confined to the overlay |
| `/dev/vdb` | Pinned raw input with `readonly=on` | Mount in the guest only with `ro,noload,nodev,nosuid,noexec` |
| `/dev/vdc` | Fresh zero-filled 65,536-byte raw image dedicated to this phase | Unmounted launch request, control-file witness and result frames |

Use the [guest build-copy installer](vm_bootstrap_install/README.md) after
independent changed-path review and explicit provisioning authorization. The
new guest implementation is `vm_bootstrap.py`. Install the reviewed first-boot
services in the separate build copy. Run a boot-ready unit
with a 60-second guest monotonic job deadline and poweroff on failure, then
a journey unit with a 300-second start deadline, both ordered before normal
login targets. The journey unit follows this contract.

1. Read `read_launch_request('/dev/vdc')`. Validate the mounted commit's
   fixture pack, manifest and ordered SQL files through `guest_inputs` before
   migration. The input image stays immutable. Initialize a fresh cluster
   on the overlay with `initdb --auth-local=trust --auth-host=reject`,
   using the dedicated guest PostgreSQL system user. Get its system ID from
   `LC_ALL=C /opt/pg17/bin/pg_controldata` on that fresh data directory.
   Write it independently through `record_cluster` before starting the
   child. The following SQL harness rechecks the ID through
   `pg_control_system()`. The two boots must produce distinct system IDs.
2. Start PostgreSQL over the private Unix socket at `/var/run/postgresql`
   with TCP disabled. Create just the candidate database (plus the standard
   maintenance databases). Confirm fresh schema, version, socket-only
   connection and control-file identity. Apply the 56 validated migrations
   in order with `psql -X -v ON_ERROR_STOP=1`, failing the journey on any
   migration error. Use the existing router function check before binding.
3. Call `run_guest_child('/dev/vdc', system_identifier)` from the candidate
   in a normal Python process with assertions enabled. It checks the witness
   and flushes the sanitized report. Stop PostgreSQL with a 15-second timeout and
   request guest poweroff only after the report is flushed. The child writes
   its report to a private staging frame; the trusted guest bootstrap validates
   the staged report, verifies clean PostgreSQL shutdown, then publishes the
   final raw frame and checks readback. Failed or timed-out units invalidate
   that frame. Make timeouts
   and failures end the attempt without re-entry. The host independently
   caps each phase from media preparation through QEMU exit at 420 seconds,
   shortens that cap to preserve 60 seconds for cleanup, and checks the
   900-second overall deadline through the outer service. On expiry it
   kills and reaps only the recorded QEMU process. Unverified exit requires
   attended containment and retains the owned phase media.

The evidence image has four fixed frames at byte offsets 0, 4096, 8192 and 61440
(65,536 bytes in total). The request and witness frames are 4096 bytes each, the report
frame is 49,152 bytes and the completion seal is 4096 bytes. Each frame contains a
four-byte big-endian length, that many ASCII JSON bytes, and zero padding. The host writes
the launch frame before boot. The trusted guest bootstrap writes the seal last: only after
PostgreSQL has stopped with the control-file state `shut down`, the report has been
published and read back. The seal binds phase, nonce, cluster system identifier, the SHA-256
of the canonical report and `postgres_state: shut down`. Failure cleanup or a flush mismatch
zeroes both the report and the seal. FINAL-02: the guest no longer requests poweroff from
inside the running journey (that stopped the unit with SIGTERM and erased a sealed run);
the journey unit's `SuccessAction=poweroff` powers off after a clean exit and ExecStopPost.
If that shutdown does not happen (or a timeout, signal or reset happens after the seal),
the host refuses the phase: it requires exactly one guest-initiated QMP `SHUTDOWN`, and its
run cleanup zeroes the evidence in every case.

CORRECTIONS-01: the launch frame (and the clock-qualification frame) also carries `binding`, the SHA-256 of
the canonical argv, the SHA-256 of QEMU, qemu-img, the guest image and the input image, the freshly created
overlay's SHA-256, the phase name and its RTC base. The seal additionally carries `request_sha256`, so the
guest-sealed record covers the binding. After QEMU exits the host witnesses completion independently of the
seal (the `wait()` status and process state must both be exactly 0 and the evidence bytes are fingerprinted),
recomputes the binding from the artifacts as they are then, requires equality, and requires the evidence to
be byte-identical to the witnessed bytes. Evidence is single use: after consumption, and on any failure,
timeout or kill, the host overwrites it with zeros (also in media retained after an unconfirmed exit). A
repeated cluster system identifier between phases is refused by both host drivers. See
`docs/engineering/TEST-INFRA-02-VM-CORRECTIONS-01.md`.

The host reads the exact-size image directly only after QEMU has exited by itself with status 0
before the phase deadline (a killed, timed-out or nonzero process is never read). It accepts
nothing without a seal that matches the report bytes it reads, so a guest killed after
publishing, a missing ExecStopPost, or an OnFailure poweroff all yield refused evidence. It
checks phase, nonce, control-file witness and report cluster ID, fixture and migration pins,
complete case results, clean child closure, and a recomputed clock proof. All phases must be
sealed; any single refusal ends the attempt. Teardown deletes only created phase media after
exit, then verifies host clock integrity. Both phases are mandatory (`run_guests` and `clock_qualification.py run`
refuse single or missing phases). The owner retains the grant and the sanitized result
outside the scratch directory.

The seal is written by the guest, so it protects against partial, stale and failed-journey
evidence, not against a malicious guest. That trust boundary is the sealed, hash-pinned image.

The guest services, installer and host ownership/cleanup checks have source-only
validation. Machine-specific pins, independent review, exact image hashes,
clock-watchdog investigation, installed-service readback and integration with
the trusted OD-09 launcher remain open.
