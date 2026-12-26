# Profile B dedicated Telegram acceptance

**NOT EXECUTED.** The Profile B entry point exits 65 before reading a grant,
opening devices or loading credentials. Independent acceptance, provisioning
and an exact OD-09 grant are pending. The [redesign contract](../../../docs/M2_L2_REDESIGN.md)
and the [assessment's adopted corrections](../../../docs/M2_L1_L2_VM_ASSESSMENT.md#independent-review-and-adopted-corrections)
govern this path. Fake tests exercise logic. Level 2 requires real Telegram
and the complete 24-case oracle evidence.

## One-time owner provisioning

These are the prerequisites for the separately reviewed native adapter and
guest agents. The checked-in entry point has no native adapter.

1. Use an owner-controlled Windows/WSL principal distinct from the coding
   account and its sudo and Docker authority. Only the owner can activate
   the static systemd units or edit the artifact and grant stores. Keep the
   existing Package D path fenced. This profile uses standard systemd
   isolation and KVM. It adds no privileged helper or delegated activation.
2. Provision QEMU 8.2.2, its exact libslirp and qemu-img build, a standalone
   Debian 12.9 qcow2 base derived from the [Package B build](NATIVE-TIMESHIFT.md),
   a hash-pinned offline wheelhouse including Telethon, and a reviewed
   bootstrap. Pin exact bytes using the `ARTIFACT_FILES` inventory in
   [plan.py](vm/plan.py). Include the owner's dedicated identity deny pins.
   Store bundles under `/opt/dincharya-uat-vm/artifacts/<bundle>/` with
   root-owned, non-writable files and protected root-owned ancestors. Verify
   the effective loaded libslirp against the pin inside both role units.
3. Export the exact reviewed commit from trusted Git. Pass commit bytes and
   a snapshot of regular file contents and Git executable modes to
   `identity.assemble_input`. The approved build adapter assembles an
   unpartitioned raw ext4 image. An independent readback reconstructs the Git
   tree from the image, then the image SHA-256 and manifest SHA-256 enter the
   binding. Mount the pinned input as `ro,noload,nodev,nosuid,noexec` in each
   guest and verify the exported files and manifest before running candidate
   code through the reviewed bootstrap. The owner launcher imports from the
   immutable installed bootstrap, with isolated Python and a fixed search path.
4. Install the exact unit texts from `render_units` for one approved pair of
   IPv4 pins. Install the reviewed immutable launchers under
   `/opt/dincharya-uat-vm/bin/`. Use two distinct system UIDs and groups, with
   no login, home or supplementary groups outside the unit's KVM grant.
   Role launchers close inherited descriptors, start with a fixed clean
   environment and keep their descendants in the same invocation cgroup.
   The root admission service uses the local systemd manager. The role
   units must have no usable host control or proxy sockets, including
   abstract Unix sockets. Mask WSL interop and shared folders at the owner
   boundary if the role isolation alone cannot establish this.
5. Precreate the root-private owner store `/var/lib/dincharya-uat-vm` and its
   `pending`, `consumed` and `recovery` directories with mode 0700. Precreate
   `vm-profile.lock` as one root-owned mode-0600 regular file. The owner
   launcher for Profile A must acquire this exact inode and check for
   unresolved recovery before executing A. Never rotate the lock inode. The reviewed Package B files do not define a
   lock. This coordination must be supplied by and tested in the external
   launcher for A. Recovery and consumed records live outside systemd runtime
   directories and are preserved on restart.
6. Mask guest time-setting agents and disable guest swap, core dumps and
   hibernation. Prepare root-controlled run and role directories under
   `/run/dincharya-l2/<nonce>/<role>/` on qualified tmpfs with `noswap`.
   The role directory is setgid to its dedicated group. Role users may
   write only their own overlay, evidence media and control subdirectory.
   Keep file names and credential raw media root-controlled. Verify that
   host, guest and underlying WSL memory custody rule out swap, dumps and
   snapshots for the run. Preserve the runtime directories for attended
   containment until both cgroups are proven empty.

## Credential-free qualification

Run only under its own exact provisioning authorization. Use both role
services and the intended machine, base, binaries, pins and cgroups. Use
fresh disposable probe overlays and no Telegram credentials.

- Confirm API 12 inside both role units, KVM-only boots and simultaneous
  operation at 1,536 MiB per guest. Verify the exact installed unit
  configuration, effective service properties and ingress and egress
  cgroup-BPF attachment. Exercise real lock contention with Profile A.
- Each guest must make one allowed TCP 443 forward, separate repeated
  connections and two overlapping connections through distinct connector
  processes. Use only approved credential-free targets and traffic.
- Verify denial from the guest and the role unit for off-pin addresses, the
  other role, host and LAN, DNS, IPv6, Docker, D-Bus, WSL interop, proxies and
  abstract Unix sockets. Probe the actual routes and exposed sockets rather
  than treating a timeout as conclusive. The cgroup IP filter constrains
  addresses. The canonical slirp rule and connector enforce TCP 443.
- Verify both probe QEMUs and connectors have stopped before opening any
  owner credential descriptors. A live journey uses fresh overlays and
  media in the same reviewed role-service invocations. Check the live
  invocations, cgroups, executable and library pins, QEMU argv, standalone
  base and overlay chain, and guest read-only mount before Telegram use.
  Keep both guest Telegram agents behind the bootstrap hold until host
  boundary checks and clock sampling pass. Start the poller only after
  exclusive-consumer preflight. Refuse missing, stale or changed readback.

The [probe plan](vm/probe.py) binds witnesses to the run nonce, service names,
invocation IDs and rendered units. The native observer must capture those
facts from systemd, cgroup v2 and the approved test peers. If the host cannot
provide an effective denial witness, it remains unqualified.

## Exact owner grant

The future owner command selects `dincharya-l2@<sha256>.service`, where
`<sha256>` is the SHA-256 of the canonical owner record. The installed
reviewed plan must match every binding. The record is an owner-created
mode-0600 regular file at `pending/<sha256>.json` within the owner store.
Canonical encoding means sorted JSON keys, ASCII escaping, compact separators
and no trailing newline. [Admission](vm/admission.py) defines the exact keys.

| Record field | Binding |
| --- | --- |
| `version`, `not_before`, `expires_at`, `rotated_at` | Version 1, integer UTC seconds, full runtime within the grant and rotation within seven days of its end |
| `binding.profile`, `run` | `vm-telegram` and exactly one of `main`, `fault-presend`, `fault-unknown` |
| `candidate`, `tree`, `manifest_sha256` | Exact Git commit, Git tree and manifest bytes |
| `artifacts`, `bundle` | SHA-256 of each pinned artifact and the SHA-256 of the canonical artifact map |
| `endpoints`, `identities` | Distinct public Bot API and MTProto IPv4s, MTProto DC ID, TCP 443, dedicated bot and test-user IDs |
| `limits`, `template_sha256`, `review_sha256` | Exact run limits, pin-bound service/argv digest and independently accepted review digest |
| `consumer_custody`, `drain_start`, `recovery` | Exclusive consumer after rotation, explicit drain decision, same-run quarantine authority restricted to `fault-unknown` |

The selector supplies no authority on its own. Under the shared lock,
admission verifies the owner file and immutable artifacts, creates a durable
non-replacing consumed link, creates a fresh nonce and persists invocation
witnesses before credential loading. If the grant is consumed, a later crash
does not reopen it. An unresolved recovery record blocks admission even
with a separate new owner grant.

## Live journey boundary

Once the exact reviewed native path is authorized, deliver owner-held descriptors
only through the custody adapter, using systemd LoadCredential in a deferred
credential-loading step or owner-controlled descriptors. Place the rotated bot
token on the app disk only, and the MTProto session and API material on the
client disk only. The raw credential disk has a fixed cap, a versioned header
and a length table followed by role-ordered fields. Both are guest read-only
devices. No credentials use argv, the environment, evidence or logs. Keep Bot
API URL paths redacted, preserve TLS verification of `api.telegram.org` using
the app guest's hosts pin, and map the approved MTProto DC to its fixed guest
forward. Migration outside the approved DC is an inconclusive platform result.
Check dedicated identities, deny pins, webhook and exclusive poller state at the
appropriate preflight/postflight boundaries.

Use one derived HMAC key per role from a fresh per-run key. The reviewed
bootstrap supplies each key in the role's private control material, separately
from Telegram fields and from evidence. The Unix peer UID check and frame
authentication bind the stream to the correct role and nonce. The Oracle
implementation supplies the command/result validator and normalization adapter.

The host's monotonic clock owns deadlines. Snapshot host UTC and boot time
with both guest clocks before Telegram use and after faults. Expiry is a
960-second observation within the 5,400-second main budget.
The presend and unknown-outcome runs are capped at 1,800 and 2,400 seconds.
The unknown-outcome flow requires a transport-handoff witness holding a
settlement barrier for the exact slot/attempt and worker process generation.
The app agent verifies the same process and database at the kill. Start the
observation at verified kill and retain client retrieval across the in-flight
kill interval. After the full window, apply same-database quarantine under the
exact recovery grant and require the Oracle's full post-recovery no-resend
observation. Guest implementation and real fault timing require independent
qualification before enabling this flow.

Stop each exact service without automatic restart. Check the last invocation
IDs, pending jobs, the complete cgroup subtrees and media handles before
collecting validated evidence and removing the run media. If a role never
returns a credible invocation ID, a process is still alive, or recovery
bookkeeping is incomplete, retain the fence and media for owner containment.
An unattended retry, automatic credentialed restart or reuse of an old grant
is outside this procedure.
