# Targeted Codex review: FINAL-02 VM owner automation

Review only commit 715dee9 (`git show 715dee9`): scripts/vm-final02.py, tests/test_vm_final02.py and
docs/engineering/FINAL-02-VM.md. Read-only. Do not run sudo, QEMU, Docker or the network.

The owner will run this script on the Acer WSL host with their sudo password. It copies the retained v3 runtime,
provisions it with the reviewed provision-guest.sh over a serial root shell, seals it and drives the existing launcher
tools/uat/isolated/vm_qualification.py. Policy is D26 personal use: no redesign, no enterprise hardening. Report only
defects that would make a run fail, corrupt or modify the preserved runtime, consume or reuse a grant wrongly, run
outside the documented boundary, leak the typed guest passwords, or accept evidence that should be refused.

Check against: tools/uat/isolated/vm_qualification.py, timeshift.py (probe, protected_artifact, _check_host_boundary,
_check_chain), clock_qualification.py run, vm_bootstrap_install/install.py (check_marker, provision, residual,
readback), provision-guest.sh, NATIVE-TIMESHIFT.md, FINAL-01-VM.md, and the owner's prior v3 script pattern
(described in FINAL-02-VM.md).

Specific questions:
1. Will the sealed layout satisfy protected_artifact for image, input, bios, qemu and the root-owned checkout
   (ts.REPO), and will the run root and consumed dir satisfy probe/consumed_dir under the systemd-run service as
   dincharya-vm-time (primary group dincharya-vm-time, stage dir root:dincharya-vm-time 0750)?
2. Is the guest command correct shell and does the serial handling correctly distinguish success (installer prints
   JSON then systemctl poweroff, QEMU exits 0) from failure (nonzero rc marker)? Any race where success is refused or
   failure accepted?
3. Will `git status --porcelain --untracked-files=all` in the root-owned copied checkout, run by dincharya-vm-time
   with safe.directory, report clean? Any issue with `cp -r` of a fresh clone?
4. Does execute ever allow a grant to be used twice or a different plan to be run than the approved digests?
5. Anything in systemd-run property syntax (ReadWritePaths with two paths, --setenv, --pipe with stdin DEVNULL)
   that would fail?

Answer each with OK or a concrete defect (file:line, failure scenario, minimal fix). Final line: ACCEPT or
CHANGES-REQUIRED.
