# M2-FINAL-03 · PAN-07 host qualification

**OPEN-VM.** The first renewal reached the host verifier and failed during the
normal-date boot. Neither shifted clock check nor the two-boot Adhika journey
ran. The remaining publication decision is distinct from this disposable test.

## 25 December 2026 · first renewal

Source is the sanitized state, plans and clock-refusal observation under
`final02-20261225T061627Z-fd7e7ac9`. The guest source is `07f717d`.
The retained plan and state agree on both digests. The sealed guest, raw
input and BIOS recorded pins begin `e60c0717afdc`, `58659479423a` and
`1a9ea4f17bcf`. Recheck the actual media on the host before reuse.

| Scope | Clock | Adhika | Disposition |
| --- | --- | --- | --- |
| Original run | `bd4fbedd…` | `f6d1d516…` | Clock consumed. Its recorded ledger marker matched on renewal. No clock receipt. The paired Adhika digest is superseded. |
| Run 2 | `ef8503a1…` | `071c5d84…` | Clock consumed before boot. No usable receipt. The paired Adhika digest is superseded. |

The [renewal procedure](FINAL-02-VM.md) checks the privileged ledger,
scratch roots, QEMU, units and media. No privileged inventory was read in
this review. The last refusal was retained at 14:54:24 UTC in
`vm-clock.stderr.txt`. State stayed `plans-rendered`. That step alone
does not grant another execution.

| Native observation | Measured |
| --- | --- |
| Phase and refusal | `normal`, `Unqualified`, `kernel log timestamps go backwards`, [clock_qualification.py:182](../../tools/uat/isolated/clock_qualification.py#L182) |
| Guest clocks | Python, PostgreSQL, CLOCK_REALTIME and CMOS RTC span 0.056189 s. The 2 s assertion passed. |
| Guest source | `tsc` active, `constant_tsc` and `nonstop_tsc` present, `no-kvmclock` set. The selected records include HPET reference calibration and a final switch to TSC. |
| Host sample | 21.103155 s boot, 21.103 s displayed host interval, 0.000 s displayed drift. Guest realtime advanced about 19.246 s from the initial host epoch. |
| Kernel evidence | 37,433 bytes, 490 sequenced records numbered 0–489, complete final newline, zero malformed headers, zero detected sequence gaps. The 37 selected messages contain no TSC instability warning. |

The boot reached the guest-initiated QMP exit check and integrity validation
before sample inspection. The first adjacent timestamp reversal triggers a
hard failure. Later checks, including the final watchdog verdict and host
interval decision, are unqualified. The selected evidence contains no
adjacent timestamp pair, so the size and location of the reversal are unknown.

## Diagnosis and next controlled comparison

The log timestamps measure a different quantity from SQL wall time. Linux
6.1 [samples local_clock before message formatting and ring-buffer
reservation](https://github.com/torvalds/linux/blob/v6.1/kernel/printk/printk.c#L2007-L2065).
With two guest CPUs a delayed writer can reserve a record after another
writer sampled later. This is a possible ordering effect. The evidence
does not establish that it happened here or that nested KVM is unstable.

The host observation previously lost the offending pair during filtering.
It now reports `kernel.timestamp_reversals` with the count, maximum adjacent
drop in microseconds, and the first reversed pair including sequence numbers,
timestamps and bounded message excerpts. The strict refusal propagates.
[Offline regressions](../../tests/test_vm_final02.py) include two backwards
steps, an ordinary watchdog refusal and oversized input diagnostics.
Reproduce with `python3 -B -m unittest discover -s tests -p test_vm_final02.py`.

The smallest controlled change is a single virtual CPU on the same sealed
media. It removes concurrent guest CPU writers. It cannot rule out interrupted
logging or a genuine source fault. A normal-only infrastructure probe can
discriminate a repeat refusal before the full acceptance profiles. A probe
cannot qualify any journey. Full qualification still requires three clock
boots, distinct clusters, complete logs, TSC, watchdog checks, two-second
clock agreement, QMP shutdown and verified cleanup. Host time, production
projection range and source horizon remain fixed.

## If the virtualization boundary proves unsuitable

If the retained evidence identifies unstable TSC, watchdog skew or a rejected
clock sample on that host, use the same sealed pair on a direct, non-nested
Linux KVM host with invariant TSC. Re-probe the tool and firmware bindings
and obtain host-specific single-use grants. A disposable native Linux boot on
an available KVM-capable machine can supply that environment. A process-only
fake clock, frozen SQL response or host time change would lose independent
clock evidence. Software-only CPU emulation would also change the approved
clock model and therefore needs separate qualification.

## What qualifies the functional journey

After a real clock receipt, check all four [manifest cases](../../tools/uat/isolated/timeshift-adhika-manifest.json).
Binding checks use the SQL, Python, guest and RTC timestamps in each boot.
The earlier date must refuse the request beyond 400 days. The ordinary
selector must refuse in the qualified later window. Those refusals leave
the schedule untouched. The confirmed positive case materializes exactly
one 25 August 2031 occurrence at 09:00 IST with one 08:45 reminder, reconciled
to the SQL row, journal and receipt. Verify both owned guest exits, scratch
cleanup and sealed-media integrity before crediting the synthetic journey.
