# M2-FINAL-02 · Future-date VM qualification and positive Adhika acceptance

Continues [FINAL-01-VM](FINAL-01-VM.md) from the FINAL-01 handoff `26781d8`. Civil, lunar, worker recovery and Telegram
acceptance are complete and are not repeated. No clock or Adhika grant has been issued or consumed. Production
stays under STOP.

**VM candidate (first successor) `33023687c6130c2cef1cbb84a0682c5133ed6786`, now superseded by `0959113`, below.** It was the minimal successor to the reviewed FINAL
`c1dc089` that the [owner packet](FINAL-01-GRANTS.md) named for provisioning. Independent review found that
`provision-guest.sh` ran the installer under `umask 077`. The installer's own `mkdir(0o755)` state and input
directories would then come out `0700`, and its exact `0755` check would refuse them. The bootstrap tree would also be
unreadable to the guest's `postgres` child. The script never ran, so nothing was consumed. The successor sets
`umask 022` before the installer line, and `tests/test_vm_provision_guest.py` reproduces the refusal. Relative to
`c1dc089` it changes no application, database, migration or calendar file. Its only other runtime change is the
already reviewed recovery correction `496fabe` in `native_worker.py`, which the guest does not use. The owner
re-adopts the candidate together with the two digests, because the plans and the protected checkout both bind it.

## Host access on 25 December 2026

On the Acer WSL host, the retained runtime directory and `/dev/kvm` are restricted to root and to the
`dincharya-vm-time` and `kvm` groups. The engineering account has neither group membership nor passwordless `sudo`.
Copying, booting, sealing and launching the image therefore need the owner's host password. Under the bootstrap rules
("no sudoers/polkit agent grants"), this is not worked around by changing host permissions. QEMU 8.2.2 is still at
its v3 executable pins. SeaBIOS is present. There is ample disk space (921 GB free).

## Automation reused

`scripts/vm-final02.py` extends the owner's v3 runtime automation (`resume_dincharya_vm_v3.py`) without redesigning it.

- It runs as the normal WSL user, with one `sudo -v` and then `sudo -n` for every privileged step.
- It uses the same `systemd-run` build boundary, with no network and the emulated RTC.
- The guest credentials are typed locally and never stored. They are used only to reach a root shell on the serial
  console of the disposable copy.

From there it calls the checked-in reviewed tools unchanged:

- `provision-guest.sh` and `install.py provision`, which generate the inventory, install, read back and power off;
- the existing launcher `tools.uat.isolated.vm_qualification` for `plans`, `clock`, `plan` and `run`, inside the
  service boundary from NATIVE-TIMESHIFT step 4.

No guest is configured by hand.

| Step | What the script does | Checks |
| --- | --- | --- |
| Stage (unprivileged) | `git archive` of the candidate is used both as the bootstrap source and as the guest input. A README-procedure manifest is built and used as both `source.json` and `input.json`. Two ext4 images are made: the staging disk (`source/` plus manifests) and the acceptance input (the export). | The candidate commit exists. No links or nonregular files. Offline, the export renders the blocked plan and passes `guest_inputs` (56 migrations, 27 fixture files). |
| Verify and copy | `qemu-img info` shows the retained v3 runtime is a standalone qcow2. The runtime is checked against `ca9989dc…80ab`. `qemu-img convert` creates a new standalone copy under `/var/lib/dincharya-vm-build/final02-<tag>/build/`. | The original is re-hashed after every privileged step and is never written. |
| Provision | The copy boots with no network, the staging disk read-only on `/dev/vdb`, and `-cpu host,-kvmclock`. Over the serial console the script writes the root-owned 0600 build-copy marker and runs `provision-guest.sh <copy_id> <manifest> <manifest>`. | `/usr/bin/python3` and the prepared venv exist. The installer JSON has `readback.ok=true` and status `installed-not-executed`. The guest powers itself off and QEMU exits 0. On any failure the copy is kept and only this transient unit is contained. |
| Seal | The copy is moved to `sealed/guest.qcow2` and the input to `sealed/input.raw`, both `root:root 0644` with root-owned parents. A root-owned clean checkout of the candidate is made. `run/` and `consumed/` are created as `dincharya-vm-time 0700`. `media.json` is written. | `qemu-img info --backing-chain` shows a standalone image. SHA-256 is recorded for the guest, the input and SeaBIOS `bios-256k.bin`. |
| Plans | `vm plans` runs as `dincharya-vm-time` with KVM, a loopback-only private network, no capabilities and NoNewPrivileges. | The launcher probe re-checks every pin and the protected media. Both approval digests are printed together in `APPROVAL-PACKET.txt`. |
| Execute | `vm clock` consumes the clock grant (normal UTC, July 2030, August 2031). `vm plan` must reproduce the approved Adhika digest. `vm run` then consumes the Adhika grant (out-of-horizon and in-horizon boots). | Launcher checks: guest, PostgreSQL, Python and RTC within 2 s; TSC; no watchdog warnings; no host time jump; distinct clusters; guest shutdown; empty run root. Adhika checks: bind, horizon refusal, ordinary refusal, and one 25 Aug 2031 09:00 IST occurrence with exactly one 08:45 reminder. |
| Cleanup | Read back the run root, QEMU processes, transient units, sealed media hashes and the preserved runtime hash. | Any leftover stops the run with an error. |

The state file and the sanitized evidence are written to `~/dincharya-vm-build/evidence/final02-<tag>/`. That folder
holds the build serial log without passwords, the provisioning JSON, `media.json`, the plans, the clock records, the
Adhika report and the cleanup readback. Nothing private is committed.

## Consolidated owner action

Owner involvement is limited to two terminal commands: the host password and the guest credentials, and the exact
approval of the two digests. Run both in an ordinary Acer WSL terminal from `~/dincharya-personal`, not through an agent
session; `sudo` and `getpass` need a TTY.

1. **Provision and seal** (about 10–15 minutes):
   `python3 -B scripts/vm-final02.py prepare`
   It prints the sealed image and input hashes and the two digests, and also writes them to `APPROVAL-PACKET.txt`.
2. **Approve and execute** (about 15–25 minutes; one attempt per grant, no retries). Passing the two printed digests is
   the exact approval:
   `python3 -B scripts/vm-final02.py execute --clock-grant <CLOCK_GRANT> --adhika-grant <ADHIKA_GRANT>`
3. `python3 -B scripts/vm-final02.py status` shows the result. Engineering reads `state.json` and records it in the
   grant ledger and acceptance matrix.

If step 1 stops, nothing is consumed: the copy is kept and a new attempt needs a new copy (rollback in the
[installer README](../../tools/uat/isolated/vm_bootstrap_install/README.md)). If step 2 stops, the grant that was
started is consumed and is not reused.

## Attempt 1 (25 Dec 2026, 04:44 UTC): stopped in the guest installer, nothing consumed

`prepare` verified and copied the runtime, booted the disposable copy and started `provision-guest.sh`. The installer
exited 1 within a minute, printing only `BLOCKED: guest installer failed`. The automation powered the guest off. No
QEMU process or transient unit remained. The disposable copy is kept, unchanged since the stop, at
`/var/lib/dincharya-vm-build/final02-20261225T044422Z-ec68d2a7/build/copy.qcow2`. No image was sealed and no plan or
grant was generated. The preserved runtime was re-verified before and after.

The copy cannot be read without root, so every installer stage was checked against a standard Debian 12 runtime
prepared the way the v3 automation prepared it. That found three blockers and a diagnostic gap. The first
blocker matches the immediate refusal. Candidate **`09591130b58cad976378cb6d877e053211b9947c`** corrects all of them.
`tests/test_vm_installer_final02.py` adds 12 tests, and all of them fail against the previous installer.

| Stage | Defect | Correction |
| --- | --- | --- |
| Pre-install residue scan (`provision`, and again in readback) | Debian's timer enablement links (`timers.target.wants/apt-daily.timer` and similar, created by `deb-systemd-helper`) are in no dpkg list, so they were refused as foreign scheduled jobs. | A same-named absolute link to a dpkg-owned unit file is package enablement. Unowned timers, renamed or relative links and local units are still refused. |
| Runtime readability (would have failed the **Adhika** run after its grant was consumed) | The v3 venv was built under `umask 077`. The journey runs the runtime interpreter as `postgres`, which could not import psycopg. The clock boot samples as root and would have passed. | Before the inventory pins modes, `share_runtime` grants read, and search or execute where the owner has it, on root-owned runtime entries. It never adds write, setuid or setgid, and refuses unsafe entries. |
| GRUB readback | The runtime already boots with `no-kvmclock`. Appending it to `_DEFAULT` doubled it on normal entries and missed recovery entries, so the exactly-once readback could never pass. A missing `grub.d` was also refused. | The drop-in removes every existing token and sets it once in `GRUB_CMDLINE_LINUX`. Tested with dash across all base configurations. A missing `grub.d` is created. |
| Hardening masks | `systemctl mask` fails on an existing package alias link, such as an enabled openssh-server's `sshd.service`. | Package unit links under `/lib` or `/usr/lib/systemd/system` are removed before masking. Existing masks are kept. Local units or other links are refused. |
| Diagnostics | Only `BLOCKED` was printed. | The fixed refusal text and the names of failed readback checks are printed. Before installing, the automation also prints a read-only guest survey to the serial evidence: the residue scan, runtime modes, the kernel command line and GRUB settings, and the unit links a mask would meet. |

The next `prepare` makes a new copy from the re-verified original and leaves attempt 1's copy in place. Nothing is
repeated beyond `prepare` itself.

## Review disposition (Codex, read-only, on `715dee9`)

| Finding | Disposition |
| --- | --- |
| Installer under `umask 077` refuses its own 0755 directories, and the bootstrap tree is unreadable to `postgres` | Fixed at source in candidate `3302368`, with a regression test. |
| Acceptance input extracted under `umask 077` is unreadable to the guest child | Fixed in `9ff36e3`: export under `umask 022`, with a test. |
| Root-owned checkout cloned under `umask 077` is unreadable to the launch account | Fixed in `9ff36e3`: recursive `u=rwX,go=rX`. |
| JSON plus QEMU exit 0 could accept a reset after the JSON | `judge_build` now requires the guest kernel's `reboot: Power down`, refuses `Restarting system` and any nonzero status line. Tests cover both cases. |
| Failure log could include an echoed password | Serial evidence is kept only from the begin marker on, including on failure, with a test. |
| Cleanup accepted a failed `systemctl list-units` as zero units | The command must now exit 0. |
| Sealed layout, grant single use, plan recheck, systemd-run syntax | OK. |

A focused Codex re-check of `715dee9..82f63bb` returned **ACCEPT**. All six findings are resolved and the fixes
introduced no new defect. Codex confirmed that Linux 6.1 prints `reboot: Power down` at emergency priority, which
`dmesg -n 1` still allows. One residual remains: if the serial console loses that last line, a successful installation
would be refused. That fails safe; the copy is kept and a new copy would be needed.

## Offline verification

`tests/test_vm_final02.py` (18 tests) and `tests/test_vm_provision_guest.py` (2 tests) cover:

- manifest parity with the README procedure, and refusal of links;
- the export of exactly the candidate's tracked files;
- marker bytes accepted by the installer's own `check_marker`;
- a guest command that is valid shell, never contains a whole marker, and with no system Python stops before the
  installer runs;
- provisioning JSON parsing that refuses a failed readback;
- the launcher service boundary and the grant environment;
- a networkless build boot;
- refusal of grants other than the rendered digests;
- the build verdict: reset after valid JSON, a late nonzero status and a missing power-down are all refused;
- serial evidence without the login exchange;
- the installer running under umask 022.

`test_uat_vm_final.py` still passes. No offline result qualifies real KVM.
