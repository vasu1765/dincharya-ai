# Shared disposable VM infrastructure: assessment and provisioning plan

**Scope:** OD-25 Part 3, engineering authority only. Nothing was installed, no VM was started, no host clock was changed and no network contact was made. The host facts below come from read-only inspection on 14 December 2026.

## Host facts (Acer)

| Fact | Value | Consequence |
| --- | --- | --- |
| Host OS | Windows 11 **Home** Single Language; hypervisor present (WSL2/VBS) | The Hyper-V role, Hyper-V Manager and Windows Sandbox are unavailable on Home |
| CPU | i7-13700HX, 24 threads, `vmx` exposed inside WSL2 | Nested virtualization is available to WSL2 |
| Memory | 15.7 GiB host; WSL2 sees 7.7 GiB (default, no `.wslconfig`) | Two 1.5 GiB guests plus PostgreSQL fit; run profiles serially |
| Disk | 939 GiB free in WSL2 | No constraint |
| `/dev/kvm` in WSL2 | Present, `root:kvm` mode 0660; `vasu1765` is not in `kvm` | KVM works once an account is granted access |
| Kernel | 6.18 WSL2, cgroup v2, `CONFIG_CGROUP_BPF=y`, KVM modules | systemd `IPAddressAllow`/`IPAddressDeny` (cgroup-BPF egress filter) is supported |
| systemd / polkit | systemd 255 enabled in WSL; polkit 124 | Static units and a narrow polkit rule are available |
| QEMU | Not installed; Ubuntu candidate `qemu-system-x86 1:8.2.2+ds-0ubuntu1.20` | Matches B's proposed QEMU 8.2.2 pin |
| Agent account | `vasu1765` is in `sudo` and `docker` | The agent account is already root-equivalent. A separate account bounds the **VM process**, not the agents (see Package E) |

## Options compared

| Criterion | **A. QEMU/KVM inside WSL2** (recommended) | B. VirtualBox or VMware Workstation on Windows | C. Hyper-V / Windows Sandbox |
| --- | --- | --- | --- |
| Feasibility | Packages available; `/dev/kvm` present; scriptable from the existing launcher | Possible. Both run on the Windows Hypervisor Platform with reduced performance and need a Windows administrator install | **Not available** on Windows 11 Home |
| Resources | ~1.5 GiB per guest; KVM-accelerated | Similar RAM; slower nested on WHP | — |
| Isolation | `-nic none` (Profile A) or slirp `restrict=on` (Profile B). The QEMU process runs inside a locked-down systemd unit (dedicated user, no home or Docker, `ProtectSystem=strict`, `DevicePolicy=closed`) | Guest isolation is good, but host-side egress control needs Windows Firewall rules: a privileged, bespoke and separately audited surface | — |
| Clock control | `-rtc base=…,clock=vm`, `no-kvmclock`, timesync masked; already designed and reviewed in Package B | `--biossystemtimeoffset` plus disabling Guest Additions time sync; workable but less tested | — |
| Networking | Slirp `restrict=on` drops all guest egress except explicit `guestfwd` endpoints. The unit's `IPAddressDeny=any` plus `IPAddressAllow=<pinned Telegram IPv4s>` is enforced by the kernel on the QEMU process. **No nft, netns, sudoers or privileged helper** | NAT with no per-destination allowlist unless a Windows Firewall policy is added | — |
| Credential custody | Runtime-only: a per-run read-only virtual disk assembled in a 0700 tmpfs by the unit and destroyed afterwards; never argv, environment or Git | Credentials would cross into the Windows filesystem and VirtualBox shared folders | — |
| Portability | Same artifacts run on any Linux host with KVM (native Linux, other WSL2) | Tied to one Windows install | — |
| Reuse | Reuses B's reviewed launcher, guest build, clock evidence and overlays | New tooling | — |

**Recommendation: Option A.** One common base (pinned Debian 12.9 guest, QEMU 8.2.2, one launcher library) with two **independently isolated profiles**:

| | Profile A: `vm-timeshift` (networkless future date) | Profile B: `vm-telegram` (normal clock, restricted network) |
| --- | --- | --- |
| Guests | 1 (app, PostgreSQL and the in-guest oracle) | **2**: an `app` guest (bot runtime, PostgreSQL, worker) and a `client` guest (dedicated test-user driver). Separate credentials, disks and egress |
| Clock | `-rtc base=<phase>,clock=vm,driftfix=none`, `no-kvmclock`; samples guest realtime against RTC | `-rtc base=utc,clock=host`, timesync masked. Host-to-guest skew is sampled at start and end; a skew limit fails the run |
| Network | `-nic none` | `-netdev user,restrict=on,guestfwd=…` per pinned endpoint. The app guest gets the Bot API IPv4 on 443 only; the client guest gets the test account's MTProto DC IPv4 on 443 only. No DNS (guest `hosts` pins names to the guestfwd address). No guest-to-guest path |
| Host unit egress | `PrivateNetwork=yes`, `RestrictAddressFamilies=AF_UNIX` | `IPAddressDeny=any`, with `IPAddressAllow=` set to the same pinned IPv4s; `RestrictAddressFamilies=AF_UNIX AF_INET` |
| Credentials | None | Bot token only on the app guest's credential disk; the MTProto session only on the client guest's disk. Both are built by the unit from owner 0600 files; the agent never reads them |
| Evidence | Evidence drive per phase (existing B design) | An evidence drive per guest, collected after shutdown. The host-side oracle joins the client transcript to app SQL, journal and receipts |

The profiles share code and the base image only. Each run uses fresh qcow2 overlays, fresh credential and evidence disks, its own unit instance and its own approval digest. Profile A cannot reach a network, and Profile B never receives a shifted clock. Isolation between the profiles does not depend on the guests.

## Why this removes Package D's privileged surface

D's host-netns design needed a root helper, an nft table, a `sudoers` grant and namespace pinning. Those were the source of the final review's Blocker and of F2, F3 and F5. Under Profile B:

- Egress is enforced twice without bespoke code: slirp `restrict=on` limits the guest to forwards only, and cgroup-BPF `IPAddressAllow` limits the QEMU process to the pinned IPs.
- Run identity is the unit instance (`vm-telegram@<approval-digest>`), not a mutable namespace.
- Cleanup ownership is the unit's control group (`KillMode=control-group`, `RuntimeMaxSec`). Overlays and credential disks live in the unit's private `RuntimeDirectory=` and go when the unit ends.

## One-time owner provisioning (privileged; not performed)

1. `apt install qemu-system-x86=1:8.2.2+ds-0ubuntu1.20 qemu-utils`, recording executable SHA-256s.
2. Create the `dincharya-uat-vm` system account: no login, no home, not in `docker`, `kvm` only through the unit's `SupplementaryGroups=`.
3. Install two **static** root-owned units, `dincharya-vm-timeshift@.service` and `dincharya-vm-telegram@.service`, with the fixed properties above. Their `ExecStart` is the root-owned, read-only verified launcher export.
4. Install one polkit rule letting `vasu1765` start and stop only those two unit templates. This replaces per-run `sudo` and adds no shell, helper or `sudoers` entry. The unit verifies the approval digest named by the instance and consumes the OD-09 grant itself.
5. Build the pinned guest base once (Package B § Pinned build), plus the Profile B Python wheelhouse: the existing runtime lock plus `telethon`, hash-pinned.
6. Profile B only: provision the dedicated Telegram test-user account and session (owner, outside agent context), its numeric IDs, the deny-pins file, the re-rotated bot token, and the owner-verified Bot API and DC IPv4s.

## Residual risks that need provisioning-time verification (fail-closed)

- **WSL2 nested KVM** stability and timing under load. Every run already has 900/300/60 s bounds, and acceptance never relies on a wall-time budget below them.
- **guestfwd semantics in QEMU 8.2:** whether connections are made per connection (`cmd:` form) or once (chardev form). The probe must demonstrate one connection per forward and refusal of any non-forwarded destination before the profile is renderable.
- **IPAddressAllow** enforcement inside WSL2. The probe must show a refused connection to a non-pinned address from inside the unit.
- **Wallclock leak.** `no-kvmclock` and B's realtime-to-RTC sample already fail closed if the guest wallclock follows the host.
- Telegram may move the test account to another DC (`*_MIGRATE`). The client treats migration as INCONCLUSIVE-PLATFORM and never widens the allowlist at run time.

## Independent review and adopted corrections

The [Codex review](evidence/l1l2/VM-review-codex-cycle0.md) found the design **VIABLE-WITH-CORRECTIONS**. Every correction below is adopted and supersedes the conflicting text above.

1. **No agent activation path (Blocker).** The polkit rule in provisioning step 4 is **withdrawn**. Only the owner activates the units, and the agent account has no grant to start them. Each run is started by one owner-issued command naming the exact unit instance. A trusted admission step inside the unit verifies an owner record before it loads QEMU or any credential. That record binds the profile, immutable artifacts, endpoints, identities, limits and expiry. The step consumes the record atomically and takes a cross-profile lock. The digest only selects the run; it carries no authority. Each run records a fresh nonce and the systemd invocation IDs. **Residual:** `vasu1765` has `sudo` and `docker`, so an agent that can use them can defeat any host boundary. Full separation needs a separate owner-controlled principal. This remains an owner decision, recorded with Package E.
2. **Per-role egress (Blocker).** The app and client guests get separate UIDs, units, cgroups and slirp instances. Each `guestfwd` uses the `cmd:` form with a fixed, bounded, unprivileged connector per connection. The connector dials only its pinned IPv4 on TCP 443; chardev backends are not used. QEMU **and libslirp** are pinned. Before any credential is loaded, a credential-free probe must:
   - verify that the BPF filters are actually attached, for ingress and egress;
   - show allowed, repeated and concurrent connections succeed;
   - show denial of off-pin, cross-role, host and LAN, DNS and IPv6 paths.

   The unit removes inherited sockets and access to the host proxy, Docker, D-Bus and WSL interop sockets.
3. **Clock (High).** Profile A also disables the KVM paravirtual clock in the QEMU CPU model (`-cpu host,-kvmclock`), in addition to the guest's `no-kvmclock`. Its clocks are verified at point of use. Both Profile B guests are verified against host UTC before Telegram use and after each fault. Skew or a suspend makes the run INCONCLUSIVE.
4. **Custody and cleanup (High).** Credentials are injected only after admission and the boundary checks: the bot token to the app guest only, the MTProto session and API material to the client guest only. They arrive by systemd credentials or owner file descriptors, never by argv, environment, agent context or evidence. Bot API URL paths are redacted. Secret media are excluded from swap, dumps and snapshots. Both QEMUs and every connector descendant must be shown gone before media are removed. A sanitized recovery record kept outside `RuntimeDirectory=` fences later runs while cleanup is unproven.
5. **Fault control (Blocker).** Profile B gets a bounded, non-networked control and witness channel (virtio-serial to the host). Through it the host can:
   - kill the exact worker after witnessed transport handoff and before durable settlement, while the client and database stay alive;
   - observe from the verified kill;
   - run the grant-bound recovery on the same database;
   - prove quarantine with no resend through the post-recovery window.

   Pre-send drops D's expectation of later delivery. Profile B has its own finite budgets: the 960 s expiry case exceeds Profile A's 900 s cap.
6. **Feasibility (High).** KVM access (`/dev/kvm` and API 12), a bounded boot inside the actual unit, and the two-guest memory budget must be shown by credential-free probes under separate provisioning authority. The `/dev/kvm` node was visible in the coordinator shell but not inside the reviewer's sandbox. VirtualBox or VMware on the Windows Hypervisor Platform stays the documented fallback, needing its own clock, firewall and custody qualification.

**Assessment verdict:** feasible. Part 4's redesign may proceed on this architecture, offline. Provisioning, probes and any VM execution need separate exact owner authority.

## OD-26 comparison for Acer

Keep the two normal-clock Telegram guests and allocate the time-shift guest
sequentially. Existing role separation gives QEMU, slirp, the pinned connector
and the host cgroup distinct enforcement identities. A single normal-clock
guest could qualify only if a privileged guest supervisor is treated as a
reviewed trust boundary and demonstrably enforces every control below. The
shared guest kernel and guest administrator would be common to the token,
the MTProto session, the application and the evidence collector. Host cgroup
egress rules on one QEMU process would allow both destinations and could not
establish per-role denial by themselves. A single-guest build is a material
change that needs new independent review.

| Normal-clock model | Resource envelope | Consequence |
| --- | --- | --- |
| Two guests together | 2 × 1,536 MiB and 2 vCPU each. PostgreSQL and the app share the app allotment. Budget a further 512 MiB per guest on WSL2 for QEMU and connector overhead, and measure it with both guests booted. | Starting estimate 4 GiB inside WSL2. Preserve separate kernel, credential media, cgroup and egress throughout the journey. |
| One guest, concurrent confined roles | Starting estimate 2.5 GiB guest with a 3 GiB host-unit ceiling. Size is unqualified until SQL and both transports are loaded. | Requires independent app, test-client and read-only witness service identities, mount/PID/network namespaces, capability and device denial, separate cgroup limits and egress, and narrowly bounded fault control. Test whether killing or freezing the app leaves SQL, client and witness available. |
| Sequential allocation | 1,536 MiB for an Adhika boot. Keep both Telegram roles concurrent only within each live journey, then verify exit before the next profile. | Gives the largest predictable reduction while preserving the reviewed isolation. Cold-start probe workloads can be serial except for the mandatory simultaneous capacity and isolation probe. Suspend idle heavy agent and Docker workloads only if already safely parked. |

Use the recorded 15.7 GiB Windows and 7.7 GiB WSL2 capacity as planning
inputs. Admit the two-guest design only if the concurrent, credential-free
probe leaves at least 2 GiB WSL2 memory available and Windows retains at least
3 GiB available, without swap or deadline pressure. These are engineering
sizing targets and must be measured on Acer. This managed shell currently
does not expose `/dev/kvm`.

### Provisioning sequence

1. Under a separate attended provisioning scope, confirm Acer nested KVM,
   cgroup v2, systemd, TCP/443 cgroup BPF enforcement, platform package
   availability and a dedicated owner principal. The coding principal must
   lack sudo, Docker, service activation and access to owner-only storage.
2. Record the exact QEMU 8.2.2 package build, qemu-img, loaded libslirp,
   pinned guest image, role wheelhouses, verified immutable source/input media
   and trusted launcher hashes. Provision the fixed owner and role units once,
   with the corrected owner-only activation, separate role UIDs and
   invocation-bound scratch and custody. Use the existing Debian, PG17 and
   Python pins in the [time-shift runbook](../tools/uat/isolated/NATIVE-TIMESHIFT.md).
3. Separately authorize credential-free probes in the exact units. Check KVM
   API 12, cold boot, read-only source/media chain, process/file/FD and
   memory limits, no inherited sockets, actual ingress/egress BPF attachment,
   both role paths concurrently, rejected off-pin traffic, denied host/LAN,
   DNS and IPv6, closed credential paths between roles and no writable
   input. Use owner-provisioned synthetic endpoints under the probe grant.
   Verify persistent and concurrent connector streams, denial beyond the
   concurrency cap, fault/readback containment, exact PID-death evidence,
   empty cgroups, media teardown and interrupted-run recovery fencing.
4. Qualify Adhika separately with no virtual NIC, no host clock changes,
   no credentials, no time synchronization and its own KVM-emulated RTC.
   Verify PostgreSQL, application, signer and independent RTC at point of use.
5. After changed-path review and owner custodial setup, use a separate exact
   Telegram preflight grant to verify dedicated numeric identities, pinned
   endpoints and exclusive consumer state before any live journey grant.
   Each run and recovery action must be covered by its exact finite record.
