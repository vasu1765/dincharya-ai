# M2-FINAL-02 · Future-date VM qualification and positive Adhika acceptance

Continues [FINAL-01-VM](FINAL-01-VM.md) from the FINAL-01 handoff `26781d8`. Civil, lunar, worker recovery and Telegram
acceptance are complete and are not repeated. No clock or Adhika grant has been issued or consumed. Production
stays under STOP.

**Current VM candidate: `07f717da7b8fcc7935d3e460216c508ef57d2ad8`** (attempt 1 corrections, two review rounds and the boot-path audit, all below). **The first successor `33023687c6130c2cef1cbb84a0682c5133ed6786` was superseded by `0959113`, which in turn was superseded.** It was the minimal successor to the reviewed FINAL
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

### Review of the corrections (Codex, `0959113`: CHANGES-REQUIRED, fixed in `a61ed6d`)

| Finding | Correction |
| --- | --- |
| The ownership exemption applied to cron, at and sudoers too. An unowned `/etc/cron.daily/true → /usr/bin/true` passed. Local `.timer.d` schedule overrides were never scanned. | The exemption now covers only a same-named absolute link in `timers.target.wants` to a package-owned timer unit directly under `/lib` or `/usr/lib/systemd/system`. Cron, at and sudoers keep the plain ownership rule. Unowned `*.timer.d/*.conf` overrides are foreign. |
| Mask cleanup accepted dangling, unowned or `../` targets. | It removes only a direct link to a package-owned unit file. |
| `share_runtime` could change the mode of a multiply linked file reached from outside the trees. | It refuses a private multiply linked file. |
| GRUB loops expanded wildcards. | `set -f` inside each substitution, with a test. |
| Diagnostics printed whole readback rows; the survey printed raw kernel and GRUB values; command and inventory failures hid their cause. | Only failed check names are printed. The survey prints counts, schedule paths and `no-kvmclock`/`console=`/`clocksource=` tokens, bounded to 6,000 bytes, and never aborts the chain (tested under `sh -e`). Failed commands report their operation and exit status. The inventory refusal keeps its reason. |

### Boot-path audit before any grant (fixed in `8a8830b`)

A read-only audit of every boot-time stage (gate, journey, child, units, clock checks) found defects that the
provisioning step cannot reveal. Each would have consumed a grant.

| | Defect | Effect | Correction |
| --- | --- | --- | --- |
| B1 | The gate and the child started `/opt/dincharya-uat/runtime-python`, a link outside the venv. Python looks for `pyvenv.cfg` next to the path it was started from, so the venv was ignored (reproduced with Python 3.12). | The Adhika child cannot import psycopg. The clock run passes; the Adhika grant is lost. | Both start the interpreter the link names (one level), which the gate also matches against the installation record before it attests. |
| B2 | The gate reads `/proc/1/environ`. PID 1's capabilities exceed the units' bounding set, so the kernel's ptrace access check refuses. | Every boot fails at readiness. | Both units bound `CAP_SYS_PTRACE`. |
| B3 | The journey ran `systemctl --no-block poweroff` from inside its own running oneshot. The shutdown transaction stops the unit with SIGTERM, so the result is `signal`, and `failure-cleanup` zeroes the sealed report. | Every successful run is erased. | The in-script request is removed; the journey unit has `SuccessAction=poweroff`. |
| B4 | sysfs prints the RTC name as `<driver> <device>` (this host: `rtc_cmos PNP0B00:00`). | Clock qualification always fails. | The driver word is compared. |
| B5 | QEMU's migratable `host` model hides `invtsc`, so the guest never reports `nonstop_tsc`. | Clock qualification always fails. | `-cpu host,+invtsc` in every guest command line (the plan digests change). |
| P1 | `runuser` opens a PAM session whose audit record needs `CAP_AUDIT_WRITE`. | Possibly every PostgreSQL command fails. | A direct uid/gid switch with no supplementary groups; no privilege added. |
| P2 | The unit timeout runs from ExecStart, but the guest deadlines started after the gate. | A slow run could be killed and erased. | Deadlines count from process start (`/proc/self/stat`). |
| P3 | Informational watchdog lines (skipped or retried check) matched the instability pattern. | A false clock failure. | Those two exact forms are exempt; instability lines are still refused. |

### Review of `8a8830b` (Codex: CHANGES-REQUIRED, fixed in the next commit)

| Finding | Disposition |
| --- | --- |
| The poweroff-failure tests became success-path tests, so a failed shutdown after the seal is no longer covered. | The host-side guarantee already existed. A regression now shows `witness_exit` refuses sealed evidence without exactly one guest-initiated QMP shutdown. NATIVE-TIMESHIFT.md states the new guest guarantee. |
| The timer scan missed nested user timers, user drop-ins and type-wide `timer.d` drop-ins. | Every unit root, including each home's `~/.config/systemd/user`, is scanned recursively for `*.timer`, `*.timer.d/*.conf` and `timer.d/*.conf`. |
| `+invtsc` without `enforce` lets QEMU start with the feature filtered, which costs the clock grant. | Not adopted: `enforce` would also refuse on any unrelated filtered `host` feature under nested Hyper-V. The provisioning boot now uses the same `+invtsc`, and `prepare` refuses before sealing, before any grant exists, unless the guest reports `constant_tsc` and `nonstop_tsc`. |
| Re-check of `347b617`: `~/.local/share/systemd/user` was not scanned, and a linked user unit directory was skipped. | Both user unit paths of every home are scanned; a linked unit directory is itself reported as foreign (`ab9a32d`). (1) and (3) were confirmed closed and the candidate pin correct. |
| SuccessAction semantics, the stat field and `CLOCK_BOOTTIME`, the direct identity switch, the venv link and record agreement, the RTC word, `CAP_SYS_PTRACE` | Confirmed correct. |

`tests/test_vm_bootpath_final02.py` fails on `a61ed6d` and passes on the corrected candidate.

A final focused Codex re-check of `ab9a32d` returned **ACCEPT**. The user-schedule gap is closed with no false
positive for empty or absent user directories. The L3 merge touched no VM path, and `CANDIDATE` names the commit
containing every VM fix. The full offline suite at `ddbddbd` ran 2,479 tests: OK, 10 skipped. Existing tests were changed
only where they encoded the old poweroff, `runuser` or link behaviour, each with an equivalent assertion.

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

## Attempt 2 (25 Dec 2026, 05:29 UTC): stopped in the guest installer, nothing consumed

`prepare` with candidate `ab9a32d`. Evidence: `~/dincharya-vm-build/evidence/final02-20261225T052952Z-4c30875b`;
the copy is kept at `/var/lib/dincharya-vm-build/final02-20261225T052952Z-4c30875b/build/copy.qcow2`. No grant exists.

The bounded survey worked as intended. The host passed the pre-grant TSC check (`constant_tsc=1 nonstop_tsc=1`,
clocksource `tsc`). The residue scan found no clusters, sudoers or schedules. The runtime trees are present (the venv
`0700`, as expected). The kernel command line has `no-kvmclock` once. The installer named its refusal:
`InventoryRefused: unsupported ELF program header table`.

| Stage | Defect | Correction (`f12e122`) |
| --- | --- | --- |
| Inventory build | CPython installs relocatable objects (`config-3.12-x86_64-linux-gnu/python.o`: `ET_REL`, no program headers). The parser required program headers on every ELF file. | A relocatable object with no program headers is inventoried and hashed as data; the loader never maps one. Executables and shared objects keep the strict checks. Refusals now name the file. |
| Inventory closure (next in line; found by a host smoke test) | psycopg-binary 3.2.13's bundled `libssl` names its bundled `libcrypto` sibling and has no RPATH of its own. glibc resolves it by reusing the SONAME the extension already loaded through its RPATH. The closure resolves each in-root ELF on its own and refused. | A dependency that resolves nowhere else but names an inventoried file in the requester's own directory is that file. It is pinned like every other in-root file; a missing sibling is still refused. |
| GRUB hardening (next in line; seen in the survey) | The runtime already ships `/etc/default/grub.d/99-dincharya-uat.cfg` (`no-kvmclock`, `console=ttyS0`). The installer required that path to be absent. | The installer's drop-in is `grub.d/zz-dincharya-uat.cfg`, sourced after every other drop-in under C, C.UTF-8 and en_US.UTF-8. It strips and resets the token, so the exactly-once readback holds; the existing file and its console are kept. |

Codex review of `f12e122` (CHANGES-REQUIRED) found the first closure change too loose: it accepted any same-named
sibling without evidence that glibc would load it. `111122d` replaces it with glibc's search order. That is the
requester's RPATH, then the DT_RPATHs inherited from the chain that loaded it (none after a RUNPATH), then RUNPATH,
the cache and the defaults. A library unresolvable on its own is accepted only if another inventoried object loads it
and it resolves in every such chain. Only an unresolved dependency is ever deferred; every integrity refusal stays final.
For psycopg-binary, libssl reaches libcrypto through libpq's `$ORIGIN`. Hardening now also locks every account
with a usable password whatever its shell, which the passwords readback requires. Codex confirmed the ELF, GRUB
(`LC_ALL=C` glob order) and survey changes.

The re-check of `111122d` (CHANGES-REQUIRED) found three closure defects. Deferral depended on traversal order, RPATH
cycles did not terminate, and `$ORIGIN` came from a symlink's target instead of the opened alias. Absolute requests
also escaped the trusted-directory check. `27cf280` fixes all of them. Synthetic-ELF regressions fail or hang on
`111122d`; the host psycopg/CPython inventory still builds. The next re-check found that a `..` after a symlinked RPATH component was
collapsed textually. `7ac67b4` resolves search directories with realpath, so a symlink is resolved before `..`, as the
kernel does. `e7beedf` makes that resolution strict, so a missing component before `..` reaches nothing. `07f717d` first checks the raw path with stat, the kernel's own traversal, so a regular file before `..` also
reaches nothing. **Codex re-check of `07f717d`: ACCEPT** (no material issue left in the closure; the pin matches).

A host smoke test now builds an inventory over the host CPython 3.12 stdlib (including `python.o` and `lib-dynload`),
the pinned psycopg-binary wheel and `dist-packages`: 14,637 entries in 2.9 s. Before the change it was refused at both
inventory points. The survey also reports entry counts for the state directories that hardening requires to be empty.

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

`tests/test_vm_installer_final02.py` (17 tests) and `tests/test_vm_bootpath_final02.py` (10 tests) cover attempt 1, the
review corrections and the boot-path audit. `test_uat_vm_final.py` still passes. No offline result qualifies real KVM.

## Attempt 3 (25 December 2026, evidence `final02-20261225T061627Z-fd7e7ac9`)

**Outcome:** guest installation, readback, shutdown and sealing passed. Sealed guest
`e60c0717afdc32d2cfd9aac92ab3c8590ff6d8dfd18263ca9396fd8e3635e69e`, input
`58659479423a035e65740ca2cd666d824d2b48c098f72f37ea64d165b7453dbb`, candidate `07f717d`. `vm plans` then stopped
with `VM qualification blocked: TargetRefused`. No grant was rendered, claimed or consumed.

**Exact condition:** `vm_qualification.candidate_checkout` → `_clean_checkout` refused, with "the launcher must run from
a clean checkout of exactly the candidate commit". `seal()` copied the service checkout with
`cp -r --no-preserve=ownership,mode`, which created every file without execute bits. `git status` therefore reported
all 29 tracked executables (mode 100755) as modified. A local reproduction of the same commands gives 29 dirty paths.
The launcher prints only the exception class; its fixed text came from the reproduction.

**Correction (host automation only; the candidate, sealed media and evidence are unchanged):**
- `service_checkout()` keeps the mode bits (`--no-preserve=ownership`); `chmod -R u=rwX,go=rX` then gives 0755 for
  executables and 0644 for the rest.
- Before the launcher is called, it checks as root that `HEAD` is the candidate and `git status` is empty.
- `resume-plans` renders the digests from the sealed attempt without repeating the copy, provisioning or sealing. It
  requires step `provisioned`, no plans, the same candidate and the sealed paths. It re-verifies the guest and input
  SHA-256, the firmware and the retained runtime. It also requires an empty run root and grant ledger. It derives
  every attempt path from the validated tag, as `prepare` does, and refuses a `state.json` that disagrees. The full
  installed and evidence media records must equal the one rebuilt from the pinned tools and the sealed state. The new
  checkout is built and verified beside the old one (`checkout.next`) before the swap. The refused checkout is kept
  as `checkout.refused-<time>`, and an interrupted earlier resume is recovered. The digests are then rendered
  through the unchanged `vm plans`.
- Codex review of `9d4ce62` (CHANGES-REQUIRED) asked for the tag-derived paths, the full media record and the build
  beside the old checkout. They are corrected in `18d9725`. Its re-check asked for the backup path to be recorded
  before the move (with `state.json` now written atomically) and for the state-file location to be checked when no
  `--state` is given. Both are corrected in the next commit.

**Offline prediction:** both digests come only from the candidate tree, the media record and the pinned QEMU hashes.
Computed from two clean checkouts of `07f717d` in different locations, they agree:
- clock `bd4fbeddd4d8d9f3544d503516ba019f714879c470d88905c8a1d5759f133930`
- Adhika `f6d1d5167b51dc359cc57f6ab008c26149946dbdd50d7ce23dce0c32ad26434f`

The authoritative digests are the ones `resume-plans` prints from the service. A mismatch stops the attempt.


## Attempt 3 execution (25 December 2026, 07:26 UTC): clock qualification stopped, clock grant consumed

`resume-plans` rendered exactly the predicted digests. `execute` then stopped at the first launcher call:
`STOP: vm clock failed (exit 1): VM qualification blocked: Unqualified`.

**Retained evidence, read without privilege:**

| Item | Finding |
|---|---|
| Transient unit `dincharya-vm-final02-clock-…` | Started 07:26:11 and exited 1 at 07:26:52 (41 s wall, 43.5 s CPU including QEMU). It was collected afterwards, and no FINAL-02 unit remains. |
| QEMU | No process remains. |
| Host clock | No time-change entry was logged around the run. |
| Pre-boot checks of `run()` | QEMU, qemu-img and the firmware each have one link and are root-owned. The run root is created as `dincharya-vm-time`, 0700. The `normal` argv is consistent with the canonical command. |
| State | `plans-rendered` (not saved as `clock-passed`). The Adhika launcher was never called. |
| `vm-clock.stderr.txt` | One line, the exception class. |

**The failing phase and assertion cannot be determined from the retained evidence.** That is itself the
demonstrated defect:
- `vm_qualification.main` prints only `type(error).__name__`.
- `_run_phase` invalidates the phase's evidence disk and deletes its directory in `finally`, by design.
- The sealed QEMU argv sets `-serial none`.

The failure is one of: guest clock or clocksource, kernel-log checks, the SQL/Python agreement, boot or shutdown
witness, or host interval. It happened in or before the first (`normal`) or second boot. Nothing retained
distinguishes these. A broader offline audit cannot replace the missing native data, so none was undertaken.

**Grants.**
- The clock grant `bd4fbedd…` was consumed (`claim` writes its marker before any boot). Without a receipt it can never
  run again: a second claim fails on the existing marker.
- The Adhika grant `f6d1d516…` was never claimed. It cannot be used, because `vm plan`/`vm run` need the clock receipt
  `bd4fbedd….clocks.json`, which can no longer be created.
- Both stay recorded as superseded; nothing reuses them.
- The ledger and run-root readback need root. `renew-clock` performs it and refuses unless the ledger holds exactly
  `bd4fbedd….consumed` (no receipt, no Adhika marker) and the run root is empty.

**Correction (host automation only; the candidate `07f717d`, sealed media and service checkout are reused):**

The guest's input is the whole `git archive` of the candidate. Any change to the candidate's launcher would
therefore change the guest source manifest and force a rebuild.

- **Diagnosing launcher.** `vm()` runs the candidate's own code from the same verified checkout through
  `python3 -B -c LAUNCHER`, which follows the candidate's main. It keeps the same choices, the same `invoke(...)`
  call and JSON output, and the same exception classes. Every `invoke` still verifies the checkout clean at the
  candidate.
  - On a refusal it also prints `reason:`, `raised at:` (file:line and function, skipping the `require`/`refuse`
    helpers), and `phase:`.
  - For a clock-check refusal it prints a bounded `observation:`:
    - sample fields and their spread;
    - boot seconds, host interval and drift;
    - kernel-log size, record count, first and last records, malformed headers, and the first sequence gap;
    - up to 60 clock-related records, each cut to 200 characters plus an ellipsis. They include the kernel command
      line and the run's random nonce, which are synthetic and carry no credential.
    - Integers beyond ±10^18 and non-finite floats are shown as placeholders. The observation is best effort: if
      building it fails, it reads `{"unavailable": <class>}` and the candidate's own refusal still propagates.
  - Two tracing wrappers record the phase name, which is cleared when a phase returns, and the `check` inputs. Arguments, results and exceptions pass through
    unchanged.
  - Offline tests pin that the launched modules are byte-identical to `07f717d`, and that the candidate calls both
    traced functions through module globals.
  - The STOP line now carries the reason and phase. The observation stays in `vm-clock.stderr.txt`.
- **`renew-clock`.** Allowed only from step `plans-rendered`, or from an interrupted `renewing` with no clock
  receipt, for this candidate and attempt. It verifies:
  - that no QEMU process or FINAL-02 unit remains;
  - the sealed guest and input SHA-256, the firmware, the runtime and the media record;
  - that the ledger is exactly the consumed clock grants;
  - that every earlier run root is empty.

  It then records the renewal (the consumed clock digest, the superseded Adhika digest and the run roots) before any
  privileged change. It moves the failed run's evidence files to `renewal-<n>/` and creates
  `<stage>/run-<n>` (`dincharya-vm-time`, 0700). It installs the media record with the new run root and renders
  two new digests through `vm plans`. A digest equal to a consumed or superseded one is refused. The approval packet
  lists the superseded grants. Nothing is installed, provisioned or sealed again.

**Predicted renewed digests:** computed offline from `07f717d` with the same method, which reproduces
`bd4fbedd…`/`f6d1d516…` exactly for `run`. For `<stage>/run-2`:
- clock `ef8503a192191d8c6c67ebcb6c7847a3816ebc280c3930fb92cc756ab1b0cfb2`
- Adhika `071c5d840f1734cba612f28c1f6d0c386b4f4224cea3899f6176cef927a20b52`

The authoritative values are the ones `renew-clock` prints from the service.

**What the diagnostics cover:**
- Every refusal names its reason and raising line.
- `phase:` appears only for a refusal from inside a phase.
- `observation:` appears only when `check` refused in that phase. A refusal in report validation, the exit witness
  or the evidence reader carries its reason and line only. If cleanup then raises its own refusal, that final
  refusal is reported, exactly as the candidate does, alongside the earlier `check` observation.

**Review (Codex, `a415651`):** CHANGES-REQUIRED for the FINAL-02 part. Corrected in the next commit:
- An observation failure (for example an overflowing integer) could replace the refusal; it is now best effort.
- Interrupted media writes could strand a renewal; both records are now staged and atomically renamed.
- Whitespace-ambiguous `ls -A` listings are replaced by NUL-separated `find -printf '%P\0'` names.
- The over-broad wording above is corrected.

Re-check of `7146650`: ACCEPT, with one Low documentation edge case, recorded above.

If the next clock run is refused again, these fields identify the cause. A guest-clock
cause such as a TSC watchdog under nested KVM is a qualification result, not a tooling defect. It would be reported
for an owner decision, never relaxed to pass.
