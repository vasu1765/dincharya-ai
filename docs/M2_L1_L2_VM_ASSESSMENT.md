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
